"""The sales overview: revenue (excl. VAT), cost and margin per week, month, quarter, year and run of months, worked out on the server."""
from datetime import date, timedelta
from decimal import Decimal

from app import reports
from tests.test_auth_api import H
from tests.test_domain_api import owner  # noqa: F401  (fixture)
from tests.test_orders import line, new_order


def sale(owner, quantity=2, cost="5.00", margin="100", vat="21", status="verstuurd", day=None, **extra):
    """An order of one calculated line: `cost` each, with `margin` percent on top, so it is easy to say what it earned."""
    return new_order(owner, [line("Vaas", quantity, "0", vat, cost_price=cost, margin_pct=margin)], status=status,
                     order_date=(day or date.today()).isoformat(), **extra)


def report(owner, **params):
    res = owner.get("/api/reports/sales", query_string=params)
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def test_margin_is_revenue_excl_vat_minus_cost(owner):
    order = sale(owner, quantity=2, cost="5.00", margin="100", vat="21")           # 2 x (5 + 100%) incl. VAT = 2 x 12.10 = 24.20; net 20.00
    assert order["totals"]["total"] == "24.20"
    totals = report(owner)["totals"]
    assert (totals["orders"], totals["revenue"], totals["cost"], totals["margin"], totals["margin_pct"]) == (1, "20.00", "10.00", "10.00", "50.0")


def test_only_sent_or_done_orders_count_unless_asked(owner):
    sale(owner, status="verstuurd")
    sale(owner, status="afgehandeld")
    sale(owner, status="nieuw")
    sale(owner, status="wacht_op_betaling")
    sale(owner, status="in_behandeling")
    sale(owner, status="verwerkt")
    assert report(owner)["totals"]["orders"] == 2
    assert report(owner, include_open="true")["totals"]["orders"] == 6


def test_a_cancelled_order_never_counts_not_even_when_open_ones_are_asked_for(owner):
    sale(owner, status="verstuurd")
    sale(owner, status="geannuleerd")
    sale(owner, status="nieuw")
    assert report(owner)["totals"]["orders"] == 1
    assert report(owner, include_open="true")["totals"]["orders"] == 2
    assert [o["status"] for o in report(owner, include_open="true")["orders"]].count("geannuleerd") == 0


def test_a_line_without_a_cost_price_is_counted_not_guessed(owner):
    new_order(owner, [line("Verzending", 1, "6.05", "21")], status="verstuurd", order_date=date.today().isoformat())
    totals = report(owner)["totals"]
    assert totals["revenue"] == "5.00" and totals["cost"] == "0.00" and totals["unknown_cost_lines"] == 1


def test_week_month_and_year_each_see_their_own_orders(owner):
    today = date.today()
    sale(owner, day=today)
    sale(owner, day=date(today.year - 1, 6, 15))                                   # last year only (400 days ago is two years back in early January)
    first_of_month = today.replace(day=1)
    sale(owner, day=first_of_month)
    now = report(owner)["now"]
    assert now["year"]["orders"] >= 1 and now["month"]["orders"] >= 1
    assert report(owner, period="year", offset=-1)["totals"]["orders"] >= 1
    assert report(owner, period="year")["totals"]["orders"] == now["year"]["orders"]
    assert now["week"]["orders"] <= now["month"]["orders"] or today.day < 7        # a week can reach into last month


def test_windows():
    thursday = date(2026, 11, 26)
    assert reports.window("week", 0, thursday) == (date(2026, 11, 23), date(2026, 11, 29))
    assert reports.window("week", -1, thursday) == (date(2026, 11, 16), date(2026, 11, 22))
    assert reports.window("month", 0, thursday) == (date(2026, 11, 1), date(2026, 11, 30))
    assert reports.window("month", 2, thursday) == (date(2027, 1, 1), date(2027, 1, 31))
    assert reports.window("month", -11, thursday) == (date(2025, 12, 1), date(2025, 12, 31))
    assert reports.window("year", -1, thursday) == (date(2025, 1, 1), date(2025, 12, 31))
    assert reports.window("quarter", 0, thursday) == (date(2026, 10, 1), date(2026, 12, 31))
    assert reports.window("quarter", -1, thursday) == (date(2026, 7, 1), date(2026, 9, 30))
    assert reports.window("quarter", 1, thursday) == (date(2027, 1, 1), date(2027, 3, 31))
    assert reports.window("quarter", 0, date(2026, 1, 1)) == (date(2026, 1, 1), date(2026, 3, 31))
    assert reports.window("months", 0, thursday, 4) == (date(2026, 8, 1), date(2026, 11, 30))       # the last 4 months, this one included
    assert reports.window("months", -1, thursday, 4) == (date(2026, 4, 1), date(2026, 7, 31))       # the 4 before
    assert reports.window("months", 0, thursday, 2) == (date(2026, 10, 1), date(2026, 11, 30))
    assert reports.window("months", 1, thursday, 2) == (date(2026, 12, 1), date(2027, 1, 31))        # across a year end


def test_buckets_add_up_to_the_totals(owner):
    today = date.today()
    sale(owner, day=today, quantity=1)
    sale(owner, day=today.replace(month=1, day=2), quantity=3)
    for period, count in (("week", 3), ("month", 3), ("quarter", 3), ("year", 3), ("months", 2), ("months", 4), ("months", 24)):
        found = report(owner, period=period, count=count)
        assert len(found["buckets"]) == {"week": 7, "month": (date.fromisoformat(found["end"]) - date.fromisoformat(found["start"])).days + 1, "quarter": 3,
                                         "year": 12, "months": count}[period]
        assert sum(Decimal(b["revenue"]) for b in found["buckets"]) == Decimal(found["totals"]["revenue"])
        assert sum(Decimal(b["margin"]) for b in found["buckets"]) == Decimal(found["totals"]["margin"])
        assert sum(b["orders"] for b in found["buckets"]) == found["totals"]["orders"] == len(found["orders"])


def test_a_quarter_and_a_run_of_months_each_see_their_own_orders(owner):
    today = date.today()
    first = today.replace(day=1)
    sale(owner, day=today)
    sale(owner, day=(first - timedelta(days=1)).replace(day=1))                    # the month before this one
    sale(owner, day=first - timedelta(days=75))                                   # about two and a half months back
    months = lambda n, **p: report(owner, period="months", count=n, **p)           # noqa: E731
    assert months(2)["totals"]["orders"] == 2 and months(2)["count"] == 2
    assert months(4)["totals"]["orders"] == 3
    assert months(2, offset=-1)["totals"]["orders"] == 1 or months(2, offset=-1)["totals"]["orders"] == 0
    quarter = report(owner, period="quarter")
    assert quarter["totals"]["orders"] == report(owner)["now"]["quarter"]["orders"]
    assert date.fromisoformat(quarter["start"]) <= today <= date.fromisoformat(quarter["end"])
    assert (date.fromisoformat(quarter["end"]).month - date.fromisoformat(quarter["start"]).month) == 2


def test_the_orders_are_listed_with_their_own_margin(owner):
    sale(owner, quantity=1, cost="10.00", margin="50", vat="0", subject="Pot")
    row = report(owner)["orders"][0]
    assert row["subject"] == "Pot" and row["revenue"] == "15.00" and row["cost"] == "10.00" and row["margin"] == "5.00"


def test_bad_period_and_a_session_are_required(owner, app):
    assert owner.get("/api/reports/sales?period=decade").status_code == 400
    assert owner.get("/api/reports/sales?offset=x").status_code == 400
    assert owner.get("/api/reports/sales?offset=99999").status_code == 400
    assert owner.get("/api/reports/sales?period=months&count=1").status_code == 400
    assert owner.get("/api/reports/sales?period=months&count=25").status_code == 400
    assert owner.get("/api/reports/sales?period=months&count=x").status_code == 400
    assert owner.get("/api/reports/sales?period=month&count=99").status_code == 200       # a count means nothing outside "months"
    assert app.test_client().get("/api/reports/sales").status_code == 401


def test_a_discount_on_a_model_line_lowers_the_revenue_and_the_margin_by_what_the_customer_really_pays(owner):
    """The revenue is what the order says, not what the model sells for: a customer who still gets the old price (a negative margin on the line)."""
    from tests.test_orders import basis, model_line, priced_model
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    full = new_order(owner, [model_line(project, base, quantity=2)], status="verstuurd", order_date=date.today().isoformat())
    discounted = new_order(owner, [model_line(project, base, extra="-20", rounding="none", quantity=2)], status="verstuurd", order_date=date.today().isoformat())
    rows = {o["id"]: o for o in report(owner)["orders"]}
    for order in (full, discounted):
        assert rows[order["id"]]["revenue"] == order["totals"]["total_excl"]                                # what the customer pays, excl. VAT
        assert rows[order["id"]]["cost"] == "5.48"                                                          # the cost is the cost: 2 x 2.74
    assert Decimal(rows[discounted["id"]]["revenue"]) < Decimal(rows[full["id"]]["revenue"])
    assert Decimal(rows[discounted["id"]]["margin"]) == Decimal(rows[discounted["id"]]["revenue"]) - Decimal("5.48")


def test_a_discount_below_the_cost_is_a_negative_margin(owner):
    sale(owner, quantity=1, cost="10.00", margin="-100", vat="21")                                          # free: the cost is lost
    totals = report(owner)["totals"]
    assert (totals["revenue"], totals["cost"], totals["margin"], totals["margin_pct"]) == ("0.00", "10.00", "-10.00", None)
    sale(owner, quantity=1, cost="10.00", margin="-50", vat="0")
    totals = report(owner)["totals"]
    assert (totals["revenue"], totals["cost"], totals["margin"], totals["margin_pct"]) == ("5.00", "20.00", "-15.00", "-300.0")
