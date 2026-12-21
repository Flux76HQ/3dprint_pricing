"""Orders: a customer's order of several prints, and the invoice made from it.

The prices on an order line are the price per piece including VAT, copied from a calculation when the line is made (or typed for
a line of its own); the totals are worked out here, never in the browser: per VAT rate the VAT is taken out of the sum of the
lines, so what the customer pays is exactly the sum of what the lines say.
"""
import re
import uuid
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from flask import Blueprint, Response, g, jsonify, request

from . import calc, customers, invoice_docs, invoice_logo, invoice_numbers, invoice_template, labels, preferences, reservations, stock_items, webhooks
from .api import _serialise, boolean, number, text
from .db import id_list, next_number
from .http import ApiError, json_body, login_required, pool
from .i18n import L

bp = Blueprint("orders", __name__, url_prefix="/api/orders")

STATUSES = ("nieuw", "wacht_op_betaling", "in_behandeling", "verwerkt", "verstuurd", "afgehandeld", "geannuleerd")
MAX_LINES = 200
CENT = Decimal("0.01")
MIN_MARGIN = Decimal(-100)          # a line's margin may be negative: a discount (-100 % is free), e.g. for a customer who still gets a model's old price


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session."""


# --- totals -----------------------------------------------------------------------------------------------------

def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _split_net(grosses: list, rate: Decimal) -> list:
    """The net part of each gross amount of one VAT rate, in cents, so that the nets add up to exactly the net of the whole
    (the VAT is taken out of the sum): every line gets its rounded-down share and the cents that are left go to the lines with the
    largest remainders."""
    total = sum(grosses, Decimal(0))
    group_net = total - (_money(total - total / (1 + rate / 100)) if rate > 0 else Decimal(0))
    if rate <= 0:
        return list(grosses)
    exact = [g / (1 + rate / 100) for g in grosses]
    nets = [e.quantize(CENT, rounding=ROUND_DOWN) for e in exact]
    left = int(((group_net - sum(nets, Decimal(0))) / CENT).to_integral_value())
    order = sorted(range(len(nets)), key=lambda i: (exact[i] - nets[i], -i), reverse=True)
    for i in order[:max(left, 0)]:
        nets[i] += CENT
    return nets


def compute_totals(lines: list) -> dict:
    """The line totals and, per VAT rate, what is net, what is VAT and what is gross; also the net and VAT part of every line.
    Amounts are strings with two decimals."""
    gross_by_rate: dict[Decimal, list] = {}
    line_totals, rates = [], []
    for index, line in enumerate(lines):
        total = _money(Decimal(line["quantity"]) * Decimal(line["unit_price"]))
        line_totals.append(total)
        rate = Decimal(line["vat_pct"]).quantize(CENT)
        rates.append(rate)
        gross_by_rate.setdefault(rate, []).append(index)
    vat_rows, net_sum, vat_sum, gross_sum = [], Decimal(0), Decimal(0), Decimal(0)
    line_net = [Decimal(0)] * len(lines)
    for rate in sorted(gross_by_rate):
        indexes = gross_by_rate[rate]
        grosses = [line_totals[i] for i in indexes]
        gross = sum(grosses, Decimal(0))
        vat = _money(gross - gross / (1 + rate / 100)) if rate > 0 else _money(Decimal(0))
        for i, net in zip(indexes, _split_net(grosses, rate)):
            line_net[i] = net
        vat_rows.append({"pct": format(rate.normalize(), "f"), "net": str(gross - vat), "vat": str(vat), "gross": str(gross)})
        net_sum, vat_sum, gross_sum = net_sum + gross - vat, vat_sum + vat, gross_sum + gross
    return {"line_totals": [str(t) for t in line_totals], "line_net": [str(n) for n in line_net],
            "line_vat": [str(t - n) for t, n in zip(line_totals, line_net)], "vat": vat_rows,
            "total_excl": str(_money(net_sum)), "total_vat": str(_money(vat_sum)), "total": str(_money(gross_sum))}


# --- validation (also used by restoring a backup) -----------------------------------------------------------------

def _date(label: str, value, *, required: bool):
    if value in (None, ""):
        if required:
            raise ApiError(400, "err.required", label=L(label))
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ApiError(400, "err.bad_date", label=L(label)) from None


def _price_on_base(base: Decimal, extra: Decimal, rounding: str) -> Decimal:
    """The price per piece (incl. VAT) of a line that starts from a model's selling price: that price as it is, and with an extra margin that
    price plus the percentage, rounded up the way the calculation rounds (never below it). The accessories of the model are lines of their own,
    so the rounding is the line's and not the whole product's."""
    if not extra:
        return base
    return _money(calc.round_up_price(base * (1 + extra / 100), rounding))


def _line(raw, n: int, rounding: str = "none") -> dict:
    """One order line. With a `base_price` (a line made from a model) the price per piece is that selling price plus the line's extra margin,
    rounded with the line's own `price_rounding`. Else, with a `cost_price`, it is worked out here from the cost price, the line's own margin, the
    VAT and the order's rounding; without one the typed `unit_price` is kept. The cost price is the cost in every case: the sales overview reads it."""
    if not isinstance(raw, dict):
        raise ApiError(400, "err.order_line", n=n)
    try:
        quantity = Decimal(str(raw.get("quantity")))
    except ArithmeticError:
        raise ApiError(400, "err.order_quantity", n=n) from None
    if not quantity.is_finite() or quantity != quantity.to_integral_value() or not 1 <= quantity <= 100_000:
        raise ApiError(400, "err.order_quantity", n=n)
    project_id = raw.get("project_id") or None
    if project_id is not None:
        try:
            project_id = uuid.UUID(str(project_id))
        except ValueError:
            raise ApiError(400, "err.order_line", n=n) from None
    vat_pct = _money(number("f.vat", maximum=100)(raw.get("vat_pct", 0)))
    cost_price = margin_pct = effective = base_price = line_rounding = None
    has_base = raw.get("base_price") not in (None, "")
    if raw.get("cost_price") not in (None, ""):
        cost_price = _money(number("f.cost_price")(raw["cost_price"]))
        margin_pct = _money(number("f.margin", minimum=MIN_MARGIN, maximum=1000)(raw.get("margin_pct") or 0))
        if has_base:
            base_price, line_rounding = _money(number("f.base_price")(raw["base_price"])), _rounding(raw.get("price_rounding"))
            unit_price = _price_on_base(base_price, margin_pct, line_rounding)
        else:
            price = calc.price_from_cost(cost_price, margin_pct, vat_pct, rounding)
            unit_price, effective = price["sell_price_incl_vat"], str(price["margin_pct_effective"])
    elif has_base:
        raise ApiError(400, "err.order_line", n=n)                                  # a model's price without the cost it was made from: the sales overview would lose it
    else:
        unit_price = _money(number("f.unit_price")(raw.get("unit_price")))
    optional = boolean("f.optional")(raw["optional"]) if "optional" in raw else False
    packaging = boolean("f.packaging")(raw["packaging"]) if "packaging" in raw else False          # packaging material: in the total, never on the invoice
    stock_kind, stock_item_id = _stock_link(raw, n)
    return {"project_id": project_id, "project_number": None, "optional": optional, "packaging": packaging, "stock_kind": stock_kind, "stock_item_id": stock_item_id, "description": text("f.description", max_len=200)(raw.get("description")),
            "quantity": int(quantity), "unit_price": unit_price, "vat_pct": vat_pct, "cost_price": cost_price, "margin_pct": margin_pct,
            "margin_pct_effective": effective, "base_price": base_price, "price_rounding": line_rounding}


def _stock_link(raw: dict, n: int) -> tuple:
    """The item of a price list a line is (`stock_kind` and `stock_item_id`), so saving the order takes it off the stock; ('', '') for a line that is none."""
    kind, item = str(raw.get("stock_kind") or ""), str(raw.get("stock_item_id") or "")
    if not kind and not item:
        return "", ""
    try:
        item = str(uuid.UUID(item))
    except ValueError:
        raise ApiError(400, "err.order_line", n=n) from None
    if kind not in stock_items.TABLES:
        raise ApiError(400, "err.order_line", n=n)
    return kind, item


def _rounding(value) -> str:
    value = value or "none"
    if value not in calc.ROUNDINGS:
        raise ApiError(400, "err.rounding")
    return value


def validated_order(body: dict) -> dict:
    """The order in `body` as it will be stored; raises ApiError for a bad value."""
    status = body.get("status", "nieuw")
    if status not in STATUSES:
        raise ApiError(400, "err.order_status")
    email = text("f.email", required=False, max_len=200)(body.get("email"))
    if email and "@" not in email:
        raise ApiError(400, "err.bad_email")
    raw_lines = body.get("lines", [])
    if not isinstance(raw_lines, list) or len(raw_lines) > MAX_LINES:
        raise ApiError(400, "err.order_lines", max=MAX_LINES)
    rounding = _rounding(body.get("price_rounding"))
    return {
        "status": status,
        "price_rounding": rounding,
        "order_date": _date("f.order_date", body.get("order_date") or date.today().isoformat(), required=True),
        "delivery_date": _date("f.delivery_date", body.get("delivery_date"), required=False),
        "customer_name": text("f.customer_name")(body.get("customer_name")),
        "customer_number": text("f.customer_number", required=False, max_len=40)(body.get("customer_number")),
        "subject": text("f.subject", required=False, max_len=200)(body.get("subject")),
        "address": text("f.address", required=False, max_len=200)(body.get("address")),
        "postal_code": text("f.postal_code", required=False, max_len=20)(body.get("postal_code")),
        "city": text("f.city", required=False, max_len=100)(body.get("city")),
        "country": text("f.country", required=False, max_len=60)(body.get("country")),
        "email": email,
        "phone": text("f.phone", required=False, max_len=40)(body.get("phone")),
        "notes": text("f.notes", required=False, max_len=2000)(body.get("notes")),
        "invoice_date": _date("f.invoice_date", body.get("invoice_date"), required=False),
        "lines": [_line(raw, n, rounding) for n, raw in enumerate(raw_lines, 1)],
    }


# --- storage ----------------------------------------------------------------------------------------------------

ORDER_FIELDS = ("price_rounding", "status", "order_date", "delivery_date", "customer_name", "customer_number", "subject", "address", "postal_code", "city",
                "country", "email", "phone", "notes")


def _write_lines(conn, order_id, lines: list) -> None:
    known = {r["id"]: r["number"] for r in conn.execute("SELECT id, number FROM projects").fetchall()}
    for position, line in enumerate(lines):
        project_id = line["project_id"] if line["project_id"] in known else None   # a calculation that is gone is let go
        conn.execute(
            "INSERT INTO order_lines (order_id, position, project_id, project_number, description, quantity, unit_price, vat_pct, "
            "cost_price, margin_pct, optional, packaging, base_price, price_rounding, stock_kind, stock_item_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (order_id, position, project_id, known.get(project_id) if project_id else line.get("project_number"),
             line["description"], line["quantity"], line["unit_price"], line["vat_pct"], line.get("cost_price"), line.get("margin_pct"),
             line["optional"], line["packaging"], line.get("base_price"), line.get("price_rounding"),
             line.get("stock_kind", ""), line.get("stock_item_id", "")))


def _lines_of(conn, order_ids: list, columns: str = "*") -> dict:
    """The lines of these orders, per order. `columns`: what of a line is needed; a list of orders needs three numbers of each, not its ids."""
    by_order: dict = {oid: [] for oid in order_ids}
    if order_ids:
        rows = conn.execute(f"SELECT {columns} FROM order_lines WHERE order_id IN (SELECT value FROM json_each(%s)) ORDER BY order_id, position", (id_list(order_ids),)).fetchall()
        for row in rows:
            by_order[row["order_id"]].append(row)
    return by_order


def _effective_margin(line: dict, rounding: str):
    """The margin a line really makes (rounding can lift it above the one typed), or None for a line with a price of its own, and for a line
    that starts from a model's price: its margin is an extra on top of that price, not a margin on the cost."""
    if line["cost_price"] is None or line.get("base_price") is not None:
        return None
    return str(calc.price_from_cost(line["cost_price"], line["margin_pct"], line["vat_pct"], rounding)["margin_pct_effective"])


def _covers(conn, lines: list) -> dict:
    """The cover picture of each calculation these lines are made from, `{project_id: picture id}` (a calculation without one is not in it): the
    editor shows it with the model's line. Only the id goes out; the picture is fetched by the address of its own (`/api/project-images/<id>/thumb`)."""
    ids = {str(line["project_id"]) for line in lines if line["project_id"]}
    if not ids:
        return {}
    rows = conn.execute("SELECT project_id, id FROM project_images WHERE is_cover AND project_id IN (SELECT value FROM json_each(%s))", (id_list(ids),)).fetchall()
    return {str(row["project_id"]): str(row["id"]) for row in rows}


def _present(order: dict, lines: list, covers: dict) -> dict:
    totals = compute_totals(lines)
    out = _serialise(order)
    out["lines"] = [{**_serialise({k: v for k, v in line.items() if k not in ("order_id",)}), "line_total": totals["line_totals"][i],
                     "margin_pct_effective": _effective_margin(line, order["price_rounding"]),
                     "cover_image_id": covers.get(str(line["project_id"])) if line["project_id"] else None}
                    for i, line in enumerate(lines)]
    out["totals"] = totals
    return out


def _with_pdf_flag(conn, order: dict, presented: dict) -> dict:
    presented["has_invoice_pdf"] = conn.execute("SELECT 1 FROM invoice_pdfs WHERE order_id = %s", (order["id"],)).fetchone() is not None
    return presented


def _carrier_label_of(conn, order_id) -> "dict | None":
    """What the screen needs to know of the carrier's label kept on this order (never its content), or None when there is none."""
    row = conn.execute("SELECT filename, size_bytes, created_at FROM order_carrier_labels WHERE order_id = %s", (order_id,)).fetchone()
    return {"filename": row["filename"], "size_bytes": row["size_bytes"], "created_at": row["created_at"].isoformat()} if row else None


def _fetch(conn, order_id):
    order = conn.execute("SELECT * FROM orders WHERE id = %s", (order_id,)).fetchone()
    if order is None:
        raise ApiError(404, "err.order_not_found")
    return order, _lines_of(conn, [order_id])[order_id]


def _event(order: dict, lines: list) -> dict:
    """What a webhook says about an order (`webhooks.emit`): which one, its numbers and total, and where the rest is read. No customer
    details and no prices of lines: the receiver asks `/api/v1` for those, with its key."""
    return {"order_id": str(order["id"]), "order_number": order["number"], "status": order["status"],
            "invoice_number": order["invoice_number"], "invoice_date": order["invoice_date"].isoformat() if order["invoice_date"] else None,
            "total": compute_totals(lines)["total"], "url": f"/api/v1/orders/{order['id']}"}


# --- API --------------------------------------------------------------------------------------------------------

LIST_COLUMNS = ("id", "number", "status", "order_date", "delivery_date", "customer_id", "customer_name", "customer_number", "subject", "city",
                "invoice_number", "invoice_date", "updated_at")

@bp.get("")
def list_orders():
    status = request.args.get("status", "")
    query = (request.args.get("q") or "").strip()
    where, params = [], []
    if status:
        if status not in STATUSES:
            raise ApiError(400, "err.order_status")
        where.append("status = %s")
        params.append(status)
    if query:
        like = f"%{query.replace('%', '').replace('_', '')}%"
        where.append("(customer_name ILIKE %s OR customer_number ILIKE %s OR subject ILIKE %s OR city ILIKE %s OR CAST(number AS TEXT) = %s OR invoice_number ILIKE %s)")
        params += [like, like, like, like, query.lstrip("#"), like]
    # Only what a row of the list shows is read: an order has 30 columns and a line three ids, and turning those into Python values was
    # most of the time of this list (docs/performance.md). The total is still worked out here, from the lines' own numbers.
    sql = (f"SELECT {', '.join(LIST_COLUMNS)} FROM orders" + (" WHERE " + " AND ".join(where) if where else "")
           + " ORDER BY order_date DESC, number DESC")
    with pool().read() as conn:
        orders = conn.execute(sql, params).fetchall()
        lines = _lines_of(conn, [o["id"] for o in orders], "order_id, quantity, unit_price, vat_pct")
        short = reservations.shortages(conn)          # over all open orders, whatever the filter: they hold filament that the listed ones need
        with_carrier = {r["order_id"] for r in conn.execute("SELECT order_id FROM order_carrier_labels").fetchall()}       # for the label dialog: which orders have the carrier's label
    out = []
    for order in orders:
        totals = compute_totals(lines[order["id"]])
        item = _serialise(order)
        item.update(line_count=len(lines[order["id"]]), total=totals["total"], filament_short=short.get(order["id"], []), has_carrier_label=order["id"] in with_carrier)
        out.append(item)
    return jsonify(out)


@bp.post("/totals")
def totals():
    """The prices and totals of lines that are being edited, so the screen shows what the server will store."""
    body = json_body()
    raw = body.get("lines", [])
    if not isinstance(raw, list) or len(raw) > MAX_LINES:
        raise ApiError(400, "err.order_lines", max=MAX_LINES)
    rounding = _rounding(body.get("price_rounding"))
    lines = [_line(line, n, rounding) for n, line in enumerate(raw, 1)]
    return jsonify({**compute_totals(lines), "priced_lines": [{"unit_price": str(l["unit_price"]), "margin_pct_effective": l["margin_pct_effective"]} for l in lines]})


def _price_without_packaging(project) -> Decimal:
    """The selling price (incl. VAT) of a calculation without its packaging, which is what an order starts from: the order has packaging lines of its own.
    A calculation keeps its packaging out of the cost price and adds it to the selling price afterwards (`calc.calculate`), so its `sell_price_incl_vat`
    is already that price. One saved before that (no `packaging_cost` in its totals) had the packaging inside the cost price and the margin on it: its
    price is worked out again from the cost less the packaging, with the margin, VAT and rounding it has."""
    totals = project["totals"]
    packaging = Decimal(totals.get("subtotals", {}).get("packaging", "0"))
    if packaging <= 0 or "packaging_cost" in totals:
        return Decimal(totals["sell_price_incl_vat"])
    price = calc.price_from_cost(Decimal(totals["cost_price"]) - packaging, Decimal(project["margin_pct"]), Decimal(project["vat_pct"]), project["price_rounding"])
    return price["sell_price_incl_vat"]


@bp.post("/model-basis")
def model_basis():
    """The price a model's line in an order starts from: the selling price of the calculation (including VAT and the rounding the calculation
    has, as stored with it) minus what the accessories that become lines of their own cost on the order, so that the lines of a product add up to
    the price of the model. The browser sends the accessory lines as it will save them (`accessories`: lines like any other) and gets the
    price back; it adds nothing up itself. `model_margin_pct` is the margin the calculation has, for a line from before this price was kept. The packaging of the calculation is left out of that
    price (`_price_without_packaging`): the order has its own."""
    body = json_body()
    raw = body.get("accessories", [])
    if not isinstance(raw, list) or len(raw) > MAX_LINES:
        raise ApiError(400, "err.order_lines", max=MAX_LINES)
    try:
        project_id = uuid.UUID(str(body.get("project_id")))
    except ValueError:
        raise ApiError(400, "err.calc_not_found") from None
    with pool().read() as conn:
        project = conn.execute("SELECT margin_pct, vat_pct, price_rounding, totals FROM projects WHERE id = %s", (project_id,)).fetchone()
    if project is None:
        raise ApiError(404, "err.calc_not_found")
    accessories = [_line(line, n) for n, line in enumerate(raw, 1)]                 # priced as the order will price them: at cost, without a margin
    taken = sum((line["unit_price"] * line["quantity"] for line in accessories), Decimal(0))
    base = max(_price_without_packaging(project) - taken, Decimal(0))
    return jsonify({"base_price": str(_money(base)), "price_rounding": project["price_rounding"], "model_margin_pct": str(project["margin_pct"])})


def _filament_line(raw, n: int):
    """What the filament check needs of a line: the calculation, how many, and the two flags that decide whether the line takes filament.
    A line still being typed (no quantity yet) is left out rather than refused, so the check can follow the screen while it is edited."""
    if not isinstance(raw, dict):
        raise ApiError(400, "err.order_line", n=n)
    try:
        project_id = uuid.UUID(str(raw["project_id"])) if raw.get("project_id") else None
        quantity = int(Decimal(str(raw.get("quantity"))))
    except (ValueError, ArithmeticError):
        return None
    if project_id is None or not 1 <= quantity <= 100_000:
        return None
    return {"project_id": project_id, "quantity": quantity, "optional": bool(raw.get("optional")), "packaging": bool(raw.get("packaging"))}


@bp.post("/filament-check")
def filament_check():
    """What the order being edited takes of the filament in stock, and whether there is enough of it next to what the other open orders
    already reserve (`reservations.check`). Nothing is stored: the same lines and status that the order would be saved with."""
    body = json_body()
    raw = body.get("lines", [])
    if not isinstance(raw, list) or len(raw) > MAX_LINES:
        raise ApiError(400, "err.order_lines", max=MAX_LINES)
    status = body.get("status", "nieuw")
    if status not in STATUSES:
        raise ApiError(400, "err.order_status")
    order_id = body.get("order_id") or None
    if order_id is not None:
        try:
            order_id = uuid.UUID(str(order_id))
        except ValueError:
            raise ApiError(400, "err.order_not_found") from None
    lines = [_filament_line(line, n) for n, line in enumerate(raw, 1)]
    with pool().read() as conn:
        return jsonify(reservations.check(conn, [line for line in lines if line], status=status, order_id=order_id))


def _order_with_customer(conn, body: dict) -> dict:
    """The order in `body`, validated, with the details of the customer it names copied in (an order always has a customer)."""
    try:
        customer_id = uuid.UUID(str(body.get("customer_id")))
    except ValueError:
        raise ApiError(400, "err.order_customer") from None
    customer = conn.execute("SELECT * FROM customers WHERE id = %s", (customer_id,)).fetchone()
    if customer is None:
        raise ApiError(400, "err.order_customer")
    values = validated_order({**body, **customers.snapshot(customer)})
    values["customer_id"] = customer_id
    return values


@bp.post("")
def create_order():
    with pool().connection() as conn:
        values = _order_with_customer(conn, json_body())
        fields = ("number", *ORDER_FIELDS, "customer_id")
        order = conn.execute(f"INSERT INTO orders ({', '.join(fields)}) VALUES ({', '.join(['%s'] * len(fields))}) RETURNING *",
                             (next_number(conn, "order"), *(values[f] for f in ORDER_FIELDS), values["customer_id"])).fetchone()     # an invoice date only exists once there is an invoice
        _write_lines(conn, order["id"], values["lines"])
        order, lines = _fetch(conn, order["id"])
        stock_items.reconcile(conn, order["id"], order["status"], lines)
        webhooks.emit(conn, "order.created", _event(order, lines))
        covers = _covers(conn, lines)
    return jsonify(_present(order, lines, covers)), 201


@bp.post("/<uuid:order_id>/duplicate")
def duplicate_order(order_id):
    """A new order made from this one, for the same customer: what the order itself holds is copied exactly (the subject, the notes, the rounding and every
    line with its price, cost price, margin, VAT, quantity, calculation and whether it is optional), nothing is typed or chosen again. What belongs to the
    moment is not: the copy is `nieuw`, dated today, with no delivery date, and it has no invoice (the number and the date are claimed once and never reused,
    and the PDF is the original's). The customer's details are the ones the customer has now, as when an order is saved, not the copy the original kept."""
    with pool().connection() as conn:
        source, _ = _fetch(conn, order_id)
        customer = conn.execute("SELECT * FROM customers WHERE id = %s", (source["customer_id"],)).fetchone()
        values = {**{f: source[f] for f in ORDER_FIELDS}, **customers.snapshot(customer), "status": "nieuw", "order_date": date.today(), "delivery_date": None}
        fields = ("number", *ORDER_FIELDS, "customer_id")
        order = conn.execute(f"INSERT INTO orders ({', '.join(fields)}) VALUES ({', '.join(['%s'] * len(fields))}) RETURNING *",
                             (next_number(conn, "order"), *(values[f] for f in ORDER_FIELDS), source["customer_id"])).fetchone()
        conn.execute("INSERT INTO order_lines (order_id, position, project_id, project_number, description, quantity, unit_price, vat_pct, cost_price, margin_pct, optional, packaging, base_price, price_rounding, stock_kind, stock_item_id) "
                     "SELECT %s, position, project_id, project_number, description, quantity, unit_price, vat_pct, cost_price, margin_pct, optional, packaging, base_price, price_rounding, stock_kind, stock_item_id "
                     "FROM order_lines WHERE order_id = %s ORDER BY position", (order["id"], order_id))
        order, lines = _fetch(conn, order["id"])
        stock_items.reconcile(conn, order["id"], order["status"], lines)
        webhooks.emit(conn, "order.created", _event(order, lines))
        covers = _covers(conn, lines)
    return jsonify(_present(order, lines, covers)), 201


MAX_ASSIGN = 500


@bp.post("/assign-customer")
def assign_customer():
    """Gives these orders to another customer, all of them or none. The orders take the details the customer has now, as when an order is saved. An order that
    has an invoice is refused: the invoice went out with the details of the customer it was made for, and what an invoice says is never rewritten (the same
    reason a customer's details are not copied into it again), so the whole request is refused and nothing changes. An order that already has this customer
    is left as it is."""
    body = json_body()
    ids = body.get("order_ids")
    if not isinstance(ids, list) or not ids or len(ids) > MAX_ASSIGN:
        raise ApiError(400, "err.order_assign_ids", max=MAX_ASSIGN)
    try:
        wanted = list(dict.fromkeys(str(uuid.UUID(str(i))) for i in ids))
    except ValueError:
        raise ApiError(400, "err.order_assign_ids", max=MAX_ASSIGN) from None
    try:
        customer_id = str(uuid.UUID(str(body.get("customer_id"))))
    except ValueError:
        raise ApiError(400, "err.order_customer") from None
    with pool().connection() as conn:
        customer = conn.execute("SELECT * FROM customers WHERE id = %s", (customer_id,)).fetchone()
        if customer is None:
            raise ApiError(400, "err.order_customer")
        rows = conn.execute("SELECT id, customer_id, invoice_number FROM orders WHERE id IN (SELECT value FROM json_each(%s))", (id_list(wanted),)).fetchall()
        if len(rows) != len(wanted):
            raise ApiError(404, "err.order_not_found")
        moving = [r for r in rows if str(r["customer_id"]) != customer_id]
        invoiced = [r for r in moving if r["invoice_number"]]
        if invoiced:
            raise ApiError(409, "err.order_assign_invoiced", n=len(invoiced))
        if moving:
            copy = customers.snapshot(customer)
            conn.execute("UPDATE orders SET customer_id = %s, " + ", ".join(f"{f} = %s" for f in copy) + ", updated_at = now() WHERE id IN (SELECT value FROM json_each(%s))",
                         (customer_id, *copy.values(), id_list([r["id"] for r in moving])))
            for row in moving:
                order, lines = _fetch(conn, row["id"])
                webhooks.emit(conn, "order.updated", _event(order, lines))
    return jsonify({"ok": True, "updated": len(moving)})


@bp.get("/<uuid:order_id>")
def get_order(order_id):
    with pool().read() as conn:
        order, lines = _fetch(conn, order_id)
        presented = _with_pdf_flag(conn, order, _present(order, lines, _covers(conn, lines)))
        presented["carrier_label"] = _carrier_label_of(conn, order["id"])
    return jsonify(presented)


@bp.put("/<uuid:order_id>")
def update_order(order_id):
    body = json_body()
    with pool().connection() as conn:
        current, _ = _fetch(conn, order_id)
        values = _order_with_customer(conn, body)
        fields = (*ORDER_FIELDS, "customer_id")
        sets = ", ".join(f"{f} = %s" for f in fields)
        invoice_date = values["invoice_date"] if current["invoice_number"] else None
        conn.execute(f"UPDATE orders SET {sets}, invoice_date = COALESCE(%s, invoice_date), updated_at = now() WHERE id = %s",
                     (*[values[f] for f in fields], invoice_date, order_id))
        conn.execute("DELETE FROM order_lines WHERE order_id = %s", (order_id,))
        _write_lines(conn, order_id, values["lines"])
        order, lines = _fetch(conn, order_id)
        stock_items.reconcile(conn, order_id, order["status"], lines)
        webhooks.emit(conn, "order.updated", _event(order, lines))
        if order["status"] != current["status"]:                     # the status can also change with the rest of the order
            webhooks.emit(conn, "order.status_changed", {**_event(order, lines), "previous_status": current["status"]})
        covers = _covers(conn, lines)
    return jsonify(_present(order, lines, covers))


@bp.patch("/<uuid:order_id>/status")
def set_status(order_id):
    status = json_body().get("status")
    if status not in STATUSES:
        raise ApiError(400, "err.order_status")
    with pool().connection() as conn:
        before = conn.execute("SELECT status FROM orders WHERE id = %s", (order_id,)).fetchone()
        if before is None:
            raise ApiError(404, "err.order_not_found")
        conn.execute("UPDATE orders SET status = %s, updated_at = now() WHERE id = %s", (status, order_id))
        if (before["status"] == "geannuleerd") != (status == "geannuleerd"):        # cancelling gives the items back, un-cancelling takes them again
            order, lines = _fetch(conn, order_id)
            stock_items.reconcile(conn, order_id, status, lines)
        if before["status"] != status:                               # setting it to what it was is not a change to report
            order, lines = _fetch(conn, order_id)
            webhooks.emit(conn, "order.status_changed", {**_event(order, lines), "previous_status": before["status"]})
    return jsonify({"ok": True, "status": status})


@bp.delete("/<uuid:order_id>")
def delete_order(order_id):
    with pool().connection() as conn:
        stock_items.release(conn, order_id)                          # what the order took goes back to the shelf before the order is gone
        row = conn.execute("DELETE FROM orders WHERE id = %s RETURNING id, number, status, invoice_number, invoice_date", (order_id,)).fetchone()
        if row is None:
            raise ApiError(404, "err.order_not_found")
        # There is nothing left to read, so the message says what was removed (an order that had an invoice keeps its number in it).
        webhooks.emit(conn, "order.deleted", {"order_id": str(row["id"]), "order_number": row["number"], "status": row["status"],
                                              "invoice_number": row["invoice_number"], "invoice_date": row["invoice_date"].isoformat() if row["invoice_date"] else None})
    return jsonify({"ok": True})


# --- the invoice ------------------------------------------------------------------------------------------------

def _file_safe(number: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", number)


def _claim_invoice_number(conn, year: int, template: str) -> str:
    """The next number, claimed atomically (two requests never get the same one). It counts per year when the template has
    the year in it, else it keeps counting (under year 0). A number that exists already, because the template was changed
    and changed back, is skipped."""
    scope = year if invoice_numbers.uses_year(template) else 0
    for _ in range(1000):
        last = conn.execute("INSERT INTO invoice_counters (year, last) VALUES (%s, 1) ON CONFLICT (year) DO UPDATE "
                            "SET last = invoice_counters.last + 1 RETURNING last", (scope,)).fetchone()["last"]
        candidate = invoice_numbers.render(template, year, last)
        if not conn.execute("SELECT 1 FROM orders WHERE invoice_number = %s", (candidate,)).fetchone():
            return candidate
    raise ApiError(409, "invoice.number_exhausted")


@bp.post("/<uuid:order_id>/invoice")
def make_invoice(order_id):
    """The invoice of this order as a PDF: the first time it gets its number and date, after that the same ones, with whatever the
    order says now. The PDF is kept (`invoice_pdfs`); a Word template is turned into a PDF first. When that fails nothing is kept,
    not even the number."""
    with pool().connection() as conn:
        order, lines = _fetch(conn, order_id)
        if not invoice_docs.invoiced(lines):                            # nothing but packaging is nothing to put on an invoice
            raise ApiError(409, "invoice.no_lines")
        shared = preferences.shared(conn)
        business = {**(shared.get("business") or {}), "currency": shared.get("currency") or "EUR"}      # the invoice is written in the business's currency
        first = not order["invoice_number"]                          # the first time is the invoice being made; after that the same one, made again
        if first:
            today = date.today()
            invoice_date = order["invoice_date"] or today
            template_text = business.get("invoice_number_format") or invoice_numbers.DEFAULT
            order = conn.execute("UPDATE orders SET invoice_number = %s, invoice_date = %s, updated_at = now() WHERE id = %s RETURNING *",
                                 (_claim_invoice_number(conn, invoice_date.year, template_text), invoice_date, order_id)).fetchone()
        template = invoice_template.load(conn)
        logo = invoice_logo.load(conn)
        try:
            lines = sorted(lines, key=lambda line: line["optional"])      # the optional lines (accessories) come after the others, stable
            content, _mimetype, extension = invoice_docs.render_invoice(order, lines, compute_totals(lines), business, template, logo)
            if extension == "docx":                                  # a Word template gives a Word file; the invoice itself is a PDF
                content = invoice_docs.docx_to_pdf(content)
        except invoice_docs.InvoiceError as exc:
            raise ApiError(422, exc.key, **exc.params) from None
        conn.execute("INSERT INTO invoice_pdfs (order_id, invoice_number, content, size_bytes) VALUES (%s, %s, %s, %s) "
                     "ON CONFLICT (order_id) DO UPDATE SET invoice_number = EXCLUDED.invoice_number, content = EXCLUDED.content, "
                     "size_bytes = EXCLUDED.size_bytes, created_at = now()",
                     (order_id, order["invoice_number"], content, len(content)))
        webhooks.emit(conn, "invoice.created" if first else "invoice.updated", _event(order, lines))
    return _pdf_response(order["invoice_number"], content)


def _pdf_response(number: str, content: bytes) -> Response:
    return Response(content, mimetype="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="Factuur-{_file_safe(number)}.pdf"'})


@bp.get("/<uuid:order_id>/invoice")
def get_invoice(order_id):
    """The invoice as it was made (the PDF kept when it was made), without making it again."""
    with pool().read() as conn:
        row = conn.execute("SELECT invoice_number, content FROM invoice_pdfs WHERE order_id = %s", (order_id,)).fetchone()
    if row is None:
        raise ApiError(404, "invoice.err_no_pdf")
    return _pdf_response(row["invoice_number"], bytes(row["content"]))


# --- the label ----------------------------------------------------------------------------------------------------

def _label_choice(shared: dict) -> tuple:
    """(template, slot) the request asks for: `?template=<id>` of a template that exists, and `?slot=2` (default 1)."""
    template_id = request.args.get("template", "").strip().lower()
    try:
        slot = int(request.args.get("slot", "1"))
    except ValueError:
        slot = 0                                                     # not a place on any sheet: the render refuses it with the number of places there are
    template = next((t for t in shared.get("label_templates") or [] if t.get("id") == template_id), None)
    if template is None:
        raise ApiError(404, "label.err_no_template")
    return template, slot


@bp.get("/<uuid:order_id>/label")
def get_label(order_id):
    """The label of this order as a PDF: a sheet of the chosen template (`?template=<id>`) with one label on it, in place `slot` of the sheet
    (`?slot=2`, default 1). It says what the order says now and is not kept: unlike an invoice nobody has to find it again as it was."""
    with pool().read() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = %s", (order_id,)).fetchone()
        if order is None:
            raise ApiError(404, "err.order_not_found")
        shared = preferences.shared(conn)
        logo = invoice_logo.load(conn)
    template, slot = _label_choice(shared)
    content = labels.render(order, shared.get("business") or {}, logo, template, slot)
    return Response(content, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="Label-{order["number"]}.pdf"'})


@bp.post("/labels")
def make_labels():
    """The labels of the orders the screen picked, in one PDF. The body is `{template, slot, items}`, `items` a list of `{order_id, kind}` in the order they
    are printed, `kind` being `own` (the label drawn from the order) or `carrier` (the carrier's label kept on it); an order that wants both is two items.
    The labels fill the places of the sheet one after the other from `slot` (default 1) and a new page starts when the sheet is full. `X-Label-Count` says how
    many labels there are, so the screen can move the place on. Like a single label it says what the orders say now and is not kept. A list in a body, not
    in the address: two hundred ids do not fit in a request line."""
    body = json_body()
    raw = body.get("items")
    if not isinstance(raw, list):
        raise ApiError(400, "label.err_batch_items")
    if len(raw) > labels.MAX_BATCH:
        raise ApiError(400, "label.err_batch_max", max=labels.MAX_BATCH)
    wanted = []
    for item in raw:
        kind = item.get("kind") if isinstance(item, dict) else None
        try:
            order_id = uuid.UUID(str(item.get("order_id"))) if isinstance(item, dict) else None
        except ValueError:
            order_id = None
        if order_id is None or kind not in ("own", "carrier"):
            raise ApiError(400, "label.err_batch_items")
        wanted.append((order_id, kind))
    try:
        slot = int(body.get("slot", 1))
    except (TypeError, ValueError):
        slot = 0                                                     # not a place on any sheet: the render refuses it with the number of places there are
    items = []
    with pool().read() as conn:
        shared = preferences.shared(conn)
        logo = invoice_logo.load(conn)
        template = next((t for t in shared.get("label_templates") or [] if t.get("id") == str(body.get("template", "")).strip().lower()), None)
        if template is None:
            raise ApiError(404, "label.err_no_template")
        for order_id, kind in wanted:
            order = conn.execute("SELECT * FROM orders WHERE id = %s", (order_id,)).fetchone()
            if order is None:
                raise ApiError(404, "err.order_not_found")
            if kind == "own":
                items.append((order, None))
                continue
            row = conn.execute("SELECT content FROM order_carrier_labels WHERE order_id = %s", (order_id,)).fetchone()
            if row is None:
                raise ApiError(404, "label.err_carrier_none")
            items.append((order, bytes(row["content"])))
    content = labels.render_batch(items, shared.get("business") or {}, logo, template, slot)
    return Response(content, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="Labels-{date.today().isoformat()}.pdf"',
                                                                     "X-Label-Count": str(len(items))})


# --- the carrier's label ------------------------------------------------------------------------------------------
# The PDF a carrier sends for a parcel (PostNL, through Marktplaats), kept on the order and printed on the same sheets as the order's own label. It belongs
# to the order, not to the customer. Nothing here changes the order itself (its invoice, its lines, its updated time), so it reports no webhook either.

@bp.put("/<uuid:order_id>/carrier-label")
def put_carrier_label(order_id):
    """Keep this PDF (the form field `file`) as the carrier's label of the order, replacing the one there was. It is checked and cut down to its single page
    first (`labels.carrier_clean`); a file that cannot be used is refused and the old label stays."""
    upload = request.files.get("file")
    if upload is None:
        raise ApiError(400, "files.pick")
    content = labels.carrier_clean(upload.stream.read(labels.MAX_CARRIER_BYTES + 1))
    with pool().connection() as conn:
        if conn.execute("SELECT 1 FROM orders WHERE id = %s", (order_id,)).fetchone() is None:
            raise ApiError(404, "err.order_not_found")
        conn.execute("INSERT INTO order_carrier_labels (order_id, filename, content, size_bytes) VALUES (%s, %s, %s, %s) "
                     "ON CONFLICT (order_id) DO UPDATE SET filename = EXCLUDED.filename, content = EXCLUDED.content, size_bytes = EXCLUDED.size_bytes, created_at = now()",
                     (order_id, labels.carrier_filename(upload.filename), content, len(content)))
        carrier = _carrier_label_of(conn, order_id)
    return jsonify({"carrier_label": carrier})


@bp.get("/<uuid:order_id>/carrier-label")
def get_carrier_label(order_id):
    """The carrier's label of this order as a PDF ready to print: a sheet of the chosen template (`?template=<id>`) with the label in place `slot`
    (`?slot=2`, default 1), the same choice as for the order's own label. Only the template's sheet counts."""
    with pool().read() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = %s", (order_id,)).fetchone()
        if order is None:
            raise ApiError(404, "err.order_not_found")
        row = conn.execute("SELECT content FROM order_carrier_labels WHERE order_id = %s", (order_id,)).fetchone()
        shared = preferences.shared(conn)
    if row is None:
        raise ApiError(404, "label.err_carrier_none")
    template, slot = _label_choice(shared)
    content = labels.render_carrier(order, shared.get("business") or {}, bytes(row["content"]), template, slot)
    return Response(content, mimetype="application/pdf", headers={"Content-Disposition": f'attachment; filename="Vervoerderslabel-{order["number"]}.pdf"'})


@bp.delete("/<uuid:order_id>/carrier-label")
def delete_carrier_label(order_id):
    """Take the carrier's label off the order. An order that has none is not an error: the screen asked for it to be gone, and it is."""
    with pool().connection() as conn:
        if conn.execute("SELECT 1 FROM orders WHERE id = %s", (order_id,)).fetchone() is None:
            raise ApiError(404, "err.order_not_found")
        conn.execute("DELETE FROM order_carrier_labels WHERE order_id = %s", (order_id,))
    return jsonify({"ok": True})
