"""Domain API: printers, energy tariffs, filament spools, projects, preferences."""
import json
import re
import uuid
from decimal import Decimal, InvalidOperation

from flask import Blueprint, g, jsonify, request

from . import colour_codes, filament_groups, invoice_docs, invoice_numbers, label_designs, labels, lowstock, preferences, push, reservations, stock, stock_items
from .calc import PART_UNITS, ROUNDINGS, calculate
from .db import id_list, next_number
from .http import ApiError, config, json_body, login_required, pool, require_admin
from .i18n import LANGUAGES, L, tr

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.before_request
@login_required
def _guard():
    """Every route in this blueprint needs a session."""


# --- field validation -----------------------------------------------------------

def text(label, *, required=True, max_len=120):
    def check(value):
        value = "" if value is None else str(value).strip()
        if required and not value:
            raise ApiError(400, "err.required", label=L(label))
        if len(value) > max_len:
            raise ApiError(400, "err.too_long", label=L(label), max=max_len)
        return value
    return check


def number(label, *, minimum=0, strict=False, maximum=10_000_000):
    def check(value):
        try:
            n = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise ApiError(400, "err.not_number", label=L(label), value=value) from None
        if not n.is_finite() or n < minimum or (strict and n == minimum) or n > maximum:
            raise ApiError(400, "err.gt" if strict else "err.ge", label=L(label), min=minimum)
        return n
    return check


def optional_int(label, *, minimum, maximum):
    """A whole number in range, or None when left empty (stored as NULL)."""
    def check(value):
        if value is None or str(value).strip() == "":
            return None
        try:
            n = Decimal(str(value).replace(",", "."))
        except (InvalidOperation, ValueError):
            raise ApiError(400, "err.not_number", label=L(label), value=value) from None
        if n != n.to_integral_value() or not minimum <= n <= maximum:
            raise ApiError(400, "err.whole_between", label=L(label), min=minimum, max=maximum)
        return int(n)
    return check


def optional_number(label, *, maximum=10_000_000):
    """A number, or None when left empty (stored as NULL)."""
    check = number(label, maximum=maximum)

    def optional(value):
        return None if value is None or str(value).strip() == "" else check(value)
    return optional


def colour_hex(label):
    """A colour as #rrggbb (stored in lower case), or empty for none."""
    def check(value):
        value = "" if value is None else str(value).strip().lower()
        if value and not re.fullmatch(r"#[0-9a-f]{6}", value):
            raise ApiError(400, "err.colour_hex", label=L(label))
        return value
    return check


def choice(label, options):
    def check(value):
        if value not in options:
            raise ApiError(400, "err.choice", label=L(label), options=", ".join(options))
        return value
    return check


def boolean(label):
    def check(value):
        if not isinstance(value, bool):
            raise ApiError(400, "err.bool", label=L(label))
        return value
    return check


SERIAL = re.compile(r"[0-9A-Z]{6,32}")


def serial_number(label):
    """A printer's serial number the way HaspelSync keeps it (upper case, letters and digits only), or empty for none. It ends up in a path
    on HaspelSync (`haspelsync.py`), which is why nothing else gets through."""
    def check(value):
        value = "" if value is None else str(value).strip().upper()
        if value and not SERIAL.fullmatch(value):
            raise ApiError(400, "err.serial", label=L(label))
        return value
    return check


RESOURCES = {
    "printers": ("printers", {
        "name": text("f.name"),
        "purchase_price": number("f.purchase_price"),
        "lifetime_hours": number("f.lifetime", strict=True),
        "power_kw": number("f.power", maximum=100),
        "notes": text("f.notes", required=False, max_len=1000),
        "archived": boolean("f.archived"),
        "haspelsync_serial": serial_number("f.haspelsync_serial"),
    }, "name"),
    "tariffs": ("energy_tariffs", {
        "name": text("f.name"),
        "price_per_kwh": number("f.price_per_kwh", maximum=100),
        "is_default": boolean("f.default"),
    }, "name"),
    "packaging": ("packaging_items", {
        "name": text("f.name"),
        "price": number("f.price_per_piece"),
        "notes": text("f.notes", required=False, max_len=1000),
        "archived": boolean("f.archived"),
    }, "name"),
    "parts": ("part_items", {
        "name": text("f.name"),
        "price": number("f.price_per_unit"),
        "unit": choice("f.unit", PART_UNITS),
        "notes": text("f.notes", required=False, max_len=1000),
        "archived": boolean("f.archived"),
    }, "name"),
    "accessories": ("accessory_items", {
        "name": text("f.name"),
        "price": number("f.price_per_unit"),
        "unit": choice("f.unit", PART_UNITS),
        "notes": text("f.notes", required=False, max_len=1000),
        "archived": boolean("f.archived"),
    }, "name"),
    "filament-library": ("filament_library", {
        "brand": text("f.brand"),
        "product_type": text("f.type", required=False, max_len=60),
        "material": text("f.material", required=False, max_len=40),
        "colour": text("f.colour", required=False, max_len=40),
        "colour_hex": colour_hex("f.colour_hex"),
        "filament_id": text("f.filament_id", required=False, max_len=20),
        "sku": text("f.sku", required=False, max_len=60),
        "barcode": text("f.barcode", required=False, max_len=100),
        "refill": boolean("f.refill"),
        "roll_weight_g": number("f.roll_weight", strict=True),
        "diameter_mm": number("f.diameter", strict=True, maximum=5),
        "print_temp_c": optional_int("f.print_temp", minimum=0, maximum=500),
        "bed_temp_c": optional_int("f.bed_temp", minimum=0, maximum=200),
        "price": optional_number("f.roll_price"),
        "notes": text("f.notes", required=False, max_len=1000),
        "spoolmandb_id": text("f.spoolmandb_id", required=False, max_len=120),
    }, "lower(brand), lower(material), lower(product_type), lower(colour)"),
    "spools": ("filament_spools", {
        "brand": text("f.brand"),
        "product_type": text("f.type", required=False, max_len=60),
        "material": text("f.material", required=False, max_len=40),
        "colour": text("f.colour", required=False, max_len=40),
        "colour_hex": colour_hex("f.colour_hex"),
        "roll_weight_g": number("f.roll_weight", strict=True),
        "price": number("f.roll_price"),
        "remaining_g": number("f.remaining"),
        "barcode": text("f.barcode", required=False, max_len=100),
        "diameter_mm": number("f.diameter", strict=True, maximum=5),
        "print_temp_c": optional_int("f.print_temp", minimum=0, maximum=500),
        "bed_temp_c": optional_int("f.bed_temp", minimum=0, maximum=200),
        "notes": text("f.notes", required=False, max_len=1000),
        "notify_low": boolean("f.notify_low"),
        "archived": boolean("f.archived"),
        "spoolmandb_id": text("f.spoolmandb_id", required=False, max_len=120),
        "bambulab_id": text("f.bambulab_id", required=False, max_len=20),
    }, "brand, colour"),
}
OPTIONAL = {"notes", "archived", "unit", "is_default", "material", "colour", "colour_hex", "product_type", "power_kw", "barcode", "diameter_mm",
            "print_temp_c", "bed_temp_c", "notify_low", "filament_id", "sku", "refill", "haspelsync_serial", "spoolmandb_id", "bambulab_id"}


def _serialise(row: dict) -> dict:
    out = {}
    for key, value in row.items():
        if isinstance(value, uuid.UUID):
            out[key] = str(value)
        elif isinstance(value, Decimal):
            out[key] = str(value)
        elif hasattr(value, "isoformat"):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


def _validated(fields, body, *, partial):
    values = {}
    for name, check in fields.items():
        if name in body:
            values[name] = check(body[name])
        elif not partial and name not in OPTIONAL:
            check(None)  # raises the "is verplicht" message for a missing required field
    return values


def _share_notify(conn, row: dict, *, explicit: bool, creating: bool) -> dict:
    """`notify_low` belongs to the kind of filament, not to the roll: every roll with the same barcode (or, without one, the same
    brand, type, material and colour) gets the same value. Saving it on a roll sets it on all of them; a new roll that does not say
    anything takes over what its kind already has."""
    everyone = conn.execute("SELECT id, brand, product_type, material, colour, barcode, diameter_mm, notify_low FROM filament_spools").fetchall()
    kinds = stock.Kinds(everyone)                              # every roll, the archived ones too: their flag is kept in step
    key = kinds.key(row)
    siblings = [r for r in everyone if r["id"] != row["id"] and kinds.key(r) == key]
    if explicit:
        differing = [r["id"] for r in siblings if r["notify_low"] != row["notify_low"]]
        if differing:
            conn.execute("UPDATE filament_spools SET notify_low = %s WHERE id IN (SELECT value FROM json_each(%s))", (row["notify_low"], id_list(differing)))
    elif creating and not row["notify_low"] and any(r["notify_low"] for r in siblings):
        row = conn.execute("UPDATE filament_spools SET notify_low = true WHERE id = %s RETURNING *", (row["id"],)).fetchone()
    return row


def _refuse_mirrored(conn, spool_id, values: "dict | None", *, spoolman_on: bool, bambu_on: bool) -> None:
    """A roll that comes from Spoolman is Spoolman's to change while Spoolman is in use (a sync would put it back); only `notify_low` is the app's own. A
    roll of the Bambu Filament Manager is the cloud's in what the cloud keeps (`bambu_cloud.OWNED`) while the cloud is in use: those fields may be sent as
    they are (the form sends every field) but not changed, and the roll cannot be deleted. `values` None is a delete. A roll of the source that is not in
    use (`sources.py`) is a roll like any other until it is chosen again."""
    from . import bambu_cloud                               # imported here: that module imports this one
    row = conn.execute("SELECT * FROM filament_spools WHERE id = %s", (spool_id,)).fetchone()
    if row is None:
        return
    if row["spoolman_id"] is not None and spoolman_on and (values is None or not set(values) <= {"notify_low"}):
        raise ApiError(409, "spoolman.managed")
    if row["bambu_id"] is not None and bambu_on and (values is None or any(k in values and values[k] != row[k] for k in bambu_cloud.OWNED)):
        raise ApiError(409, "bambu.managed")


def _with_bambulab_id(conn, values: dict) -> dict:
    """A Bambu Lab roll that has no Bambu Lab ID yet takes the one the library knows for that filament (`filament_library.id_for`), so a roll that is added by
    hand, by scanning or in bulk has it without anybody typing it. A roll that has one, and a roll of another brand, is returned as it is."""
    if values.get("bambulab_id") or str(values.get("brand") or "").strip().lower() != "bambu lab":
        return values
    from . import filament_library                          # imported here: that module imports this one
    found = filament_library.id_for(filament_library._rows(conn), values)
    return {**values, "bambulab_id": found} if found else values


def _sources_in_use() -> tuple[bool, bool]:
    """(Spoolman in use, the Bambu cloud in use), asked before a request holds a connection (see `spoolman.address`, `bambu_cloud.settings`)."""
    from . import bambu_cloud, spoolman                     # imported here: those modules import this one
    return spoolman.enabled(), bambu_cloud.active()


def _refuse_taken_serial(conn, printer_id, serial: str) -> None:
    """A printer of HaspelSync is one printer here: another one that already names this serial number refuses it (the database insists too, this says which).
    `printer_id` is the printer being saved, None for a new one."""
    if not serial:
        return
    row = conn.execute("SELECT name FROM printers WHERE haspelsync_serial = %s AND haspelsync_serial <> '' AND id IS NOT %s",          # the second test is what lets SQLite use the partial index
                       (serial, None if printer_id is None else str(printer_id))).fetchone()
    if row:
        raise ApiError(409, "haspelsync.serial_taken", name=row["name"])


LISTS: dict = {}                     # path -> rows(conn): what `GET /api/<path>` answers, for whoever needs the same list (model_editor)


def _register(path, table, fields, order):
    kind = stock_items.PATHS.get(path)                          # packaging, parts and accessories keep a stock (`stock_items.py`)

    def rows(conn) -> list:
        if table == "filament_spools":                          # with the name of the group each roll is in (`filament_groups`)
            found = conn.execute(f"{filament_groups.SPOOLS_WITH_GROUP} ORDER BY s.archived, {order}").fetchall()
            kinds = stock.Kinds(r for r in found if not r["archived"])          # the kind of each roll, as the stock counts it (also for an archived roll)
            return [{**_serialise(r), "kind": kinds.key(r)} for r in found]
        found = conn.execute(f"SELECT * FROM {table} ORDER BY archived, {order}"
                             if "archived" in fields else f"SELECT * FROM {table} ORDER BY {order}").fetchall()
        return [_serialise(r) for r in found]

    LISTS[path] = rows

    def list_all():
        with pool().read() as conn:
            return jsonify(rows(conn))

    def create():
        body = json_body()
        values = _validated(fields, body, partial=False)
        delta = stock_items.delta_of(body.get("stock_delta")) if kind else None          # packaging, parts, accessories: how many there are to start with
        if delta is not None and delta < 0:
            raise ApiError(400, "err.stock_negative")
        if delta is not None:
            values["stock"] = delta
        group = filament_groups.clean(body.get("group"), required=False) if table == "filament_spools" else ""          # the name of a group, made when it is new
        # A roll may be added more than once (Dupliceren): `count` identical rolls, all or none, as many as a scanned delivery may hold.
        count = (optional_int("f.count", minimum=1, maximum=BULK_MAX_ROLLS)(body.get("count")) or 1) if table == "filament_spools" else 1
        cols = ", ".join(values)
        marks = ", ".join(["%s"] * len(values))
        with pool().connection() as conn:
            if table == "filament_library":
                from . import filament_library                  # imported here: that module imports this one
                filament_library.before_create(conn, values)     # refuses a filament that is already in the library
            if table == "printers":
                _refuse_taken_serial(conn, None, values.get("haspelsync_serial", ""))
            if values.get("is_default"):
                conn.execute(f"UPDATE {table} SET is_default = false")
            elif table == "energy_tariffs" and not conn.execute("SELECT 1 FROM energy_tariffs").fetchone():
                values["is_default"] = True  # the first tariff is the default
                cols, marks = ", ".join(values), ", ".join(["%s"] * len(values))
            if group:
                values["group_id"] = filament_groups.ensure(conn, group)
                cols, marks = ", ".join(values), ", ".join(["%s"] * len(values))
            if table == "filament_spools":
                values = _with_bambulab_id(conn, values)
                cols, marks = ", ".join(values), ", ".join(["%s"] * len(values))
            row = conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks}) RETURNING *",
                               tuple(values.values())).fetchone()
            if table == "filament_spools":
                row = _share_notify(conn, row, explicit="notify_low" in values, creating=True)
                if count > 1:                                   # the other rolls are the same kind, so they take the notification the first one ended with
                    copy = {**values, "notify_low": row["notify_low"]}
                    cols, marks = ", ".join(copy), ", ".join(["%s"] * len(copy))
                    for _ in range(count - 1):
                        conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(copy.values()))
                if body.get("add_to_library") is True:          # a roll typed in by hand may also be put in the library, if it is not there yet
                    from . import filament_library              # imported here: that module imports this one
                    filament_library.add_roll(conn, row, body.get("library"))
                row = filament_groups.named(conn, row)
        if table == "filament_spools":
            stock_changed()
        return jsonify(_serialise(row)), 201

    def update(item_id):
        body = json_body()
        values = _validated(fields, body, partial=True)
        moving = table == "filament_spools" and "group" in body          # the group is changed by `filament_groups.assign`, which also tells Spoolman
        group = filament_groups.clean(body.get("group"), required=False) if moving else ""
        delta = stock_items.delta_of(body.get("stock_delta")) if kind else None          # added to what is on the shelf, never a total
        if not values and not moving and delta is None:
            raise ApiError(400, "err.nothing_to_change")
        sets = ", ".join(f"{k} = %s" for k in values)
        spoolman_on, bambu_on = _sources_in_use() if table == "filament_spools" else (False, False)
        if moving:
            if values:                                                   # what else is sent must be allowed before the roll is moved
                with pool().read() as conn:
                    _refuse_mirrored(conn, item_id, values, spoolman_on=spoolman_on, bambu_on=bambu_on)
            filament_groups.assign([item_id], group, spoolman_on=spoolman_on)
            if not values:
                with pool().read() as conn:
                    row = conn.execute(f"{filament_groups.SPOOLS_WITH_GROUP} WHERE s.id = %s", (item_id,)).fetchone()
                return jsonify(_serialise(row))
        with pool().connection() as conn:
            if table == "filament_spools":
                _refuse_mirrored(conn, item_id, values, spoolman_on=spoolman_on, bambu_on=bambu_on)
            if table == "filament_library":
                from . import filament_library
                filament_library.before_update(conn, item_id, values)
            if table == "printers":
                _refuse_taken_serial(conn, item_id, values.get("haspelsync_serial", ""))
            if values.get("is_default"):
                conn.execute(f"UPDATE {table} SET is_default = false")
            row = (conn.execute(f"UPDATE {table} SET {sets} WHERE id = %s RETURNING *", (*values.values(), item_id)).fetchone() if values
                   else conn.execute(f"SELECT * FROM {table} WHERE id = %s", (item_id,)).fetchone())
            if row is not None and delta is not None:
                row = stock_items.adjust(conn, kind, item_id, delta)
            if row is not None and table == "filament_spools":
                row = filament_groups.named(conn, _share_notify(conn, row, explicit="notify_low" in values, creating=False))
        if row is None:
            raise ApiError(404, "err.not_found")
        if table == "filament_spools":
            stock_changed()
        return jsonify(_serialise(row))

    def delete(item_id):
        spoolman_on, bambu_on = _sources_in_use() if table == "filament_spools" else (False, False)
        with pool().connection() as conn:
            if table == "filament_spools":
                _refuse_mirrored(conn, item_id, None, spoolman_on=spoolman_on, bambu_on=bambu_on)
            row = conn.execute(f"DELETE FROM {table} WHERE id = %s RETURNING id", (item_id,)).fetchone()
        if row is None:
            raise ApiError(404, "err.not_found")
        if table == "filament_spools":
            stock_changed()
        return jsonify({"ok": True})

    bp.add_url_rule(f"/{path}", f"{path}_list", list_all, methods=["GET"])
    bp.add_url_rule(f"/{path}", f"{path}_create", create, methods=["POST"])
    bp.add_url_rule(f"/{path}/<uuid:item_id>", f"{path}_update", update, methods=["PATCH"])
    bp.add_url_rule(f"/{path}/<uuid:item_id>", f"{path}_delete", delete, methods=["DELETE"])


def stock_changed() -> None:
    """Something that changes what is on the shelf was saved: see whether a kind of filament has just run low."""
    lowstock.check(pool(), config())


for _path, (_table, _fields, _order) in RESOURCES.items():
    _register(_path, _table, _fields, _order)


def _bambulab_ids(conn, groups: list[dict]) -> None:
    """A kind in stock whose rolls have no Bambu Lab ID (a roll from before the field, or typed without) takes the one the library knows for that filament
    (`filament_library.id_for`: Bambu Lab only, by one of the kind's barcodes or by brand, material, type and colour, and none when the library is not
    sure). What a roll holds itself (`stock.groups`) is never replaced. The library is only read when a Bambu Lab kind lacks one."""
    missing = [g_ for g_ in groups if not g_["bambulab_id"] and str(g_["brand"] or "").strip().lower() == "bambu lab"]
    if missing:
        from . import filament_library                      # imported here: that module imports this one
        rows = filament_library._rows(conn)
        for g_ in missing:
            for code in (*g_["barcodes"], ""):              # each barcode of the kind, then its name
                g_["bambulab_id"] = filament_library.id_for(rows, {**g_, "barcode": code})
                if g_["bambulab_id"]:
                    break


def _stock(conn) -> dict:
    """What is left, per kind of filament and per material. A kind with the notification on says at what weight it is
    announced and whether it is under that now."""
    groups = stock.groups(stock.fetch(conn))
    reservations.add_to_stock(conn, groups)               # what the open orders hold of each kind, and what is left after that
    _bambulab_ids(conn, groups)                           # the Bambu Lab ID of each kind: its rolls' own, else the library's
    colour_codes.add_to_stock(conn, groups)               # its colour code: its rolls' own, else the library's or SpoolmanDB's (`colour_hex` stays what the rolls hold)
    limits = lowstock.settings(preferences.shared(conn))
    materials: dict[str, dict] = {}
    for g_ in groups:
        limit = lowstock.threshold_for(limits, lowstock.material_key(g_["material"])) if g_["notify_low"] else None
        g_["threshold_g"] = int(limit) if limit is not None else None
        g_["low"] = limit is not None and Decimal(g_["remaining_g"]) <= limit
        key = lowstock.material_key(g_["material"])           # "" = no material filled in
        name = (g_["material"] or tr("stock.unknown_material")).strip()
        m = materials.setdefault(key or name.lower(), {"material": name, "key": key, "roll_count": 0, "remaining_g": Decimal(0)})   # "PLA" = "pla"
        m["roll_count"] += g_["roll_count"]
        m["remaining_g"] += Decimal(g_["remaining_g"])
    return {"groups": groups, "materials": [{**m, "remaining_g": str(m["remaining_g"])}
                                            for m in sorted(materials.values(), key=lambda m: m["material"].lower())]}


LOW_FILAMENT_G = Decimal(1000)                         # a kind of filament with less than a kilo on the shelf is "nearly out" on the stock overview


@bp.get("/stock-overview")
def stock_overview():
    """The stock at a glance: the kinds of filament with less than a kilo left (`low_filament`, emptiest first) and, of packaging, parts and
    accessories, exactly how many there are of each (`stock_items.overview`). Worked out here; the page only draws it."""
    with pool().read() as conn:
        groups = stock.groups(stock.fetch(conn))
        reservations.add_to_stock(conn, groups)
        _bambulab_ids(conn, groups)
        low = sorted((g_ for g_ in groups if Decimal(g_["remaining_g"]) < LOW_FILAMENT_G), key=lambda g_: (Decimal(g_["remaining_g"]), str(g_["brand"]).lower()))
        out = {"low_filament": low, "filament_kinds": len(groups), "limit_g": int(LOW_FILAMENT_G)}
        out.update(stock_items.overview(conn))
    return jsonify(out)


@bp.get("/spools/stock")
def spool_stock():
    with pool().read() as conn:
        return jsonify(_stock(conn))


def _label_of(conn, code: str) -> "dict | None":
    """What a Spoolman label says (`spoolman.scanned_spool`): `{number, roll}`, the roll being the one that is that spool here (None when it has not been
    synced yet), or None when the code is no Spoolman label but an ordinary barcode. A label is a code that names one spool, so it is never a barcode:
    the roll form, the scan list and the search all ask this first."""
    from . import spoolman                                  # imported here: that module imports this one
    number = spoolman.scanned_spool(code)
    if number is None:
        return None
    row = conn.execute(f"{filament_groups.SPOOLS_WITH_GROUP} WHERE s.spoolman_id = %s", (number,)).fetchone()
    return {"number": number, "roll": _serialise(row) if row else None}


@bp.get("/spools/scan")
def scan_spool():
    """What a scanned code is: a label printed by Spoolman (`label`, with the roll that is that spool, so the screen can bring it up) or something
    else (`label` None: an ordinary barcode, searched for as text)."""
    code = (request.args.get("code") or "").strip()
    with pool().read() as conn:
        return jsonify({"code": code, "label": _label_of(conn, code) if code else None})


@bp.get("/spools/lookup")
def lookup_spool():
    """The newest roll with this barcode (so a re-purchase can copy its details) and what is in stock of it. A Spoolman label has no barcode in it:
    it answers `label` instead (see `_label_of`)."""
    barcode = (request.args.get("barcode") or "").strip()
    if not barcode:
        return jsonify({"spool": None, "stock": None, "label": None})
    with pool().read() as conn:
        label = _label_of(conn, barcode)
        if label:
            return jsonify({"spool": None, "stock": None, "label": label})
        row = conn.execute("SELECT * FROM filament_spools WHERE barcode = %s ORDER BY created_at DESC LIMIT 1",
                           (barcode,)).fetchone()
        found = stock.group_of(conn, row) if row else None
    return jsonify({"spool": _serialise(row) if row else None, "stock": found, "label": None})


# Details of the product, not of one roll: the same barcode means the same brand, type, material, colour,
# weight and diameter. Price, what is left and notes differ per roll and are never passed on.
PRODUCT_FIELDS = ("brand", "product_type", "material", "colour", "colour_hex", "roll_weight_g", "diameter_mm", "print_temp_c", "bed_temp_c")


def _barcode_of(conn, spool_id) -> str:
    row = conn.execute("SELECT barcode FROM filament_spools WHERE id = %s", (spool_id,)).fetchone()
    if row is None:
        raise ApiError(404, "err.not_found")
    return (row["barcode"] or "").strip()


@bp.get("/spools/<uuid:spool_id>/siblings")
def spool_siblings(spool_id):
    """How many other rolls have the same barcode (none when this roll has no barcode)."""
    with pool().read() as conn:
        barcode = _barcode_of(conn, spool_id)
        count = conn.execute("SELECT count(*) AS n FROM filament_spools WHERE barcode = %s AND id <> %s AND spoolman_id IS NULL AND bambu_id IS NULL",
                             (barcode, spool_id)).fetchone()["n"] if barcode else 0
    return jsonify({"count": count})


@bp.post("/spools/<uuid:spool_id>/propagate")
def propagate_spool(spool_id):
    """Copy the chosen product details of this roll to every other roll with the same barcode."""
    fields = json_body().get("fields")
    if not isinstance(fields, list) or not fields or not all(f in PRODUCT_FIELDS for f in fields):
        raise ApiError(400, "err.propagate_fields")
    fields = list(dict.fromkeys(fields))
    with pool().connection() as conn:
        barcode = _barcode_of(conn, spool_id)
        if not barcode:
            return jsonify({"updated": 0})
        row = conn.execute(f"SELECT {', '.join(fields)} FROM filament_spools WHERE id = %s", (spool_id,)).fetchone()
        sets = ", ".join(f"{name} = %s" for name in fields)
        done = conn.execute(f"UPDATE filament_spools SET {sets} WHERE barcode = %s AND id <> %s AND spoolman_id IS NULL AND bambu_id IS NULL RETURNING id",
                            (*[row[name] for name in fields], barcode, spool_id)).fetchall()
    if "material" in fields:                                        # the rolls moved to another material's total
        stock_changed()
    return jsonify({"updated": len(done)})


# --- adding rolls by scanning their barcodes ------------------------------------

# One delivery at a time: a request with more is refused, so one transaction never holds the write lock for long.
BULK_MAX_ROLLS = 200
# What a scanned roll takes over from the roll or library entry with its barcode. Notes, what is left and archived are per roll and never copied.
FROM_BARCODE = ("brand", "product_type", "material", "colour", "colour_hex", "roll_weight_g", "price", "diameter_mm", "print_temp_c", "bed_temp_c",
                "spoolmandb_id")


def _from_barcode(conn, barcode: str) -> "tuple[str, dict] | None":
    """What a new roll with this barcode is made of, and where that came from: the newest roll with the barcode (`roll`, what was paid
    last time too), else the filament library's entry with it (`library`, its reference price when it has one). None when neither knows
    it. The roll starts full. Both the scan list (`from-barcode`) and adding the rolls (`bulk`) use this, so what is shown is what is made."""
    row = conn.execute("SELECT * FROM filament_spools WHERE barcode = %s ORDER BY created_at DESC LIMIT 1", (barcode,)).fetchone()
    source = "roll"
    if row is None:
        row = conn.execute("SELECT * FROM filament_library WHERE lower(barcode) = lower(%s) ORDER BY created_at, id LIMIT 1", (barcode,)).fetchone()
        source = "library"
    if row is None:
        return None
    values = {key: row[key] for key in FROM_BARCODE}
    # A roll has its Bambu Lab ID. A library entry calls it `filament_id`, and `_with_bambulab_id` reads it from there: the entry is the one with this barcode.
    values["bambulab_id"] = row["bambulab_id"] if source == "roll" else ""
    values.update(barcode=barcode, remaining_g=row["roll_weight_g"], notes="")
    return source, _with_bambulab_id(conn, values)


@bp.get("/spools/from-barcode")
def spool_from_barcode():
    """What scanning this barcode adds (`roll`, None when the barcode is unknown), where it comes from, and what is in stock of it."""
    barcode = (request.args.get("barcode") or "").strip()
    found, stock_now, label = None, [], None
    if barcode:
        with pool().read() as conn:
            label = _label_of(conn, barcode)                # a label of Spoolman names a roll that is here already: it adds nothing
            found = None if label else _from_barcode(conn, barcode)
            stock_now = stock.group_of(conn, found[1]) if found else None
    return jsonify({"barcode": barcode, "source": found[0] if found else None, "roll": _serialise(found[1]) if found else None,
                    "stock": stock_now, "label": label})


def insert_rolls(conn, values: dict, count: int, *, group_id=None) -> list:
    """Put `count` identical, new rolls on the shelf (`values`: a roll as `RESOURCES["spools"]` validated it) and return them. **The one place that makes rolls from
    outside the roll form** (a scan list, an invoice): the first roll takes over the notification its kind already has (`_share_notify`) and the others, being
    the same kind, take over what it ended with. The caller holds the transaction and calls `stock_changed()` after it."""
    values = {**values, **({"group_id": group_id} if group_id is not None else {})}
    cols, marks = ", ".join(values), ", ".join(["%s"] * len(values))
    first = conn.execute(f"INSERT INTO filament_spools ({cols}) VALUES ({marks}) RETURNING *", tuple(values.values())).fetchone()
    first = _share_notify(conn, first, explicit=False, creating=True)
    values["notify_low"] = first["notify_low"]
    cols, marks = ", ".join(values), ", ".join(["%s"] * len(values))
    return [first, *[conn.execute(f"INSERT INTO filament_spools ({cols}) VALUES ({marks}) RETURNING *", tuple(values.values())).fetchone()
                     for _ in range(count - 1)]]


@bp.post("/spools/bulk")
def add_spools_by_barcode():
    """Add the rolls of a scan list in one go: per barcode a number of rolls, each made from what `_from_barcode` finds, at the price the list
    gives (else the one found). All or nothing: an unknown barcode, a missing price or anything else that is refused adds no roll at all."""
    body = json_body()
    items = body.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(item, dict) for item in items):
        raise ApiError(400, "bulk.empty")
    fields = RESOURCES["spools"][1]
    count_of = optional_int("f.count", minimum=1, maximum=BULK_MAX_ROLLS)
    lines = []
    for item in items:
        barcode = text("f.barcode", max_len=100)(item.get("barcode"))
        count = count_of(item.get("count"))
        if count is None:
            raise ApiError(400, "err.required", label=L("f.count"))
        price = item.get("price")
        lines.append((barcode, count, None if price is None or str(price).strip() == "" else fields["price"](price)))
    if sum(count for _, count, _ in lines) > BULK_MAX_ROLLS:
        raise ApiError(400, "bulk.too_many", max=BULK_MAX_ROLLS)
    group = filament_groups.clean(body.get("group"), required=False)           # where the whole delivery is put away; empty = in no group
    created = []
    with pool().connection() as conn:
        group_id = filament_groups.ensure(conn, group)
        for barcode, count, price in lines:
            found = _from_barcode(conn, barcode)
            if found is None:
                raise ApiError(400, "bulk.unknown", barcode=barcode)
            values = {**found[1], **({"price": price} if price is not None else {})}
            if values["price"] is None:                                   # a library entry without a reference price
                raise ApiError(400, "bulk.no_price", barcode=barcode)
            first, *others = insert_rolls(conn, _validated(fields, values, partial=False), count, group_id=group_id)
            created += [first, *others]
            if body.get("add_to_library") is True:                        # as the roll form does: the filament goes in the library when it is not there yet
                from . import filament_library                          # imported here: that module imports this one
                filament_library.add_roll(conn, first)
    stock_changed()
    return jsonify({"created": len(created), "rolls": [_serialise({**row, "group_name": group}) for row in created]}), 201


# --- preferences ----------------------------------------------------------------

THEMES = ("system", "light", "dark")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


@bp.get("/preferences")
def get_preferences():
    with pool().read() as conn:
        return jsonify(preferences.load(conn, g.user_id))


def validated_preferences(body: dict) -> dict:
    """The preferences in `body` that are valid, as they will be stored; raises ApiError for a bad value.
    Used by the settings screen and by restoring a backup, so both accept exactly the same things."""
    prefs = {}
    if "theme" in body:
        if body["theme"] not in THEMES:
            raise ApiError(400, "err.theme")
        prefs["theme"] = body["theme"]
    if "accent" in body:
        if not isinstance(body["accent"], str) or not HEX.match(body["accent"]):
            raise ApiError(400, "err.accent")
        prefs["accent"] = body["accent"].lower()
    if "vat_pct" in body:
        prefs["vat_pct"] = str(number("f.default_vat", maximum=100)(body["vat_pct"]))
    if "notify_release" in body:
        prefs["notify_release"] = boolean("f.notify_release")(body["notify_release"])
    if "quiet_hours" in body:
        window = body["quiet_hours"]
        if not isinstance(window, dict) or not isinstance(window.get("enabled"), bool) \
                or not push.valid_window({"tz": window.get("tz"), "start": window.get("start"), "end": window.get("end")}):
            raise ApiError(400, "err.quiet_hours")
        prefs["quiet_hours"] = {"enabled": window["enabled"], "start": window["start"], "end": window["end"], "tz": window["tz"]}
    if "blur_costs" in body:
        prefs["blur_costs"] = boolean("f.blur")(body["blur_costs"])
    if "auto_adopt_file" in body:
        prefs["auto_adopt_file"] = boolean("f.auto_adopt")(body["auto_adopt_file"])
    if "price_rounding" in body:
        if body["price_rounding"] not in ROUNDINGS:
            raise ApiError(400, "err.rounding")
        prefs["price_rounding"] = body["price_rounding"]
    if "currency" in body:
        if body["currency"] not in preferences.CURRENCIES:
            raise ApiError(400, "err.currency")
        prefs["currency"] = body["currency"]
    if "language" in body:
        if body["language"] not in LANGUAGES:
            raise ApiError(400, "err.language")
        prefs["language"] = body["language"]
    if "navbar_style" in body:                                    # the bar at the bottom of a phone: floating "ios" or the native "android" one
        if body["navbar_style"] not in ("auto", "ios", "android"):          # auto: the bar of the device (Android or iOS-like)
            raise ApiError(400, "err.navbar_style")
        prefs["navbar_style"] = body["navbar_style"]
    if "navbar_glass" in body:                                    # how glassy the floating bar is, 0 (solid) to 100
        value = body["navbar_glass"]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise ApiError(400, "err.navbar_glass")
        prefs["navbar_glass"] = value
    if "sidebar_collapsed" in body:
        prefs["sidebar_collapsed"] = boolean("f.sidebar")(body["sidebar_collapsed"])
    if "notify_print_done" in body:                                # a message when a print is finished (printdone.py)
        prefs["notify_print_done"] = boolean("f.notify_print_done")(body["notify_print_done"])
    if "low_stock" in body:
        prefs["low_stock"] = _validated_low_stock(body["low_stock"])
    if "business" in body:
        prefs["business"] = _validated_business(body["business"])
    if "label_templates" in body:
        prefs["label_templates"] = labels.validated_templates(body["label_templates"])      # the choices an order picks its label from
    if "spool_label_designs" in body:
        prefs["spool_label_designs"] = label_designs.validated_designs(body["spool_label_designs"])      # imported from Spoolman (spool_labels.py); a backup holds them
    if "business_mode" in body:
        prefs["business_mode"] = boolean("f.business_mode")(body["business_mode"])      # shows the Business part of the settings
    return prefs


BUSINESS_TEXT = (("name", "f.company_name", 120), ("address", "f.address", 200), ("postal_code", "f.postal_code", 20),
                 ("city", "f.city", 100), ("country", "f.country", 60), ("email", "f.email", 200), ("phone", "f.phone", 40),
                 ("website", "f.website", 200), ("kvk", "f.kvk", 30), ("vat_id", "f.vat_id", 30), ("iban", "f.iban", 40), ("bic", "f.bic", 20),
                 ("note", "f.invoice_note", 500))


def _validated_business(value) -> dict:
    """The company details that go on an invoice: texts, the days to pay in and the language of the invoice."""
    if not isinstance(value, dict):
        raise ApiError(400, "err.business")
    out = {key: text(label, required=False, max_len=limit)(value.get(key)) for key, label, limit in BUSINESS_TEXT}
    days = optional_int("f.payment_days", minimum=0, maximum=365)(value.get("payment_days", 14))
    out["payment_days"] = 14 if days is None else days
    language = value.get("invoice_language", "nl")
    if language not in LANGUAGES:
        raise ApiError(400, "err.language")
    out["invoice_language"] = language
    paper = value.get("invoice_paper", "a4")
    if paper not in invoice_docs.PAPERS:
        raise ApiError(400, "err.invoice_paper")
    out["invoice_paper"] = paper                                                               # the page of the built-in invoice (a template has its own)
    out["invoice_qr"] = boolean("f.invoice_qr")(value.get("invoice_qr", True))              # a payment QR code under the invoice
    link = text("f.invoice_qr_link", required=False, max_len=invoice_docs.MAX_LINK_LENGTH)(value.get("invoice_qr_link"))
    if link and invoice_docs.link_template_problem(link):
        raise ApiError(400, "err.invoice_qr_link")
    out["invoice_qr_link"] = link                                                              # an own payment link instead of the SEPA code
    out["invoice_number_format"] = invoice_numbers.validate(value.get("invoice_number_format"))
    return out


def _validated_low_stock(value) -> dict:
    """The threshold for every kind of filament and the ones that differ per material, all in whole grams. Which kinds are
    watched is chosen on the rolls themselves."""
    if not isinstance(value, dict):
        raise ApiError(400, "err.low_stock")
    grams = optional_int("f.low_stock_g", minimum=0, maximum=1_000_000)

    def whole(raw):
        n = grams(raw)
        if n is None:
            raise ApiError(400, "err.required", label=L("f.low_stock_g"))
        return n

    own = value.get("materials", {})
    if not isinstance(own, dict) or len(own) > 100:
        raise ApiError(400, "err.low_stock")
    materials = {}
    for name, raw in own.items():
        key = lowstock.material_key(name)
        if not key or len(key) > 40:
            raise ApiError(400, "err.low_stock")
        materials[key] = whole(raw)
    return {"threshold_g": whole(value.get("threshold_g", lowstock.DEFAULT_THRESHOLD_G)), "materials": materials}


@bp.put("/preferences")
def put_preferences():
    prefs = validated_preferences(json_body())
    own, business = preferences.split(prefs)
    if business:
        require_admin()                                              # the company's details, VAT, rounding, thresholds and label templates are everybody's
    with pool().connection() as conn:
        if own:
            current = conn.execute("SELECT preferences FROM users WHERE id = %s", (g.user_id,)).fetchone()["preferences"]
            conn.execute("UPDATE users SET preferences = %s WHERE id = %s", (json.dumps({**current, **own}), g.user_id))
        preferences.merge_shared(conn, business)
        merged = preferences.load(conn, g.user_id)
    if "low_stock" in prefs:
        stock_changed()                                              # a raised threshold: what is under it now is announced now
    return jsonify(merged)


# --- calculations ---------------------------------------------------------------

def _calc(body):
    data = body.get("data")
    if not isinstance(data, dict):
        raise ApiError(400, "err.data_missing")
    try:
        return data, calculate(data, body.get("margin_pct", 0), body.get("vat_pct", 0),
                               body.get("price_rounding", "none"))
    except ValueError as exc:
        raise ApiError(400, exc) from None


@bp.post("/calculate")
def calculate_endpoint():
    _, totals = _calc(json_body())
    return jsonify(totals)


def _project_row(row):
    if "ai_busy" in row:
        # An EXISTS comes back as 0 or 1, and a sub-select as SQLite computed it (the price of the listing: text, as every amount leaves here).
        row = {**row, "ai_busy": bool(row["ai_busy"]), "for_sale": bool(row["for_sale"]),
               "listing_price": None if row["listing_price"] is None else f"{Decimal(str(row['listing_price'])):.2f}"}
    return _serialise(row)


# The prices a list shows of a calculation. The whole of `totals` (every line of the calculation, about 1.3 kB) is in `GET /api/projects/<id>`.
LIST_PRICES = ("cost_price", "sell_price", "vat_amount", "sell_price_incl_vat")


@bp.get("/projects")
def list_projects():
    """Every calculation as a list shows it: its name, its links and its four prices, not its lines. The prices are read out of the stored
    totals by SQLite (`json_extract`), so the 1.3 kB of every row is neither parsed nor sent: with 300 calculations that was most of the
    answer and of the time it took (docs/performance.md). Whoever needs the lines (the order editor, when a model is picked) asks for that one."""
    prices = ", ".join(f"json_extract(totals, '$.{key}') AS {key}" for key in LIST_PRICES)
    with pool().read() as conn:
        rows = conn.execute(f"SELECT id, number, name, margin_pct, vat_pct, price_rounding, {prices}, links, stock_booked_at, created_at, updated_at, "
                            "(SELECT i.id FROM project_images i WHERE i.project_id = projects.id AND i.is_cover) AS cover_image_id , "
                            "EXISTS (SELECT 1 FROM ai_image_jobs j WHERE j.project_id = projects.id AND j.status IN ('queued', 'running')) AS ai_busy, "
                            "EXISTS (SELECT 1 FROM listings l WHERE l.project_id = projects.id) AS for_sale, "
                            "(SELECT l.price FROM listings l WHERE l.project_id = projects.id) AS listing_price "
                            "FROM projects ORDER BY updated_at DESC").fetchall()
    return jsonify([_project_row({**{k: v for k, v in r.items() if k not in LIST_PRICES}, "totals": {key: r[key] for key in LIST_PRICES}}) for r in rows])


def _project(conn, project_id) -> dict:
    # The cover is read with the calculation, as the list does, so that its screen can show it at the top from the first moment.
    row = conn.execute("SELECT *, (SELECT i.id FROM project_images i WHERE i.project_id = projects.id AND i.is_cover) AS cover_image_id "
                       "FROM projects WHERE id = %s", (project_id,)).fetchone()
    if row is None:
        raise ApiError(404, "err.calc_not_found")
    return _project_row(row)


@bp.get("/projects/<uuid:project_id>")
def get_project(project_id):
    with pool().read() as conn:
        return jsonify(_project(conn, project_id))


@bp.get("/model-editor")
def model_editor():
    """What the screen of one calculation reads when it opens, in one answer: the calculation itself (`?project=<id>`; none for a new
    one), and the lists it chooses from. The screen used to send nine requests for this. Every part is what its own address answers,
    made by the same function and read in one snapshot, so nothing is decided twice and the parts belong together."""
    from . import haspelsync, listings, spoolman            # imported here: those modules import this one
    wanted = request.args.get("project")
    try:
        project_id = uuid.UUID(wanted) if wanted else None
    except ValueError:
        raise ApiError(404, "err.calc_not_found") from None
    spoolman_on = spoolman.enabled()                        # asked before this request holds a connection (see `spoolman.address`)
    haspelsync_on = haspelsync.enabled()                    # the same; whether there is one, never what it answers: that is another service, asked after the screen is open
    bambu_on = _sources_in_use()[1]
    with pool().read() as conn:
        answer = {name: LISTS[name](conn) for name in ("spools", "printers", "tariffs", "packaging", "parts", "accessories")}
        answer["stock"] = _stock(conn)
        answer["project"] = _project(conn, project_id) if project_id else None
        answer["listing"] = listings.present(conn, project_id) if project_id else None       # what it is offered for sale as (listings.py)
    answer["spoolman"] = {"enabled": spoolman_on}           # only decides what is offered; the server refuses a booking itself
    answer["haspelsync"] = {"enabled": haspelsync_on}       # decides whether the filament choice also offers what is in the printers (the screen asks for that itself, later)
    answer["bambu_cloud"] = {"enabled": bambu_on}           # the same, read from the Bambu cloud when there is no HaspelSync (bambu_live.py)
    return jsonify(answer)


URL = re.compile(r"^https?://[^\s]+$", re.I)
# What a link of a 3D model points at: the model itself (MakerWorld, Printables...) or a place where it is offered for sale. The kind is
# kept with the link so that a connection to such a channel can find, and later make, its own listing.
LINK_KINDS = ("model", "marktplaats", "bol", "etsy", "vinted", "webshop", "other")
MAX_LINKS = 12


def _project_links(body):
    """The links of a 3D model: `links` (a list of kind, label and address), or the single `source_url` of a client or backup from before
    there were several. Returns the list and the address of the model itself (still kept in `source_url`)."""
    source_url = text("f.source_url", required=False, max_len=500)(body.get("source_url"))
    if source_url and not URL.match(source_url):
        raise ApiError(400, "err.source_url")
    given = body.get("links")
    if given is None:
        return ([{"kind": "model", "label": "", "url": source_url}] if source_url else []), source_url
    if not isinstance(given, list) or len(given) > MAX_LINKS or not all(isinstance(item, dict) for item in given):
        raise ApiError(400, "err.links", max=MAX_LINKS)
    links = []
    for item in given:
        url = text("f.link", max_len=500)(item.get("url"))
        if not URL.match(url):
            raise ApiError(400, "err.source_url")
        links.append({"kind": choice("f.link_kind", LINK_KINDS)(item.get("kind") or "other"),
                      "label": text("f.link_label", required=False, max_len=60)(item.get("label")), "url": url})
    return links, next((link["url"] for link in links if link["kind"] == "model"), "")


# Where the files of a 3D model are kept outside this app: a link to a cloud drive or the path of a folder on a network share (a NAS). The place is only remembered and shown, never
# opened or read by the server. It has to be one of the forms below, so that what the screen turns into a link can never run anything (javascript:, data:): a web address, an
# smb:// or file:// address, a Windows network path (\\server\share\folder) or a path on a mapped drive (Z:\folder). Paths may hold spaces; a web address may not.
FILE_KINDS = ("icloud", "gdrive", "onedrive", "dropbox", "nas", "other")
MAX_FILE_REFS = 12
PLACE = re.compile(r"^(https?://\S+|smb://\S.*|file://\S.*|\\\\[^\\\s].*|[A-Za-z]:\\.*)$", re.I)


def project_file_refs(body):
    """The places of a 3D model's files: `file_refs`, a list of kind, label and location. None when the body says nothing about them (an update then leaves them as they are)."""
    given = body.get("file_refs")
    if given is None:
        return None
    if not isinstance(given, list) or len(given) > MAX_FILE_REFS or not all(isinstance(item, dict) for item in given):
        raise ApiError(400, "err.file_refs", max=MAX_FILE_REFS)
    refs = []
    for item in given:
        location = text("f.file_location", max_len=500)(item.get("location"))
        if not PLACE.match(location):
            raise ApiError(400, "err.file_location")
        refs.append({"kind": choice("f.file_kind", FILE_KINDS)(item.get("kind") or "other"),
                     "label": text("f.file_label", required=False, max_len=60)(item.get("label")), "location": location})
    return refs


MAX_MODELS = 12


def project_models(body, *, known=None) -> list:
    """The 3D models of a calculation: `models`, a list of {file_id, label}, one per part of the object. They are apart from
    `file_id`, the file the filament is worked out from. Every file has to exist (`known`: the ids that do, for a restore that
    brings its own; else the database is asked) and is named once."""
    given = body.get("models")
    if given is None:
        return []
    if not isinstance(given, list) or len(given) > MAX_MODELS or not all(isinstance(item, dict) for item in given):
        raise ApiError(400, "err.models", max=MAX_MODELS)
    models, seen = [], set()
    for item in given:
        try:
            file_id = str(uuid.UUID(str(item.get("file_id"))))
        except ValueError:
            raise ApiError(400, "err.bad_file") from None
        if file_id in seen:
            continue
        seen.add(file_id)
        models.append({"file_id": file_id, "label": text("f.model_label", required=False, max_len=60)(item.get("label"))})
    if known is None and models:
        with pool().connection() as conn:
            known = {str(r["id"]) for r in conn.execute("SELECT id FROM print_files WHERE id IN (SELECT value FROM json_each(%s))",
                                                        (json.dumps([m["file_id"] for m in models]),)).fetchall()}
        if any(m["file_id"] not in known for m in models):
            raise ApiError(400, "err.file_gone")
    return [m for m in models if known is None or m["file_id"] in known]


MAX_CALC_FILES = 12


def project_calc_files(body, *, known=None) -> list:
    """The files the filament of a calculation is worked out from, in order: `calc_files`, a list of file ids (an object printed as
    several jobs has a sliced file per job), or the single `file_id` of a client or backup from before there were several. Every
    file has to exist (`known` as in `project_models`) and is named once. The first is also kept in `file_id`."""
    given = body.get("calc_files")
    if given is None:
        given = [body["file_id"]] if body.get("file_id") else []
    if not isinstance(given, list) or len(given) > MAX_CALC_FILES:
        raise ApiError(400, "err.calc_files", max=MAX_CALC_FILES)
    files = []
    for item in given:
        try:
            file_id = str(uuid.UUID(str(item)))
        except ValueError:
            raise ApiError(400, "err.bad_file") from None
        if file_id not in files:
            files.append(file_id)
    if known is None and files:
        with pool().read() as conn:
            known = {str(r["id"]) for r in conn.execute("SELECT id FROM print_files WHERE id IN (SELECT value FROM json_each(%s))",
                                                        (json.dumps(files),)).fetchall()}
        if any(file_id not in known for file_id in files):
            raise ApiError(400, "err.file_gone")
    return [file_id for file_id in files if file_id in known] if known is not None else files


def _project_fields(body, *, known_files=None):
    name = text("f.name")(body.get("name"))
    links, source_url = _project_links(body)
    file_refs = project_file_refs(body)
    models = project_models(body, known=known_files)
    calc_files = project_calc_files(body, known=known_files)
    file_id = calc_files[0] if calc_files else None
    notes = text("f.notes", required=False, max_len=2000)(body.get("notes"))
    object_description = text("f.object_description", required=False, max_len=500)(body.get("object_description"))
    margin = number("f.margin", maximum=1000)(body.get("margin_pct", 0))
    vat = number("f.vat", maximum=100)(body.get("vat_pct", 0))
    rounding = body.get("price_rounding", "none")
    if rounding not in ROUNDINGS:
        raise ApiError(400, "err.rounding")
    data, totals = _calc({"data": body.get("data"), "margin_pct": margin, "vat_pct": vat, "price_rounding": rounding})
    return {"name": name, "notes": notes, "object_description": object_description, "margin_pct": margin, "vat_pct": vat, "price_rounding": rounding, "data": data,
            "totals": totals, "source_url": source_url, "links": links, "file_refs": file_refs, "file_id": file_id, "calc_files": calc_files, "models": models}


def _copy_pictures(conn, source, target) -> None:
    """What a copy of a model takes along from the model it is a copy of, besides what the screen sends: the choices of the product pictures
    (`image_text`: purpose, colour, setting, texts) and every picture that is kept with it (`project_images`: the uploaded photos, the saved views of
    the 3D model with the model and plate they show, the pictures that were made, which of them go to the image model, the cover), as copies with
    the same time, so they come in the same order (pictures are made one after the other, seconds apart) and nobody has to make or choose them again. The bytes are copied by the database; nothing is read
    into Python and nothing is written again, so a picture is the very same picture. The 3D models themselves (`models`, `calc_files`) are not copied:
    a file is kept while any calculation names it (`files._purge_orphans`), and a saved view names its model by file id, so both stay valid.
    Not copied: what it cost to make them (`ai_image_usage` belongs to the money spent on the original), the jobs and the log, and what the model is for sale as."""
    conn.execute("UPDATE projects SET image_text = (SELECT image_text FROM projects WHERE id = %s) WHERE id = %s", (source, target))
    conn.execute("INSERT INTO project_images (project_id, kind, origin, model_ref, selected, variant, purpose, mime, content, width_px, height_px, is_cover, created_at) "
                 "SELECT %s, kind, origin, model_ref, selected, variant, purpose, mime, content, width_px, height_px, is_cover, created_at "
                 "FROM project_images WHERE project_id = %s ORDER BY created_at, id", (target, source))


@bp.post("/projects")
def create_project():
    """A new calculation. With `duplicate_of` (the id of a calculation) it is a copy of that one: the screen sends the fields, and the pictures that belong to the
    original are copied in the same transaction (`_copy_pictures`), so there is never a copy without them, nor half of them."""
    body = json_body()
    f = _project_fields(body)
    original = None
    if body.get("duplicate_of") not in (None, ""):
        try:
            original = str(uuid.UUID(str(body["duplicate_of"])))
        except ValueError:
            raise ApiError(404, "err.calc_not_found") from None
    with pool().connection() as conn:
        if original is not None and conn.execute("SELECT 1 FROM projects WHERE id = %s", (original,)).fetchone() is None:
            raise ApiError(404, "err.calc_not_found")
        row = conn.execute(
            "INSERT INTO projects (name, notes, object_description, margin_pct, vat_pct, price_rounding, data, totals, source_url, "
            "links, file_refs, file_id, calc_files, models, number) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (f["name"], f["notes"], f["object_description"], f["margin_pct"], f["vat_pct"], f["price_rounding"], json.dumps(f["data"]),
             json.dumps(f["totals"]), f["source_url"], json.dumps(f["links"]), json.dumps(f["file_refs"] or []), f["file_id"], json.dumps(f["calc_files"]),
             json.dumps(f["models"]), next_number(conn, "project"))).fetchone()
        if original is not None:
            _copy_pictures(conn, original, row["id"])
            row = conn.execute("SELECT * FROM projects WHERE id = %s", (row["id"],)).fetchone()          # with the image choices it now has
    return jsonify(_project_row(row)), 201


@bp.put("/projects/<uuid:project_id>")
def update_project(project_id):
    f = _project_fields(json_body())
    with pool().connection() as conn:
        row = conn.execute(
            "UPDATE projects SET name=%s, notes=%s, object_description=%s, margin_pct=%s, vat_pct=%s, price_rounding=%s, data=%s, "
            "totals=%s, source_url=%s, links=%s, file_refs=COALESCE(%s, file_refs), file_id=%s, calc_files=%s, models=%s, updated_at=now() WHERE id=%s RETURNING *",
            (f["name"], f["notes"], f["object_description"], f["margin_pct"], f["vat_pct"], f["price_rounding"], json.dumps(f["data"]),
             json.dumps(f["totals"]), f["source_url"], json.dumps(f["links"]), None if f["file_refs"] is None else json.dumps(f["file_refs"]), f["file_id"], json.dumps(f["calc_files"]),
             json.dumps(f["models"]), project_id)).fetchone()
    if row is None:
        raise ApiError(404, "err.calc_not_found")
    return jsonify(_project_row(row))


@bp.delete("/projects/<uuid:project_id>")
def delete_project(project_id):
    with pool().connection() as conn:
        row = conn.execute("DELETE FROM projects WHERE id = %s RETURNING id", (project_id,)).fetchone()
    if row is None:
        raise ApiError(404, "err.calc_not_found")
    return jsonify({"ok": True})


@bp.post("/projects/<uuid:project_id>/book-stock")
def book_stock(project_id):
    """Subtract the project's filament grams from the spools it used, once. Not with a Spoolman: what is used is kept there (the printer
    reports it), so a booking here would take the same grams off a second time. That goes for every roll, also one typed in by hand.
    With the Bambu Filament Manager it is booked here, and what a roll of the cloud lost is queued in the same transaction and written back
    to the cloud right after (`bambu_cloud.write_back`): the cloud itself never takes off what a print used of a spool without an RFID chip."""
    from . import bambu_cloud, listings, spoolman           # imported here: those modules import this one
    if spoolman.enabled():                                  # asked before this request holds a connection (see `spoolman.address`)
        raise ApiError(409, "spoolman.no_booking")
    bambu_on = bambu_cloud.active()
    with pool().connection() as conn:
        project = conn.execute("SELECT data, stock_booked_at FROM projects WHERE id = %s",
                               (project_id,)).fetchone()
        if project is None:
            raise ApiError(404, "err.calc_not_found")
        if project["stock_booked_at"] is not None:
            raise ApiError(409, "err.already_booked")
        used: dict[str, Decimal] = {}
        for line in project["data"].get("filament", []):
            spool_id = line.get("spool_id")
            if spool_id:
                used[spool_id] = used.get(spool_id, Decimal(0)) + Decimal(str(line.get("grams") or 0))
        # A line names one roll but means the kind of filament: what its roll does not hold is taken from the other rolls of
        # that kind (the ones nearest to empty first), and it is only short when all of them together are.
        shelf = {str(r["id"]): r for r in stock.fetch(conn)}
        kinds = stock.Kinds(shelf.values())
        left = {roll_id: r["remaining_g"] for roll_id, r in shelf.items()}
        short, queued = [], False
        for spool_id, grams in used.items():
            row = shelf.get(str(spool_id)) or conn.execute(
                "SELECT id, brand, product_type, material, colour, barcode, diameter_mm, remaining_g, bambu_id FROM filament_spools WHERE id = %s", (spool_id,)).fetchone()
            if row is None:
                continue  # spool was deleted since; nothing to subtract from
            left.setdefault(str(row["id"]), row["remaining_g"])
            kind = kinds.key(row)
            others = sorted((roll_id for roll_id, r in shelf.items() if roll_id != str(row["id"]) and kinds.key(r) == kind and left[roll_id] > 0),
                            key=lambda roll_id: left[roll_id])
            have, need = left[str(row["id"])] + sum(left[o] for o in others), grams
            for roll_id in [str(row["id"]), *others]:
                take = min(left[roll_id], need)
                if take > 0:
                    left[roll_id] -= take
                    need -= take
                    conn.execute("UPDATE filament_spools SET remaining_g = round(max(remaining_g - %s, 0), 1) WHERE id = %s", (take, roll_id))
                    cloud = (shelf.get(roll_id) or row)["bambu_id"]
                    if bambu_on and cloud is not None:
                        conn.execute("INSERT INTO bambu_cloud_pending_use (bambu_id, grams) VALUES (%s, %s)", (cloud, take))
                        queued = True
            if need > 0:
                short.append(tr("book.short_item", name=" ".join(x for x in (row["brand"], row["product_type"]) if x), left=have, need=grams))
        conn.execute("UPDATE projects SET stock_booked_at = now() WHERE id = %s", (project_id,))
    stock_changed()
    waiting = bambu_cloud.write_back() if queued else 0     # after the transaction: never hold one while another service is called
    return jsonify({"ok": True, "spools_updated": len(used), "short": short, "cloud_waiting": waiting})
