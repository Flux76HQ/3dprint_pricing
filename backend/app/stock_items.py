"""Stock of packaging, parts and accessories.

`stock` on an item is how many are on the shelf (in the item's unit). It is never set as a total by the screen: it changes by an amount
(`adjust`, the *Add to stock* control, which may be negative to write off a mistake) and by the orders that use the item.

An order takes its items off the stock when it is saved (`reconcile`): the loose lines that name an item (`order_lines.stock_kind` and
`stock_item_id`: packaging and accessories picked from their lists, and the accessory lines a model brings) times their quantity, and the parts
and packaging that the calculation of each model line holds, per piece, times the quantity. What an order has taken is kept per item in
`stock_bookings`, so saving it again, changing its lines, cancelling it (`geannuleerd` takes nothing) or deleting it only moves the difference:
the stock is never booked twice and never lost. Stock may go below zero when an order asks for more than there is; the overview shows it.

Filament is not here: it is the roll's own `remaining_g` (`stock.py`).
"""
from decimal import ROUND_HALF_UP, Decimal

from .db import id_list
from .http import ApiError

TABLES = {"packaging": "packaging_items", "part": "part_items", "accessory": "accessory_items"}
PATHS = {"packaging": "packaging", "parts": "part", "accessories": "accessory"}              # the API's name of a list -> the kind
PLACES = Decimal("0.001")
MAX_DELTA = Decimal(1_000_000)


def _q(value) -> Decimal:
    return Decimal(str(value)).quantize(PLACES, rounding=ROUND_HALF_UP)


def delta_of(value) -> "Decimal | None":
    """The amount to add to the stock of an item (`stock_delta`), negative to take away; None when it is not sent or zero."""
    if value is None or str(value).strip() == "":
        return None
    try:
        n = Decimal(str(value).replace(",", "."))
    except ArithmeticError:
        raise ApiError(400, "err.not_number", label="stock_delta", value=value) from None
    if not n.is_finite() or abs(n) > MAX_DELTA:
        raise ApiError(400, "err.stock_delta")
    n = _q(n)
    return n or None


def adjust(conn, kind: str, item_id, delta: Decimal) -> dict:
    """Add `delta` to the stock of one item and return the item. Writing off more than there is refused (the stock a person sets by hand never goes below zero)."""
    table = TABLES[kind]
    row = conn.execute(f"SELECT stock FROM {table} WHERE id = %s", (str(item_id),)).fetchone()
    if row is None:
        raise ApiError(404, "err.not_found")
    if delta < 0 and Decimal(row["stock"]) + delta < 0:
        raise ApiError(400, "err.stock_negative")
    return conn.execute(f"UPDATE {table} SET stock = stock + %s WHERE id = %s RETURNING *", (delta, str(item_id))).fetchone()


def _items(conn, kind: str, ids) -> set:
    ids = sorted({str(i) for i in ids if i})
    if not ids:
        return set()
    rows = conn.execute(f"SELECT id FROM {TABLES[kind]} WHERE id IN (SELECT value FROM json_each(%s))", (id_list(ids),)).fetchall()
    return {str(r["id"]) for r in rows}


def wanted(conn, status: str, lines) -> dict:
    """What an order with this status and these lines takes: `{(kind, item id): Decimal}`. `lines` are dicts with `project_id`, `quantity`,
    `optional`, `packaging`, `stock_kind` and `stock_item_id`. A cancelled order takes nothing; an item that is gone is not taken."""
    if status == "geannuleerd":
        return {}
    want: dict = {}

    def add(kind, item_id, amount):
        key = (kind, str(item_id))
        want[key] = want.get(key, Decimal(0)) + Decimal(str(amount))

    pieces: dict = {}
    for line in lines:
        if line.get("stock_kind") and line.get("stock_item_id"):
            add(line["stock_kind"], line["stock_item_id"], line["quantity"])
        elif line.get("project_id") and not line.get("optional") and not line.get("packaging"):
            key = str(line["project_id"])
            pieces[key] = pieces.get(key, 0) + int(line["quantity"])
    if pieces:                                               # the parts and the packaging a calculation holds, per piece
        rows = conn.execute("SELECT id, data FROM projects WHERE id IN (SELECT value FROM json_each(%s))", (id_list(sorted(pieces)),)).fetchall()
        for row in rows:
            for part in (row["data"] or {}).get("parts", []) or []:
                for field, kind in (("part_id", "part"), ("packaging_id", "packaging")):
                    if part.get(field):
                        try:
                            amount = Decimal(str(part.get("quantity") or 0))
                        except ArithmeticError:
                            continue
                        if amount > 0:
                            add(kind, part[field], amount * pieces[str(row["id"])])
    for kind in TABLES:                                      # an item that no longer exists takes nothing
        known = _items(conn, kind, [i for k, i in want if k == kind])
        for key in [k for k in want if k[0] == kind and k[1] not in known]:
            del want[key]
    return {key: _q(value) for key, value in want.items() if _q(value) > 0}


def reconcile(conn, order_id, status: str, lines) -> None:
    """Make what the order has taken (`stock_bookings`) equal what it takes now, moving only the difference to the stock of the items."""
    want = wanted(conn, status, lines)
    have = {(r["kind"], r["item_id"]): Decimal(r["quantity"])
            for r in conn.execute("SELECT kind, item_id, quantity FROM stock_bookings WHERE order_id = %s", (order_id,)).fetchall()}
    for key in set(want) | set(have):
        difference = want.get(key, Decimal(0)) - have.get(key, Decimal(0))
        kind, item_id = key
        if difference != 0:
            conn.execute(f"UPDATE {TABLES[kind]} SET stock = stock - %s WHERE id = %s", (difference, item_id))
        if key in want:
            conn.execute("INSERT INTO stock_bookings (order_id, kind, item_id, quantity) VALUES (%s, %s, %s, %s) "
                         "ON CONFLICT (order_id, kind, item_id) DO UPDATE SET quantity = EXCLUDED.quantity", (order_id, kind, item_id, want[key]))
        else:
            conn.execute("DELETE FROM stock_bookings WHERE order_id = %s AND kind = %s AND item_id = %s", (order_id, kind, item_id))


def release(conn, order_id) -> None:
    """Give back everything this order took (before the order is deleted)."""
    reconcile(conn, order_id, "geannuleerd", [])


def _plain(value) -> str:
    """A quantity without trailing zeros: "12", "2.5"."""
    n = Decimal(str(value)).normalize()
    return format(n, "f")


def overview(conn) -> dict:
    """What is on the shelf of packaging, parts and accessories, by name (archived items left out), for the stock overview."""
    out = {}
    for kind, table in TABLES.items():
        name = next(path for path, k in PATHS.items() if k == kind)           # packaging, parts, accessories
        unit = "unit" if kind != "packaging" else "'stuks'"
        rows = conn.execute(f"SELECT id, name, stock, {unit} AS unit FROM {table} WHERE NOT archived ORDER BY lower(name)").fetchall()
        out[name] = [{"id": str(r["id"]), "name": r["name"], "unit": r["unit"], "stock": _plain(r["stock"])} for r in rows]
    return out
