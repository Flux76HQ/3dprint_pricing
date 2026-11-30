"""The filament library: entries, the JSON file in and out, the Bambu Lab invoice and the sync from GitHub."""
import dataclasses
import io
import json
from pathlib import Path

import pytest
import requests

from app import bambu_store
from tests.bambu_invoices import FILAMENT, Reply as ShopReply, Shop, invoice_pdf
from tests.test_auth_api import H, post
from tests.test_domain_api import make, owner  # noqa: F401  (fixture)

NL = {"X-Lang": "nl"}
GREY = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "filament_id": "10103",
        "sku": "A00-D0-1.75-1000-SPLFREE", "refill": True, "roll_weight_g": 1000, "diameter_mm": "1.75", "price": "19.32"}


@pytest.fixture(autouse=True)
def shop(monkeypatch):
    """The Bambu Lab web shop is never reached from a test: this is a stand-in with the variants of the synthetic invoice."""
    bambu_store._cache.clear()
    fake = Shop()
    monkeypatch.setattr(requests, "get", fake.get)
    return fake


def library(owner):
    return owner.get("/api/filament-library").get_json()


def upload(owner, content, name="factuur.pdf"):
    return owner.post("/api/filament-library/invoice", data={"file": (io.BytesIO(content), name)}, headers=H, content_type="multipart/form-data")


def lines_of(owner):
    return upload(owner, invoice_pdf()).get_json()["lines"]


# --- entries -----------------------------------------------------------------------------------------------------

def test_an_entry_keeps_its_specs_and_its_filament_id(owner):
    entry = make(owner, "/api/filament-library", {**GREY, "print_temp_c": 220, "bed_temp_c": 55, "colour_hex": " #9E9E9E ", "notes": "koel bed"})
    assert (entry["filament_id"], entry["sku"], entry["refill"], entry["price"], entry["colour_hex"]) == ("10103", GREY["sku"], True, "19.32", "#9e9e9e")
    assert (entry["print_temp_c"], entry["bed_temp_c"], entry["diameter_mm"]) == (220, 55, "1.75")
    changed = owner.patch(f"/api/filament-library/{entry['id']}", json={"filament_id": "10104", "price": ""}, headers=H).get_json()
    assert changed["filament_id"] == "10104" and changed["price"] is None            # an empty price is "not known", not zero
    assert owner.delete(f"/api/filament-library/{entry['id']}", headers=H).status_code == 200
    assert library(owner) == []


def test_a_price_and_a_weight_are_checked(owner):
    assert owner.post("/api/filament-library", json={"brand": "x", "roll_weight_g": 0}, headers=H).status_code == 400
    assert owner.post("/api/filament-library", json={"brand": "x", "roll_weight_g": 1000, "price": "-1"}, headers=H).status_code == 400
    assert owner.post("/api/filament-library", json={"roll_weight_g": 1000}, headers=H).status_code == 400
    bare = make(owner, "/api/filament-library", {"brand": "Sunlu", "roll_weight_g": 1000})
    assert bare["price"] is None and bare["diameter_mm"] == "1.75" and bare["refill"] is False


def test_the_library_needs_a_session(client):
    for method, path in (("get", "/api/filament-library"), ("get", "/api/filament-library/export"), ("post", "/api/filament-library/sync"),
                         ("post", "/api/filament-library/import"), ("post", "/api/filament-library/invoice"),
                         ("post", "/api/filament-library/from-rolls"), ("post", "/api/filament-library/contribution")):
        assert getattr(client, method)(path, headers=H).status_code == 401


# --- the JSON file -----------------------------------------------------------------------------------------------

def test_the_export_is_a_json_file_with_numbers_and_no_ids(owner):
    make(owner, "/api/filament-library", {**GREY, "print_temp_c": 220})
    res = owner.get("/api/filament-library/export")
    assert "attachment" in res.headers["Content-Disposition"] and res.headers["Content-Disposition"].endswith('.json"')
    doc = res.get_json()
    assert doc["format"] == "printpricing-filament-library" and doc["format_version"] == 1
    [entry] = doc["filaments"]
    assert "id" not in entry and "created_at" not in entry
    assert (entry["roll_weight_g"], entry["diameter_mm"], entry["price"], entry["print_temp_c"], entry["filament_id"]) == (1000.0, 1.75, 19.32, 220, "10103")


def test_what_is_exported_can_be_imported_elsewhere_and_again_changes_nothing(owner):
    make(owner, "/api/filament-library", GREY)
    make(owner, "/api/filament-library", {"brand": "Sunlu", "material": "PETG", "colour": "Zwart", "roll_weight_g": 1000})
    doc = owner.get("/api/filament-library/export").get_json()
    for row in library(owner):
        owner.delete(f"/api/filament-library/{row['id']}", headers=H)
    first = owner.post("/api/filament-library/import", json=doc, headers=H).get_json()
    assert (first["added"], first["updated"], first["unchanged"]) == (2, 0, 0)
    again = owner.post("/api/filament-library/import", json=doc, headers=H).get_json()
    assert (again["added"], again["updated"], again["unchanged"]) == (0, 0, 2) and len(library(owner)) == 2


def test_an_import_updates_a_known_filament_keeps_the_rest_and_a_dry_run_changes_nothing(owner):
    mine = make(owner, "/api/filament-library", {**GREY, "print_temp_c": 220, "notes": "mijn"})
    other = make(owner, "/api/filament-library", {"brand": "Sunlu", "roll_weight_g": 1000})
    doc = {"format": "printpricing-filament-library", "format_version": 1, "filaments": [{**GREY, "price": "20.00"}]}   # same SKU, newer price
    dry = owner.post("/api/filament-library/import?dry_run=1", json=doc, headers=H).get_json()
    assert dry["dry_run"] is True and dry["updated"] == 1 and library(owner)[0]["price"] != "20.00"
    done = owner.post("/api/filament-library/import", json=doc, headers=H).get_json()
    assert (done["added"], done["updated"]) == (0, 1)
    rows = {r["id"]: r for r in library(owner)}
    assert rows[mine["id"]]["price"] == "20.00" and rows[mine["id"]]["print_temp_c"] == 220 and rows[mine["id"]]["notes"] == "mijn"   # what the file leaves out stays
    assert other["id"] in rows                                                          # nothing is ever deleted by an import


def test_two_entries_of_one_file_that_are_the_same_filament_are_one(owner):
    doc = {"format": "printpricing-filament-library", "format_version": 1,
           "filaments": [{**GREY, "price": "10"}, {**GREY, "price": "11"}]}
    assert owner.post("/api/filament-library/import", json=doc, headers=H).get_json()["added"] == 1
    [row] = library(owner)
    assert row["price"] == "11.00"


@pytest.mark.parametrize("change, status, fragment", [
    ({"format": "something-else"}, 400, "geen filamentbibliotheek"),
    ({"format_version": 2}, 400, "nieuwere versie"),
    ({"filaments": "no"}, 400, "klopt niet"),
    ({"filaments": [GREY, {"brand": "x", "roll_weight_g": 0}]}, 400, "Regel 2"),
    ({"filaments": [GREY, "text"]}, 400, "Regel 2"),
])
def test_a_file_that_is_not_a_valid_library_is_refused_and_nothing_changes(owner, change, status, fragment):
    doc = {"format": "printpricing-filament-library", "format_version": 1, "filaments": [GREY], **change}
    res = owner.post("/api/filament-library/import", json=doc, headers=NL)
    assert res.status_code == status and fragment in res.get_json()["error"]
    assert library(owner) == []


# --- the invoice -------------------------------------------------------------------------------------------------

def test_an_invoice_is_read_and_checked_against_the_library_without_writing_anything(owner):
    make(owner, "/api/filament-library", GREY)
    res = upload(owner, invoice_pdf())
    assert res.status_code == 200
    invoice = res.get_json()
    assert [bool(line["library_id"]) for line in invoice["lines"]] == [True, False, False]       # the grey one is known by its SKU
    assert invoice["order_number"] == "EN000000000000000001" and invoice["warnings"] == []
    assert len(library(owner)) == 1 and owner.get("/api/spools").get_json() == []


def test_an_invoice_whose_lines_do_not_add_up_carries_a_warning(owner):
    invoice = upload(owner, invoice_pdf(total="99.00")).get_json()
    assert len(invoice["warnings"]) == 1 and "99.00" in invoice["warnings"][0]


@pytest.mark.parametrize("content, fragment", [(b"nope", "geen PDF"), (invoice_pdf(bambu=False), "geen Bambu Lab-factuur")])
def test_a_file_that_is_no_bambu_invoice_is_refused_with_a_reason(owner, content, fragment):
    res = owner.post("/api/filament-library/invoice", data={"file": (io.BytesIO(content), "x.pdf")}, headers={**H, **NL}, content_type="multipart/form-data")
    assert res.status_code == 422 and fragment in res.get_json()["error"]
    assert owner.post("/api/filament-library/invoice", headers=H).status_code == 400            # no file at all


def test_applying_an_invoice_fills_the_library_and_leaves_the_shelf_alone_unless_asked(owner):
    owner.post("/api/spools", json={"brand": "Mijn", "roll_weight_g": 1000, "price": 5, "remaining_g": 300}, headers=H)
    lines = lines_of(owner)
    for line in lines:
        line["rolls"], line["paid_price"] = 5, "1.00"                 # what an older screen may still send: never acted on
    res = owner.post("/api/filament-library/invoice/apply", json={"order_number": "EN000000000000000001", "lines": lines}, headers=H).get_json()
    assert (res["added"], res["updated"], res["unchanged"], res["rolls"]) == (3, 0, 0, 0)          # nothing is put on the shelf unless a line asks for it (`stock_quantity`)
    entries = {e["colour"]: e for e in library(owner)}
    assert entries["Red"]["price"] == "21.84" and entries["Red"]["filament_id"] == "10200" and entries["Gray"]["refill"] is True      # the colours are stored in English
    assert [r["brand"] for r in owner.get("/api/spools").get_json()] == ["Mijn"]            # not one roll was made from the invoice
    assert owner.get("/api/spools/stock").get_json()["groups"][0]["remaining_g"] == "300.0"



# --- an invoice puts its rolls on the shelf, and keeps what it did ----------------------------------------------------------

def preview(owner, items=None):
    return upload(owner, invoice_pdf(items)).get_json()


def meta_of(invoice):
    return {k: invoice[k] for k in ("invoice_number", "order_number", "invoice_date", "total", "lines_total")}


def apply(owner, invoice, *, stock=None, library=None, **extra):
    """Apply what the preview showed: `stock` is the number of rolls per line (default: what the invoice says), `library` per line whether it goes in the library."""
    lines = [{**line, "stock_quantity": line["quantity"] if stock is None else stock[n], **({} if library is None else {"library": library[n]})}
             for n, line in enumerate(invoice["lines"])]
    return owner.post("/api/filament-library/invoice/apply", json={"lines": lines, "invoice": meta_of(invoice), **extra}, headers=H)


def rolls(owner):
    return owner.get("/api/spools").get_json()


def test_an_invoice_puts_its_rolls_on_the_shelf_full_at_the_price_paid(owner):
    invoice = preview(owner)
    res = apply(owner, invoice).get_json()
    assert (res["added"], res["rolls"]) == (3, 4)                                                  # 1 + 2 + 1 rolls, as the invoice says
    by = {}
    for roll in rolls(owner):
        by.setdefault(roll["colour"], []).append(roll)
    assert {k: len(v) for k, v in by.items()} == {"Gray": 1, "Red": 2, "Plum": 1}
    assert {r["price"] for r in by["Red"]} == {"10.26"}                                            # 24.84 for two, after the discount, without VAT: 12.42 / 1.21
    assert by["Gray"][0]["price"] == "9.08" and by["Plum"][0]["price"] == "9.08"                   # 10.99 / 1.21, not the list price of 19.32
    assert all(r["remaining_g"] == r["roll_weight_g"] == "1000.0" and r["archived"] is False for r in rolls(owner))      # a new roll is full
    assert {r["barcode"] for r in by["Red"]} == {"43000000000004"} and by["Gray"][0]["barcode"] == "43000000000001"     # the shop's ID of the variant
    assert {r["notes"] for r in rolls(owner)} == {"Bambu Lab-factuur BBLEU25000000AAAA1"}
    assert sum(float(g["remaining_g"]) for g in owner.get("/api/spools/stock").get_json()["groups"]) == 4000.0
    assert {e["colour"]: e["price"] for e in library(owner)}["Red"] == "21.84"                     # the library keeps the list price as its reference


def test_a_roll_from_an_invoice_has_the_bambu_lab_id_of_its_line(owner):
    apply(owner, preview(owner))
    assert sorted((r["colour"], r["bambulab_id"]) for r in rolls(owner)) == [("Gray", "10103"), ("Plum", "11204"), ("Red", "10200"), ("Red", "10200")]


def test_a_line_that_is_not_put_in_the_library_still_gives_its_rolls_the_id_of_the_line(owner):
    apply(owner, preview(owner), library=[False, False, False], stock=[1, 1, 1])
    assert library(owner) == []
    assert sorted((r["colour"], r["bambulab_id"]) for r in rolls(owner)) == [("Gray", "10103"), ("Plum", "11204"), ("Red", "10200")]


def test_a_line_puts_nothing_on_the_shelf_without_a_number_and_may_skip_the_library(owner):
    invoice = preview(owner)
    res = apply(owner, invoice, stock=[0, 2, 0], library=[True, False, True]).get_json()           # Gray: library only; Red: shelf only; Plum: library only
    assert (res["added"], res["rolls"]) == (2, 2)
    assert sorted(e["colour"] for e in library(owner)) == ["Gray", "Plum"]
    assert [r["colour"] for r in rolls(owner)] == ["Red", "Red"]
    record = owner.get("/api/filament-library/invoice-imports").get_json()[0]
    assert [(l["colour"], l["library"], l["rolls_added"]) for l in record["lines"]] == [("Gray", "added", 0), ("Red", "skipped", 2), ("Plum", "added", 0)]


@pytest.mark.parametrize("amount", [-1, "x", 1.5, True, 201, None, [3]])
def test_a_bad_number_of_rolls_is_refused_and_changes_nothing(owner, amount):
    invoice = preview(owner)
    lines = [{**line, "stock_quantity": amount if n == 1 else 1} for n, line in enumerate(invoice["lines"])]
    res = owner.post("/api/filament-library/invoice/apply", json={"lines": lines, "invoice": meta_of(invoice)}, headers=H)
    assert res.status_code == 400 and "geheel getal" in res.get_json()["error"], (amount, res.get_json())
    assert library(owner) == [] and rolls(owner) == [] and owner.get("/api/filament-library/invoice-imports").get_json() == []


def test_more_rolls_than_a_delivery_may_hold_are_refused_whole(owner):
    invoice = preview(owner)
    res = apply(owner, invoice, stock=[150, 150, 0])
    assert res.status_code == 400 and "200" in res.get_json()["error"]
    assert library(owner) == [] and rolls(owner) == []


def test_what_an_import_did_is_kept_line_by_line_to_check_it_against_the_invoice(owner):
    invoice = preview(owner)
    assert invoice["already_imported"] == [] and owner.get("/api/filament-library/invoice-imports").get_json() == []
    apply(owner, invoice, stock=[1, 1, 0])                                                         # the owner took one Red less (a partial delivery) and no Plum
    [record] = owner.get("/api/filament-library/invoice-imports").get_json()
    assert (record["invoice_number"], record["order_number"], record["invoice_date"]) == ("BBLEU25000000AAAA1", "EN000000000000000001", "2025-12-07")
    assert (record["invoice_total"], record["lines_total"], record["rolls_added"]) == (46.82, 46.82, 2) and record["imported_at"]
    assert [(l["colour"], l["refill"], l["sku"], l["filament_id"], l["quantity"], l["rolls_added"], l["paid_price"], l["list_price"], l["library"]) for l in record["lines"]] == [
        ("Gray", True, "A00-D0-1.75-1000-SPLFREE", "10103", 1, 1, 9.08, 19.32, "added"),
        ("Red", False, "A00-R0-1.75-1000-SPL", "10200", 2, 1, 10.26, 21.84, "added"),            # the invoice says 2, one went on the shelf: it shows
        ("Plum", True, "A01-R3-1.75-1000-SPLFREE", "11204", 1, 0, 9.08, 19.32, "added")]
    assert all(l["barcode"] and l["brand"] == "Bambu Lab" and l["roll_weight_g"] == 1000 for l in record["lines"])


def test_an_invoice_that_was_read_in_before_is_recognised_and_may_be_read_in_again(owner):
    first = preview(owner)
    apply(owner, first, stock=[0, 0, 0])                                                           # first only the library: no rolls
    again = preview(owner)
    assert [(e["rolls_added"]) for e in again["already_imported"]] == [0]
    apply(owner, again)
    third = preview(owner)
    assert [e["rolls_added"] for e in third["already_imported"]] == [0, 4] and third["already_imported"][1]["imported_at"] > third["already_imported"][0]["imported_at"]
    apply(owner, third)                                                                            # on purpose: it is allowed, and it shows as an import of its own
    imports = owner.get("/api/filament-library/invoice-imports").get_json()
    assert [i["rolls_added"] for i in imports] == [4, 4, 0] and len(rolls(owner)) == 8              # newest first


def test_what_the_invoices_brought_survives_a_backup_and_replaces_what_is_there(owner):
    apply(owner, preview(owner), stock=[1, 2, 0])
    doc = owner.get("/api/backup").get_json()
    assert doc["format_version"] == 11 and [i["rolls_added"] for i in doc["invoice_imports"]] == [3] and len(doc["invoice_imports"][0]["lines"]) == 3
    without_ids = lambda: [{k: v for k, v in i.items() if k != "id"} for i in owner.get("/api/filament-library/invoice-imports").get_json()]
    kept = without_ids()
    apply(owner, preview(owner), stock=[0, 0, 1])                                                  # another import after the backup
    assert len(owner.get("/api/filament-library/invoice-imports").get_json()) == 2
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert without_ids() == kept                                                                   # the file's record, as it was (the numbers go on, the rest is the same)
    del doc["invoice_imports"]                                                                     # a file from before the record has none
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert owner.get("/api/filament-library/invoice-imports").get_json() == []


GOOD_LINE = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Gray", "filament_id": "10103", "sku": "A00-D0-1.75-1000-SPLFREE", "barcode": "1",
             "refill": True, "roll_weight_g": 1000, "diameter_mm": 1.75, "quantity": 1, "rolls_added": 0, "paid_price": "9.08", "list_price": "19.32", "library": "added"}


def test_a_record_of_imports_that_is_in_order_is_accepted(owner):                                  # the control of the refusals below
    doc = owner.get("/api/backup").get_json()
    doc["invoice_imports"] = [{"invoice_number": "A1", "lines": [GOOD_LINE]}]
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    [record] = owner.get("/api/filament-library/invoice-imports").get_json()
    assert record["invoice_number"] == "A1" and record["rolls_added"] == 0 and record["lines"][0]["colour"] == "Gray"


@pytest.mark.parametrize("entries", [{"lines": []}, ["x"], [{"invoice_number": "1"}], [{"lines": ["x"]}], [{"lines": [{**GOOD_LINE, "library": "maybe"}]}],
                                     [{"lines": [{**GOOD_LINE, "quantity": -1}]}], [{"lines": [{**GOOD_LINE, "rolls_added": 201}]}], [{"lines": [{**GOOD_LINE, "brand": ""}]}]])
def test_a_backup_with_a_bad_record_of_imports_is_refused_whole(owner, entries):
    apply(owner, preview(owner), stock=[1, 0, 0])
    doc = owner.get("/api/backup").get_json()
    doc["invoice_imports"] = entries
    res = post(owner, "/api/backup/restore", doc)
    assert res.status_code == 400 and "Geïmporteerde facturen" in res.get_json()["error"]          # refused by the check of the file, naming where, not by the database
    assert len(owner.get("/api/filament-library/invoice-imports").get_json()) == 1                  # nothing was replaced


def test_the_refill_and_the_roll_with_spool_of_one_colour_from_one_invoice_are_one_kind_on_the_shelf(owner):
    items = [("PLA Basic", ["A00-D0-1.75-1000-", "SPLFREE"], ["Grijs (10103) / Bijvullen", "/ 1kg"], 1, "23.38", "12.39", "21", "1.91", "10.99"),
             ("PLA Basic", ["A00-D0-1.75-1000-SPL"], ["Grijs (10103) / Filament ", "met spoel / 1kg"], 1, "26.43", "0.00", "21", "4.59", "26.43")]
    assert apply(owner, preview(owner, items)).get_json()["rolls"] == 2
    (kind,) = owner.get("/api/spools/stock").get_json()["groups"]
    assert (kind["roll_count"], kind["remaining_g"], kind["colour"]) == (2, "2000.0", "Gray") and len(kind["barcodes"]) == 2     # two barcodes, one kind


def test_a_roll_from_an_invoice_takes_what_the_library_knows_about_its_filament(owner):
    make(owner, "/api/filament-library", {**GREY, "print_temp_c": 220, "bed_temp_c": 55, "colour_hex": "#9e9e9e", "barcode": "OWN-1"})       # the owner's own entry, under a Dutch name
    apply(owner, preview(owner), stock=[2, 0, 0])
    gray = [r for r in rolls(owner) if r["price"] == "9.08"]
    assert len(gray) == 2 and {(r["colour"], r["print_temp_c"], r["bed_temp_c"], r["colour_hex"], r["barcode"]) for r in gray} == {("Grijs", 220, 55, "#9e9e9e", "OWN-1")}
    assert len(library(owner)) == 3                                                                # the entry was recognised, not added again


def test_a_filament_line_without_a_colour_is_warned_about(owner):
    items = [("PLA Basic", ["A00-D0-1.75-1000-SPLFREE"], [], 1, "23.38", "12.39", "21", "1.91", "10.99"), FILAMENT[1]]                # no variant: no colour
    invoice = preview(owner, items)
    assert [w for w in invoice["warnings"] if "kleur kon niet worden gelezen" in w] == [
        "De kleur kon niet worden gelezen bij: PLA Basic (A00-D0-1.75-1000-SPLFREE). Controleer de factuur: een regel zonder kleur is niet te herkennen."]
    assert not any("kleur kon niet" in w for w in preview(owner)["warnings"])                                                       # a whole invoice has none


def test_applying_to_a_known_filament_only_brings_the_new_price_and_keeps_what_you_entered(owner):
    mine = make(owner, "/api/filament-library", {**GREY, "price": "15", "print_temp_c": 215, "colour_hex": "#aaaaaa", "notes": "mijn"})
    grey = lines_of(owner)[0]
    grey["colour"], grey["colour_hex"] = "Gris", "#000000"                                        # the invoice must not rename or recolour it
    res = owner.post("/api/filament-library/invoice/apply", json={"lines": [grey]}, headers=H).get_json()
    assert (res["added"], res["updated"], res["unchanged"]) == (0, 1, 0)
    [row] = library(owner)
    assert row["id"] == mine["id"] and row["price"] == "19.32"
    assert (row["colour"], row["colour_hex"], row["print_temp_c"], row["notes"]) == ("Grijs", "#aaaaaa", 215, "mijn")


@pytest.mark.parametrize("body", [{}, {"lines": []}, {"lines": ["x"]}, {"lines": [{"brand": "x", "roll_weight_g": 0}]}])
def test_a_bad_apply_is_refused_and_changes_nothing(owner, body):
    assert owner.post("/api/filament-library/invoice/apply", json=body, headers=H).status_code == 400
    assert library(owner) == [] and owner.get("/api/spools").get_json() == []


# --- sync from GitHub --------------------------------------------------------------------------------------------

class Reply:
    def __init__(self, body=b"", status=200):
        self.body, self.status_code = body, status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, size):
        yield self.body


@pytest.fixture
def remote(monkeypatch):
    """Stands in for GitHub: whatever `.reply` is gets served, and every call is remembered. The real network is never touched."""
    class Remote:
        reply = Reply()
        calls = []
    def get(url, **kwargs):
        Remote.calls.append((url, kwargs))
        if isinstance(Remote.reply, Exception):
            raise Remote.reply
        return Remote.reply
    monkeypatch.setattr(requests, "get", get)
    return Remote


def shared(*entries):
    return Reply(json.dumps({"format": "printpricing-filament-library", "format_version": 1, "filaments": list(entries)}).encode())


def test_sync_reads_the_shared_file_from_the_configured_address_and_merges_it(owner, remote, app):
    remote.reply = shared(GREY, {"brand": "Bambu Lab", "material": "PLA", "colour": "Rood", "filament_id": "10200", "roll_weight_g": 1000})
    assert owner.get("/api/filament-library/source").get_json()["url"].startswith("https://raw.githubusercontent.com/")
    dry = owner.post("/api/filament-library/sync?dry_run=1", headers=H).get_json()
    assert (dry["dry_run"], dry["added"]) == (True, 2) and library(owner) == []
    done = owner.post("/api/filament-library/sync", headers=H).get_json()
    assert done["added"] == 2 and len(library(owner)) == 2
    url, kwargs = remote.calls[-1]
    assert url == app.config["APP_CONFIG"].filament_library_url and kwargs["allow_redirects"] is False and kwargs["timeout"] <= 30
    assert owner.post("/api/filament-library/sync", headers=H).get_json()["unchanged"] == 2


@pytest.mark.parametrize("reply, status, fragment", [
    (Reply(status=404), 502, "fout 404"),
    (Reply(status=302), 502, "fout 302"),                                         # a redirect is not followed
    (Reply(b"<html>"), 502, "geen geldige JSON"),
    (Reply(b"x" * (2 * 1024 * 1024 + 1)), 502, "te groot"),
    (requests.ConnectionError("down"), 502, "niet bereikbaar"),
    (Reply(b'{"format": "printpricing-backup"}'), 400, "geen filamentbibliotheek"),
])
def test_a_source_that_fails_or_is_not_a_library_changes_nothing(owner, remote, reply, status, fragment):
    remote.reply = reply
    res = owner.post("/api/filament-library/sync", headers={**H, **NL})
    assert res.status_code == status and fragment in res.get_json()["error"] and library(owner) == []


def test_sync_is_off_without_an_address_and_the_address_is_never_taken_from_the_request(owner, remote, app):
    app.config["APP_CONFIG"] = dataclasses.replace(app.config["APP_CONFIG"], filament_library_url="")
    assert owner.get("/api/filament-library/source").get_json() == {"url": "", "contribute_url": ""}
    assert owner.post("/api/filament-library/sync", json={"url": "https://evil.example/x.json"}, headers=H).status_code == 404
    assert remote.calls == []


@pytest.mark.parametrize("url", ["http://raw.githubusercontent.com/x.json", "https://evil.example/x.json", "https://raw.githubusercontent.com.evil.example/x.json", "ftp://x"])
def test_only_an_https_github_raw_address_is_accepted_in_the_configuration(monkeypatch, url):
    from app.config import ConfigError, _library_url
    monkeypatch.setenv("FILAMENT_LIBRARY_URL", url)
    with pytest.raises(ConfigError):
        _library_url()
    monkeypatch.setenv("FILAMENT_LIBRARY_URL", "")
    assert _library_url() == ""


def test_the_shared_library_file_in_the_repository_is_a_valid_library(owner):
    path = Path(__file__).resolve().parents[2] / "library" / "filaments.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    res = owner.post("/api/filament-library/import", json=doc, headers=H).get_json()
    assert res["added"] == len(doc["filaments"]) > 0 and res["updated"] == 0


# --- the web shop's ID as barcode ----------------------------------------------------------------------------------

def test_the_preview_carries_the_shops_id_of_each_line_as_its_barcode(owner, shop):
    lines = upload(owner, invoice_pdf()).get_json()["lines"]
    assert [line["barcode"] for line in lines] == ["43000000000001", "43000000000004", "43992833229019"]    # refill, with spool, matte refill
    assert {url.split("/")[2] for url, _ in shop.calls} == {"eu.store.bambulab.com"}


def test_applying_stores_the_barcode_on_the_filament(owner):
    owner.post("/api/filament-library/invoice/apply", json={"lines": lines_of(owner)}, headers=H)
    assert {e["colour"]: e["barcode"] for e in library(owner)} == {"Gray": "43000000000001", "Red": "43000000000004", "Plum": "43992833229019"}
    assert owner.get("/api/spools").get_json() == []



def test_a_known_filament_without_a_barcode_gets_one_but_one_that_has_one_keeps_it(owner):  # noqa: E501
    make(owner, "/api/filament-library", GREY)
    make(owner, "/api/filament-library", {**GREY, "sku": "A00-R0-1.75-1000-SPL", "colour": "Rood", "refill": False, "filament_id": "10200", "barcode": "mine"})
    lines = lines_of(owner)
    owner.post("/api/filament-library/invoice/apply", json={"lines": lines}, headers=H)
    assert {e["colour"]: e["barcode"] for e in library(owner)}["Grijs"] == "43000000000001"
    assert {e["colour"]: e["barcode"] for e in library(owner)}["Rood"] == "mine"


def test_without_the_shop_the_import_still_works_and_says_so(owner, monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("down")))
    invoice = upload(owner, invoice_pdf()).get_json()
    assert [line["barcode"] for line in invoice["lines"]] == ["", "", ""] and "Bambu Lab" in invoice["warnings"][0]
    lines = invoice["lines"]
    assert owner.post("/api/filament-library/invoice/apply", json={"lines": lines}, headers=H).get_json()["added"] == 3


def test_a_line_the_shop_does_not_know_is_counted_in_a_warning(owner, shop):
    shop.pages.pop("https://eu.store.bambulab.com/nl/products/pla-matte")
    invoice = upload(owner, invoice_pdf()).get_json()
    assert invoice["lines"][2]["barcode"] == "" and "1 regel" in invoice["warnings"][0]


# --- a roll typed in by hand may go in the library too ------------------------------------------------------------------

ROLL = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "colour_hex": "#9e9e9e", "roll_weight_g": 1000, "price": "9.08",
        "remaining_g": 640, "barcode": "555", "diameter_mm": "1.75", "print_temp_c": 220, "bed_temp_c": 55, "notes": "kast"}


def test_a_new_roll_can_be_put_in_the_library_at_the_same_time_without_its_price_or_what_is_left(owner):
    make(owner, "/api/spools", {**ROLL, "add_to_library": True})
    [entry] = library(owner)
    assert (entry["brand"], entry["material"], entry["product_type"], entry["colour"], entry["colour_hex"], entry["barcode"]) == \
        ("Bambu Lab", "PLA", "Basic", "Grijs", "#9e9e9e", "555")
    assert (entry["roll_weight_g"], entry["diameter_mm"], entry["print_temp_c"], entry["bed_temp_c"]) == ("1000.0", "1.75", 220, 55)
    assert entry["price"] is None and entry["notes"] == ""                      # the price is the roll's, and so are the notes


def test_a_roll_is_not_put_in_the_library_unless_it_says_so(owner):
    make(owner, "/api/spools", ROLL)
    make(owner, "/api/spools", {**ROLL, "colour": "Rood", "barcode": "", "add_to_library": False})
    make(owner, "/api/spools", {**ROLL, "colour": "Blauw", "barcode": "", "add_to_library": "yes"})
    assert library(owner) == []


def test_a_roll_of_a_filament_that_is_already_in_the_library_does_not_add_it_again(owner):
    make(owner, "/api/filament-library", GREY)                                       # has a SKU; the roll has not, but is the same filament
    make(owner, "/api/spools", {**ROLL, "barcode": "", "add_to_library": True})
    make(owner, "/api/spools", {**ROLL, "colour": "GRIJS", "brand": "bambu lab", "barcode": "", "add_to_library": True})
    assert len(library(owner)) == 1
    make(owner, "/api/spools", {**ROLL, "colour": "Zwart", "barcode": "777", "add_to_library": True})
    make(owner, "/api/spools", {**ROLL, "colour": "Zwart (nieuw)", "barcode": "777", "add_to_library": True})     # the same barcode is the same filament
    assert sorted(e["colour"] for e in library(owner)) == ["Grijs", "Zwart"]


def test_a_roll_that_is_refused_puts_nothing_in_the_library(owner):
    assert owner.post("/api/spools", json={**ROLL, "price": "-1", "add_to_library": True}, headers=H).status_code == 400
    assert library(owner) == []


def test_changing_a_roll_never_touches_the_library(owner):
    roll = make(owner, "/api/spools", ROLL)
    assert owner.patch(f"/api/spools/{roll['id']}", json={"colour": "Rood", "add_to_library": True}, headers=H).status_code == 200
    assert library(owner) == []


# --- a contribution to the shared library -----------------------------------------------------------------------------

def test_a_contribution_is_what_the_shared_library_lacks_without_the_notes(owner, remote):
    remote.reply = shared(GREY)
    make(owner, "/api/filament-library", {**GREY, "notes": "kast 2"})                                  # in the shared library already
    make(owner, "/api/filament-library", {"brand": "Sunlu", "material": "PETG", "colour": "Zwart", "roll_weight_g": 1000, "price": "14.5",
                                          "barcode": "123", "notes": "mijn eigen tekst"})
    before = library(owner)
    res = owner.post("/api/filament-library/contribution", headers=H).get_json()
    assert res["already_there"] == 1 and len(res["entries"]) == 1
    [entry] = res["entries"]
    assert (entry["brand"], entry["colour"], entry["barcode"], entry["price"]) == ("Sunlu", "Zwart", "123", 14.5)
    assert "notes" not in entry and "id" not in entry and "created_at" not in entry
    assert library(owner) == before                                                                        # nothing is written


def test_a_filament_the_shared_library_knows_under_another_name_is_not_offered_again(owner, remote):
    remote.reply = shared({**GREY, "colour": "Gray"})                                                      # the same SKU, however it is named
    make(owner, "/api/filament-library", GREY)
    assert owner.post("/api/filament-library/contribution", headers=H).get_json() == {"entries": [], "already_there": 1}


def test_a_contribution_is_not_offered_when_the_source_is_the_owners_own(owner, remote, app):
    assert owner.get("/api/filament-library/source").get_json()["contribute_url"].startswith("https://github.com/Flux76HQ/3dprint_pricing/issues/new")
    app.config["APP_CONFIG"] = dataclasses.replace(app.config["APP_CONFIG"], filament_library_url="https://gist.githubusercontent.com/me/x/raw/f.json")
    assert owner.get("/api/filament-library/source").get_json()["contribute_url"] == ""
    assert owner.post("/api/filament-library/contribution", headers=H).status_code == 404 and remote.calls == []


def test_a_contribution_with_an_unreachable_source_fails_cleanly(owner, remote):
    remote.reply = requests.ConnectionError("down")
    res = owner.post("/api/filament-library/contribution", headers={**H, **NL})
    assert res.status_code == 502 and "niet bereikbaar" in res.get_json()["error"]


# --- the rolls in the filament list go to the library in one go ----------------------------------------------------------

def from_rolls(owner, query=""):
    return owner.post(f"/api/filament-library/from-rolls{query}", headers=H).get_json()


def test_syncing_the_rolls_adds_each_missing_filament_once_and_leaves_the_rolls_alone(owner):
    first = make(owner, "/api/spools", ROLL)
    make(owner, "/api/spools", {**ROLL, "remaining_g": 100})                                      # a second roll of the same filament
    make(owner, "/api/spools", {**ROLL, "colour": "Rood", "barcode": "", "colour_hex": "#ff0000"})
    before = owner.get("/api/spools").get_json()
    dry = from_rolls(owner, "?dry_run=1")
    assert (dry["dry_run"], dry["added"], dry["unchanged"]) == (True, 2, 1) and library(owner) == []      # a dry run writes nothing
    done = from_rolls(owner)
    assert (done["added"], done["updated"], done["unchanged"], done["unclear"]) == (2, 0, 1, 0)
    assert sorted(e["colour"] for e in library(owner)) == ["Grijs", "Rood"]
    assert all(e["price"] is None and e["notes"] == "" for e in library(owner))                   # the price and notes are the roll's
    assert owner.get("/api/spools").get_json() == before and any(r["id"] == first["id"] for r in before)
    again = from_rolls(owner)
    assert (again["added"], again["updated"], again["unchanged"]) == (0, 0, 3)


def test_syncing_the_rolls_skips_archived_ones_and_completes_known_entries(owner):
    make(owner, "/api/spools", {**ROLL, "colour": "Blauw", "barcode": "", "archived": True})
    mine = make(owner, "/api/filament-library", {**GREY, "print_temp_c": None, "bed_temp_c": None, "colour_hex": ""})
    make(owner, "/api/spools", {**ROLL, "barcode": ""})                                           # the same filament as GREY, which lacks the temperatures
    done = from_rolls(owner)
    assert (done["added"], done["updated"]) == (0, 1)
    [entry] = library(owner)
    assert entry["id"] == mine["id"] and (entry["print_temp_c"], entry["bed_temp_c"], entry["colour_hex"]) == (220, 55, "#9e9e9e")
    assert entry["sku"] == GREY["sku"] and entry["price"] == mine["price"]                        # nothing that was filled in is overwritten


def test_a_roll_that_fits_two_entries_is_counted_as_unclear_and_touches_nothing(owner):
    make(owner, "/api/filament-library", GREY)
    make(owner, "/api/filament-library", {**GREY, "sku": "A00-D0-1.75-1000-SPL", "refill": False, "filament_id": "10104"})
    make(owner, "/api/spools", {**ROLL, "barcode": ""})
    assert from_rolls(owner)["unclear"] == 1 and len(library(owner)) == 2


def both(owner):
    """The library as an invoice leaves it: the same colour as a refill and with a spool, each with the shop's barcode."""
    refill = make(owner, "/api/filament-library", {**GREY, "barcode": "BIJVUL1"})
    spool = make(owner, "/api/filament-library", {**GREY, "sku": "A00-D0-1.75-1000-SPL", "refill": False, "filament_id": "10104", "barcode": "METSPOOL1"})
    return refill, spool


def choose(owner, choices, query=""):
    return owner.post(f"/api/filament-library/from-rolls{query}", json={"choices": choices}, headers=H)


def roll_of(owner, roll):
    return next(r for r in owner.get("/api/spools").get_json() if r["id"] == roll["id"])


def test_a_roll_that_fits_two_entries_is_listed_with_the_entries_it_could_be(owner):
    refill, spool = both(owner)
    roll = make(owner, "/api/spools", {**ROLL, "barcode": ""})
    dry = from_rolls(owner, "?dry_run=1")
    assert dry["unclear"] == 1 and len(dry["unclear_rolls"]) == 1
    [offer] = dry["unclear_rolls"]
    assert (offer["id"], offer["brand"], offer["colour"], offer["barcode"], float(offer["price"]), float(offer["remaining_g"])) == (roll["id"], "Bambu Lab", "Grijs", "", 9.08, 640.0)
    assert {(c["id"], c["refill"], c["sku"], c["filament_id"], c["barcode"]) for c in offer["candidates"]} == {
        (refill["id"], True, GREY["sku"], "10103", "BIJVUL1"), (spool["id"], False, "A00-D0-1.75-1000-SPL", "10104", "METSPOOL1")}
    assert offer["taggable"] is True and all("notes" not in c for c in offer["candidates"]) and roll_of(owner, roll)["barcode"] == ""       # only read


def test_a_roll_that_is_clear_is_not_listed(owner):
    both(owner)
    make(owner, "/api/spools", {**ROLL, "barcode": "METSPOOL1"})                                  # the barcode says which one it is
    done = from_rolls(owner)
    assert (done["unclear"], done["tagged"], done["unclear_rolls"]) == (0, 0, [])


def test_choosing_what_a_roll_is_completes_that_entry_and_gives_the_roll_its_barcode(owner):
    refill, spool = both(owner)
    roll = make(owner, "/api/spools", {**ROLL, "barcode": ""})
    done = choose(owner, {roll["id"]: spool["id"]}).get_json()
    assert (done["updated"], done["unclear"], done["tagged"], done["unclear_rolls"]) == (1, 0, 1, [])
    mine = roll_of(owner, roll)
    assert (mine["barcode"], mine["remaining_g"], mine["price"], mine["notes"]) == ("METSPOOL1", "640.0", "9.08", "kast")       # only the barcode changed
    chosen, other = (next(e for e in library(owner) if e["id"] == i["id"]) for i in (spool, refill))
    assert (chosen["print_temp_c"], chosen["colour_hex"]) == (220, "#9e9e9e") and (other["print_temp_c"], other["colour_hex"]) == (None, "")
    assert len(library(owner)) == 2
    again = from_rolls(owner)                                                                     # settled for good: the barcode says which one it is
    assert (again["unclear"], again["unchanged"], again["tagged"]) == (0, 1, 0)
    assert owner.get("/api/spools/stock").get_json()["groups"][0]["key"] == "barcode:METSPOOL1"


def test_a_dry_run_with_a_choice_reports_it_and_writes_nothing(owner):
    refill, spool = both(owner)
    roll = make(owner, "/api/spools", {**ROLL, "barcode": ""})
    dry = choose(owner, {roll["id"]: refill["id"]}, "?dry_run=1").get_json()
    assert (dry["dry_run"], dry["tagged"], dry["updated"]) == (True, 1, 1)
    assert roll_of(owner, roll)["barcode"] == "" and all(e["print_temp_c"] is None for e in library(owner))


def test_a_choice_that_does_not_fit_is_refused_and_nothing_changes(owner):
    refill, spool = both(owner)
    red = make(owner, "/api/filament-library", {**GREY, "colour": "Rood", "sku": "", "filament_id": "", "barcode": ""})
    roll = make(owner, "/api/spools", {**ROLL, "barcode": ""})
    before = library(owner)
    for choices in ({roll["id"]: red["id"]},                                                      # an entry the roll cannot be
                    {roll["id"]: "no-such-entry"},
                    {"no-such-roll": spool["id"]},                                                # a roll that is not in the list
                    {roll["id"]: 7}, ["x"]):                                                      # not a map of ids
        res = choose(owner, choices)
        assert res.status_code == 400 and "past niet bij deze rol" in res.get_json()["error"], (choices, res.status_code, res.get_json())
    assert roll_of(owner, roll)["barcode"] == "" and library(owner) == before


def test_a_roll_that_has_its_own_barcode_or_belongs_to_spoolman_keeps_it(owner):
    refill, spool = both(owner)
    own = make(owner, "/api/spools", {**ROLL, "barcode": "EIGEN-1"})                              # typed or scanned: not the library's to replace
    mirrored = make(owner, "/api/spools", {**ROLL, "barcode": "", "colour": "Grijs "})
    with owner.application.extensions["pool"].connection() as conn:
        conn.execute("UPDATE filament_spools SET spoolman_id = 9 WHERE id = %s", (mirrored["id"],))
    dry = from_rolls(owner, "?dry_run=1")
    assert {o["id"]: o["taggable"] for o in dry["unclear_rolls"]} == {own["id"]: False, mirrored["id"]: False}         # the dialog is told
    done = choose(owner, {own["id"]: spool["id"], mirrored["id"]: spool["id"]}).get_json()
    assert done["tagged"] == 0
    assert (roll_of(owner, own)["barcode"], roll_of(owner, mirrored)["barcode"]) == ("EIGEN-1", "")


def test_a_choice_that_stopped_fitting_while_choosing_never_adds_an_entry(owner):
    refill = make(owner, "/api/filament-library", GREY)
    spool = make(owner, "/api/filament-library", {**GREY, "sku": "A00-D0-1.75-1000-SPL", "refill": False, "filament_id": "10104"})
    first = make(owner, "/api/spools", {**ROLL, "barcode": "X1"})
    second = make(owner, "/api/spools", {**ROLL, "barcode": "X1"})                                # the same barcode, chosen as the other entry
    done = choose(owner, {first["id"]: spool["id"], second["id"]: refill["id"]}).get_json()       # the first one gives the spool entry the barcode X1
    assert len(library(owner)) == 2 and (done["unclear"], done["added"]) == (1, 0)
    assert next(e for e in library(owner) if e["id"] == spool["id"])["barcode"] == "X1"


def test_a_roll_that_fits_one_entry_is_never_given_a_barcode_unasked(owner):
    make(owner, "/api/filament-library", {**GREY, "barcode": "BIJVUL1"})                         # the only entry of this filament, with a barcode
    roll = make(owner, "/api/spools", {**ROLL, "barcode": ""})
    for choices in ({}, {"choices": {}}):
        done = owner.post("/api/filament-library/from-rolls", json=choices, headers=H).get_json()
        assert (done["tagged"], done["unclear"]) == (0, 0) and roll_of(owner, roll)["barcode"] == ""         # a roll changes only when the owner chose


def test_a_roll_without_a_choice_is_only_read(owner):
    refill, spool = both(owner)
    roll = make(owner, "/api/spools", {**ROLL, "barcode": ""})
    before = owner.get("/api/spools").get_json()
    done = choose(owner, {}).get_json()
    assert (done["unclear"], done["tagged"], len(done["unclear_rolls"])) == (1, 0, 1)
    assert owner.get("/api/spools").get_json() == before and roll_of(owner, roll)["barcode"] == ""


# --- no filament twice ------------------------------------------------------------------------------------------------

PLUM = {"brand": "Bambu Lab", "product_type": "Matte", "material": "PLA", "colour": "Pruim", "roll_weight_g": 1000, "diameter_mm": "1.75"}


def refused(res, fragment="al in de bibliotheek"):
    assert res.status_code == 409 and fragment in res.get_json()["error"], res.get_json()


@pytest.mark.parametrize("change", [
    {"sku": " a00-d0-1.75-1000-splfree "},                                         # the same SKU, however it is typed
    {"sku": "", "barcode": "", "filament_id": "10103", "colour": "anders"},         # the same supplier ID of the same kind
    {"sku": "", "filament_id": "", "brand": "BAMBU LAB", "colour": " grijs "},      # the same name, weight and diameter
])
def test_typing_in_a_filament_that_is_already_there_is_refused(owner, change):
    make(owner, "/api/filament-library", GREY)
    refused(owner.post("/api/filament-library", json={**GREY, **change}, headers={**H, **NL}))
    assert len(library(owner)) == 1


def test_the_same_barcode_is_the_same_filament_even_under_another_name(owner):
    make(owner, "/api/filament-library", {**PLUM, "barcode": "4300"})
    refused(owner.post("/api/filament-library", json={**PLUM, "colour": "Plum", "barcode": " 4300 "}, headers={**H, **NL}))


def test_what_differs_in_refill_weight_or_diameter_is_another_filament(owner):
    make(owner, "/api/filament-library", PLUM)
    for change in ({"refill": True}, {"roll_weight_g": 500}, {"diameter_mm": "2.85"}, {"colour": "Ivoor"}, {"brand": "Sunlu"}):
        make(owner, "/api/filament-library", {**PLUM, **change})
    assert len(library(owner)) == 6


def test_a_change_that_makes_an_entry_a_copy_of_another_is_refused_but_other_changes_are_fine(owner):
    a = make(owner, "/api/filament-library", PLUM)
    b = make(owner, "/api/filament-library", {**PLUM, "colour": "Ivoor"})
    assert owner.patch(f"/api/filament-library/{b['id']}", json={"notes": "x", "price": "9"}, headers=H).status_code == 200
    refused(owner.patch(f"/api/filament-library/{b['id']}", json={"colour": "pruim"}, headers={**H, **NL}))
    assert owner.patch(f"/api/filament-library/{a['id']}", json={"colour": "Pruim", "notes": "own"}, headers=H).status_code == 200      # itself is no clash
    assert {e["colour"] for e in library(owner)} == {"Pruim", "Ivoor"}


def test_an_entry_that_was_already_a_copy_before_can_still_be_edited(owner, app):
    from tests.conftest import connect
    a = make(owner, "/api/filament-library", PLUM)
    with connect(app.config["APP_CONFIG"].database_path, autocommit=True) as conn:       # as an older release may have left it
        conn.execute("INSERT INTO filament_library (brand, product_type, material, colour, roll_weight_g, diameter_mm) VALUES ('Bambu Lab', 'Matte', 'PLA', 'Pruim', 1000, 1.75)")
    assert owner.patch(f"/api/filament-library/{a['id']}", json={"notes": "fine"}, headers=H).status_code == 200


def test_two_requests_at_once_for_the_same_filament_make_one_entry(owner, app):
    from concurrent.futures import ThreadPoolExecutor

    def post(_):
        client = app.test_client()
        client.set_cookie("pp_session", owner.get_cookie("pp_session").value)
        return client.post("/api/filament-library", json=PLUM, headers=H).status_code
    with ThreadPoolExecutor(8) as pool:
        statuses = sorted(pool.map(post, range(8)))
    assert statuses == [201] + [409] * 7 and len(library(owner)) == 1


def test_an_import_or_sync_cannot_add_a_filament_twice_nor_turn_one_into_a_copy(owner, remote):
    make(owner, "/api/filament-library", PLUM)
    make(owner, "/api/filament-library", {**PLUM, "colour": "Ivoor", "barcode": "9"})
    doc = {"format": "printpricing-filament-library", "format_version": 1, "filaments": [{**PLUM, "price": "5"}, {**PLUM, "colour": "pruim", "price": "6"}]}
    done = owner.post("/api/filament-library/import", json=doc, headers=H).get_json()
    assert (done["added"], done["updated"]) == (0, 2) and len(library(owner)) == 2           # both lines are the one existing entry
    assert {e["price"] for e in library(owner)} == {"6.00", None}
    bad = {**doc, "filaments": [{**PLUM, "barcode": "9"}]}                                    # would give the first entry the barcode of the second
    for path in ("/api/filament-library/import?dry_run=1", "/api/filament-library/import"):
        res = owner.post(path, json=bad, headers={**H, **NL})
        assert res.status_code == 400 and "Regel 1" in res.get_json()["error"] and "al in de bibliotheek" in res.get_json()["error"]
    remote.reply = shared(*bad["filaments"])
    assert owner.post("/api/filament-library/sync", headers=H).status_code == 400
    assert {e["barcode"] for e in library(owner)} == {"", "9"}


def test_an_invoice_line_that_is_a_filament_typed_in_before_completes_it_instead_of_adding_it_again(owner):
    mine = make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "refill": True,
                                                 "roll_weight_g": 1000, "diameter_mm": "1.75", "print_temp_c": 215, "notes": "mijn"})
    lines = lines_of(owner)
    res = owner.post("/api/filament-library/invoice/apply", json={"lines": [lines[0], lines[0]]}, headers=H).get_json()
    assert (res["added"], res["updated"], res["unchanged"]) == (0, 1, 1)
    [row] = library(owner)
    assert row["id"] == mine["id"] and (row["sku"], row["filament_id"], row["barcode"], row["price"]) == ("A00-D0-1.75-1000-SPLFREE", "10103", "43000000000001", "19.32")
    assert (row["print_temp_c"], row["notes"]) == (215, "mijn")                                # what was entered stays


def invoice_lines(owner):
    return upload(owner, invoice_pdf()).get_json()["lines"]


def test_an_invoice_is_read_with_its_colours_in_english(owner):
    lines = invoice_lines(owner)
    assert [line["colour"] for line in lines] == ["Gray", "Red", "Plum"]                              # the invoice says Grijs, Rood, Pruim
    assert [line["filament_id"] for line in lines] == ["10103", "10200", "11204"] and len(library(owner)) == 0


def test_an_invoice_line_is_the_filament_the_library_already_has_under_the_other_language(owner):
    """A filament made from SpoolmanDB is "Gray"; the invoice says "Grijs". Without this the import would add "Grijs" next to it."""
    for name in ("Gray", "Grijs"):                                                                    # an English entry, and a Dutch one from an earlier invoice
        mine = make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": name, "refill": True,
                                                     "roll_weight_g": 1000, "diameter_mm": "1.75", "print_temp_c": 215, "notes": "mijn"})
        line = next(l for l in invoice_lines(owner) if l["filament_id"] == "10103")
        assert line["library_id"] == mine["id"], name                                                  # the preview says it is known
        res = owner.post("/api/filament-library/invoice/apply", json={"lines": [line]}, headers=H).get_json()
        assert (res["added"], res["updated"], res["unchanged"]) == (0, 1, 0), name
        [row] = library(owner)
        assert row["id"] == mine["id"] and row["colour"] == name, name                                 # it keeps the name it has: nothing is renamed
        assert (row["sku"], row["filament_id"], row["barcode"], row["price"], row["print_temp_c"], row["notes"]) == \
            ("A00-D0-1.75-1000-SPLFREE", "10103", "43000000000001", "19.32", 215, "mijn"), name        # and gets what it lacked
        owner.delete(f"/api/filament-library/{mine['id']}", headers=H)


def test_a_refill_and_a_roll_with_a_spool_stay_two_filaments_whatever_the_language(owner):
    make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Gray", "refill": False,
                                          "roll_weight_g": 1000, "diameter_mm": "1.75"})
    grey = next(l for l in invoice_lines(owner) if l["filament_id"] == "10103")                        # the invoice's grey is a refill
    assert grey["refill"] is True and grey["library_id"] is None
    res = owner.post("/api/filament-library/invoice/apply", json={"lines": [grey]}, headers=H).get_json()
    assert (res["added"], res["updated"]) == (1, 0) and len(library(owner)) == 2


def test_a_line_sent_in_dutch_is_stored_in_english_and_the_same_filament_twice_is_added_once(owner):
    lines = invoice_lines(owner)
    dutch = {**lines[1], "colour": "Rood"}                                                             # a caller that did not go through the preview
    res = owner.post("/api/filament-library/invoice/apply", json={"lines": [dutch, {**dutch, "colour": "Red"}]}, headers=H).get_json()
    assert (res["added"], res["updated"], res["unchanged"]) == (1, 0, 1)
    assert [e["colour"] for e in library(owner)] == ["Red"]


def test_a_filament_added_by_one_line_is_found_by_the_next_line_under_its_other_name(owner):
    """Neither line has a SKU, ID or barcode, and their types and colours are spelled differently ("Basic" + "Grijs", and "Basic Gray" as a colour)."""
    base = {"brand": "Bambu Lab", "material": "PLA", "refill": False, "roll_weight_g": "1000", "diameter_mm": "1.75"}
    res = owner.post("/api/filament-library/invoice/apply", headers=H,
                     json={"lines": [{**base, "product_type": "Basic", "colour": "Grijs"}, {**base, "product_type": "", "colour": "Basic Gray"}]}).get_json()
    assert (res["added"], res["updated"], res["unchanged"]) == (1, 0, 1) and [e["colour"] for e in library(owner)] == ["Gray"]


def test_a_backup_with_the_same_filament_twice_is_refused(owner):
    make(owner, "/api/filament-library", PLUM)
    doc = owner.get("/api/backup", headers=H).get_json()
    doc["filament_library"].append({**doc["filament_library"][0], "colour": "PRUIM"})
    res = owner.post("/api/backup/restore", json=doc, headers={**H, **NL})
    assert res.status_code == 400 and "al in de bibliotheek" in res.get_json()["error"]
    assert len(library(owner)) == 1


# --- an entry already there is completed, not overwritten, by a roll ----------------------------------------------------

def test_a_roll_completes_the_entry_it_belongs_to_with_what_that_lacks(owner):
    make(owner, "/api/filament-library", {**GREY, "colour_hex": "#111111", "print_temp_c": 200})        # refill, with SKU, no barcode, no bed temperature
    make(owner, "/api/spools", {**ROLL, "refill": True, "add_to_library": True})                         # same name, weight and diameter
    [row] = library(owner)
    assert (row["barcode"], row["bed_temp_c"]) == ("555", 55)                                            # filled in
    assert (row["colour_hex"], row["print_temp_c"], row["price"], row["sku"]) == ("#111111", 200, "19.32", GREY["sku"])   # not overwritten


def test_a_roll_with_a_known_barcode_completes_that_entry(owner):
    make(owner, "/api/filament-library", {**PLUM, "barcode": "555"})
    make(owner, "/api/spools", {**ROLL, "colour": "Anders", "colour_hex": "#abcdef", "add_to_library": True})
    [row] = library(owner)
    assert (row["colour"], row["colour_hex"], row["print_temp_c"]) == ("Pruim", "#abcdef", 220)


def test_a_roll_that_could_be_a_refill_or_a_spool_changes_neither(owner):
    make(owner, "/api/filament-library", {**GREY, "refill": True, "sku": "A"})
    make(owner, "/api/filament-library", {**GREY, "refill": False, "sku": "B", "filament_id": "10103"})
    make(owner, "/api/spools", {**ROLL, "add_to_library": True})
    assert len(library(owner)) == 2 and {e["barcode"] for e in library(owner)} == {""}


def test_a_roll_from_the_shop_brings_its_filament_id_and_refill_to_the_library(owner):
    make(owner, "/api/spools", {**ROLL, "barcode": "43992833229019", "add_to_library": True, "library": {"filament_id": "10103", "refill": True}})
    [entry] = library(owner)
    assert (entry["filament_id"], entry["refill"], entry["barcode"]) == ("10103", True, "43992833229019")


def test_with_a_known_refill_the_roll_is_matched_exactly_and_completes_only_that_one(owner):
    make(owner, "/api/filament-library", {**GREY, "refill": True, "sku": "A", "filament_id": ""})
    spool = make(owner, "/api/filament-library", {**GREY, "refill": False, "sku": "B", "filament_id": ""})
    make(owner, "/api/spools", {**ROLL, "add_to_library": True, "library": {"filament_id": "10103", "refill": False}})
    assert {e["sku"]: (e["barcode"], e["filament_id"]) for e in library(owner)} == {"A": ("", ""), "B": ("555", "10103")} and spool


@pytest.mark.parametrize("extra", ["text", 5, ["x"], {"refill": "yes", "filament_id": 5}])
def test_what_the_form_adds_about_the_filament_is_never_trusted(owner, extra):
    make(owner, "/api/spools", {**ROLL, "add_to_library": True, "library": extra})
    [entry] = library(owner)
    assert entry["refill"] is False and entry["colour"] == "Grijs"
