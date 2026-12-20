"""Orders and invoices: the lines and their totals (worked out on the server, per VAT rate), numbering, the status, and the invoice
file made from the built-in layout, from a Word template and from a PDF used as letter paper."""
import io
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pytest
from docx import Document
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from app import invoice_docs
from tests.test_auth_api import H, post
from tests.test_domain_api import make, owner, sheet_payload      # noqa: F401  (fixture)


def line(description="Vaas", quantity=1, unit_price="12.10", vat_pct="21", **extra):
    return {"description": description, "quantity": quantity, "unit_price": unit_price, "vat_pct": vat_pct, **extra}


CUSTOMER_KEYS = {"customer_name": "name", "customer_number": "number", "address": "address", "postal_code": "postal_code", "city": "city",
                 "country": "country", "email": "email", "phone": "phone"}


def customer(owner, **extra):
    """A customer: without arguments the usual one (number K9999, made once), with arguments a new one (its number is the next free one
    unless given)."""
    body = {"name": "Jan Jansen", "number": "K9999", "address": "Kerkstraat 1", "postal_code": "1234 AB", "city": "Utrecht", "country": "Nederland",
            "email": "jan@example.nl", "phone": ""}
    if extra:
        body = {**body, "number": "", **extra}
    else:
        found = [c for c in owner.get("/api/customers?q=K9999").get_json() if c["number"] == "K9999"]
        if found:
            return found[0]
    res = owner.post("/api/customers", json=body, headers=H)
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def new_order(owner, lines=None, **extra):
    own = {CUSTOMER_KEYS[key]: extra.pop(key) for key in list(extra) if key in CUSTOMER_KEYS}
    customer_id = extra.pop("customer_id", None) or customer(owner, **own)["id"]
    body = {"customer_id": customer_id, "subject": "Rack-houders voor oktober", "order_date": "2026-10-01", "delivery_date": "2026-10-15",
            "lines": [line()] if lines is None else lines, **extra}
    res = owner.post("/api/orders", json=body, headers=H)
    assert res.status_code == 201, res.get_json()
    return res.get_json()


def business(owner, **extra):
    body = {"name": "Flux76 Prints", "address": "Industrieweg 5", "postal_code": "3500 AA", "city": "Utrecht", "email": "info@flux76.nl",
            "kvk": "12345678", "vat_id": "NL001234567B01", "iban": "NL91ABNA0417164300", "bic": "ABNANL2A", "website": "flux76.nl",
            "phone": "06 12345678", "note": "Bedankt voor je bestelling!", "payment_days": 14, "invoice_language": "nl", **extra}
    res = owner.put("/api/preferences", json={"business": body}, headers=H)
    assert res.status_code == 200, res.get_json()
    return res.get_json()["business"]


KEPT = []                                                  # the Word files that were handed to the converter


@pytest.fixture(autouse=True)
def fake_libreoffice(monkeypatch):
    """The Word invoice goes through LibreOffice in real life; here the Word file is kept for the test to read and a one-page PDF stands in."""
    KEPT.clear()
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    pdf.drawString(72, 700, "PDF van het Word-sjabloon")
    pdf.save()

    def convert(content):
        KEPT.append(content)
        return buf.getvalue()
    monkeypatch.setattr(invoice_docs, "docx_to_pdf", convert)
    return convert


def word(owner, url):
    """Make the invoice and return the Word file that was turned into the PDF."""
    res = post(owner, url)
    assert res.status_code == 200 and res.mimetype == "application/pdf", res.get_data(as_text=True)
    return KEPT[-1]


def pdf_text(content: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages)


def upload(owner, name, content, **form):
    return owner.post("/api/invoice-template", data={"file": (io.BytesIO(content), name), **form}, headers=H,
                      content_type="multipart/form-data")


def docx_text(content: bytes) -> str:
    doc = Document(io.BytesIO(content))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        parts += [cell.text for row in table.rows for cell in row.cells]
    return "\n".join(parts)


# --- calculation numbers --------------------------------------------------------------------------------------

def test_calculations_have_a_number_to_find_them_by(owner):
    first = make(owner, "/api/projects", sheet_payload())
    second = make(owner, "/api/projects", {**sheet_payload(), "name": "Tweede"})
    assert (first["number"], second["number"]) == (1, 2)
    assert {p["number"] for p in owner.get("/api/projects").get_json()} == {1, 2}
    owner.delete(f"/api/projects/{first['id']}", headers=H)
    assert make(owner, "/api/projects", sheet_payload())["number"] == 3          # a number is never given out twice


# --- totals ---------------------------------------------------------------------------------------------------

def test_the_vat_is_taken_out_of_the_prices_per_rate(owner):
    order = new_order(owner, [line("A", 2, "12.10", "21"), line("B", 1, "10.90", "9"), line("C", 1, "5.00", "0")])
    totals = order["totals"]
    assert totals["line_totals"] == ["24.20", "10.90", "5.00"]
    assert totals["vat"] == [{"pct": "0", "net": "5.00", "vat": "0.00", "gross": "5.00"},
                             {"pct": "9", "net": "10.00", "vat": "0.90", "gross": "10.90"},
                             {"pct": "21", "net": "20.00", "vat": "4.20", "gross": "24.20"}]
    assert (totals["total_excl"], totals["total_vat"], totals["total"]) == ("35.00", "5.10", "40.10")


def test_lines_with_the_same_rate_are_added_up_before_the_vat_is_taken_out(owner):
    order = new_order(owner, [line("A", 1, "0.99", "21"), line("B", 1, "0.99", "21"), line("C", 1, "0.99", "21")])
    (row,) = order["totals"]["vat"]
    assert row["gross"] == "2.97" and row["vat"] == "0.52" and row["net"] == "2.45"             # not 3 x 0.17 + ...
    assert Decimal(row["net"]) + Decimal(row["vat"]) == Decimal(row["gross"])


def test_the_totals_endpoint_gives_what_saving_will_store(owner):
    lines = [line("A", 3, "4.99", "21"), line("B", 1, "20.00", "9")]
    shown = post(owner, "/api/orders/totals", {"lines": lines}).get_json()
    assert {k: v for k, v in shown.items() if k != "priced_lines"} == new_order(owner, lines)["totals"]
    assert post(owner, "/api/orders/totals", {"lines": [line(quantity=0)]}).status_code == 400


# --- validation -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", [
    {"customer_id": ""}, {"customer_id": "niet-een-uuid"}, {"customer_id": "00000000-0000-0000-0000-000000000000"}, {"customer_id": None},
    {"status": "klaar"}, {"order_date": "morgen"}, {"delivery_date": "31-12-2026"},
    {"lines": "veel"}, {"lines": [line(quantity=0)]}, {"lines": [line(quantity=1.5)]}, {"lines": [line(quantity="x")]},
    {"lines": [line(unit_price="-1")]}, {"lines": [line(unit_price="abc")]}, {"lines": [line(vat_pct="101")]},
    {"lines": [line(description="")]}, {"lines": [line(project_id="niet-een-uuid")]}, {"lines": [line()] * 201},
    {"subject": "x" * 201},
])
def test_an_order_that_makes_no_sense_is_refused(owner, change):
    body = {"customer_id": customer(owner)["id"], "order_date": "2026-10-01", "lines": [line()], **change}
    assert owner.post("/api/orders", json=body, headers=H).status_code == 400


def test_an_order_may_start_without_lines_and_with_only_a_customer(owner):
    order = owner.post("/api/orders", json={"customer_id": customer(owner)["id"]}, headers=H).get_json()
    assert order["lines"] == [] and order["totals"]["total"] == "0.00" and order["status"] == "nieuw"
    assert order["order_date"] == date.today().isoformat() and order["number"] == 1


def test_every_order_endpoint_needs_a_session(client):
    for method, path in (("get", "/api/orders"), ("post", "/api/orders"), ("get", "/api/orders/" + "0" * 8 + "-0000-0000-0000-" + "0" * 12),
                         ("post", "/api/orders/totals"), ("get", "/api/invoice-template"), ("get", "/api/invoice-template/sample")):
        assert getattr(client, method)(path, headers=H).status_code == 401, path


# --- lines linked to calculations -------------------------------------------------------------------------------

def test_a_line_remembers_its_calculation_and_survives_its_removal(owner):
    project = make(owner, "/api/projects", sheet_payload())
    order = new_order(owner, [line("Rack-houder", 2, "4.50", "21", project_id=project["id"])])
    assert order["lines"][0]["project_id"] == project["id"] and order["lines"][0]["project_number"] == project["number"]
    owner.delete(f"/api/projects/{project['id']}", headers=H)
    kept = owner.get(f"/api/orders/{order['id']}").get_json()
    assert kept["lines"][0]["project_id"] is None and kept["lines"][0]["project_number"] == project["number"]
    assert kept["lines"][0]["description"] == "Rack-houder" and kept["totals"]["total"] == "9.00"


def test_a_line_keeps_the_price_it_was_made_with(owner):
    project = make(owner, "/api/projects", sheet_payload())
    order = new_order(owner, [line("X", 1, "9.99", "21", project_id=project["id"])])
    owner.put(f"/api/projects/{project['id']}", json={**sheet_payload(), "margin_pct": "300"}, headers=H)
    assert owner.get(f"/api/orders/{order['id']}").get_json()["lines"][0]["unit_price"] == "9.99"


# --- list, search, status, editing --------------------------------------------------------------------------------

def test_the_list_filters_by_status_and_searches_by_name_number_and_city(owner):
    a = new_order(owner, customer_name="Anna de Vries", city="Zwolle")
    b = new_order(owner, customer_name="Bram Bakker", city="Utrecht", order_date="2026-11-01")
    assert [o["number"] for o in owner.get("/api/orders").get_json()] == [b["number"], a["number"]]         # newest first
    assert [o["customer_name"] for o in owner.get("/api/orders?q=vries").get_json()] == ["Anna de Vries"]
    assert [o["customer_name"] for o in owner.get("/api/orders?q=utrecht").get_json()] == ["Bram Bakker"]
    assert [o["customer_name"] for o in owner.get(f"/api/orders?q=%23{a['number']}").get_json()] == ["Anna de Vries"]
    assert owner.patch(f"/api/orders/{a['id']}/status", json={"status": "verstuurd"}, headers=H).status_code == 200
    assert [o["customer_name"] for o in owner.get("/api/orders?status=verstuurd").get_json()] == ["Anna de Vries"]
    assert owner.get("/api/orders?status=onzin").status_code == 400
    assert owner.patch(f"/api/orders/{a['id']}/status", json={"status": "onzin"}, headers=H).status_code == 400
    listed = owner.get("/api/orders").get_json()[0]
    assert listed["total"] == "12.10" and listed["line_count"] == 1


def test_the_list_carries_the_subject_and_finds_an_order_by_it(owner):
    """The overview is headed by an order's “Betreft” (the customer goes under it), so the list has to say it, and searching has to find it."""
    a = new_order(owner, customer_name="Anna de Vries", subject="Plantenbakken voor de winkel")
    new_order(owner, customer_name="Bram Bakker", subject="")
    listed = {o["customer_name"]: o for o in owner.get("/api/orders").get_json()}
    assert listed["Anna de Vries"]["subject"] == "Plantenbakken voor de winkel" and listed["Bram Bakker"]["subject"] == ""
    assert [o["number"] for o in owner.get("/api/orders?q=plantenbak").get_json()] == [a["number"]]
    assert owner.get("/api/orders?q=bestaat+niet").get_json() == []


def test_an_order_can_be_edited_and_deleted(owner):
    order = new_order(owner)
    body = {**order, "customer_id": customer(owner, name="Piet")["id"], "lines": [line("Nieuw", 4, "2.50", "0")]}
    saved = owner.put(f"/api/orders/{order['id']}", json=body, headers=H).get_json()
    assert saved["customer_name"] == "Piet" and [l["description"] for l in saved["lines"]] == ["Nieuw"] and saved["totals"]["total"] == "10.00"
    assert owner.delete(f"/api/orders/{order['id']}", headers=H).status_code == 200
    assert owner.get(f"/api/orders/{order['id']}").status_code == 404
    assert owner.put(f"/api/orders/{order['id']}", json=body, headers=H).status_code == 404


def test_the_status_can_be_set_to_every_stage(owner):
    order = new_order(owner)
    for status in ("wacht_op_betaling", "in_behandeling", "verwerkt", "verstuurd", "afgehandeld", "geannuleerd", "nieuw"):
        assert owner.patch(f"/api/orders/{order['id']}/status", json={"status": status}, headers=H).get_json()["status"] == status
        assert owner.get(f"/api/orders/{order['id']}").get_json()["status"] == status


def test_an_order_can_be_made_in_progress_and_found_by_that_status(owner):
    busy = new_order(owner, status="in_behandeling")
    new_order(owner, status="nieuw")
    assert busy["status"] == "in_behandeling"
    assert [o["id"] for o in owner.get("/api/orders?status=in_behandeling").get_json()] == [busy["id"]]
    assert owner.patch(f"/api/orders/{busy['id']}/status", json={"status": "bezig"}, headers=H).status_code == 400
    copy = owner.post(f"/api/orders/{busy['id']}/duplicate", headers=H).get_json()
    assert copy["status"] == "nieuw"                                                          # a copy starts again, whatever the original was


def test_an_order_can_wait_for_payment_and_be_created_edited_and_filtered(owner):
    waiting = new_order(owner, status="wacht_op_betaling")
    order = new_order(owner)
    assert [o["id"] for o in owner.get("/api/orders?status=wacht_op_betaling").get_json()] == [waiting["id"]]
    saved = owner.put(f"/api/orders/{order['id']}", json={**order, "status": "wacht_op_betaling"}, headers=H)
    assert saved.status_code == 200 and saved.get_json()["status"] == "wacht_op_betaling"
    copy = owner.post(f"/api/orders/{waiting['id']}/duplicate", headers=H).get_json()
    assert copy["status"] == "nieuw"


def test_an_order_can_be_cancelled_and_found_by_that_status(owner):
    cancelled = new_order(owner, status="geannuleerd")
    kept = new_order(owner, status="nieuw")
    assert cancelled["status"] == "geannuleerd"
    assert [o["id"] for o in owner.get("/api/orders?status=geannuleerd").get_json()] == [cancelled["id"]]
    assert owner.patch(f"/api/orders/{kept['id']}/status", json={"status": "geannuleerd"}, headers=H).get_json()["status"] == "geannuleerd"
    assert {o["id"] for o in owner.get("/api/orders?status=geannuleerd").get_json()} == {cancelled["id"], kept["id"]}
    assert owner.patch(f"/api/orders/{kept['id']}/status", json={"status": "canceled"}, headers=H).status_code == 400      # only the app's own words are statuses
    copy = owner.post(f"/api/orders/{cancelled['id']}/duplicate", headers=H).get_json()
    assert copy["status"] == "nieuw"                                                          # a copy of a cancelled order starts again as a new one
    assert owner.patch(f"/api/orders/{cancelled['id']}/status", json={"status": "nieuw"}, headers=H).status_code == 200      # and a cancellation can be undone


def test_an_invoiced_order_can_be_cancelled_and_keeps_its_invoice(owner):
    """The invoice number was claimed once and is never reused: cancelling the order does not take the invoice away."""
    order = new_order(owner)
    assert post(owner, f"/api/orders/{order['id']}/invoice").status_code == 200
    assert owner.patch(f"/api/orders/{order['id']}/status", json={"status": "geannuleerd"}, headers=H).status_code == 200
    saved = owner.get(f"/api/orders/{order['id']}").get_json()
    assert saved["status"] == "geannuleerd" and saved["invoice_number"] and saved["has_invoice_pdf"] is True


def test_the_status_survives_a_backup_and_a_restore(owner):
    busy = new_order(owner, status="in_behandeling")
    cancelled = new_order(owner, status="geannuleerd")
    waiting = new_order(owner, status="wacht_op_betaling")
    doc = owner.get("/api/backup", headers=H).get_json()
    owner.delete(f"/api/orders/{busy['id']}", headers=H)
    owner.delete(f"/api/orders/{cancelled['id']}", headers=H)
    owner.delete(f"/api/orders/{waiting['id']}", headers=H)
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert owner.get(f"/api/orders/{busy['id']}").get_json()["status"] == "in_behandeling"
    assert owner.get(f"/api/orders/{cancelled['id']}").get_json()["status"] == "geannuleerd"
    assert owner.get(f"/api/orders/{waiting['id']}").get_json()["status"] == "wacht_op_betaling"


# --- the company details ---------------------------------------------------------------------------------------

def test_company_details_are_validated_and_given_defaults(owner):
    saved = owner.put("/api/preferences", json={"business": {"name": "Flux"}}, headers=H).get_json()["business"]
    assert saved["name"] == "Flux" and saved["payment_days"] == 14 and saved["invoice_language"] == "nl" and saved["iban"] == ""
    for bad in ("x", None, {"payment_days": -1}, {"payment_days": "veel"}, {"invoice_language": "fr"}, {"name": "x" * 121}):
        assert owner.put("/api/preferences", json={"business": bad}, headers=H).status_code == 400, bad


# --- the invoice: numbering ---------------------------------------------------------------------------------------

def test_an_order_without_lines_cannot_be_invoiced(owner):
    order = new_order(owner, [])
    assert post(owner, f"/api/orders/{order['id']}/invoice").status_code == 409


def test_an_invoice_number_is_given_once_and_counted_per_year(owner, app):
    first, second = new_order(owner), new_order(owner)
    year = date.today().year
    one = post(owner, f"/api/orders/{first['id']}/invoice")
    assert one.status_code == 200 and one.mimetype == "application/pdf"
    assert f'filename="Factuur-{year}-0001.pdf"' in one.headers["Content-Disposition"]
    again = post(owner, f"/api/orders/{first['id']}/invoice")
    assert f"{year}-0001" in again.headers["Content-Disposition"]                                  # the same number again
    assert f"{year}-0002" in post(owner, f"/api/orders/{second['id']}/invoice").headers["Content-Disposition"]
    saved = owner.get(f"/api/orders/{first['id']}").get_json()
    assert saved["invoice_number"] == f"{year}-0001" and saved["invoice_date"] == date.today().isoformat()
    with app.extensions["pool"].connection() as conn:                                              # a new year starts again at 1
        conn.execute("UPDATE orders SET invoice_number = NULL, invoice_date = %s WHERE id = %s", (date(year - 1, 12, 30), second["id"]))
    assert f"{year - 1}-0001" in post(owner, f"/api/orders/{second['id']}/invoice").headers["Content-Disposition"]


def test_the_invoice_number_template_gives_a_prefix_and_a_running_number(owner, app):
    year = date.today().year
    assert business(owner)["invoice_number_format"] == "{JJJJ}-{NNNN}"                              # the default
    business(owner, invoice_number_format="FLX-{JJJJ}-{NNNNN}")
    first, second = new_order(owner), new_order(owner)
    assert f"Factuur-FLX-{year}-00001.pdf" in post(owner, f"/api/orders/{first['id']}/invoice").headers["Content-Disposition"]
    assert owner.get(f"/api/orders/{second['id']}").get_json()["invoice_number"] is None
    business(owner, invoice_number_format="B{JJ}/{N}")                                                # changed: new invoices only, the count goes on
    assert f"Factuur-B{year % 100}_2.pdf" in post(owner, f"/api/orders/{second['id']}/invoice").headers["Content-Disposition"]
    assert owner.get(f"/api/orders/{second['id']}").get_json()["invoice_number"] == f"B{year % 100}/2"
    assert owner.get(f"/api/orders/{first['id']}").get_json()["invoice_number"] == f"FLX-{year}-00001"      # an existing number stays


def test_without_the_year_in_the_template_the_count_goes_on_in_the_next_year(owner, app):
    business(owner, invoice_number_format="F{NNN}")
    one, two = new_order(owner), new_order(owner)
    assert "Factuur-F001.pdf" in post(owner, f"/api/orders/{one['id']}/invoice").headers["Content-Disposition"]
    with app.extensions["pool"].connection() as conn:
        conn.execute("UPDATE orders SET invoice_date = %s WHERE id = %s", (date(date.today().year - 1, 12, 30), two["id"]))
    assert "Factuur-F002.pdf" in post(owner, f"/api/orders/{two['id']}/invoice").headers["Content-Disposition"]


def test_a_number_that_exists_already_is_skipped(owner, app):
    business(owner, invoice_number_format="X{NN}")
    one, two = new_order(owner), new_order(owner)
    post(owner, f"/api/orders/{one['id']}/invoice")                                                   # X01
    business(owner, invoice_number_format="Y{NN}")
    post(owner, f"/api/orders/{two['id']}/invoice")                                                   # Y02
    business(owner, invoice_number_format="X{NN}")                                                    # back again: X02 is free, X01 is not
    three = new_order(owner)
    with app.extensions["pool"].connection() as conn:
        conn.execute("UPDATE invoice_counters SET last = 0 WHERE year = 0")
    assert "Factuur-X02.pdf" in post(owner, f"/api/orders/{three['id']}/invoice").headers["Content-Disposition"]


def test_the_invoice_number_template_is_checked(owner):
    for bad in ("FLX-{JJJJ}", "{NNNN}{NN}", "{FOO}-{NNNN}", "A\"B{NNNN}", "{NNNNNNNNNN}", "x" * 40 + "{N}", 5, ["{N}"], "A\n{N}"):
        res = owner.put("/api/preferences", json={"business": {"name": "x", "invoice_number_format": bad}}, headers=H)
        assert res.status_code == 400, bad
    assert business(owner, invoice_number_format="")["invoice_number_format"] == "{JJJJ}-{NNNN}"      # empty: the default
    assert business(owner, invoice_number_format=" {yyyy}.{nn} ")["invoice_number_format"] == "{yyyy}.{nn}"


def test_rendering_the_invoice_number_template():
    from app import invoice_numbers as n
    assert n.render("FLX-{JJJJ}-{NNNN}", 2026, 7) == "FLX-2026-0007"
    assert n.render("{YY}{N}", 2026, 12345) == "2612345"
    assert n.uses_year("{JJ}{N}") and not n.uses_year("F{NN}")


def test_the_invoice_is_kept_as_a_pdf_and_can_be_downloaded_again_as_it_was(owner, app):
    business(owner)
    order = new_order(owner)
    assert owner.get(f"/api/orders/{order['id']}").get_json()["has_invoice_pdf"] is False
    assert owner.get(f"/api/orders/{order['id']}/invoice").status_code == 404
    made = post(owner, f"/api/orders/{order['id']}/invoice")
    assert made.status_code == 200 and made.mimetype == "application/pdf" and made.data.startswith(b"%PDF")
    assert owner.get(f"/api/orders/{order['id']}").get_json()["has_invoice_pdf"] is True
    kept = owner.get(f"/api/orders/{order['id']}/invoice")
    assert kept.status_code == 200 and kept.mimetype == "application/pdf" and kept.data == made.data
    assert f'Factuur-{date.today().year}-0001.pdf' in kept.headers["Content-Disposition"]
    owner.put(f"/api/customers/{order['customer_id']}", json={**customer(owner), "name": "Piet Pietersen"}, headers=H)
    owner.put(f"/api/orders/{order['id']}", json=order, headers=H)
    assert owner.get(f"/api/orders/{order['id']}/invoice").data == made.data                       # a change does not touch the kept one
    again = post(owner, f"/api/orders/{order['id']}/invoice")
    assert "Piet Pietersen" in pdf_text(again.data) and owner.get(f"/api/orders/{order['id']}/invoice").data == again.data
    assert "Factuur-" in again.headers["Content-Disposition"] and f"{date.today().year}-0001" in pdf_text(again.data)
    assert owner.delete(f"/api/orders/{order['id']}", headers=H).status_code == 200
    with app.extensions["pool"].connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM invoice_pdfs").fetchone()["n"] == 0        # gone with its order


def test_a_word_template_that_cannot_be_turned_into_a_pdf_leaves_no_invoice_number_behind(owner, app, monkeypatch, fake_libreoffice):
    business(owner)
    upload(owner, "sjabloon.docx", owner.get("/api/invoice-template/sample").data)
    order = new_order(owner)

    def broken(content):
        raise invoice_docs.InvoiceError("invoice.err_convert")
    monkeypatch.setattr(invoice_docs, "docx_to_pdf", broken)
    res = post(owner, f"/api/orders/{order['id']}/invoice")
    assert res.status_code == 422 and "PDF" in res.get_json()["error"]
    assert owner.get(f"/api/orders/{order['id']}").get_json()["invoice_number"] is None and owner.get(f"/api/orders/{order['id']}/invoice").status_code == 404
    monkeypatch.setattr(invoice_docs, "docx_to_pdf", fake_libreoffice)                    # the converter works again
    assert f"{date.today().year}-0001" in post(owner, f"/api/orders/{order['id']}/invoice").headers["Content-Disposition"]      # the number was not used up


def test_the_invoice_date_can_be_changed_once_there_is_an_invoice(owner):
    order = new_order(owner)
    owner.put(f"/api/orders/{order['id']}", json={**order, "invoice_date": "2026-01-01"}, headers=H)
    assert owner.get(f"/api/orders/{order['id']}").get_json()["invoice_date"] is None            # no invoice yet: nothing to date
    post(owner, f"/api/orders/{order['id']}/invoice")
    saved = owner.get(f"/api/orders/{order['id']}").get_json()
    changed = owner.put(f"/api/orders/{order['id']}", json={**saved, "invoice_date": "2026-01-01"}, headers=H).get_json()
    assert changed["invoice_date"] == "2026-01-01" and changed["invoice_number"] == saved["invoice_number"]


# --- the invoice: built-in layout -------------------------------------------------------------------------------

def test_the_built_in_invoice_follows_the_example_layout(owner):
    business(owner)
    order = new_order(owner, [line("Rack-houder", 2, "12.10", "21"), line("Verzending", 1, "5.00", "0")])
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    year = date.today().year
    due = (date.today() + timedelta(days=14)).strftime("%d/%m/%Y")
    for expected in ("Flux76 Prints", "Industrieweg 5", "3500 AA Utrecht", "Btw-nummer: NL001234567B01", "KVK-nummer: 12345678", "Tel.: 06 12345678",
                     "E-mail: info@flux76.nl", "Website: flux76.nl", "IBAN: NL91ABNA0417164300", "BIC: ABNANL2A",
                     "Jan Jansen", "Kerkstraat 1", "1234 AB Utrecht",
                     f"Factuurdatum: {date.today().strftime('%d/%m/%Y')}", f"Vervaldatum: {due}", "Klantnummer: K9999",
                     f"Factuur: {year}-0001", "Betreft: Rack-houders voor oktober",
                     "Aantal", "Beschrijving", "Bedrag", "excl. btw", "incl. btw", "Rack-houder", "Verzending", "€ 20,00", "€ 24,20", "€ 5,00", "21% Btw", "0% Btw",
                     "Totaalbedrag excl. btw", "€ 25,00", "Btw hoog (21%)", "€ 4,20", "Totaalbedrag incl. btw", "€ 29,20",
                     f"Gelieve dit bedrag van € 29,20 te betalen voor: {due} onder vermelding van {year}-0001.", "Bedankt voor je bestelling!"):
        assert expected in text, expected


def test_a_subject_that_was_not_filled_in_says_which_order_it_is(owner):
    business(owner)
    order = new_order(owner, subject="")
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    assert f"Betreft: Bestelling {order['number']}" in text


def test_the_invoice_can_be_in_english(owner):
    business(owner, invoice_language="en")
    order = new_order(owner, subject="")
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    for expected in ("Invoice: ", "Subject: Order 1", "Invoice date: ", "Due date: ", "Customer number: K9999", "Description", "Total incl. VAT",
                     "VAT standard rate (21%)", "Please pay this amount of € 12.10 by", "VAT no.: NL001234567B01", "CoC no.: 12345678"):
        assert expected in text, expected
    assert "Factuur" not in text and "Beschrijving" not in text


def test_an_order_without_vat_shows_only_the_total(owner):
    order = new_order(owner, [line("Vrijgesteld", 3, "5.00", "0")])
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    assert "€ 15,00" in text and "Totaalbedrag excl. btw" not in text and "Btw hoog" not in text and "Totaalbedrag" in text


def test_a_long_order_continues_on_a_second_page_with_the_header_repeated(owner):
    order = new_order(owner, [line(f"Model nummer {i}", 1, "1.00", "21") for i in range(80)])
    reader = PdfReader(io.BytesIO(post(owner, f"/api/orders/{order['id']}/invoice").data))
    assert len(reader.pages) >= 2 and "Beschrijving" in reader.pages[1].extract_text() and "Model nummer 79" in reader.pages[-1].extract_text()


def test_markup_in_a_name_is_not_taken_for_markup(owner):
    order = new_order(owner, [line("<b>Vet</b> & <i>schuin</i>")], customer_name="A & B <script>")
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    assert "<b>Vet</b> & <i>schuin</i>" in text and "A & B <script>" in text


# --- the invoice: Word template ---------------------------------------------------------------------------------

def lines_table(docx_bytes):
    """The table that holds the lines (its first cell says Aantal), among the layout tables of the template."""
    return next(t for t in Document(io.BytesIO(docx_bytes)).tables if t.rows[0].cells[0].text.strip() == "Aantal")


def test_the_sample_template_is_a_word_file_in_the_example_layout(owner):
    res = owner.get("/api/invoice-template/sample")
    assert res.status_code == 200 and "wordprocessingml" in res.mimetype
    text = docx_text(res.data)
    for name in ("logo", "betaal_qr", "factuurnummer", "factuurdatum", "vervaldatum", "betreft", "klant.naam", "klant.adres", "klant.postcode_plaats",
                 "klant.nummer", "regel.aantal", "regel.omschrijving", "regel.bedrag_excl", "regel.bedrag_incl", "regel.btw", "totaal_excl",
                 "btw_labels", "btw_bedragen", "totaal", "betaaltekst", "bedrijf.naam", "bedrijf.btw_nummer", "bedrijf.kvk", "bedrijf.telefoon",
                 "bedrijf.email", "bedrijf.website", "bedrijf.iban", "bedrijf.bic", "bedrijf.tekst"):
        assert "{{%s}}" % name in text, name
    assert [c.text.strip() for c in lines_table(res.data).rows[0].cells] == ["Aantal", "Beschrijving", "Bedrag\nexcl. btw", "Bedrag\nincl. btw"]
    assert owner.get("/api/invoice-template").get_json()["placeholders"] == list(invoice_docs.PLACEHOLDERS)


def test_every_placeholder_that_is_offered_is_actually_filled_in(owner):
    business(owner)
    plain = [n for n in invoice_docs.PLACEHOLDERS if not n.startswith("regel.")]
    template = make_docx(paragraphs=["{{%s}}" % n for n in plain], rows=[["{{%s}}" % n for n in invoice_docs.PLACEHOLDERS if n.startswith("regel.")]])
    assert upload(owner, "alles.docx", template).status_code == 201
    order = new_order(owner, [line("Rack", 2, "12.10", "21")], notes="Graag in doos")
    text = docx_text(word(owner, f"/api/orders/{order['id']}/invoice"))
    assert "{{" not in text and "Graag in doos" in text and "NL001234567B01" in text and "Nederland" in text and "jan@example.nl" in text


def test_an_order_is_filled_into_the_sample_template_with_one_row_per_line(owner):
    business(owner)
    sample = owner.get("/api/invoice-template/sample").data
    res = upload(owner, "mijn factuur.docx", sample)
    assert res.status_code == 201 and res.get_json()["template"]["kind"] == "docx" and res.get_json()["template"]["filename"] == "mijn factuur.docx"
    order = new_order(owner, [line("Rack-houder", 2, "12.10", "21"), line("Verzending", 1, "5.00", "0")])
    made = post(owner, f"/api/orders/{order['id']}/invoice")
    assert made.status_code == 200 and made.mimetype == "application/pdf" and made.data.startswith(b"%PDF")      # a PDF, from the Word file
    year = date.today().year
    assert f'Factuur-{year}-0001.pdf' in made.headers["Content-Disposition"]
    docx_bytes = KEPT[-1]
    text = docx_text(docx_bytes)
    assert "{{" not in text
    for expected in ("Flux76 Prints", "Industrieweg 5", "KVK-nummer: 12345678", "IBAN: NL91ABNA0417164300", "BIC: ABNANL2A", "Website: flux76.nl",
                     f"Factuur: {year}-0001", "Betreft: Rack-houders voor oktober", "Klantnummer: K9999", "Jan Jansen", "Kerkstraat 1", "1234 AB Utrecht",
                     "Rack-houder", "Verzending", "€ 20,00", "€ 24,20", "€ 5,00", "21% Btw", "Totaalbedrag incl. btw", "€ 29,20", "€ 25,00",
                     "Btw hoog (21%)", "€ 4,20", "Gelieve dit bedrag van € 29,20"):
        assert expected in text, expected
    table = lines_table(docx_bytes)
    assert [row.cells[0].text for row in table.rows] == ["Aantal", "2", "1"]                       # header + one row per line
    assert [row.cells[1].text for row in table.rows][1:] == ["Rack-houder", "Verzending"]
    assert len(Document(io.BytesIO(docx_bytes)).inline_shapes) == 1                                     # the payment QR; there is no logo yet


def make_docx(paragraphs=(), rows=(), runs=None):
    doc = Document()
    for text in paragraphs:
        doc.add_paragraph(text)
    if runs:
        paragraph = doc.add_paragraph()
        for piece in runs:
            paragraph.add_run(piece)
    if rows:
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        for row, values in zip(table.rows, rows):
            for cell, value in zip(row.cells, values):
                cell.text = value
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_a_placeholder_that_word_split_over_several_runs_is_still_filled_in(owner):
    template = make_docx(runs=["Aan: {{kl", "ant.na", "am}} te ", "{{klant.plaats}}"], rows=[["{{regel.omschrijving}}", "{{regel.totaal}}"]])
    assert upload(owner, "t.docx", template).status_code == 201
    order = new_order(owner)
    text = docx_text(word(owner, f"/api/orders/{order['id']}/invoice"))
    assert "Aan: Jan Jansen te Utrecht" in text


def test_a_placeholder_that_does_not_exist_is_left_visible_so_a_typo_shows(owner):
    template = make_docx(paragraphs=["{{klant.naam}} / {{klant.nmaa}}"], rows=[["{{regel.omschrijving}}"]])
    assert upload(owner, "t.docx", template).status_code == 201
    text = docx_text(word(owner, f"/api/orders/{new_order(owner)['id']}/invoice"))
    assert "Jan Jansen / {{klant.nmaa}}" in text


def test_a_word_template_needs_a_row_for_the_lines(owner):
    res = upload(owner, "t.docx", make_docx(paragraphs=["{{klant.naam}}"]))
    assert res.status_code == 400 and "{{regel.omschrijving}}" in res.get_json()["error"]
    assert owner.get("/api/invoice-template").get_json()["template"] is None


def test_a_header_and_footer_are_filled_in_too(owner):
    doc = Document()
    doc.sections[0].header.paragraphs[0].text = "Kop {{bedrijf.naam}}"
    doc.sections[0].footer.paragraphs[0].text = "Voet {{factuurnummer}}"
    table = doc.add_table(rows=1, cols=1)
    table.rows[0].cells[0].text = "{{regel.omschrijving}}"
    out = io.BytesIO()
    doc.save(out)
    business(owner)
    assert upload(owner, "t.docx", out.getvalue()).status_code == 201
    doc = Document(io.BytesIO(word(owner, f"/api/orders/{new_order(owner)['id']}/invoice")))
    assert doc.sections[0].header.paragraphs[0].text == "Kop Flux76 Prints"
    assert doc.sections[0].footer.paragraphs[0].text == f"Voet {date.today().year}-0001"


# --- the invoice: PDF as letter paper -------------------------------------------------------------------------------

def letter_paper(text="BRIEFPAPIER Flux76", size=(595.27, 841.89)):
    out = io.BytesIO()
    pdf = canvas.Canvas(out, pagesize=size)
    pdf.drawString(60, size[1] - 40, text)
    pdf.save()
    return out.getvalue()


def test_the_invoice_is_drawn_on_the_letter_paper_and_the_paper_stays(owner):
    business(owner)
    res = upload(owner, "briefpapier.pdf", letter_paper(), margin_top_mm="60", margin_bottom_mm="30")
    assert res.status_code == 201 and res.get_json()["template"]["margin_top_mm"] == 60
    order = new_order(owner)
    made = post(owner, f"/api/orders/{order['id']}/invoice")
    assert made.mimetype == "application/pdf"
    reader = PdfReader(io.BytesIO(made.data))
    text = reader.pages[0].extract_text()
    assert "BRIEFPAPIER Flux76" in text and "Jan Jansen" in text and "Btw-nummer" not in text and "€ 12,10" in text
    assert "Industrieweg" not in text                       # the paper carries the company details, so they are not printed twice
    assert float(reader.pages[0].mediabox.width) == pytest.approx(595.27, abs=0.1)


def test_letter_paper_of_another_size_sets_the_page_size(owner):
    assert upload(owner, "a5.pdf", letter_paper(size=(419.5, 595.3))).status_code == 201
    reader = PdfReader(io.BytesIO(post(owner, f"/api/orders/{new_order(owner)['id']}/invoice").data))
    assert float(reader.pages[0].mediabox.width) == pytest.approx(419.5, abs=0.1)


def test_the_margins_of_the_paper_can_be_changed_later_and_must_leave_room(owner):
    upload(owner, "p.pdf", letter_paper())
    res = owner.patch("/api/invoice-template", json={"margin_top_mm": 40, "margin_bottom_mm": 20}, headers=H)
    assert res.get_json()["template"]["margin_top_mm"] == 40
    assert owner.patch("/api/invoice-template", json={"margin_top_mm": 201}, headers=H).status_code == 400
    owner.patch("/api/invoice-template", json={"margin_top_mm": 200, "margin_bottom_mm": 200}, headers=H)
    made = post(owner, f"/api/orders/{new_order(owner)['id']}/invoice")
    assert made.status_code == 422 and "marges" in made.get_json()["error"]


# --- the template: upload rules -----------------------------------------------------------------------------------

def encrypted_pdf():
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt("geheim")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("name, content", [
    ("t.txt", b"hallo"), ("t.docx", b"geen zip"), ("t.pdf", b"geen pdf"), ("t.docx", b""), ("t.pdf", b"%PDF-1.4 kapot"),
    ("t.docx", b"PK\x03\x04kapot"), ("t.pdf", encrypted_pdf()),
])
def test_a_template_that_cannot_be_used_is_refused(owner, name, content):
    assert upload(owner, name, content).status_code == 400
    assert owner.get("/api/invoice-template").get_json()["template"] is None


def test_a_missing_file_is_refused(owner):
    assert owner.post("/api/invoice-template", data={}, headers=H, content_type="multipart/form-data").status_code == 400


def test_a_template_that_unpacks_to_far_too_much_is_refused(owner):
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"0" * (invoice_docs.MAX_UNPACKED_BYTES + 1))
    assert upload(owner, "bom.docx", out.getvalue()).status_code == 400


def test_a_new_template_replaces_the_old_one(owner, app):
    upload(owner, "een.pdf", letter_paper("EEN"))
    two = letter_paper("TWEE")
    upload(owner, "twee.pdf", two)
    assert owner.get("/api/invoice-template").get_json()["template"]["filename"] == "twee.pdf"
    assert owner.get("/api/invoice-template/download").data == two


def test_the_template_and_the_logo_live_in_the_database_not_in_the_uploads_folder(owner, app):
    """So they are still there when the container is rebuilt without its uploads volume."""
    import shutil
    from pathlib import Path
    paper, png = letter_paper("BLIJFT"), picture()
    upload(owner, "p.pdf", paper)
    upload_logo(owner, "logo.png", png)
    folder = Path(app.config["APP_CONFIG"].upload_dir)
    assert not folder.exists() or list(folder.iterdir()) == []
    shutil.rmtree(folder, ignore_errors=True)
    assert owner.get("/api/invoice-template/download").data == paper and owner.get("/api/invoice-logo/file").data == png
    business(owner)
    assert "BLIJFT" in pdf_text(post(owner, f"/api/orders/{new_order(owner)['id']}/invoice").data)
    with app.extensions["pool"].connection() as conn:
        rows = conn.execute("SELECT (SELECT count(*) FROM invoice_template WHERE content IS NOT NULL AND stored_name IS NULL) AS t, "
                            "(SELECT count(*) FROM invoice_logo WHERE content IS NOT NULL AND stored_name IS NULL) AS l").fetchone()
    assert (rows["t"], rows["l"]) == (1, 1)


def test_a_template_and_a_logo_from_an_earlier_release_are_moved_into_the_database(owner, app):
    from pathlib import Path
    paper, png = letter_paper("OUD"), picture()
    upload(owner, "p.pdf", paper)
    upload_logo(owner, "logo.png", png)
    folder = Path(app.config["APP_CONFIG"].upload_dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "invoice-template-old.pdf").write_bytes(paper)
    (folder / "invoice-logo-old.png").write_bytes(png)
    with app.extensions["pool"].connection() as conn:                                   # the way an earlier release left them
        conn.execute("UPDATE invoice_template SET content = NULL, stored_name = 'invoice-template-old.pdf'")
        conn.execute("UPDATE invoice_logo SET content = NULL, stored_name = 'invoice-logo-old.png'")
    assert owner.get("/api/invoice-template/download").data == paper and owner.get("/api/invoice-logo/file").data == png
    assert list(folder.iterdir()) == []                                                  # moved, not copied
    with app.extensions["pool"].connection() as conn:
        assert conn.execute("SELECT content IS NOT NULL AS ok FROM invoice_template").fetchone()["ok"]
        assert conn.execute("SELECT content IS NOT NULL AS ok FROM invoice_logo").fetchone()["ok"]


def test_a_backup_reads_a_template_and_a_logo_from_an_earlier_release_without_moving_them(owner, app):
    """A backup only reads (`Database.read()`, which cannot write): it takes the files as they are and leaves the move to a block that may write."""
    import base64
    from pathlib import Path
    paper, png = letter_paper("OUD"), picture()
    upload(owner, "p.pdf", paper)
    upload_logo(owner, "logo.png", png)
    folder = Path(app.config["APP_CONFIG"].upload_dir)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "invoice-template-old.pdf").write_bytes(paper)
    (folder / "invoice-logo-old.png").write_bytes(png)
    with app.extensions["pool"].connection() as conn:
        conn.execute("UPDATE invoice_template SET content = NULL, stored_name = 'invoice-template-old.pdf'")
        conn.execute("UPDATE invoice_logo SET content = NULL, stored_name = 'invoice-logo-old.png'")
    saved = owner.get("/api/backup")
    assert saved.status_code == 200
    assert base64.b64decode(saved.get_json()["invoice_template"]["content_b64"]) == paper
    assert base64.b64decode(saved.get_json()["invoice_logo"]["content_b64"]) == png
    assert sorted(path.name for path in folder.iterdir()) == ["invoice-logo-old.png", "invoice-template-old.pdf"]
    assert owner.get("/api/invoice-template/download").data == paper and list(folder.iterdir()) != []       # and the next block that may write moves them


def test_the_template_can_be_downloaded_and_removed_to_return_to_the_built_in_layout(owner, app):
    from pathlib import Path
    paper = letter_paper("BLIJFT")
    upload(owner, "p.pdf", paper)
    assert owner.get("/api/invoice-template/download").data == paper
    assert owner.delete("/api/invoice-template", headers=H).status_code == 200
    assert owner.get("/api/invoice-template").get_json()["template"] is None
    assert owner.get("/api/invoice-template/download").status_code == 404
    business(owner)
    assert "Industrieweg 5" in pdf_text(post(owner, f"/api/orders/{new_order(owner)['id']}/invoice").data)


def test_a_template_file_that_went_missing_is_said_so(owner, app):
    upload(owner, "p.pdf", letter_paper())
    with app.extensions["pool"].connection() as conn:                                   # an earlier release's row whose file is gone
        conn.execute("UPDATE invoice_template SET content = NULL, stored_name = 'invoice-template-weg.pdf'")
    made = post(owner, f"/api/orders/{new_order(owner)['id']}/invoice")
    assert made.status_code == 422 and "opnieuw" in made.get_json()["error"]


# --- money in words -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value, lang, shown", [("1234.5", "nl", "€ 1.234,50"), ("1234.5", "en", "€ 1,234.50"), ("0", "nl", "€ 0,00"),
                                                  ("0.005", "nl", "€ 0,01"), ("1000000", "nl", "€ 1.000.000,00")])
def test_amounts_are_written_the_way_the_language_does(value, lang, shown):
    assert invoice_docs.money(value, lang) == shown


# --- the lines add up exactly ---------------------------------------------------------------------------------------

def test_the_net_and_vat_of_the_lines_add_up_to_the_totals_to_the_cent():
    import random
    from app.orders import compute_totals
    rng = random.Random(7)
    for _ in range(300):
        lines = [{"quantity": rng.randint(1, 5), "unit_price": Decimal(rng.randint(1, 9999)) / 100, "vat_pct": rng.choice(["0", "9", "21", "21", "12.5"])}
                 for _ in range(rng.randint(1, 7))]
        totals = compute_totals(lines)
        nets, vats, gross = (list(map(Decimal, totals[k])) for k in ("line_net", "line_vat", "line_totals"))
        assert sum(nets) == Decimal(totals["total_excl"]) and sum(vats) == Decimal(totals["total_vat"]) and sum(gross) == Decimal(totals["total"]), lines
        assert all(n + v == g and 0 <= n <= g for n, v, g in zip(nets, vats, gross)), lines


def test_three_lines_of_99_cents_share_the_cents_of_the_group(owner):
    order = new_order(owner, [line("A", 1, "0.99", "21"), line("B", 1, "0.99", "21"), line("C", 1, "0.99", "21")])
    totals = order["totals"]
    assert sorted(totals["line_net"]) == ["0.81", "0.82", "0.82"] and totals["total_excl"] == "2.45"      # not 3 x 0.82
    assert sum(map(Decimal, totals["line_vat"])) == Decimal("0.52")


# --- the new order and company fields ------------------------------------------------------------------------------------

def test_an_order_keeps_its_customer_number_and_subject(owner):
    order = new_order(owner)
    assert (order["customer_number"], order["subject"]) == ("K9999", "Rack-houders voor oktober")
    bare = owner.post("/api/orders", json={"customer_id": customer(owner)["id"]}, headers=H).get_json()
    assert (bare["customer_number"], bare["subject"]) == ("K9999", "")
    assert owner.post("/api/orders", json={"customer_id": customer(owner)["id"], "subject": "x" * 201}, headers=H).status_code == 400


def test_the_company_details_have_a_website_a_bic_and_a_qr_switch(owner):
    saved = business(owner)
    assert saved["website"] == "flux76.nl" and saved["bic"] == "ABNANL2A" and saved["invoice_qr"] is True
    assert business(owner, invoice_qr=False)["invoice_qr"] is False
    for bad in ("yes", 1, None):
        assert owner.put("/api/preferences", json={"business": {"name": "x", "invoice_qr": bad}}, headers=H).status_code == 400, bad
    assert owner.put("/api/preferences", json={"business": {"name": "x"}}, headers=H).get_json()["business"]["invoice_qr"] is True      # default: on


# --- the payment QR code ----------------------------------------------------------------------------------------------

def test_the_payment_qr_is_a_sepa_code_with_the_amount_and_the_invoice_number():
    order = {"invoice_number": "2026-0001"}
    payload = invoice_docs.epc_payload({"name": "Flux76 Prints", "iban": "nl91 abna 0417 1643 00", "bic": "abnanl2a"}, order, Decimal("29.2"))
    assert payload.split("\n") == ["BCD", "002", "1", "SCT", "ABNANL2A", "Flux76 Prints", "NL91ABNA0417164300", "EUR29.20", "", "", "2026-0001", ""]
    assert invoice_docs.qr_png(payload).startswith(b"\x89PNG")


@pytest.mark.parametrize("business_, amount", [
    ({"name": "Flux", "iban": ""}, "10"), ({"name": "Flux", "iban": "geen iban"}, "10"), ({"name": "", "iban": "NL91ABNA0417164300"}, "10"),
    ({"name": "Flux", "iban": "NL91ABNA0417164300", "invoice_qr": False}, "10"), ({"name": "Flux", "iban": "NL91ABNA0417164300"}, "0"),
])
def test_there_is_no_qr_without_what_a_payment_needs(business_, amount):
    assert invoice_docs.epc_payload(business_, {"invoice_number": "2026-0001"}, Decimal(amount)) is None


def pdf_images(content: bytes) -> int:
    return len(PdfReader(io.BytesIO(content)).pages[0].images)


def test_the_qr_is_on_the_invoice_only_when_it_can_and_should_be(owner):
    business(owner)
    order = new_order(owner)
    assert pdf_images(post(owner, f"/api/orders/{order['id']}/invoice").data) == 1                       # the QR
    business(owner, invoice_qr=False)
    assert pdf_images(post(owner, f"/api/orders/{order['id']}/invoice").data) == 0
    business(owner, iban="")
    assert pdf_images(post(owner, f"/api/orders/{order['id']}/invoice").data) == 0


# --- the logo -----------------------------------------------------------------------------------------------------------

def picture(size=(600, 200), fmt="PNG", colour=(200, 30, 30)):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, fmt)
    return out.getvalue()


def upload_logo(owner, name, content):
    return owner.post("/api/invoice-logo", data={"file": (io.BytesIO(content), name)}, headers=H, content_type="multipart/form-data")


def test_a_logo_can_be_uploaded_looked_at_replaced_and_removed(owner, app):
    assert owner.get("/api/invoice-logo").get_json() == {"logo": None} and owner.get("/api/invoice-logo/file").status_code == 404
    png = picture()
    res = upload_logo(owner, "mijn logo.png", png)
    assert res.status_code == 201 and res.get_json()["logo"] | {"uploaded_at": 0} == {
        "filename": "mijn logo.png", "kind": "png", "size_bytes": len(png), "width_px": 600, "height_px": 200, "uploaded_at": 0}
    shown = owner.get("/api/invoice-logo/file")
    assert shown.data == png and shown.mimetype == "image/png"
    jpeg = picture((300, 100), "JPEG")
    assert upload_logo(owner, "logo.jpg", jpeg).get_json()["logo"]["kind"] == "jpeg"
    assert owner.get("/api/invoice-logo/file").mimetype == "image/jpeg"
    assert owner.get("/api/invoice-logo/file").data == jpeg                                              # the new one replaced the old one
    assert owner.delete("/api/invoice-logo", headers=H).status_code == 200
    assert owner.get("/api/invoice-logo").get_json() == {"logo": None} and owner.get("/api/invoice-logo/file").status_code == 404


@pytest.mark.parametrize("name, content", [
    ("logo.png", b"dit is geen plaatje"), ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><rect width='9' height='9'/></svg>"),
    ("logo.png", picture(fmt="GIF")), ("logo.png", picture(fmt="BMP")), ("logo.png", picture()[:60]), ("logo.png", b""),
    ("logo.png", b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024 + 1)),
])
def test_a_file_that_is_not_a_png_or_jpeg_logo_is_refused(owner, name, content):
    res = upload_logo(owner, name, content)
    assert res.status_code == 400 and owner.get("/api/invoice-logo").get_json() == {"logo": None}


def test_an_image_with_far_too_many_pixels_is_refused(owner):
    assert upload_logo(owner, "groot.png", picture((6000, 5000))).status_code == 400


def test_the_logo_needs_a_session(client):
    for method, path in (("get", "/api/invoice-logo"), ("post", "/api/invoice-logo"), ("delete", "/api/invoice-logo"), ("get", "/api/invoice-logo/file")):
        assert getattr(client, method)(path, headers=H).status_code == 401, path


def test_the_logo_is_drawn_on_the_built_in_invoice_but_not_on_letter_paper(owner):
    business(owner)
    upload_logo(owner, "logo.png", picture())
    order = new_order(owner)
    assert pdf_images(post(owner, f"/api/orders/{order['id']}/invoice").data) == 2                      # the logo and the QR
    upload(owner, "paper.pdf", letter_paper())                                                          # the paper has its own header
    assert pdf_images(post(owner, f"/api/orders/{order['id']}/invoice").data) == 1


def test_a_logo_that_went_missing_does_not_stop_the_invoice(owner, app):
    from pathlib import Path
    upload_logo(owner, "logo.png", picture())
    for path in Path(app.config["APP_CONFIG"].upload_dir).glob("invoice-logo-*"):
        path.unlink()
    assert post(owner, f"/api/orders/{new_order(owner)['id']}/invoice").status_code == 200


def test_the_logo_and_the_qr_become_pictures_in_a_word_template(owner):
    business(owner)
    upload(owner, "sjabloon.docx", owner.get("/api/invoice-template/sample").data)
    order = new_order(owner)
    assert len(Document(io.BytesIO(word(owner, f"/api/orders/{order['id']}/invoice"))).inline_shapes) == 1
    upload_logo(owner, "logo.png", picture((900, 300)))
    made = Document(io.BytesIO(word(owner, f"/api/orders/{order['id']}/invoice")))
    shapes = made.inline_shapes
    assert len(shapes) == 2
    widths = sorted(round(s.width.cm, 1) for s in shapes)
    assert widths == [2.4, 5.0] and round(max(shapes, key=lambda s: s.width).height.cm, 1) == 1.7      # the QR is square, the logo keeps its shape


def test_a_picture_placeholder_without_a_picture_just_disappears(owner):
    business(owner, iban="")
    upload(owner, "sjabloon.docx", owner.get("/api/invoice-template/sample").data)
    made = word(owner, f"/api/orders/{new_order(owner)['id']}/invoice")
    assert "{{" not in docx_text(made) and len(Document(io.BytesIO(made)).inline_shapes) == 0


# --- Word to PDF (the real function, with a stand-in for LibreOffice) -------------------------------------------------

def fake_soffice(tmp_path, body):
    script = tmp_path / "soffice"
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(0o755)
    return str(script)


def test_the_word_file_is_converted_by_the_program_named_in_soffice_bin(tmp_path, monkeypatch):
    monkeypatch.undo()                                                           # the real docx_to_pdf, not the stand-in
    program = fake_soffice(tmp_path, 'for last; do :; done\ncp "$last" /dev/null\nprintf "%%PDF-1.4 fake" > "$(dirname "$last")/factuur.pdf"\n')
    monkeypatch.setenv("SOFFICE_BIN", program)
    assert invoice_docs.docx_to_pdf(b"PK word").startswith(b"%PDF-1.4")


@pytest.mark.parametrize("body", ["exit 1\n", "true\n", 'printf "geen pdf" > "$(dirname "$(eval echo \\${$#})")/factuur.pdf"\n'])
def test_a_converter_that_fails_or_makes_no_pdf_is_an_error(tmp_path, monkeypatch, body):
    monkeypatch.undo()
    monkeypatch.setenv("SOFFICE_BIN", fake_soffice(tmp_path, body))
    with pytest.raises(invoice_docs.InvoiceError) as caught:
        invoice_docs.docx_to_pdf(b"PK word")
    assert caught.value.key == "invoice.err_convert"


def test_without_a_converter_the_error_says_so(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("SOFFICE_BIN", "bestaat-niet-xyz")
    with pytest.raises(invoice_docs.InvoiceError) as caught:
        invoice_docs.docx_to_pdf(b"PK word")
    assert caught.value.key == "invoice.err_no_converter"


# --- the payment QR: switch, own link ---------------------------------------------------------------------------------

LINK = "https://betaal.example.nl/pay?amount={bedrag}&cents={bedrag_cent}&ref={factuurnummer}&klant={klantnummer}&omschrijving={betreft}&iban={iban}&order={bestelnummer}"
ORDER = {"invoice_number": "FLX 2026/0001", "customer_number": "K 9&9", "subject": "Rack-houders & meer", "number": 7}


def test_the_own_payment_link_is_filled_in_with_every_value_made_safe_for_an_address():
    link = invoice_docs.payment_link({"invoice_qr_link": LINK, "iban": "nl91 abna 0417 1643 00"}, ORDER, Decimal("29.2"))
    assert link == ("https://betaal.example.nl/pay?amount=29.20&cents=2920&ref=FLX%202026%2F0001&klant=K%209%269&"
                    "omschrijving=Rack-houders%20%26%20meer&iban=NL91ABNA0417164300&order=7")


def test_the_payment_qr_is_the_own_link_when_there_is_one_else_the_sepa_code_else_nothing():
    sepa = {"name": "Flux76", "iban": "NL91ABNA0417164300"}
    total = Decimal("12.10")
    assert invoice_docs.qr_payload(sepa, ORDER, total).startswith("BCD\n002")
    assert invoice_docs.qr_payload({**sepa, "invoice_qr_link": "https://pay.example.nl/{factuurnummer}"}, ORDER, total) == "https://pay.example.nl/FLX%202026%2F0001"
    assert invoice_docs.qr_payload({"invoice_qr_link": "https://pay.example.nl/x"}, ORDER, total) == "https://pay.example.nl/x"      # a link needs no IBAN
    assert invoice_docs.qr_payload({**sepa, "invoice_qr_link": "https://pay.example.nl/x", "invoice_qr": False}, ORDER, total) is None   # off is off
    assert invoice_docs.qr_payload({}, ORDER, total) is None
    assert invoice_docs.qr_payload({"invoice_qr_link": "https://pay.example.nl/x"}, {**ORDER, "invoice_number": None}, total) is None   # no invoice yet


@pytest.mark.parametrize("link", ["http://onveilig.example.nl/{bedrag}", "ftp://x.nl", "betaal.example.nl/{bedrag}", "https://x.nl/{onbekend}",
                                  "https://x.nl/ {bedrag}", "https://x.nl/" + "a" * 500, "javascript:alert(1)", "https://x.nl/{bedrag"])
def test_a_payment_link_that_cannot_be_used_is_refused(owner, link):
    res = owner.put("/api/preferences", json={"business": {"name": "x", "invoice_qr_link": link}}, headers=H)
    assert res.status_code == 400 and "Betaallink" in res.get_json()["error"]


def test_the_payment_link_is_saved_and_may_be_emptied(owner):
    assert business(owner, invoice_qr_link=LINK)["invoice_qr_link"] == LINK
    assert business(owner)["invoice_qr_link"] == ""
    assert business(owner, invoice_qr_link="  https://pay.example.nl/{factuurnummer}  ")["invoice_qr_link"] == "https://pay.example.nl/{factuurnummer}"


def test_the_qr_on_the_invoice_follows_the_switch_and_the_link(owner):
    def pictures(**extra):
        business(owner, **extra)
        return pdf_images(post(owner, f"/api/orders/{new_order(owner)['id']}/invoice").data)
    assert pictures() == 1                                                          # SEPA code
    assert pictures(invoice_qr_link="https://pay.example.nl/{factuurnummer}") == 1  # own link
    assert pictures(iban="", invoice_qr_link="https://pay.example.nl/{factuurnummer}") == 1     # a link needs no IBAN
    assert pictures(iban="") == 0
    assert pictures(invoice_qr=False, invoice_qr_link="https://pay.example.nl/{factuurnummer}") == 0   # switched off: no QR, whatever else is set
    assert pictures(invoice_qr=False) == 0


def test_a_word_template_without_a_qr_loses_the_placeholder_and_keeps_the_rest(owner):
    business(owner, invoice_qr=False)
    upload(owner, "sjabloon.docx", owner.get("/api/invoice-template/sample").data)
    made = word(owner, f"/api/orders/{new_order(owner)['id']}/invoice")
    assert "{{" not in docx_text(made) and len(Document(io.BytesIO(made)).inline_shapes) == 0


# --- margin per line and rounding per order --------------------------------------------------------------------------

def calculated(description="Vaas", cost_price="10.00", margin_pct="50", quantity=1, vat_pct="21", **extra):
    return {"description": description, "quantity": quantity, "cost_price": cost_price, "margin_pct": margin_pct, "vat_pct": vat_pct, **extra}


def test_a_line_with_a_cost_price_gets_its_price_from_its_own_margin(owner):
    order = new_order(owner, [calculated(margin_pct="50"), calculated("Dop", margin_pct="100")])
    # 10,00 + 50% = 15,00 excl. -> 18,15 incl. 21%; 10,00 + 100% = 20,00 -> 24,20
    assert [l["unit_price"] for l in order["lines"]] == ["18.15", "24.20"]
    assert [l["margin_pct"] for l in order["lines"]] == ["50.00", "100.00"]
    assert order["totals"]["total"] == "42.35"


def test_the_rounding_is_the_orders_and_the_margin_becomes_a_minimum(owner):
    order = new_order(owner, [calculated(margin_pct="50")], price_rounding="1.00")
    line_ = order["lines"][0]
    assert order["price_rounding"] == "1.00"
    assert line_["unit_price"] == "19.00"                       # 18,15 rounded up to a whole euro
    assert Decimal(line_["margin_pct_effective"]) > Decimal(line_["margin_pct"])
    ending = new_order(owner, [calculated(margin_pct="50")], price_rounding="x.95")
    assert ending["lines"][0]["unit_price"] == "18.95"


def test_changing_the_rounding_or_the_margin_reprices_the_line_but_not_a_free_one(owner):
    order = new_order(owner, [calculated(margin_pct="50"), line("Eigen regel", unit_price="7.77")])
    body = {"customer_id": order["customer_id"], "price_rounding": "5.00",
            "lines": [calculated(margin_pct="50"), line("Eigen regel", unit_price="7.77")]}
    saved = owner.put(f"/api/orders/{order['id']}", json=body, headers=H).get_json()
    assert [l["unit_price"] for l in saved["lines"]] == ["20.00", "7.77"]
    body["lines"][0]["margin_pct"] = "0"
    saved = owner.put(f"/api/orders/{order['id']}", json=body, headers=H).get_json()
    assert saved["lines"][0]["unit_price"] == "15.00"           # 10,00 + 21% = 12,10, up to 5 euros
    assert saved["lines"][1]["unit_price"] == "7.77" and saved["lines"][1]["cost_price"] is None
    assert owner.get(f"/api/orders/{order['id']}").get_json()["price_rounding"] == "5.00"


def test_the_totals_endpoint_returns_the_prices_the_server_will_store(owner):
    res = owner.post("/api/orders/totals", json={"price_rounding": "1.00", "lines": [calculated(quantity=2), line("Eigen", unit_price="1.00")]}, headers=H)
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert [l["unit_price"] for l in body["priced_lines"]] == ["19.00", "1.00"]
    assert body["priced_lines"][1]["margin_pct_effective"] is None
    assert body["total"] == "39.00"


def test_a_bad_rounding_or_margin_is_refused(owner):
    customer_id = customer(owner)["id"]
    for extra in ({"price_rounding": "7.77"}, {"lines": [calculated(margin_pct="-101")]}, {"lines": [calculated(margin_pct="abc")]},
                  {"lines": [calculated(cost_price="-5")]}):
        res = owner.post("/api/orders", json={"customer_id": customer_id, "lines": [line()], **extra}, headers=H)
        assert res.status_code == 400, extra


def test_an_order_without_rounding_keeps_its_old_behaviour(owner):
    order = new_order(owner)
    assert order["price_rounding"] == "none"
    assert order["lines"][0]["cost_price"] is None and order["lines"][0]["margin_pct_effective"] is None


# --- optional lines (accessories) ---------------------------------------------------------------------------------

def test_an_order_line_is_optional_only_when_it_says_so(owner):
    order = new_order(owner, [line("Vaas"), line("USB-C kabel", 1, "1.21", "21", optional=True)])
    assert [l["optional"] for l in order["lines"]] == [False, True]
    again = owner.get(f"/api/orders/{order['id']}").get_json()
    assert [l["optional"] for l in again["lines"]] == [False, True]
    res = owner.post("/api/orders", json={"customer_id": order["customer_id"], "lines": [line(optional="ja")]}, headers=H)
    assert res.status_code == 400
    assert "Optional" in res.get_json()["error"] or "Optioneel" in res.get_json()["error"]


def test_a_calculated_line_can_be_optional_and_keeps_its_price(owner):
    order = new_order(owner, [{"description": "Lader", "quantity": 1, "cost_price": "4.00", "margin_pct": "0", "vat_pct": "21", "optional": True}])
    assert order["lines"][0]["optional"] is True and order["lines"][0]["unit_price"] == "4.84"
    assert order["totals"]["total"] == "4.84"                     # an optional line is billed like any other


def test_the_invoice_lists_optional_lines_apart_after_the_others(owner):
    business(owner)
    order = new_order(owner, [line("USB-C kabel", 1, "1.21", "21", optional=True), line("Rack-houder", 2, "12.10", "21"),
                              line("Lader", 1, "6.05", "21", optional=True)])
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    assert text.count("Accessoires (optioneel)") == 1
    assert text.index("Rack-houder") < text.index("Accessoires (optioneel)") < text.index("USB-C kabel") < text.index("Lader")
    assert "€ 31,46" in text                                       # 2 × 12,10 + 1,21 + 6,05: the optional lines count towards the total


def test_an_invoice_without_optional_lines_has_no_heading_for_them(owner):
    business(owner)
    order = new_order(owner, [line("Rack-houder", 2, "12.10", "21")])
    assert "optioneel" not in pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)


def test_the_optional_heading_follows_the_invoice_language(owner):
    business(owner, invoice_language="en")
    order = new_order(owner, [line("Vase"), line("Cable", 1, "1.21", "21", optional=True)])
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    assert "Accessories (optional)" in text and "optioneel" not in text


def test_in_a_word_template_an_optional_line_says_so_and_has_its_own_placeholder(owner):
    business(owner)
    sample = owner.get("/api/invoice-template/sample").data
    assert upload(owner, "sjabloon.docx", sample).status_code == 201
    order = new_order(owner, [line("Rack-houder"), line("USB-C kabel", 1, "1.21", "21", optional=True)])
    text = docx_text(word(owner, f"/api/orders/{order['id']}/invoice"))
    assert "USB-C kabel (optioneel)" in text and "Rack-houder (optioneel)" not in text
    template = make_docx(paragraphs=[], rows=[["{{regel.omschrijving}}", "[{{regel.optioneel}}]"]])
    assert upload(owner, "eigen.docx", template).status_code == 201
    cells = docx_text(word(owner, f"/api/orders/{order['id']}/invoice"))
    assert "[]" in cells and "[optioneel]" in cells


# --- packaging material: in the total, never on the invoice ---------------------------------------------------------

def packaged(owner, **extra):
    """An order with a box (first, so that the amounts have to stay with their own lines), a vase, some tape and an accessory."""
    business(owner)
    return new_order(owner, [line("Verzenddoos M", 1, "1.21", "21", packaging=True), line("Vaas", 2, "12.10", "21"),
                             line("Tape", 3, "0.50", "21", packaging=True), line("USB-kabel", 1, "4.00", "21", optional=True)], **extra)


def test_packaging_is_in_the_total_but_never_on_the_invoice_it_is_in_the_price_of_the_product(owner):
    order = packaged(owner)
    assert [l["packaging"] for l in order["lines"]] == [True, False, True, False]
    totals = order["totals"]
    assert totals["total"] == "30.91"                                                       # 1.21 + 24.20 + 1.50 + 4.00: the packaging is charged
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    assert "Vaas" in text and "USB-kabel" in text
    assert "Verzenddoos" not in text and "Tape" not in text
    assert "€ 26,91" in text and "€ 4,00" in text                                           # the vase carries the box and the tape (24.20 + 1.21 + 1.50); the cable (optional) does not
    assert "€ 24,20" not in text and "€ 1,21" not in text and "€ 1,50" not in text
    for amount in (totals["total"], totals["total_excl"], totals["total_vat"]):             # the totals and the VAT have the packaging in them
        assert "€ " + amount.replace(".", ",") in text, amount


def test_the_lines_of_a_word_template_are_the_ones_on_the_invoice_and_are_numbered_without_gaps(owner):
    assert upload(owner, "t.docx", make_docx(rows=[["{{regel.nr}}", "{{regel.omschrijving}}", "{{regel.totaal}}"]])).status_code == 201
    order = packaged(owner)
    table = Document(io.BytesIO(word(owner, f"/api/orders/{order['id']}/invoice"))).tables[0]
    assert [[cell.text for cell in row.cells] for row in table.rows] == [["1", "Vaas", "€ 26,91"], ["2", "USB-kabel (optioneel)", "€ 4,00"]]       # the lines add up to the total: the packaging is in the vase's price


def test_an_order_of_nothing_but_packaging_has_nothing_to_invoice(owner):
    order = new_order(owner, [line("Doos", 1, "1.00", packaging=True)])
    res = post(owner, f"/api/orders/{order['id']}/invoice")
    assert res.status_code == 409 and res.get_json()["error"] == "Deze bestelling heeft nog geen regels. Voeg eerst een model toe."
    assert owner.get(f"/api/orders/{order['id']}").get_json()["invoice_number"] is None          # and no number was used up


def test_a_line_is_not_packaging_unless_it_says_so_and_it_says_so_with_a_boolean(owner):
    order = new_order(owner, [line("Vaas")])
    assert order["lines"][0]["packaging"] is False                                           # also what every line from before it existed is
    assert "Vaas" in pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    for bad in ("ja", 1, None, "true"):
        res = owner.post("/api/orders", json={"customer_id": customer(owner)["id"], "lines": [line(packaging=bad)]}, headers=H)
        assert res.status_code == 400, bad


def test_a_copy_of_an_order_keeps_what_is_packaging(owner):
    order = packaged(owner)
    copy = owner.post(f"/api/orders/{order['id']}/duplicate", headers=H).get_json()
    assert [l["packaging"] for l in copy["lines"]] == [True, False, True, False] and copy["totals"] == order["totals"]
    assert "Verzenddoos" not in pdf_text(post(owner, f"/api/orders/{copy['id']}/invoice").data)


def test_what_is_packaging_comes_back_with_a_backup_and_an_old_backup_has_none(owner):
    order = packaged(owner)
    doc = owner.get("/api/backup", headers=H).get_json()
    assert [l["packaging"] for l in doc["orders"][0]["lines"]] == [True, False, True, False]
    owner.delete(f"/api/orders/{order['id']}", headers=H)
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    restored = owner.get(f"/api/orders/{order['id']}").get_json()
    assert [l["packaging"] for l in restored["lines"]] == [True, False, True, False] and restored["totals"] == order["totals"]
    for item in doc["orders"][0]["lines"]:                                                   # a backup from before the marking: every line is an ordinary one
        item.pop("packaging")
    doc["format_version"] = 5
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert [l["packaging"] for l in owner.get(f"/api/orders/{order['id']}").get_json()["lines"]] == [False] * 4


def test_a_backup_with_packaging_lines_is_not_taken_by_a_release_that_does_not_know_them(owner):
    assert owner.get("/api/backup", headers=H).get_json()["format_version"] >= 6              # an older release refuses a newer file, and so lists no packaging on an invoice



# --- a model's line starts from the model's selling price; an extra margin goes on top ----------------------------------------------------

def priced_model(owner, *, margin="40", rounding="x.95", cable=False, name="Vaas"):
    """A calculation with a margin, VAT and a rounding of its own, and optionally a cable that becomes a line of its own on an order."""
    payload = sheet_payload()
    payload.update(name=name, margin_pct=margin, vat_pct="21", price_rounding=rounding)
    if cable:
        payload["data"]["parts"] = [{"label": "USB-C kabel", "quantity": 2, "unit": "stuks", "unit_price": "1.50", "group": "oplader"}]
    return make(owner, "/api/projects", payload)


def cable_line(project):
    """The accessory line the order editor makes of that cable: at cost price, without a margin, optional."""
    return {"project_id": project["id"], "description": "USB-C kabel", "quantity": 2, "vat_pct": "21", "optional": True, "cost_price": "1.50", "margin_pct": 0}


def basis(owner, project, accessories=()):
    res = owner.post("/api/orders/model-basis", json={"project_id": project["id"], "accessories": list(accessories)}, headers=H)
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def model_line(project, base, *, extra="0", rounding="x.95", quantity=1, cost="2.74", **more):
    return {"project_id": project["id"], "description": project["name"], "quantity": quantity, "vat_pct": "21", "cost_price": cost, "margin_pct": extra,
            "base_price": base, "price_rounding": rounding, **more}


def test_the_basis_of_a_model_is_its_selling_price_with_the_rounding_the_model_has(owner):
    project = priced_model(owner)
    selling = project["totals"]["sell_price_incl_vat"]
    assert selling.endswith(".95") and Decimal(selling) > Decimal(project["totals"]["cost_price"])           # rounded up at the model
    assert basis(owner, project) == {"base_price": selling, "price_rounding": "x.95", "model_margin_pct": "40.00"}


def test_the_accessories_are_taken_off_the_price_so_that_the_lines_add_up_to_the_models_price(owner):
    project = priced_model(owner, cable=True)
    selling = Decimal(project["totals"]["sell_price_incl_vat"])
    answer = basis(owner, project, [cable_line(project)])
    assert Decimal(answer["base_price"]) == selling - 2 * Decimal("1.82")                                    # 1.50 + 21% VAT = 1.815, priced as the order prices it: 1.82 each
    order = new_order(owner, [model_line(project, answer["base_price"], cost="2.74"), cable_line(project)])
    assert Decimal(order["totals"]["total"]) == selling                                                       # the model and its cable together are the model's price


def test_a_model_line_costs_the_selling_price_of_the_model_unless_an_extra_margin_is_added(owner):
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    order = new_order(owner, [model_line(project, base, quantity=3)], price_rounding="1.00")           # the rounding of the order is no part of it
    row = order["lines"][0]
    assert Decimal(row["unit_price"]) == Decimal(base) and Decimal(order["totals"]["total"]) == 3 * Decimal(base)
    assert row["base_price"] == base and row["price_rounding"] == "x.95" and row["margin_pct"] == "0.00" and row["margin_pct_effective"] is None
    assert row["cost_price"] == "2.74"                                                                        # the cost stays the cost


def test_an_extra_margin_is_a_percentage_of_the_models_price_rounded_up_the_way_the_model_rounds(owner):
    project = priced_model(owner)
    base = Decimal(basis(owner, project)["base_price"])
    for extra, rounding in (("10", "x.95"), ("10", "none"), ("10", "0.50"), ("33.33", "x.99")):
        order = new_order(owner, [model_line(project, str(base), extra=extra, rounding=rounding)])
        price = Decimal(order["lines"][0]["unit_price"])
        raw = base * (1 + Decimal(extra) / 100)
        cents = raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)                                      # cents are rounded half up, as everywhere
        assert price >= cents, (extra, rounding)                                                            # never below the price plus the margin
        assert price - raw < 5, (extra, rounding)
        if rounding == "none":
            assert price == cents
        if rounding == "x.95":
            assert str(price).endswith(".95"), price
        if rounding == "x.99":
            assert str(price).endswith(".99"), price
        if rounding == "0.50":
            assert price % Decimal("0.50") == 0, price


def test_a_line_from_before_the_models_price_was_kept_is_priced_as_it_always_was(owner):
    project = priced_model(owner)
    old = {"project_id": project["id"], "description": "Vaas", "quantity": 1, "vat_pct": "21", "cost_price": "10.00", "margin_pct": "40"}
    plain = new_order(owner, [old], price_rounding="none")["lines"][0]
    rounded = new_order(owner, [old], price_rounding="x.95")["lines"][0]
    assert plain["unit_price"] == "16.94" and rounded["unit_price"] == "16.95"                              # cost + 40% + VAT, then the order's rounding
    assert plain["base_price"] is None and plain["price_rounding"] is None and plain["margin_pct_effective"] is not None


def test_a_models_price_needs_the_cost_it_was_made_from_and_both_must_be_numbers(owner):
    project = priced_model(owner)
    body = lambda line: {"customer_id": customer(owner)["id"], "lines": [line]}
    no_cost = {"project_id": project["id"], "description": "Vaas", "quantity": 1, "vat_pct": "21", "unit_price": "10", "base_price": "9.95", "price_rounding": "none"}
    assert owner.post("/api/orders", json=body(no_cost), headers=H).status_code == 400
    for bad in ({"base_price": "veel"}, {"base_price": -1}, {"price_rounding": "0.07"}):
        assert owner.post("/api/orders", json=body(model_line(project, "9.95", **bad)), headers=H).status_code == 400, bad
    assert owner.post("/api/orders/model-basis", json={"project_id": "x", "accessories": []}, headers=H).status_code == 400
    assert owner.post("/api/orders/model-basis", json={"project_id": "00000000-0000-4000-8000-000000000000", "accessories": []}, headers=H).status_code == 404
    assert owner.post("/api/orders/model-basis", json={"project_id": project["id"], "accessories": "x"}, headers=H).status_code == 400


def test_the_totals_of_the_editor_say_the_price_the_order_will_have(owner):
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    res = owner.post("/api/orders/totals", json={"lines": [model_line(project, base, extra="10", rounding="x.95", quantity=2)]}, headers=H).get_json()
    saved = new_order(owner, [model_line(project, base, extra="10", rounding="x.95", quantity=2)])
    assert res["priced_lines"][0]["unit_price"] == saved["lines"][0]["unit_price"] and res["total"] == saved["totals"]["total"]
    assert res["priced_lines"][0]["margin_pct_effective"] is None


def test_a_copy_and_a_backup_keep_the_models_price_and_an_old_backup_has_none(owner):
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    order = new_order(owner, [model_line(project, base, extra="10", rounding="0.50")])
    copy = owner.post(f"/api/orders/{order['id']}/duplicate", headers=H).get_json()
    assert [(l["base_price"], l["price_rounding"], l["margin_pct"], l["unit_price"]) for l in copy["lines"]] == \
           [(l["base_price"], l["price_rounding"], l["margin_pct"], l["unit_price"]) for l in order["lines"]]
    doc = owner.get("/api/backup", headers=H).get_json()
    assert doc["format_version"] >= 8                                                                         # an older release would price the line from the cost and lose the model's price
    assert {(l["base_price"], l["price_rounding"]) for o in doc["orders"] for l in o["lines"]} == {(base, "0.50")}
    owner.delete(f"/api/orders/{order['id']}", headers=H)
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    restored = owner.get(f"/api/orders/{order['id']}").get_json()
    assert [(l["base_price"], l["price_rounding"], l["unit_price"]) for l in restored["lines"]] == [(base, "0.50", order["lines"][0]["unit_price"])]
    for o in doc["orders"]:                                                                                    # a backup from before: lines are priced from their cost, as they were
        for l in o["lines"]:
            l.pop("base_price"), l.pop("price_rounding")
    doc["format_version"] = 7
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert owner.get(f"/api/orders/{order['id']}").get_json()["lines"][0]["base_price"] is None


def test_the_sales_overview_still_takes_the_cost_of_a_line_that_starts_from_the_models_price(owner):
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    new_order(owner, [model_line(project, base, quantity=2, cost="2.74")], status="verstuurd", order_date=date.today().isoformat())
    totals = owner.get("/api/reports/sales").get_json()["totals"]
    assert totals["cost"] == "5.48" and totals["unknown_cost_lines"] == 0 and Decimal(totals["revenue"]) > Decimal("5.48")


def test_the_invoice_names_the_price_of_a_model_line_like_any_other(owner):
    business(owner)
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    order = new_order(owner, [model_line(project, base, quantity=2)])
    text = pdf_text(post(owner, f"/api/orders/{order['id']}/invoice").data)
    assert "Vaas" in text and "€ " + order["totals"]["total"].replace(".", ",") in text


# --- a negative margin is a discount ---------------------------------------------------------------------------------------------------

def test_a_model_line_can_get_a_discount_as_a_negative_extra_margin_and_the_cost_stays(owner):
    project = priced_model(owner)
    base = Decimal(basis(owner, project)["base_price"])
    order = new_order(owner, [model_line(project, str(base), extra="-10", rounding="none", quantity=2)])
    row = order["lines"][0]
    assert Decimal(row["unit_price"]) == (base * Decimal("0.9")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert row["margin_pct"] == "-10.00" and row["cost_price"] == "2.74" and row["base_price"] == str(base)
    free = new_order(owner, [model_line(project, str(base), extra="-100", rounding="x.95")])["lines"][0]
    assert free["unit_price"] == "0.00"                                                                  # -100 %: free
    rounded = Decimal(new_order(owner, [model_line(project, str(base), extra="-10", rounding="x.95")])["lines"][0]["unit_price"])
    assert str(rounded).endswith(".95") and rounded >= base * Decimal("0.9")                           # the model's rounding still holds, and never rounds down below the discount


def test_a_calculated_line_without_a_model_price_can_have_a_negative_margin_too(owner):
    old = {"description": "Vaas", "quantity": 1, "vat_pct": "21", "cost_price": "10.00", "margin_pct": "-20"}
    row = new_order(owner, [old], price_rounding="none")["lines"][0]
    assert row["unit_price"] == "9.68" and row["margin_pct_effective"] == "-20.00"                       # 10 - 20% = 8, + 21% VAT
    assert new_order(owner, [{**old, "margin_pct": "-100"}])["lines"][0]["unit_price"] == "0.00"


def test_a_discount_larger_than_the_price_is_refused(owner):
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    for bad in ("-100.01", "-250"):
        res = owner.post("/api/orders", json={"customer_id": customer(owner)["id"], "subject": "x", "lines": [model_line(project, base, extra=bad)]}, headers=H)
        assert res.status_code == 400, bad


def test_a_discount_survives_duplicating_and_a_backup(owner):
    project = priced_model(owner)
    base = basis(owner, project)["base_price"]
    order = new_order(owner, [model_line(project, base, extra="-15")])
    copy = owner.post(f"/api/orders/{order['id']}/duplicate", headers=H).get_json()
    assert copy["lines"][0]["margin_pct"] == "-15.00" and copy["lines"][0]["unit_price"] == order["lines"][0]["unit_price"]
    doc = owner.get("/api/backup", headers=H).get_json()
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert owner.get(f"/api/orders/{order['id']}").get_json()["lines"][0]["unit_price"] == order["lines"][0]["unit_price"]


# --- the packaging of a model is added to its plain selling price, and an order starts from the plain price -------------------------------------

def test_a_models_packaging_is_added_after_the_margin_and_an_order_starts_from_the_plain_price(owner):
    plain = priced_model(owner, name="Zonder doos")
    payload = sheet_payload()
    payload.update(name="Met doos", margin_pct="40", vat_pct="21", price_rounding="x.95")
    payload["data"]["parts"] = [{"label": "Doos", "quantity": 1, "unit": "stuks", "unit_price": "2.00", "group": "verpakking"}]
    boxed = make(owner, "/api/projects", payload)
    assert boxed["totals"]["cost_price"] == plain["totals"]["cost_price"]                                    # the box is no part of the cost, so no margin goes over it
    assert boxed["totals"]["sell_price_incl_vat"] == plain["totals"]["sell_price_incl_vat"]                  # the plain price for the internet
    assert Decimal(boxed["totals"]["sell_price_incl_vat_with_packaging"]) == Decimal(plain["totals"]["sell_price_incl_vat"]) + Decimal("2.42")   # + 2.00 and its VAT
    assert basis(owner, boxed)["base_price"] == basis(owner, plain)["base_price"] == plain["totals"]["sell_price_incl_vat"]       # an order starts from the plain price


def test_a_calculation_saved_before_the_packaging_left_the_cost_price_is_still_priced_without_it(owner):
    from app.orders import _price_without_packaging
    old = {"margin_pct": "40", "vat_pct": "21", "price_rounding": "none",
           "totals": {"cost_price": "7.74", "subtotals": {"packaging": "2.00"}, "sell_price_incl_vat": "99.99"}}              # no `packaging_cost`: from before
    assert _price_without_packaging(old) == Decimal("9.73")                                                  # (7.74 - 2.00) = 5.74, + 40% = 8.04, + 21% VAT
    assert _price_without_packaging({**old, "totals": {**old["totals"], "packaging_cost": "2.00", "sell_price_incl_vat": "9.73"}}) == Decimal("9.73")


def test_the_packaging_is_shared_over_the_lines_of_its_vat_rate_and_the_lines_add_up_to_the_total(owner):
    from app.invoice_docs import invoice_rows
    from app.orders import compute_totals
    lines = [line("Doos", 1, "3.00", "21", packaging=True), line("Vaas", 3, "10.00", "21"), line("Beker", 1, "20.00", "21"), line("Boek", 1, "5.00", "9"),
             line("Kabel", 1, "2.00", "21", optional=True)]
    totals = compute_totals(lines)
    rows = invoice_rows(lines, totals)
    assert [r["line"]["description"] for r in rows] == ["Vaas", "Beker", "Boek", "Kabel"]
    assert [r["total"] for r in rows] == ["31.80", "21.20", "5.00", "2.00"]                       # 3.00 shared 30:20; another VAT rate and optional lines take none
    assert sum(Decimal(r["total"]) for r in rows) == Decimal(totals["total"])
    assert sum(Decimal(r["net"]) for r in rows) == Decimal(totals["total_excl"]) and sum(Decimal(r["vat"]) for r in rows) == Decimal(totals["total_vat"])
    assert [str(r["unit_price"]) for r in rows] == ["10.60", "21.20", "5.00", "2.00"]


def test_packaging_whose_vat_rate_no_listed_line_has_stays_only_in_the_totals(owner):
    from app.invoice_docs import invoice_rows
    from app.orders import compute_totals
    lines = [line("Doos", 1, "3.00", "9", packaging=True), line("Vaas", 1, "10.00", "21")]
    rows = invoice_rows(lines, compute_totals(lines))
    assert [(r["total"], str(r["unit_price"])) for r in rows] == [("10.00", "10.00")]


# --- the paper of the built-in invoice ------------------------------------------------------------------------------

def test_the_built_in_invoice_is_a4_or_letter(owner):
    for paper, width, height in (("a4", 595.27, 841.89), ("letter", 612, 792)):
        assert business(owner, invoice_paper=paper)["invoice_paper"] == paper
        page = PdfReader(io.BytesIO(post(owner, f"/api/orders/{new_order(owner)['id']}/invoice").data)).pages[0]
        assert (float(page.mediabox.width), float(page.mediabox.height)) == (pytest.approx(width, abs=0.1), pytest.approx(height, abs=0.1))
    assert business(owner)["invoice_paper"] == "a4"                                     # not said: A4, as before
    assert owner.put("/api/preferences", json={"business": {"name": "x", "invoice_paper": "a3"}}, headers=H).status_code == 400
