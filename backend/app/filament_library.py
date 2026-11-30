"""The filament library: what a filament is (specs and a reference price), apart from the rolls on the shelf.

Plain create / edit / delete of an entry is the generic resource in `api.RESOURCES` ("filament-library"); this module adds what only the
library does: reading a Bambu Lab invoice into entries, syncing from GitHub, and exporting / importing the library as a JSON file.
The library is a separate list of the filaments that exist, and a roll is made from an entry by copying, in the roll form. Only the invoice import
makes rolls itself, and only the ones the person switched on, line by line (`apply_invoice`): the sync, the JSON import and every other way into the
library never create, change or delete a roll. An entry is matched on its SKU, else its barcode, else its filament ID, else brand + material +
type + colour + refill, so the same filament is never added twice by an import.
"""
import json
from datetime import datetime, timezone
from decimal import Decimal

import requests
from flask import Blueprint, Response, g, jsonify, request

from . import bambu_invoice, bambu_store, stock
from .api import BULK_MAX_ROLLS, RESOURCES, _validated, insert_rolls, optional_int, stock_changed
from .colour_names import loose_kind, to_english
from .config import CONTRIBUTE_URL, DEFAULT_LIBRARY_URL
from .http import ApiError, config, json_body, login_required, pool
from .i18n import L, Localized, tr

bp = Blueprint("filament_library", __name__, url_prefix="/api/filament-library")

TABLE, FIELDS = RESOURCES["filament-library"][:2]
FORMAT = "printpricing-filament-library"
FORMAT_VERSION = 1
MAX_ROWS = 5_000
DEFAULTS = {"roll_weight_g": 1000, "diameter_mm": 1.75}          # an entry in a hand-written file may leave these out
BLANK = {"product_type": "", "material": "", "colour": "", "colour_hex": "", "filament_id": "", "sku": "", "barcode": "", "refill": False,
         "print_temp_c": None, "bed_temp_c": None, "price": None, "notes": "", "spoolmandb_id": ""}      # what a validated entry lacks when the input left it out


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session."""


FILLABLE = ("sku", "filament_id", "barcode", "colour_hex", "print_temp_c", "bed_temp_c", "spoolmandb_id")      # what an entry may be given when it lacks it


def _n(values: dict, key: str) -> str:
    return (values.get(key) or "").strip().lower()


def _num(value) -> str:
    return format(Decimal(str(value)).normalize(), "f") if value not in (None, "") else ""


def _kind(values: dict) -> tuple:
    """Brand, material, type, colour, weight and diameter: what a roll says about its filament (a roll has no refill or SKU)."""
    return (_n(values, "brand"), _n(values, "material"), _n(values, "product_type"), _n(values, "colour"),
            _num(values.get("roll_weight_g")), _num(values.get("diameter_mm")))


def keys(values: dict) -> list[tuple]:
    """Every way an entry is recognised, most certain first. Two entries that share *one* of them are the same filament: the shop's SKU, the
    barcode, the supplier's filament ID (a refill and a roll with spool share it, hence `refill`), or the name with its weight and diameter."""
    found = []
    if _n(values, "sku"):
        found.append(("sku", _n(values, "brand"), _n(values, "sku")))
    if _n(values, "barcode"):
        found.append(("barcode", _n(values, "barcode")))
    if _n(values, "filament_id"):
        found.append(("id", _n(values, "brand"), _n(values, "filament_id"), _n(values, "material"), _n(values, "product_type"), bool(values.get("refill"))))
    found.append(("name", *_kind(values), bool(values.get("refill"))))
    return found


def name_of(values: dict) -> str:
    return " · ".join(v for v in (values.get("brand"), values.get("product_type"), values.get("colour"), values.get("material")) if v)


class Index:
    """The entries of the library by each of their keys, to find the one a new or changed entry would be a copy of."""

    def __init__(self, rows=()):
        self.by: dict[tuple, list] = {}
        for row in rows:
            self.add(row)

    def add(self, row: dict) -> None:
        for key in keys(row):
            self.by.setdefault(key, []).append(row)

    def drop(self, row: dict) -> None:
        for key in keys(row):
            self.by[key] = [r for r in self.by.get(key, []) if r is not row]

    def find(self, values: dict, *, only=None, skip=None) -> "dict | None":
        """The first entry that shares a key with `values` (only these keys, when given), other than `skip`."""
        for key in keys(values):
            if only is None or key in only:
                for row in self.by.get(key, ()):
                    if row is not skip:
                        return row
        return None

    def clash(self, row: dict, merged: dict) -> "dict | None":
        """The entry that `row` would become a copy of once it looks like `merged`. Only what is new counts: two entries that were
        already alike (from before this check existed) can still be edited."""
        return self.find(merged, only=set(keys(merged)) - set(keys(row)), skip=row)


class Loose:
    """The entries of the library by what `colour_names.loose_kind` says they are (and whether they are a refill), to find a filament under its name in the
    other language: an invoice line "Grijs" is the library's "Gray". It is only used where something is being *added* from outside (the invoice import), after
    `Index` found nothing; `keys` and the restore check stay exact, because a restore refuses what `keys` calls a copy."""

    def __init__(self, rows=()):
        self.by: dict[tuple, list] = {}
        for row in rows:
            self.add(row)

    @staticmethod
    def key(values: dict) -> tuple:
        return loose_kind(values), bool(values.get("refill"))

    def add(self, row: dict) -> None:
        self.by.setdefault(self.key(row), []).append(row)

    def drop(self, row: dict) -> None:
        self.by[self.key(row)] = [r for r in self.by.get(self.key(row), []) if r is not row]

    def find(self, values: dict) -> "dict | None":
        found = self.by.get(self.key(values))
        return found[0] if found else None


def _duplicate(other: dict) -> ApiError:
    return ApiError(409, "library.duplicate", name=name_of(other))


def _rows(conn) -> list[dict]:
    return conn.execute(f"SELECT * FROM {TABLE} ORDER BY created_at, id").fetchall()


def _insert(conn, values: dict):
    return conn.execute(f"INSERT INTO {TABLE} ({', '.join(values)}) VALUES ({', '.join(['%s'] * len(values))}) RETURNING *",
                        tuple(values.values())).fetchone()


def _update(conn, item_id, values: dict):
    return conn.execute(f"UPDATE {TABLE} SET {', '.join(f'{k} = %s' for k in values)} WHERE id = %s RETURNING *",
                        (*values.values(), item_id)).fetchone()


def _differs(row: dict, values: dict) -> bool:
    """Whether saving `values` would change `row`: 1000 and Decimal('1000.0') are the same weight."""
    def same(a, b):
        if isinstance(a, bool) or isinstance(b, bool) or not (isinstance(a, (int, float, Decimal)) and isinstance(b, (int, float, Decimal))):
            return a == b
        return Decimal(str(a)) == Decimal(str(b))
    return any(not same(row[k], v) for k, v in values.items())


def _blank(value) -> bool:
    return value is None or str(value).strip() == ""


def before_create(conn, values: dict) -> None:
    """Typing in a new entry (the generic resource calls this before it inserts): refused when it is a filament that is already there."""
    other = Index(_rows(conn)).find({**BLANK, **DEFAULTS, **values})
    if other:
        raise _duplicate(other)


def before_update(conn, item_id, values: dict) -> None:
    """Changing an entry: refused when it would become a copy of another one."""
    rows = _rows(conn)
    row = next((r for r in rows if r["id"] == item_id), None)
    other = row and Index(rows).clash(row, {**row, **values})
    if other:
        raise _duplicate(other)


def first_clash(rows: list[dict]) -> "tuple[int, dict] | None":
    """(position, the earlier entry) of the first entry of a list that is a copy of one before it; used before a restore."""
    index = Index()
    for n, values in enumerate(rows, 1):
        full = {**BLANK, **DEFAULTS, **values}
        other = index.find(full)
        if other:
            return n, other
        index.add(full)
    return None


def complete(conn, index: Index, row: dict, source: dict, *, price=None) -> dict:
    """Give an entry that already exists what it is missing, from `source` (the same filament as an invoice line or a roll says it): the
    fields in FILLABLE that are empty, and the reference `price` when one is given. Nothing that is filled in is overwritten. Returns the
    entry as it is now."""
    change = {k: source[k] for k in FILLABLE if _blank(row[k]) and not _blank(source.get(k))}
    if price is not None:
        change["price"] = price
    if not change or not _differs(row, change):
        return row
    merged = {**row, **change}
    other = index.clash(row, merged)
    if other:
        raise _duplicate(other)
    index.drop(row)
    updated = _update(conn, row["id"], change)
    index.add(updated)
    return updated


def add_roll(conn, roll: dict, extra=None) -> str:
    """A roll typed in by hand may go in the library too: when the filament is not there yet it is added (what the roll says about the
    filament, never what it cost or what is left), and when it is, that entry gets what it was missing. The same barcode is the same
    filament; so is the same SpoolmanDB id (`spoolmandb_id`: its id says weight and diameter too); without either, the same brand, material,
    type, colour, weight and diameter, as a refill or not, **with the colour read in either language** (`colour_names.loose_kind`: a roll
    "Yellow" picked from SpoolmanDB is the library's "Geel", which is completed and not added a second time; `keys` stays exact, because
    a restore refuses what it calls a copy). When that is more than one
    entry (a refill and a roll with spool), it is not clear which one this roll is, so none is touched. `extra` is what the form knows
    about the filament that a roll does not hold: its supplier `filament_id` and whether it is a `refill` (from the Bambu Lab shop); with a
    `refill` the match is exact, so that is no longer unclear. Returns what happened: `added`, `updated`, `unchanged` or `unclear`."""
    rows = _rows(conn)
    index = Index(rows)
    extra = extra if isinstance(extra, dict) else {}
    refill = extra["refill"] if isinstance(extra.get("refill"), bool) else None
    spec = {**BLANK, **{k: roll[k] for k in ("brand", "product_type", "material", "colour", "colour_hex", "barcode", "roll_weight_g",
                                              "diameter_mm", "print_temp_c", "bed_temp_c", "spoolmandb_id")},
            "filament_id": str(extra.get("filament_id") or "").strip()[:20], "refill": bool(refill)}
    code, source = _n(spec, "barcode"), spec["spoolmandb_id"]
    found = [r for r in rows if code and _n(r, "barcode") == code] or \
        [r for r in rows if source and r["spoolmandb_id"] == source and (refill is None or r["refill"] == refill)] or \
        [r for r in rows if loose_kind(r) == loose_kind(spec) and (refill is None or r["refill"] == refill)]
    if not found:
        index.add(_insert(conn, {k: v for k, v in spec.items() if k in FIELDS and k not in ("price", "notes", "sku")}))
        return "added"
    if len(found) > 1:
        return "unclear"
    try:
        updated = complete(conn, index, found[0], spec)
    except ApiError:                                              # it would clash with another entry: leave the entry as it is
        return "unclear"
    return "unchanged" if updated is found[0] else "updated"


# --- export / import as JSON -------------------------------------------------------------------------------------

def _plain(value):
    """Numbers are numbers in the file (the API sends them as text), so it can be read and edited by hand."""
    return float(value) if isinstance(value, Decimal) else value


def _app_version() -> str:
    from . import VERSION, _commit                        # imported here: the package imports this module while it is being set up
    return f"{VERSION} ({_commit()})"


@bp.get("/export")
def export():
    with pool().read() as conn:
        rows = conn.execute(f"SELECT {', '.join(FIELDS)} FROM {TABLE} ORDER BY lower(brand), lower(material), lower(product_type), lower(colour), sku").fetchall()
    doc = {"format": FORMAT, "format_version": FORMAT_VERSION, "app_version": _app_version(),
           "created_at": datetime.now(timezone.utc).isoformat(),
           "filaments": [{k: _plain(v) for k, v in row.items()} for row in rows]}
    name = f"printpricing-filaments-{datetime.now().strftime('%Y-%m-%d')}.json"
    return Response(json.dumps(doc, ensure_ascii=False, indent=1), mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _parse_library(doc) -> list[dict]:
    """The whole file checked with the rules of typing an entry in by hand; nothing is written here."""
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ApiError(400, "library.not_library")
    version = doc.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ApiError(400, "library.not_library")
    if version > FORMAT_VERSION:
        raise ApiError(400, "library.too_new", version=str(doc.get("app_version", "?"))[:40])
    rows = doc.get("filaments")
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ApiError(400, "library.bad_list", max=MAX_ROWS)
    out = []
    for n, row in enumerate(rows, 1):
        try:
            if not isinstance(row, dict):
                raise Localized("backup.bad_row_type")
            out.append(_validated(FIELDS, {**DEFAULTS, **row}, partial=False))
        except (ApiError, Localized) as exc:
            reason = exc.msg if hasattr(exc, "msg") else str(exc)
            raise ApiError(400, "library.bad_row", n=n, reason=reason) from None
    return out


def _merge(conn, items: list[dict], *, write: bool) -> dict:
    """Add what is new and bring what is already there in line with the file. Nothing is ever deleted. A line of the file is the same
    filament as an entry when they share a key (see `keys`); a change that would make an entry a copy of another one is refused, with its line."""
    index = Index(_rows(conn))
    counts = {"added": 0, "updated": 0, "unchanged": 0}
    for n, values in enumerate(items, 1):
        row = index.find(values)
        if row is None:
            counts["added"] += 1
            index.add(_insert(conn, values) if write else {**BLANK, **values, "id": None})
            continue
        merged = {**row, **values}
        other = index.clash(row, merged)
        if other:
            raise ApiError(400, "library.bad_row", n=n, reason=L("library.duplicate", name=name_of(other)))
        if _differs(row, values):
            counts["updated"] += 1
            index.drop(row)
            index.add(_update(conn, row["id"], values) if write else merged)
        else:
            counts["unchanged"] += 1
    return counts


@bp.post("/import")
def import_library():
    items = _parse_library(json_body())
    dry_run = request.args.get("dry_run") == "1"
    with pool().connection() as conn:
        counts = _merge(conn, items, write=not dry_run)
    return jsonify({"ok": True, "dry_run": dry_run, **counts})


# --- sync from GitHub --------------------------------------------------------------------------------------------

MAX_REMOTE_BYTES = 2 * 1024 * 1024


def _remote() -> dict:
    """The shared library file from `FILAMENT_LIBRARY_URL`. The address comes from the server's configuration (https, a GitHub raw host:
    see `config._library_url`) and never from the request, and a redirect is not followed, so this can only ever read that one file."""
    url = config().filament_library_url
    if not url:
        raise ApiError(404, "library.sync_off")
    try:
        with requests.get(url, timeout=15, allow_redirects=False, stream=True,
                          headers={"Accept": "application/json", "User-Agent": "3dprint-pricing"}) as res:
            if res.status_code != 200:
                raise ApiError(502, "library.sync_status", code=res.status_code)
            data = b""
            for chunk in res.iter_content(65536):
                data += chunk
                if len(data) > MAX_REMOTE_BYTES:
                    raise ApiError(502, "library.sync_too_big")
    except requests.RequestException:
        raise ApiError(502, "library.sync_failed") from None
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError:
        raise ApiError(502, "library.sync_not_json") from None


def _contribute_url() -> str:
    """Where a contribution goes: only the shared library of this project has an issue form behind it, so a source of the owner's own has none."""
    return CONTRIBUTE_URL if config().filament_library_url == DEFAULT_LIBRARY_URL else ""


@bp.get("/source")
def source():
    """Where Sync reads from (empty when it is switched off) and where a contribution goes (empty when there is no place for it)."""
    return jsonify({"url": config().filament_library_url, "contribute_url": _contribute_url()})


@bp.post("/sync")
def sync():
    """Merge the shared library into this one: new filaments are added and known ones get what the file says; nothing is deleted."""
    items = _parse_library(_remote())
    dry_run = request.args.get("dry_run") == "1"
    with pool().connection() as conn:
        counts = _merge(conn, items, write=not dry_run)
    return jsonify({"ok": True, "dry_run": dry_run, **counts})


@bp.post("/contribution")
def contribution():
    """What this library has that the shared one lacks, to offer as a contribution: the entries as the export writes them, but without the
    notes (they are the owner's own). Which filament is "the same" is `keys()`, as everywhere. Nothing is written and no roll is touched."""
    if not _contribute_url():
        raise ApiError(404, "library.contribute_off")
    shared = Index({**BLANK, **DEFAULTS, **item} for item in _parse_library(_remote()))
    with pool().connection() as conn:
        rows = _rows(conn)
    missing = [row for row in rows if shared.find(row) is None]
    entries = [{k: _plain(row[k]) for k in FIELDS if k != "notes"} for row in missing]
    return jsonify({"entries": entries, "already_there": len(rows) - len(missing)})


# --- the rolls on the shelf ---------------------------------------------------------------------------------------

@bp.post("/from-rolls")
def from_rolls():
    """Put the filaments of the rolls in the filament list (not archived: those are on the shelf) in the library, so they can be shared too.
    Each roll goes through `add_roll`: a filament that is not there yet is added with what the roll says about it (never its price or what is
    left), one that is there only gets what it lacked, and a roll that cannot be told from more than one entry is left out and counted as
    `unclear`. The rolls themselves are only read. With `dry_run=1` everything is done and then rolled back, so the counts are exact."""
    dry_run = request.args.get("dry_run") == "1"
    counts = {"added": 0, "updated": 0, "unchanged": 0, "unclear": 0}
    with pool().connection() as conn:
        for roll in conn.execute("SELECT * FROM filament_spools WHERE NOT archived ORDER BY created_at, id").fetchall():
            counts[add_roll(conn, roll)] += 1
        if dry_run:
            conn.rollback()
    return jsonify({"ok": True, "dry_run": dry_run, **counts})


# --- Bambu Lab invoice -------------------------------------------------------------------------------------------

ORDER_NOTE = "Bambu Lab bestelling"        # what the notes of a roll made from an invoice start with: it names the order, and a second import of it is told by it


def _order_of(invoice: dict) -> str:
    return str(invoice.get("order_number") or invoice.get("invoice_number") or "").strip()[:60]


def _imported(invoice: dict) -> dict:
    """{kind of filament (`stock.key_of`): how many rolls} that were made from this order before: the rolls (archived ones too) whose notes start with the
    order's note. Nothing for an invoice that names no order. The notes are the person's to edit, so this is a guard against a second import by mistake, not a key."""
    order = _order_of(invoice)
    if not order:
        return {}
    tag = f"{ORDER_NOTE} {order}"
    found: dict = {}
    with pool().read() as conn:
        rows = conn.execute("SELECT brand, product_type, material, colour, barcode, notes FROM filament_spools WHERE substr(notes, 1, %s) = %s", (len(tag), tag)).fetchall()
    for row in rows:
        if row["notes"] == tag or row["notes"].startswith(tag + " "):
            found[stock.key_of(row)] = found.get(stock.key_of(row), 0) + 1
    return found


@bp.post("/invoice")
def read_invoice():
    """What a Bambu Lab invoice holds, checked against the library. Nothing is written."""
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise ApiError(400, "files.pick")
    try:
        invoice = bambu_invoice.read(upload.stream.read(bambu_invoice.MAX_BYTES + 1))
    except Localized as exc:
        raise ApiError(422, exc) from None
    with pool().connection() as conn:
        rows = _rows(conn)
    known, loose = Index(rows), Loose(rows)
    store = bambu_store.lookup(invoice["lines"])                    # the Bambu Lab web shop's ID of each line: what the owner uses as barcode
    warnings = []
    for n, line in enumerate(invoice["lines"]):
        line["colour"] = to_english(line["colour"])                  # the invoice is Dutch, SpoolmanDB and Spoolman are English: one language, so no colour comes twice
        match = known.find(line) or loose.find(line)                 # ...and a filament that is there under its Dutch or its English name is the same one
        line["library_id"] = str(match["id"]) if match else None
        line["barcode"] = store["ids"].get(n, "")
    already = _imported(invoice)
    for line in invoice["lines"]:
        line["imported"] = already.get(stock.key_of(line), 0)       # rolls of this order and this kind that are in stock already: the line starts switched off
    if any(line["imported"] for line in invoice["lines"]):
        warnings.append(tr("bambu.warn_imported", n=sum(1 for line in invoice["lines"] if line["imported"])))
    if invoice["total"] is not None and invoice["total"] != invoice["lines_total"]:
        warnings.append(tr("bambu.warn_total", lines=invoice["lines_total"], invoice=invoice["total"]))
    if not store["reachable"]:
        warnings.append(tr("bambu.warn_store"))
    elif invoice["lines"] and len(store["ids"]) < len(invoice["lines"]):
        warnings.append(tr("bambu.warn_store_missing", n=len(invoice["lines"]) - len(store["ids"])))
    invoice["warnings"] = warnings
    return jsonify(invoice)


def _roll_request(line: dict) -> "tuple[int, Decimal | None]":
    """How many rolls a line of the apply request asks for (0 or absent: none, only the library) and what one cost: the line's own subtotal, quantity and VAT
    worked out again here (`bambu_invoice.paid_each`), never a price the browser names. Not more rolls than were bought."""
    count = optional_int("f.count", minimum=0, maximum=BULK_MAX_ROLLS)(line.get("rolls")) or 0
    if not count:
        return 0, None
    quantity = line.get("quantity")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or count > quantity:
        raise Localized("bambu.err_rolls")
    return count, bambu_invoice.paid_each(line.get("subtotal"), quantity, line.get("vat_pct"))


def _roll_values(entry: dict, row: dict, paid: Decimal, order: str) -> dict:
    """One roll from an invoice line: the line's brand, type, material and colour (in English), weight, diameter, barcode and Bambu Lab ID, what the library entry
    adds (colour code, temperatures, the SpoolmanDB id), full, at the price paid. Its notes name the order. Checked like a roll typed in."""
    note = " · ".join(part for part in (f"{ORDER_NOTE} {order}" if order else "", "bijvulling" if entry["refill"] else "") if part)
    values = {"brand": entry["brand"], "product_type": entry["product_type"], "material": entry["material"], "colour": entry["colour"],
              "colour_hex": entry["colour_hex"] or row["colour_hex"], "filament_id": entry["filament_id"], "barcode": entry["barcode"] or row["barcode"],
              "roll_weight_g": str(entry["roll_weight_g"]), "remaining_g": str(entry["roll_weight_g"]), "diameter_mm": str(entry["diameter_mm"]),
              "print_temp_c": entry["print_temp_c"] if entry["print_temp_c"] is not None else row["print_temp_c"],
              "bed_temp_c": entry["bed_temp_c"] if entry["bed_temp_c"] is not None else row["bed_temp_c"],
              "price": str(paid), "notes": note, "spoolmandb_id": row["spoolmandb_id"]}
    return _validated(RESOURCES["spools"][1], values, partial=False)


def _to_spoolman(rolls: list) -> "dict | None":
    """Make spools of these new rolls in Spoolman (every one a new spool: `link` off) and say how it went; nothing when Spoolman is not in use or the person is
    no administrator (`/api/spoolman` is the administrators'). A Spoolman that cannot be reached leaves the rolls here, typed in as they are, for *Rollen naar Spoolman*."""
    from . import spoolman                                   # imported here: that module imports this one
    if not rolls or getattr(g, "role", None) != "admin" or not spoolman.enabled():
        return None
    ids = [str(roll["id"]) for roll in rolls]
    answer = {}
    try:
        answer = spoolman.push_rolls(dry_run=False, only=set(ids), link=False)
    except spoolman.SpoolmanError as exc:
        answer = {"error": exc.words()}
    with pool().read() as conn:
        linked = conn.execute("SELECT count(*) AS n FROM filament_spools WHERE spoolman_id IS NOT NULL AND id IN (SELECT value FROM json_each(%s))",
                              (json.dumps(ids),)).fetchone()["n"]
    return {**answer, "pushed": linked}


@bp.post("/invoice/apply")
def apply_invoice():
    """Put the chosen lines of an invoice in the library, and the rolls the person switched on in the stock. A filament that is already in the library (see `keys`,
    or `Loose`: the same filament under its name in the other language) only gets the newer price and what it was missing (SKU, filament ID, barcode); one that is
    new is stored with its colour in English, as the preview showed it. A line with `rolls` makes that many full rolls (at most what was bought, `BULK_MAX_ROLLS` in all)
    at the price that was paid, with the order in their notes; library and rolls are written in one transaction, so a line that is refused makes nothing. With Spoolman in
    use and an administrator asking, the new rolls go to Spoolman at once as new spools (`_to_spoolman`)."""
    body = json_body()
    lines = body.get("lines")
    if not isinstance(lines, list) or not lines or len(lines) > bambu_invoice.MAX_LINES:
        raise ApiError(400, "bambu.err_no_lines")
    order = str(body.get("order_number") or "").strip()[:60]
    entries, wanted = [], []
    for n, line in enumerate(lines, 1):
        try:
            if not isinstance(line, dict):
                raise Localized("backup.bad_row_type")
            entries.append({**BLANK, **_validated(FIELDS, {**DEFAULTS, **line, "colour": to_english(line.get("colour"))}, partial=False)})
            wanted.append(_roll_request(line))
        except (ApiError, Localized) as exc:
            raise ApiError(400, "library.bad_row", n=n, reason=exc.msg) from None
    if sum(count for count, _ in wanted) > BULK_MAX_ROLLS:
        raise ApiError(400, "bulk.too_many", max=BULK_MAX_ROLLS)
    counts = {"added": 0, "updated": 0, "unchanged": 0}
    made: list = []
    with pool().connection() as conn:
        rows = _rows(conn)
        index, loose = Index(rows), Loose(rows)
        for n, (entry, (count, paid)) in enumerate(zip(entries, wanted), 1):
            row = index.find(entry) or loose.find(entry)
            if row is None:
                row = _insert(conn, entry)
                index.add(row)
                loose.add(row)
                counts["added"] += 1
            else:
                try:
                    updated = complete(conn, index, row, entry, price=entry["price"])
                except ApiError as exc:
                    raise ApiError(400, "library.bad_row", n=n, reason=exc.msg) from None
                if updated is not row:
                    loose.drop(row)
                    loose.add(updated)
                counts["unchanged" if updated is row else "updated"] += 1
                row = updated
            if count:
                made += insert_rolls(conn, _roll_values(entry, row, paid, order), count)
    if made:
        stock_changed()                                       # what is in stock changed: see whether a kind that was low is not any more
    return jsonify({"ok": True, **counts, "rolls": len(made), "spoolman": _to_spoolman(made)})
