"""A Bambu Lab invoice that also puts the rolls in the stock: one roll per piece bought, in English, with the Bambu Lab ID, the barcode and the price that was
paid; all or nothing; a second import is told by the order in the notes. The Spoolman side (the rolls go on as new spools) is in `test_spoolman.py`."""
from decimal import Decimal

from app import filament_library
from tests.bambu_invoices import invoice_pdf
from tests.test_auth_api import H
from tests.test_domain_api import owner  # noqa: F401  (fixture)
from tests.test_filament_library import library, lines_of, shop, upload  # noqa: F401  (fixtures and helpers)

ORDER = "EN000000000000000001"
NOTE = f"Bambu Lab bestelling {ORDER}"


def apply(owner, lines, **body):
    return owner.post("/api/filament-library/invoice/apply", json={"order_number": ORDER, "lines": lines, **body}, headers=H)


def with_rolls(lines, only=None):
    """Every line (or the ones named by colour) asks for as many rolls as were bought."""
    return [{**line, "rolls": line["quantity"]} if only is None or line["colour"] in only else line for line in lines]


def rolls(owner):
    return sorted(owner.get("/api/spools").get_json(), key=lambda r: (r["colour"], r["created_at"]))


def test_one_roll_per_piece_bought(owner):
    res = apply(owner, with_rolls(lines_of(owner))).get_json()
    assert (res["added"], res["rolls"]) == (3, 4) and res["spoolman"] is None             # Gray 1, Red 2, Plum 1: and no Spoolman to tell
    made = rolls(owner)
    assert [r["colour"] for r in made] == ["Gray", "Plum", "Red", "Red"]
    assert all(r["remaining_g"] == r["roll_weight_g"] and not r["archived"] for r in made)          # each starts full
    assert len(library(owner)) == 3                                                                 # the library is what it was: one entry per filament


def test_a_line_asks_for_its_own_number_of_rolls(owner):
    lines = lines_of(owner)
    lines[1]["rolls"] = 1                                                                           # two Red were bought, one goes on the shelf
    assert apply(owner, lines).get_json()["rolls"] == 1
    assert [r["colour"] for r in rolls(owner)] == ["Red"]


def test_roll_takes_english_colour_barcode_and_bambu_id(owner):
    apply(owner, with_rolls(lines_of(owner)))
    red, plum = (next(r for r in rolls(owner) if r["colour"] == c) for c in ("Red", "Plum"))
    assert (red["brand"], red["product_type"], red["material"], red["filament_id"], red["barcode"]) == ("Bambu Lab", "Basic", "PLA", "10200", "43000000000004")
    assert (Decimal(red["roll_weight_g"]), Decimal(red["diameter_mm"])) == (1000, Decimal("1.75"))
    assert (plum["product_type"], plum["material"], plum["filament_id"], plum["barcode"]) == ("Matte", "PLA", "11204", "43992833229019")
    lines = lines_of(owner)                                                                         # the invoice says "Rood"; the roll says what the preview said
    assert next(l for l in lines if l["filament_id"] == "10200")["colour"] == "Red"


def test_a_roll_takes_the_colour_code_and_temperatures_of_its_library_entry(owner):
    from tests.test_domain_api import make
    make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Red", "filament_id": "10200",
                                          "roll_weight_g": 1000, "diameter_mm": "1.75", "colour_hex": "#c12e1f", "print_temp_c": 220, "bed_temp_c": 55})
    apply(owner, with_rolls(lines_of(owner), only={"Red"}))
    red = rolls(owner)[0]
    assert (red["colour_hex"], red["print_temp_c"], red["bed_temp_c"]) == ("#c12e1f", 220, 55)


def test_roll_price_is_the_price_paid_excl_vat(owner):
    apply(owner, with_rolls(lines_of(owner)))
    got = {(r["colour"]): r["price"] for r in rolls(owner)}
    # 10.99 incl. VAT after the discount, one roll: 9.08 excl. VAT; Red: 24.84 for two, 12.42 each, 10.26 excl. VAT
    assert got == {"Gray": "9.08", "Plum": "9.08", "Red": "10.26"}
    assert {e["colour"]: e["price"] for e in library(owner)}["Red"] == "21.84"                      # the library keeps the list price excl. VAT


def test_the_price_is_worked_out_on_the_server_from_the_line_and_not_taken_from_the_browser(owner):
    lines = with_rolls(lines_of(owner), only={"Red"})
    lines[1]["paid"] = "0.01"
    lines[1]["price"] = "0.01"                                                                      # neither a price nor a `paid` the browser names is used
    apply(owner, lines)
    assert {r["price"] for r in rolls(owner)} == {"10.26"}


def test_roll_notes_name_the_order(owner):
    apply(owner, with_rolls(lines_of(owner)))
    notes = {r["colour"]: r["notes"] for r in rolls(owner)}
    assert notes == {"Gray": NOTE + " · bijvulling", "Plum": NOTE + " · bijvulling", "Red": NOTE}
    apply(owner, with_rolls(lines_of(owner), only={"Red"}), order_number="")
    assert any(r["notes"] == "" for r in rolls(owner))                                              # an import that names no order has nothing to name


def test_a_second_import_offers_no_rolls_by_default(owner):
    apply(owner, with_rolls(lines_of(owner)))
    again = upload(owner, invoice_pdf()).get_json()
    assert [(line["colour"], line["imported"]) for line in again["lines"]] == [("Gray", 1), ("Red", 2), ("Plum", 1)]
    assert "3 regels" in again["warnings"][0] and "uit" in again["warnings"][0]
    victim = next(r for r in rolls(owner) if r["colour"] == "Gray")
    owner.patch(f"/api/spools/{victim['id']}", json={"archived": True}, headers=H)
    assert next(l for l in upload(owner, invoice_pdf()).get_json()["lines"] if l["colour"] == "Gray")["imported"] == 1
    assert apply(owner, with_rolls(lines_of(owner))).get_json()["rolls"] == 4                       # switched on again by hand: it is the person's call


def test_an_edited_note_is_no_longer_told_by_the_guard(owner):
    apply(owner, with_rolls(lines_of(owner)))
    owner.patch(f"/api/spools/{next(r for r in rolls(owner) if r['colour'] == 'Gray')['id']}", json={"notes": "mijn eigen notitie"}, headers=H)
    counted = {l["colour"]: l["imported"] for l in upload(owner, invoice_pdf()).get_json()["lines"]}
    assert counted == {"Gray": 0, "Red": 2, "Plum": 1}                                              # the guard is a note, not a key: the person's own words win


def test_nothing_is_made_when_a_line_is_refused(owner):
    lines = with_rolls(lines_of(owner))
    lines[1]["rolls"] = 3                                                                           # three of the two that were bought
    res = apply(owner, lines)
    assert res.status_code == 400 and "Regel 2" in res.get_json()["error"]
    lines[1]["rolls"] = -1
    assert apply(owner, lines).status_code == 400
    assert library(owner) == [] and rolls(owner) == []


def test_the_cap_is_checked_before_anything_is_written(owner, monkeypatch):
    monkeypatch.setattr(filament_library, "BULK_MAX_ROLLS", 3)
    res = apply(owner, with_rolls(lines_of(owner)))                                                 # four in all
    assert res.status_code == 400 and "3" in res.get_json()["error"]
    assert library(owner) == [] and rolls(owner) == []


def test_library_and_rolls_are_written_in_one_transaction(owner, monkeypatch):
    real, calls = filament_library.insert_rolls, []

    def failing(conn, values, count):
        calls.append(count)
        if len(calls) == 2:
            raise RuntimeError("the second line fails halfway")
        return real(conn, values, count)

    monkeypatch.setattr(filament_library, "insert_rolls", failing)
    assert apply(owner, with_rolls(lines_of(owner))).status_code == 500                            # the app answers an unexpected error with a 500, never with half the invoice
    monkeypatch.setattr(filament_library, "insert_rolls", real)
    assert library(owner) == [] and rolls(owner) == []                                              # neither the first line's entry and rolls nor the second's


def test_a_notification_on_a_kind_is_taken_over_by_the_new_rolls(owner):
    from tests.test_domain_api import make
    make(owner, "/api/spools", {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Red", "barcode": "43000000000004",
                                "roll_weight_g": 1000, "price": 10, "remaining_g": 100, "notify_low": True})
    apply(owner, with_rolls(lines_of(owner), only={"Red"}))
    assert [r["notify_low"] for r in rolls(owner)] == [True, True, True]                            # the kind is watched, so are its new rolls
