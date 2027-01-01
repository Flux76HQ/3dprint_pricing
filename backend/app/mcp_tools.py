"""The tools of the MCP server: what an assistant can do in the app, in the name of the person who gave permission.

Every tool works through the app's own API handlers (`mcp_bridge.call`), so the rules are those of the screens. **The ceiling** (pinned by
`tests/test_mcp.py`): no tool removes anything, and none makes an invoice (an invoice number is claimed once and never given back) or touches users,
backups, settings or connections. A new tool that writes has to be classified there on purpose.

What the screens do in the browser and a tool therefore does here: turning a print file into a calculation (`_filament_rows`, the twin of `stockFor`
and `adoptSliced` in `frontend/js/projects.js`) and turning a model into order lines (`_model_lines`, the twin of `modelLines` in `orders.js`)."""
import base64
import binascii
import math
import re
import time
from decimal import Decimal

from . import colour_names, mcp_oauth
from .mcp_bridge import ToolError, call
from .mcp_fetch import fetch

MAX_ITEMS = 100
MAX_INLINE_BYTES = 6 * 1024 * 1024                  # a file sent inside the request itself, before base64
SAME_COLOUR = 10                                    # projects.js: how close a slicer's colour and a roll's are to be the same
ORDER_STATUSES = ("nieuw", "wacht_op_betaling", "in_behandeling", "verwerkt", "verstuurd", "afgehandeld", "geannuleerd")
ROUNDINGS = ("none", "0.05", "0.10", "0.50", "1.00", "5.00", "x.95", "x.99")


class Context:
    def __init__(self, user_id, language: str, base_url: str, max_upload_bytes: int):
        self.user_id, self.language, self.base_url, self.max_upload_bytes = user_id, language, base_url, max_upload_bytes

    def api(self, method, path, **kwargs):
        return call(self.user_id, method, path, language=self.language, **kwargs)


TOOLS: dict = {}


def tool(name, title, description, properties=None, required=(), *, kind="read", meta=None):
    """`kind`: `read`, `create` (adds something, changes nothing there was) or `change` (writes over something)."""
    def register(handler):
        TOOLS[name] = {"name": name, "title": title, "description": description, "kind": kind, "handler": handler, "meta": meta or {},
                       "schema": {"type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}
        return handler
    return register


def _s(description, **extra):
    return {"type": "string", "description": description, **extra}


def _n(description, low=0, high=10_000_000):
    return {"type": "number", "description": description, "minimum": low, "maximum": high}


def _i(description, low=1, high=100_000):
    return {"type": "integer", "description": description, "minimum": low, "maximum": high}


def _pick(item: dict, *keys) -> dict:
    return {k: item.get(k) for k in keys}


def _limited(items: list, limit=None) -> dict:
    limit = min(int(limit or MAX_ITEMS), MAX_ITEMS)
    return {"total": len(items), "items": items[:limit], "truncated": len(items) > limit}


def _matches(query: str, *values) -> bool:
    text = " ".join(str(v or "") for v in values).casefold()
    return all(word in text for word in str(query or "").casefold().split())


# --- finding things ------------------------------------------------------------------------------

def _model_row(ctx, ref) -> dict:
    """A 3D model by its id or its number (`12` or `#12`)."""
    text = str(ref or "").strip()
    for row in ctx.api("GET", "/api/projects"):
        if row["id"] == text or str(row["number"]) == text.lstrip("#"):
            return row
    raise ToolError(f"There is no 3D model '{text}'. Use list_models.")


def _order_row(ctx, ref) -> dict:
    text = str(ref or "").strip()
    for row in ctx.api("GET", "/api/orders"):
        if row["id"] == text or str(row["number"]) == text.lstrip("#"):
            return row
    raise ToolError(f"There is no order '{text}'. Use list_orders.")


def _customer_row(ctx, ref) -> dict:
    text = str(ref or "").strip()
    for row in ctx.api("GET", "/api/customers"):
        if row["id"] == text or str(row["number"]).casefold() == text.casefold():
            return row
    raise ToolError(f"There is no customer '{text}'. Use list_customers.")


def _by_name(items: list, ref, what: str) -> dict:
    """An item of a price list by id or name."""
    text = str(ref or "").strip().casefold()
    usable = [i for i in items if not i.get("archived")]
    found = [i for i in usable if i["id"] == text or i["name"].casefold() == text] or [i for i in usable if text and text in i["name"].casefold()]
    if len(found) != 1:
        names = ", ".join(i["name"] for i in usable) or "none yet"
        raise ToolError(f"Which {what} is '{ref}'? There is: {names}.")
    return found[0]


# --- reading -------------------------------------------------------------------------------------

@tool("list_models", "Search 3D models", "The 3D models with their cost price and selling price. A model is also what an order line and a sales advertisement are made from.",
      {"query": _s("Words of the name, or the number"), "limit": _i("At most this many", 1, MAX_ITEMS)})
def list_models(ctx, args):
    rows = [r for r in ctx.api("GET", "/api/projects") if _matches(args.get("query"), r["name"], r["number"])]
    return _limited([{**_pick(r, "id", "number", "name", "margin_pct", "vat_pct", "price_rounding", "for_sale", "listing_price", "updated_at"),
                      "prices": r["totals"]} for r in rows], args.get("limit"))


def _file_out(meta: dict) -> dict:
    return {**_pick(meta, "id", "filename", "kind", "size_bytes", "created_at"), **meta["analysis"]}


@tool("get_model", "Show a 3D model", "Everything about one 3D model: every calculation line and total, margin, the print files with all their specs "
      "(print time, grams and filaments per plate, dimensions, volume) and its sales advertisement.", {"model": _s("Id or number of the model")}, ["model"])
def get_model(ctx, args):
    project = ctx.api("GET", f"/api/projects/{_model_row(ctx, args['model'])['id']}")
    ids = list(dict.fromkeys([*(project.get("calc_files") or []), *(m["file_id"] for m in project.get("models") or [])]))
    files = []
    for file_id in ids:
        try:
            files.append(_file_out(ctx.api("GET", f"/api/print-files/{file_id}")))
        except ToolError:
            pass
    listing = ctx.api("GET", f"/api/projects/{project['id']}/listing")
    return {**_pick(project, "id", "number", "name", "notes", "object_description", "margin_pct", "vat_pct", "price_rounding", "links", "file_refs", "created_at", "updated_at"),
            "calculation": project["data"], "totals": project["totals"], "files": files,
            "listing": listing["listing"], "listing_photos": len(listing["photos"])}


@tool("get_print_file", "Read an uploaded file", "The specs of an uploaded STL, 3MF or G-code file: print time, grams and filaments per plate, dimensions and volume.",
      {"file_id": _s("Id of the uploaded file"), "material": _s("For a file without slicer data: material to estimate the weight with, e.g. PLA"),
       "fill_pct": _n("For that estimate: how full the part is, in percent", 1, 100)}, ["file_id"])
def get_print_file(ctx, args):
    meta = ctx.api("GET", f"/api/print-files/{_uuid(args['file_id'])}")
    out = _file_out(meta)
    if not meta["analysis"].get("plates") and meta["analysis"].get("volume_cm3"):
        out["estimate"] = _estimate(ctx, meta["id"], args.get("material") or "PLA", args.get("fill_pct") or 40)
    return out


def _uuid(value) -> str:
    text = str(value or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f-]{36}", text):
        raise ToolError(f"'{value}' is not an id.")
    return text


def _estimate(ctx, file_id: str, material: str, fill_pct) -> dict:
    densities = ctx.api("GET", "/api/print-files/materials")
    density = next((v for k, v in densities.items() if k.casefold() == str(material).casefold()), None)
    if density is None:
        raise ToolError(f"Unknown material. Known: {', '.join(densities)}.")
    return {**ctx.api("GET", f"/api/print-files/{file_id}/estimate", query={"density": density, "fill": fill_pct}), "material": material}


@tool("get_price_sources", "Show printers and price lists", "What calculations and orders are priced with: printers, energy tariffs, parts, accessories, packaging "
      "(with their stock) and the company's VAT percentage, currency and price rounding. Use the names or ids in create_model, update_model and create_order.")
def get_price_sources(ctx, args):
    prefs = ctx.api("GET", "/api/preferences")
    keep = lambda path, *keys: [_pick(i, *keys) for i in ctx.api("GET", path) if not i.get("archived")]
    return {"printers": keep("/api/printers", "id", "name", "purchase_price", "lifetime_hours", "power_kw"),
            "energy_tariffs": keep("/api/tariffs", "id", "name", "price_per_kwh", "is_default"),
            "parts": keep("/api/parts", "id", "name", "price", "unit", "stock"),
            "accessories": keep("/api/accessories", "id", "name", "price", "unit", "stock"),
            "packaging": keep("/api/packaging", "id", "name", "price", "stock"),
            "vat_pct": prefs.get("vat_pct", 21), "currency": prefs.get("currency", "EUR"), "price_rounding_for_new_models": prefs.get("price_rounding", "none")}


def _colour_match(kind: dict, wanted: str) -> bool:
    wanted = wanted.strip()
    if re.fullmatch(r"#?[0-9a-fA-F]{6}", wanted):
        code = "#" + wanted.lstrip("#").lower()
        return any(h and _gap(h, code) <= SAME_COLOUR for h in (kind.get("colour_hex"), kind.get("colour_code")))
    asked = set(colour_names.words(wanted))                 # "geel" also finds "Yellow"
    return bool(asked) and asked <= set(colour_names.words(kind.get("product_type"), kind.get("colour"), kind.get("colour_name_en")))


@tool("get_filament_stock", "Check filament stock", "How much filament is in stock per kind (brand, type, material, colour): grams on the shelf, grams reserved by open "
      "orders and grams still free. Filter on colour (Dutch or English name, or #rrggbb), material, brand or type.",
      {"colour": _s("e.g. 'zwart', 'yellow' or '#ff8800'"), "material": _s("e.g. PLA, PETG, TPU"), "brand": _s("e.g. Bambu Lab"), "type": _s("Product type, e.g. Matte")})
def get_filament_stock(ctx, args):
    kinds = ctx.api("GET", "/api/spools/stock")["groups"]
    for key, field in (("material", "material"), ("brand", "brand"), ("type", "product_type")):
        if args.get(key):
            kinds = [k for k in kinds if str(args[key]).casefold() in str(k.get(field) or "").casefold()]
    if args.get("colour"):
        kinds = [k for k in kinds if _colour_match(k, str(args["colour"]))]
    total = lambda key: str(sum((Decimal(str(k.get(key) or 0)) for k in kinds), Decimal(0)))
    return {**_limited([_pick(k, "brand", "product_type", "material", "colour", "colour_name_en", "colour_hex", "remaining_g", "reserved_g", "available_g",
                              "roll_count", "low") for k in kinds]),
            "total_remaining_g": total("remaining_g"), "total_available_g": total("available_g")}


@tool("get_printer_status", "Show printers and AMS", "What each printer is doing now (print, progress, time left) and which filament is in every slot of the AMS.")
def get_printer_status(ctx, args):
    for path in ("/api/haspelsync/live", "/api/bambu-cloud/live"):
        answer = ctx.api("GET", path)
        for _ in range(5):                              # the Bambu cloud connection opens at the first question: give a printer a moment to report
            if not any(p.get("error") == "bambu.live_waiting" for p in answer.get("printers", [])):
                break
            time.sleep(1.5)
            answer = ctx.api("GET", path)
        if answer.get("enabled"):
            if not answer["printers"]:
                return {"printers": [], "note": "A printer connection is set up, but no printer in the app is linked to it (Printers, the printer's serial number)."}
            return {"printers": answer["printers"]}
    return {"printers": [], "note": "No live connection to a printer is set up. The owner can set one up under Settings > Integrations (HaspelSync or the Bambu Lab cloud)."}


@tool("list_customers", "Search customers", "Customers with their contact details and number of orders.", {"query": _s("Name, number, city or e-mail"), "limit": _i("At most this many", 1, MAX_ITEMS)})
def list_customers(ctx, args):
    rows = ctx.api("GET", "/api/customers", query={"q": args.get("query") or ""})
    return _limited([_pick(r, "id", "number", "name", "city", "email", "phone", "origin", "orders") for r in rows], args.get("limit"))


@tool("get_customer", "Show a customer", "All fields of one customer.", {"customer": _s("Id or customer number")}, ["customer"])
def get_customer(ctx, args):
    return ctx.api("GET", f"/api/customers/{_customer_row(ctx, args['customer'])['id']}")


@tool("list_orders", "Search orders", "Orders, newest first. Statuses: nieuw (new), wacht_op_betaling (awaiting payment), in_behandeling (in progress), "
      "verwerkt (processed), verstuurd (sent), afgehandeld (done), geannuleerd (cancelled).",
      {"status": _s("Only this status", enum=list(ORDER_STATUSES)), "query": _s("Customer name, subject or number"), "limit": _i("At most this many", 1, MAX_ITEMS)})
def list_orders(ctx, args):
    rows = [r for r in ctx.api("GET", "/api/orders") if (not args.get("status") or r["status"] == args["status"])
            and _matches(args.get("query"), r.get("customer_name"), r.get("subject"), r.get("number"))]
    return _limited(rows, args.get("limit"))


def _order_out(order: dict) -> dict:
    lines = [{"line": n, **{k: v for k, v in line.items() if k not in ("cover_image_id", "position", "id")}} for n, line in enumerate(order["lines"], 1)]
    return {**{k: v for k, v in order.items() if k != "lines"}, "lines": lines}


@tool("get_order", "Show an order", "One order with its lines (numbered), totals, margins and invoice number.", {"order": _s("Id or order number")}, ["order"])
def get_order(ctx, args):
    return _order_out(ctx.api("GET", f"/api/orders/{_order_row(ctx, args['order'])['id']}"))


# --- files ---------------------------------------------------------------------------------------

_FILE_PARAM = {"type": "object", "description": "A file handed over by ChatGPT", "properties": {"download_url": {"type": "string"}, "file_id": {"type": "string"},
               "file_name": {"type": "string"}, "mime_type": {"type": "string"}}, "required": ["download_url", "file_id"], "additionalProperties": True}
_EXTENSIONS = (".stl", ".3mf", ".gcode")


def _bytes_of(ctx, args) -> tuple[bytes, str]:
    """The file of an upload tool: exactly one of `file`, `url`, `content_base64` or `content_text`."""
    given = [k for k in ("file", "url", "content_base64", "content_text") if args.get(k)]
    if len(given) != 1:
        raise ToolError("Give exactly one of file, url, content_base64 or content_text. For a large file use create_upload_link.")
    name = str(args.get("filename") or "")
    kind = given[0]
    if kind in ("file", "url"):
        url = args["file"].get("download_url") if kind == "file" and isinstance(args["file"], dict) else args.get("url")
        data, found = fetch(str(url or ""), ctx.max_upload_bytes)
        if kind == "file":
            name = name or str(args["file"].get("file_name") or "")
        return data, name or found
    if kind == "content_text":
        data = str(args["content_text"]).encode("utf-8")
    else:
        try:
            data = base64.b64decode(str(args["content_base64"]), validate=True)
        except (binascii.Error, ValueError):
            raise ToolError("content_base64 is not valid base64.") from None
    if len(data) > min(MAX_INLINE_BYTES, ctx.max_upload_bytes):
        raise ToolError("Too large to send inside the request. Use create_upload_link or url.")
    return data, name


@tool("upload_print_file", "Upload a 3D model or G-code", "Puts an STL, 3MF (also a sliced .gcode.3mf) or G-code file in the app and returns its specs and file_id. "
      "Then use create_model. Give one of: url (https address of the file), file (ChatGPT file), content_text (ASCII STL or G-code), content_base64 "
      "(small binary files). For a larger local file use create_upload_link.",
      {"filename": _s("Name with extension .stl, .3mf or .gcode"), "url": _s("https address to download the file from"), "file": _FILE_PARAM,
       "content_text": _s("The text of an ASCII STL or G-code file"), "content_base64": _s("The file, base64 encoded")},
      kind="create", meta={"openai/fileParams": ["file"]})
def upload_print_file(ctx, args):
    data, name = _bytes_of(ctx, args)
    if not name.lower().endswith(_EXTENSIONS):
        raise ToolError("Give a filename that ends in .stl, .3mf or .gcode.")
    return _file_out(ctx.api("POST", "/api/print-files", upload=(name, data)))


@tool("create_upload_link", "Make an upload link", "A one-time link (30 minutes) to send a file that is too large to pass along: the person opens it in a browser and "
      "picks the file, or you send it with: curl -F file=@model.3mf <url>. Then call get_upload to get the file_id. With purpose 'photo' the file becomes "
      "a photo of the model's sales advertisement.", {"purpose": _s("What the file is", enum=["model", "photo"]), "model": _s("For a photo: id or number of the model")},
      kind="create")
def create_upload_link(ctx, args):
    purpose = args.get("purpose") or "model"
    project_id = _model_row(ctx, args.get("model"))["id"] if purpose == "photo" else None
    token, upload_id = mcp_oauth.create_upload(ctx.user_id, purpose, project_id)
    return {"upload_id": upload_id, "url": f"{ctx.base_url}/mcp-upload/{token}", "expires_in_minutes": 30}


@tool("get_upload", "Check an upload link", "Whether a file arrived through an upload link, and what it is.", {"upload_id": _s("From create_upload_link")}, ["upload_id"])
def get_upload(ctx, args):
    found = mcp_oauth.upload_status(ctx.user_id, _uuid(args["upload_id"]))
    if not found:
        raise ToolError("There is no such upload.")
    return found


# --- models and calculations ---------------------------------------------------------------------

def _lab(value: str):
    channels = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in channels]
    f = lambda v: v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116
    x, y, z = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047), f(0.2126 * r + 0.7152 * g + 0.0722 * b), f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883)
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def _gap(a: str, b: str) -> float:
    return math.dist(_lab(a.lower()), _lab(b.lower()))


def _hex(value) -> str:
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})([0-9a-fA-F]{2})?", str(value or "").strip())
    return f"#{match.group(1).lower()}" if match else ""


def _kind_for(kinds: list, material, colour) -> "dict | None":
    """The kind in stock a filament of a file is: its material, and the colour that looks nearest (`stockFor` in projects.js)."""
    wanted = str(material or "").strip().upper()
    of = lambda k: str(k.get("material") or "").strip().upper()
    same = [k for k in kinds if wanted and of(k) == wanted]
    if not same:
        same = [k for k in kinds if wanted and of(k).startswith(wanted) and not re.match(r"[A-Z0-9]", of(k)[len(wanted):len(wanted) + 1])]
    code = _hex(colour)
    if not code:
        return same[0] if len(same) == 1 else None
    near = [(_gap(h, code), -float(k.get("remaining_g") or 0), n, k) for n, k in enumerate(same) if (h := _hex(k.get("colour_hex")) or _hex(k.get("colour_code")))]
    near = sorted(item for item in near if item[0] <= SAME_COLOUR)
    return near[0][3] if near else None


def _filament_row(kind, spools: list, label: str, grams, colour: str) -> dict:
    roll = None
    if kind:                                            # the roll nearest to empty, as the editor picks it
        open_rolls = sorted(kind["rolls"], key=lambda r: float(r["remaining_g"]))
        roll_id = open_rolls[0]["id"] if open_rolls else kind["spool_ids"][0]
        roll = next((s for s in spools if s["id"] == roll_id), None)
    if not roll:
        return {"spool_id": "", "colour": _hex(colour), "label": label, "grams": str(grams), "price_per_kg": "0"}
    per_kg = round(float(roll["price"]) / float(roll["roll_weight_g"]) * 1000, 2)
    return {"spool_id": roll["id"], "colour": _hex(colour), "label": " ".join(x for x in (roll["brand"], roll.get("product_type"), roll.get("colour")) if x),
            "grams": str(grams), "price_per_kg": str(per_kg)}


def _filament_rows(ctx, plates: list, overrides: list) -> list:
    kinds = ctx.api("GET", "/api/spools/stock")["groups"]
    spools = ctx.api("GET", "/api/spools")
    if overrides:                                       # the assistant names the filament itself
        rows = []
        for item in overrides:
            found = [k for k in kinds if (not item.get("colour") or _colour_match(k, item["colour"]))
                     and (not item.get("material") or str(item["material"]).casefold() in str(k.get("material") or "").casefold())
                     and (not item.get("brand") or str(item["brand"]).casefold() in str(k.get("brand") or "").casefold())]
            label = " ".join(str(item.get(k) or "") for k in ("brand", "material", "colour")).strip() or "Filament"
            if len(found) != 1 and item.get("price_per_kg") is None:
                names = "; ".join(f"{k['brand']} {k['product_type']} {k['material']} {k['colour']}" for k in (found or kinds)[:20])
                raise ToolError(f"'{label}' is not one kind of filament in stock. Name it further or give price_per_kg. There is: {names or 'nothing'}.")
            row = _filament_row(found[0] if len(found) == 1 else None, spools, label, item["grams"], "")
            if item.get("price_per_kg") is not None:
                row["price_per_kg"] = str(item["price_per_kg"])
            rows.append(row)
        return rows
    merged: dict = {}
    for plate in plates:
        for f in plate["filaments"]:
            key = (f.get("type"), _hex(f.get("color")) or f.get("color"))
            merged.setdefault(key, {**f, "grams": 0})["grams"] += f["grams"]
    return [_filament_row(_kind_for(kinds, f.get("type"), f.get("color")), spools, f"{f.get('type', '')} {f.get('color', '')}".strip() or "Filament",
                          round(f["grams"], 1), f.get("color")) for f in merged.values()]


def _machine_rows(ctx, printer_ref, tariff_ref, hours) -> tuple[list, list]:
    printers = ctx.api("GET", "/api/printers")
    usable = [p for p in printers if not p.get("archived")]
    if not usable:
        return [], []
    printer = _by_name(printers, printer_ref, "printer") if printer_ref else usable[0]
    tariffs = ctx.api("GET", "/api/tariffs")
    tariff = _by_name(tariffs, tariff_ref, "energy tariff") if tariff_ref else next((t for t in tariffs if t.get("is_default")), tariffs[0] if tariffs else None)
    rate = round(float(printer["purchase_price"]) / float(printer["lifetime_hours"]), 4)
    return ([{"label": printer["name"], "printer_id": printer["id"], "hours": str(hours), "price_per_hour": str(rate)}],
            [{"label": printer["name"], "tariff_id": tariff["id"] if tariff else None, "hours": str(hours), "kw": str(printer["power_kw"]),
              "price_per_kwh": str(tariff["price_per_kwh"]) if tariff else "0"}])


def _part_rows(ctx, items: list) -> list:
    rows = []
    for item in items or []:
        kind = item["kind"]
        path, group, link, what = {"part": ("/api/parts", "onderdeel", "part_id", "part"), "accessory": ("/api/accessories", "oplader", "accessory_id", "accessory"),
                                   "packaging": ("/api/packaging", "verpakking", "packaging_id", "packaging")}[kind]
        found = _by_name(ctx.api("GET", path), item["item"], what)
        rows.append({"group": group, link: found["id"], "label": found["name"], "quantity": str(item.get("quantity") or 1), "unit": found.get("unit") or "stuks",
                     "unit_price": str(found["price"])})
    return rows


_FILAMENT_ITEMS = {"type": "array", "maxItems": 16, "description": "Only to choose the filament yourself; without it the file's filaments are matched to the stock.",
                   "items": {"type": "object", "additionalProperties": False, "required": ["grams"], "properties": {
                       "material": _s("e.g. PLA"), "colour": _s("Name or #rrggbb"), "brand": _s("Brand"), "grams": _n("Grams per piece", 0, 100_000),
                       "price_per_kg": _n("Only for a filament that is not in stock")}}}
_ITEM_ITEMS = {"type": "array", "maxItems": 30, "description": "Parts, accessories and packaging from the price lists",
               "items": {"type": "object", "additionalProperties": False, "required": ["kind", "item"], "properties": {
                   "kind": _s("Which price list", enum=["part", "accessory", "packaging"]), "item": _s("Name or id"), "quantity": _n("Per piece of the model", 0)}}}
_LINKS = {"type": "array", "maxItems": 12, "description": "Links, e.g. where the model is from or where it is for sale; replaces the list",
          "items": {"type": "object", "additionalProperties": False, "required": ["url"], "properties": {
              "url": _s("https://..."), "kind": _s("Kind", enum=["model", "marktplaats", "bol", "etsy", "vinted", "webshop", "other"]), "label": _s("Label")}}}
_CALC_PROPERTIES = {"name": _s("Name of the model", maxLength=120), "notes": _s("Internal note", maxLength=2000), "object_description": _s("What the object is", maxLength=500),
                    "margin_pct": _n("Margin on the cost price, percent", 0, 1000), "vat_pct": _n("VAT percentage", 0, 100),
                    "price_rounding": _s("Round the price incl. VAT up to", enum=list(ROUNDINGS)), "printer": _s("Printer name or id (default: the first)"),
                    "energy_tariff": _s("Tariff name or id (default: the default)"), "print_hours": _n("Print time per piece in hours; default from the sliced file", 0, 10_000),
                    "filament": _FILAMENT_ITEMS, "items": _ITEM_ITEMS, "links": _LINKS,
                    "file_ids": {"type": "array", "maxItems": 12, "items": {"type": "string"}, "description": "Uploaded files of this model"},
                    "material": _s("For a file without slicer data (STL): material to estimate the weight with; default PLA"),
                    "fill_pct": _n("For that estimate: how full, percent; default 40", 1, 100)}


def _from_files(ctx, args, file_ids: list) -> dict:
    """What the files say: filament rows, hours and which files are 3D models (the twin of `adoptAll` in projects.js)."""
    metas = [ctx.api("GET", f"/api/print-files/{_uuid(i)}") for i in file_ids]
    plates, estimated, hours = [], [], 0.0
    for meta in metas:
        analysis = meta["analysis"]
        if analysis.get("plates"):
            plates += analysis["plates"]
            hours += sum(p.get("hours") or 0 for p in analysis["plates"])
        elif analysis.get("volume_cm3"):
            material = args.get("material") or "PLA"
            guess = _estimate(ctx, meta["id"], material, args.get("fill_pct") or 40)
            estimated.append({"index": 1, "filaments": [{"type": material, "color": "", "grams": guess["grams"]}]})
    return {"plates": plates, "estimated": estimated, "hours": hours, "models": [{"file_id": m["id"], "label": ""} for m in metas if m["analysis"].get("volume_cm3")],
            "calc_files": [m["id"] for m in metas], "exact": bool(plates) and not estimated}


def _summary(project: dict, notes: list) -> dict:
    return {**_pick(project, "id", "number", "name", "margin_pct", "vat_pct", "price_rounding"), "totals": project["totals"],
            "filament": project["data"].get("filament"), **({"attention": notes} if notes else {})}


def _attention(data: dict, hours, exact=True) -> list:
    notes = []
    if any(not float(r.get("price_per_kg") or 0) for r in data["filament"]):
        notes.append("A filament line has no matching roll in stock and no price yet.")
    if not hours:
        notes.append("There is no print time, so printer depreciation and energy are not in the price. Give print_hours.")
    elif not data["print"]["depreciation"]:
        notes.append("There is no printer in the app yet, so depreciation and energy are not in the price.")
    if not exact:
        notes.append("The weight is an estimate from the geometry (the file is not sliced).")
    return notes


@tool("create_model", "Create a 3D model with its price", "A new 3D model with its calculation, made from uploaded files (upload_print_file): filament is taken from the file "
      "and matched to the stock, print time from a sliced file, and the selling price follows from margin and VAT.", _CALC_PROPERTIES, ["name"], kind="create")
def create_model(ctx, args):
    prefs = ctx.api("GET", "/api/preferences")
    found = _from_files(ctx, args, args.get("file_ids") or []) if args.get("file_ids") else {"plates": [], "estimated": [], "hours": 0, "models": [], "calc_files": [], "exact": True}
    filament = _filament_rows(ctx, found["plates"] + found["estimated"], args.get("filament") or [])
    hours = args.get("print_hours") if args.get("print_hours") is not None else round(found["hours"], 2)
    billed = math.ceil(hours) if hours else 0                # machine time is charged in whole hours
    depreciation, energy = _machine_rows(ctx, args.get("printer"), args.get("energy_tariff"), billed) if billed else ([], [])
    data = {"filament": filament, "parts": _part_rows(ctx, args.get("items")), "print": {"depreciation": depreciation, "energy": energy}}
    body = {"name": args["name"], "notes": args.get("notes", ""), "object_description": args.get("object_description", ""),
            "margin_pct": args.get("margin_pct", 0), "vat_pct": args.get("vat_pct", prefs.get("vat_pct", 21)),
            "price_rounding": args.get("price_rounding") or prefs.get("price_rounding", "none"), "data": data, "links": args.get("links") or [],
            "calc_files": found["calc_files"], "models": found["models"]}
    return _summary(ctx.api("POST", "/api/projects", body=body), _attention(data, billed, found["exact"]))


@tool("update_model", "Change a 3D model or its margin", "Changes a model: name, margin, VAT, rounding, notes, links, print time, printer, filament, parts, or its files. "
      "Only what you give changes. Orders already made keep their own prices.", {"model": _s("Id or number of the model"), **_CALC_PROPERTIES}, ["model"], kind="change")
def update_model(ctx, args):
    project = ctx.api("GET", f"/api/projects/{_model_row(ctx, args['model'])['id']}")
    data = {"filament": [], "parts": [], **project["data"]}
    machine = {"depreciation": [], "energy": [], **(data.get("print") or {})}
    body = {k: project.get(k) for k in ("name", "notes", "object_description", "margin_pct", "vat_pct", "price_rounding", "source_url", "links", "calc_files", "models")}
    body.update({k: args[k] for k in ("name", "notes", "object_description", "margin_pct", "vat_pct", "price_rounding", "links") if args.get(k) is not None})
    exact = True
    if args.get("file_ids") is not None:
        found = _from_files(ctx, args, args["file_ids"])
        body.update(calc_files=found["calc_files"], models=found["models"])
        exact = found["exact"]
        if not args.get("filament") and (found["plates"] or found["estimated"]):
            data["filament"] = _filament_rows(ctx, found["plates"] + found["estimated"], [])
        if args.get("print_hours") is None and found["hours"]:
            args = {**args, "print_hours": round(found["hours"], 2)}
    if args.get("filament"):
        data["filament"] = _filament_rows(ctx, [], args["filament"])
    hours = args.get("print_hours")
    if hours is not None or args.get("printer") or args.get("energy_tariff"):
        old = next((r.get("hours") for r in machine["depreciation"] + machine["energy"] if r.get("hours")), 0)
        billed = math.ceil(float(hours if hours is not None else old or 0))
        if args.get("printer") or args.get("energy_tariff") or not (machine["depreciation"] or machine["energy"]):
            old_printer = next((r.get("printer_id") for r in machine["depreciation"] if r.get("printer_id")), None)
            machine["depreciation"], machine["energy"] = _machine_rows(ctx, args.get("printer") or old_printer, args.get("energy_tariff"), billed) if billed else ([], [])
        else:
            for row in machine["depreciation"] + machine["energy"]:
                row["hours"] = str(billed)
    if args.get("items") is not None:
        data["parts"] = _part_rows(ctx, args["items"])
    data["print"] = machine
    body["data"] = data
    changed = ctx.api("PUT", f"/api/projects/{project['id']}", body=body)
    billed = next((float(r.get("hours") or 0) for r in machine["depreciation"] + machine["energy"]), 0)
    return _summary(changed, _attention(data, billed, exact))


# --- the sales advertisement ---------------------------------------------------------------------

@tool("set_listing", "Set a sales advertisement", "The advertisement of a model for Marktplaats or another sales channel: title (max 80), description, price incl. VAT and EAN. "
      "One per model; fields you leave out stay as they are. The app does not place it on the channel itself: the person copies it from the app.",
      {"model": _s("Id or number of the model"), "title": _s("Title", maxLength=80), "description": _s("Text of the advertisement", maxLength=4000),
       "price": _n("Asking price incl. VAT", 0, 1_000_000), "ean": _s("EAN/GTIN")}, ["model"], kind="change")
def set_listing(ctx, args):
    project = _model_row(ctx, args["model"])
    current = ctx.api("GET", f"/api/projects/{project['id']}/listing")["listing"] or {"title": project["name"][:80], "description": "",
                                                                                      "price": project["totals"].get("sell_price_incl_vat"), "ean": ""}
    body = {k: args[k] if args.get(k) is not None else current.get(k) for k in ("title", "description", "price", "ean")}
    saved = ctx.api("PUT", f"/api/projects/{project['id']}/listing", body=body)
    return {"model": project["number"], "listing": saved["listing"], "photos": len(saved["photos"])}


@tool("add_listing_photo", "Add a photo to an advertisement", "Adds a photo to a model's sales advertisement, from a url, a ChatGPT file or base64. For a local file use "
      "create_upload_link with purpose 'photo'.", {"model": _s("Id or number of the model"), "url": _s("https address of the image"), "file": _FILE_PARAM,
                                                   "content_base64": _s("The image, base64 encoded")}, ["model"], kind="create", meta={"openai/fileParams": ["file"]})
def add_listing_photo(ctx, args):
    project = _model_row(ctx, args["model"])
    data, name = _bytes_of(ctx, args)
    ctx.api("POST", f"/api/projects/{project['id']}/listing/photos", upload=(name or "photo.jpg", data))
    return {"model": project["number"], "added": True}


# --- customers -----------------------------------------------------------------------------------

_CUSTOMER = {"name": _s("Name", maxLength=120), "number": _s("Customer number; empty takes the next free one"), "address": _s("Street and number"),
             "postal_code": _s("Postal code"), "city": _s("City"), "country": _s("Country"), "email": _s("E-mail"), "phone": _s("Phone"), "notes": _s("Internal note"),
             "origin": _s("Where the customer came from", enum=["", "marktplaats", "webshop", "other"]),
             "marktplaats_profile_url": _s("Their Marktplaats profile"), "marktplaats_chat_url": _s("The Marktplaats chat with them")}


@tool("create_customer", "Create a customer", "A new customer. Check list_customers first so nobody is added twice.", _CUSTOMER, ["name"], kind="create")
def create_customer(ctx, args):
    return ctx.api("POST", "/api/customers", body=args)


@tool("update_customer", "Change a customer", "Changes the fields you give of one customer; open orders without an invoice take the new details.",
      {"customer": _s("Id or customer number"), **_CUSTOMER}, ["customer"], kind="change")
def update_customer(ctx, args):
    current = ctx.api("GET", f"/api/customers/{_customer_row(ctx, args['customer'])['id']}")
    body = {k: current.get(k) for k in _CUSTOMER}
    body.update({k: v for k, v in args.items() if k in _CUSTOMER and v is not None})
    return ctx.api("PUT", f"/api/customers/{current['id']}", body=body)


# --- orders --------------------------------------------------------------------------------------

_LINE_KEYS = ("project_id", "project_number", "description", "quantity", "unit_price", "vat_pct", "cost_price", "margin_pct", "optional", "packaging",
              "base_price", "price_rounding", "stock_kind", "stock_item_id")


def _line_payload(line: dict) -> dict:
    return {k: line[k] for k in _LINE_KEYS if line.get(k) is not None}


def _model_lines(ctx, ref, quantity: int) -> list:
    """The lines a model becomes in an order: the model, and a line of its own per accessory (`modelLines` in orders.js)."""
    project = ctx.api("GET", f"/api/projects/{_model_row(ctx, ref)['id']}")
    totals = project["totals"]
    extras = [p for p in totals.get("parts", []) if p.get("group") == "oplader" and float(p.get("cost") or 0) > 0]
    cost = Decimal(totals["cost_price"]) - Decimal(totals["subtotals"].get("charger") or "0")
    if "packaging_cost" not in totals:
        cost -= Decimal(totals["subtotals"].get("packaging") or "0")
    vat = str(project["vat_pct"])
    lines = [{"project_id": project["id"], "description": project["name"], "quantity": quantity, "optional": False, "cost_price": str(cost), "margin_pct": "0", "vat_pct": vat}]
    for x in extras:
        count, price = float(x.get("quantity") or 0), float(x.get("unit_price") or 0)
        whole = x.get("unit") == "stuks" and count.is_integer() and 1 <= count <= 100_000 and round(price, 2) == price
        line = {"project_id": project["id"], "optional": True, "vat_pct": vat, "margin_pct": "0",
                "quantity": int(count) if whole else 1, "cost_price": str(x["unit_price"] if whole else x["cost"]),
                "description": x["label"] if whole else f"{x['label']} ({x.get('quantity')} {x.get('unit')})"}
        if whole and x.get("accessory_id"):
            line.update(stock_kind="accessory", stock_item_id=x["accessory_id"])
        lines.append(line)
    basis = ctx.api("POST", "/api/orders/model-basis", body={"project_id": project["id"], "accessories": lines[1:]})
    lines[0].update(base_price=basis["base_price"], price_rounding=basis["price_rounding"])
    for line in lines[1:]:                              # the lines above are per piece of the model
        line["quantity"] *= quantity
    return lines


def _order_lines(ctx, items: list) -> list:
    prefs = ctx.api("GET", "/api/preferences")
    lines = []
    for item in items or []:
        quantity = int(item.get("quantity") or 1)
        chosen = [k for k in ("model", "accessory", "packaging", "description") if item.get(k)]
        if not chosen:
            raise ToolError("Every line needs a model, accessory, packaging or description.")
        if item.get("model"):
            made = _model_lines(ctx, item["model"], quantity)
            if item.get("extra_margin_pct") is not None:
                made[0]["margin_pct"] = str(item["extra_margin_pct"])
            if item.get("description"):
                made[0]["description"] = item["description"]
            lines += made
            continue
        vat = str(item["vat_pct"] if item.get("vat_pct") is not None else prefs.get("vat_pct", 21))
        if item.get("accessory") or item.get("packaging"):
            kind = "accessory" if item.get("accessory") else "packaging"
            path = "/api/accessories" if kind == "accessory" else "/api/packaging"
            found = _by_name(ctx.api("GET", path), item[kind], kind)
            unit = found.get("unit") or "stuks"
            name = found["name"] if unit == "stuks" else f"{found['name']} ({'kg' if unit == 'g' else unit})"
            lines.append({"description": item.get("description") or name, "quantity": quantity, "optional": kind == "accessory", "packaging": kind == "packaging",
                          "cost_price": str(found["price"]), "margin_pct": str(item.get("extra_margin_pct") or 0), "vat_pct": vat,
                          "stock_kind": kind, "stock_item_id": found["id"]})
        elif item.get("cost_price") is not None:
            lines.append({"description": item["description"], "quantity": quantity, "cost_price": str(item["cost_price"]),
                          "margin_pct": str(item.get("extra_margin_pct") or 0), "vat_pct": vat})
        elif item.get("unit_price") is not None:
            lines.append({"description": item["description"], "quantity": quantity, "unit_price": str(item["unit_price"]), "vat_pct": vat})
        else:
            raise ToolError(f"The line '{item['description']}' needs a unit_price or a cost_price.")
    return lines


_LINE_ITEMS = {"type": "array", "maxItems": 50, "items": {"type": "object", "additionalProperties": False, "properties": {
    "model": _s("A 3D model (id or number); its price comes from the model"), "accessory": _s("An accessory of the price list"), "packaging": _s("Packaging of the price list (not listed on the invoice)"),
    "description": _s("Text of the line; required for a free line", maxLength=200), "quantity": _i("How many", 1),
    "unit_price": _n("Free line: price per piece incl. VAT"), "cost_price": _n("Free line: or cost price excl. VAT, with a margin"),
    "extra_margin_pct": _n("Margin in percent: on top of the model's price, or on the cost price", -100, 1000), "vat_pct": _n("VAT percentage", 0, 100)}}}
_ORDER = {"status": _s("Status", enum=list(ORDER_STATUSES)), "subject": _s("Subject", maxLength=200), "notes": _s("Internal note", maxLength=2000),
          "order_date": _s("YYYY-MM-DD"), "delivery_date": _s("YYYY-MM-DD")}


@tool("create_order", "Create an order", "A new order for a customer. Lines from a model take its selling price (plus an optional extra margin).",
      {"customer": _s("Id or customer number"), "lines": _LINE_ITEMS, **_ORDER}, ["customer", "lines"], kind="create")
def create_order(ctx, args):
    body = {k: args[k] for k in _ORDER if args.get(k) is not None}
    body.update(customer_id=_customer_row(ctx, args["customer"])["id"], lines=_order_lines(ctx, args["lines"]))
    return _order_out(ctx.api("POST", "/api/orders", body=body))


@tool("update_order", "Change an order", "Changes an order: status, subject, notes, dates, customer; adds lines; or changes quantity, extra margin or description of a line "
      "(line numbers from get_order). Lines cannot be removed here. An order with an invoice keeps its lines.",
      {"order": _s("Id or order number"), "customer": _s("Move to this customer (id or number)"), "add_lines": _LINE_ITEMS,
       "change_lines": {"type": "array", "maxItems": 50, "items": {"type": "object", "additionalProperties": False, "required": ["line"], "properties": {
           "line": _i("Line number"), "quantity": _i("New quantity"), "extra_margin_pct": _n("New margin percent", -100, 1000), "description": _s("New text", maxLength=200)}}},
       **_ORDER}, ["order"], kind="change")
def update_order(ctx, args):
    order = ctx.api("GET", f"/api/orders/{_order_row(ctx, args['order'])['id']}")
    only_status = set(args) <= {"order", "status"}
    if only_status:
        if not args.get("status"):
            raise ToolError("Say what has to change.")
        ctx.api("PATCH", f"/api/orders/{order['id']}/status", body={"status": args["status"]})
        return _order_out(ctx.api("GET", f"/api/orders/{order['id']}"))
    if order.get("invoice_number") and (args.get("add_lines") or args.get("change_lines") or args.get("customer")):
        raise ToolError("This order has an invoice: its lines and customer are not changed here.")
    body = {k: order.get(k) for k in ("status", "price_rounding", "order_date", "delivery_date", "subject", "notes", "customer_id", "invoice_date")}
    body.update({k: args[k] for k in _ORDER if args.get(k) is not None})
    if args.get("customer"):
        body["customer_id"] = _customer_row(ctx, args["customer"])["id"]
    lines = [_line_payload(line) for line in order["lines"]]
    for change in args.get("change_lines") or []:
        if not 1 <= change["line"] <= len(lines):
            raise ToolError(f"The order has no line {change['line']}.")
        line = lines[change["line"] - 1]
        if change.get("quantity") is not None:
            line["quantity"] = change["quantity"]
        if change.get("extra_margin_pct") is not None:
            if line.get("cost_price") is None:
                raise ToolError(f"Line {change['line']} has a typed price and no cost price, so it has no margin.")
            line["margin_pct"] = str(change["extra_margin_pct"])
        if change.get("description"):
            line["description"] = change["description"]
    body["lines"] = lines + _order_lines(ctx, args.get("add_lines"))
    return _order_out(ctx.api("PUT", f"/api/orders/{order['id']}", body=body))
