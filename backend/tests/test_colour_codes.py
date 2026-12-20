"""The colour code of a kind in stock: its rolls' own, else the library's, else SpoolmanDB's, and none when it is not sure.

What each test pins is written as the sentence it must keep true.
"""
from app import colour_codes, filament_library
from tests.test_auth_api import H
from tests.test_domain_api import make, owner  # noqa: F401  (fixture)

ENTRY = {**filament_library.BLANK, "brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Geel", "colour_hex": "#F4EE2A"}
ROWS = [{"id": "a", "brand": "Bambu Lab", "name": "Gray", "material": "PLA", "hex": "8e9089"},
        {"id": "b", "brand": "Bambu Lab", "name": "Matte Black", "material": "PLA", "hex": "000000"},
        {"id": "c", "brand": "Bambu Lab", "name": "Matte Black", "material": "PLA", "hex": "111111"},
        {"id": "d", "brand": "Prusament", "name": "Gray", "material": "PLA", "hex": "aaaaaa"}]
KIND = {"brand": "Bambu Lab", "product_type": "", "material": "PLA", "colour": "Grijs"}


def test_the_library_comes_first_and_reads_a_dutch_name_as_the_english_one():
    assert colour_codes.lookup({**KIND, "colour": "Yellow"}, [ENTRY], ROWS) == ("#f4ee2a", "", "library")      # "Basic Geel" is "Yellow"; the code is written in lower case


def test_spoolmandb_answers_with_its_name_when_the_library_has_none():
    assert colour_codes.lookup(KIND, [], ROWS) == ("#8e9089", "Gray", "spoolmandb")
    assert colour_codes.lookup({**KIND, "brand": "Prusament"}, [], ROWS) == ("#aaaaaa", "Gray", "spoolmandb")      # the brand narrows it


def test_a_colour_that_two_entries_write_differently_has_no_code():
    assert colour_codes.lookup({**KIND, "product_type": "Matte", "colour": "Black"}, [], ROWS) == ("", "", "")
    assert colour_codes.lookup(KIND, [{**ENTRY, "colour": "Grijs", "colour_hex": "#111111"}, {**ENTRY, "colour": "Grijs", "colour_hex": "#222222"}], ROWS) == ("", "", "")
    assert colour_codes.lookup({**KIND, "colour": "Purple"}, [ENTRY], ROWS) == ("", "", "")                       # not known at all
    assert colour_codes.lookup({**KIND, "material": "PETG"}, [], ROWS) == ("", "", "")                            # another material is another filament
    assert colour_codes.lookup({**KIND, "colour": ""}, [], ROWS) == ("", "", "")


def test_the_stock_gives_every_kind_a_colour_code_and_a_roll_keeps_its_own(owner):
    own = make(owner, "/api/spools", {"brand": "Bambu Lab", "material": "PLA", "colour": "Black", "colour_hex": "#123ABC", "roll_weight_g": 1000, "price": 20, "remaining_g": 500})
    found = make(owner, "/api/spools", {"brand": "Bambu Lab", "material": "PLA", "colour": "Gray", "roll_weight_g": 1000, "price": 20, "remaining_g": 500})
    none = make(owner, "/api/spools", {"brand": "Home Brand", "material": "PLA", "colour": "Gray", "roll_weight_g": 1000, "price": 20, "remaining_g": 500})
    kinds = {g["spool_ids"][0]: g for g in owner.get("/api/spools/stock", headers=H).get_json()["groups"]}
    assert (kinds[own["id"]]["colour_code"], kinds[own["id"]]["colour_code_from"], kinds[own["id"]]["colour_hex"]) == ("#123abc", "roll", "#123abc")
    assert (kinds[found["id"]]["colour_code"], kinds[found["id"]]["colour_code_from"], kinds[found["id"]]["colour_name_en"]) == ("#8e9089", "spoolmandb", "Gray")
    assert kinds[found["id"]]["colour_hex"] == ""                    # what the rolls hold is never filled in: only `colour_code` is looked up
    assert kinds[none["id"]]["colour_code"] == "" and kinds[none["id"]]["colour_code_from"] == ""


def test_the_library_is_asked_before_spoolmandb_through_the_api(owner):
    make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "colour_hex": "#abcdef", "filament_id": "10103",
                                          "roll_weight_g": 1000, "diameter_mm": "1.75"})
    roll = make(owner, "/api/spools", {"brand": "Bambu Lab", "material": "PLA", "colour": "Gray", "roll_weight_g": 1000, "price": 20, "remaining_g": 500})
    kind = next(g for g in owner.get("/api/spools/stock", headers=H).get_json()["groups"] if g["spool_ids"] == [roll["id"]])
    assert (kind["colour_code"], kind["colour_code_from"]) == ("#abcdef", "library")
