"""The Bambu Lab ID of a kind in stock, and what a colour in a sliced file is called (`filament_ids`): the roll's own ID first, else the library's, never stored,
and never a guess when a colour code belongs to more than one filament."""
import io

from app import filament_ids
from tests import printfiles as pf
from tests.test_auth_api import H
from tests.test_domain_api import make, owner  # noqa: F401  (fixture)

BASIC_GREY = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "filament_id": "10103",
              "sku": "A00-D0-1.75-1000-SPLFREE", "refill": True, "roll_weight_g": 1000, "diameter_mm": "1.75", "price": "19.32"}
ROLL = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Gray", "roll_weight_g": "1000", "price": "19.50", "remaining_g": "800"}


def stock(owner):
    return {(g["brand"], g["colour"]): g for g in owner.get("/api/spools/stock").get_json()["groups"]}


def sliced(*filaments):
    """A sliced 3MF with one plate that prints these filaments: `(type, colour, slicer code or "")`."""
    lines = "".join(f'<filament id="{n}" {f"tray_info_idx={chr(34)}{code}{chr(34)}" if code else ""} type="{kind}" color="{colour}" used_m="1.0" used_g="3.0"/>'
                    for n, (kind, colour, code) in enumerate(filaments, 1))
    info = ('<?xml version="1.0" encoding="UTF-8"?><config><plate><metadata key="index" value="1"/><metadata key="prediction" value="3600"/>'
            f"{lines}</plate></config>")
    return pf.zip_bytes({"3D/3dmodel.model": pf.model_3mf(), "Metadata/slice_info.config": info})


def identities(owner, *filaments):
    res = owner.post("/api/print-files", data={"file": (io.BytesIO(sliced(*filaments)), "plate.gcode.3mf")}, content_type="multipart/form-data", headers=H)
    assert res.status_code == 201
    plate = res.get_json()["analysis"]["plates"][0]
    again = owner.get(f"/api/print-files/{res.get_json()['id']}").get_json()["analysis"]["plates"][0]
    assert again == plate                                                  # the same answer when it is read again
    return [f.get("identity") for f in plate["filaments"]]


def who(colour, number, brand="Bambu Lab", line="Basic"):
    return {"colour": colour, "bambulab_id": number, "brand": brand, "product_type": line}


# --- the Bambu Lab ID of a kind in stock ----------------------------------------------------------------------------

def test_a_kind_in_stock_has_the_bambu_lab_id_its_rolls_hold(owner):
    make(owner, "/api/spools", {**ROLL, "bambulab_id": "10103"})
    make(owner, "/api/spools", {**ROLL, "brand": "Sunlu", "bambulab_id": "10103"})
    make(owner, "/api/spools", {**ROLL, "colour": "Red"})
    kinds = stock(owner)
    assert kinds[("Bambu Lab", "Gray")]["bambulab_id"] == "10103"
    assert kinds[("Sunlu", "Gray")]["bambulab_id"] == "10103"                              # what a roll holds is passed on as it is, whatever the brand
    assert kinds[("Bambu Lab", "Red")]["bambulab_id"] == ""


def test_a_kind_whose_rolls_have_none_takes_the_one_the_library_knows(owner):
    """A roll made before the field (or without it) has no ID; the library's entry for that filament says it, in either language of the colour."""
    make(owner, "/api/spools", ROLL)                                                      # made first: a new roll would be given the ID by the library itself
    make(owner, "/api/spools", {**ROLL, "brand": "Sunlu", "colour": "Gray"})
    make(owner, "/api/filament-library", BASIC_GREY)                                      # the library says "Grijs", the roll "Gray": one colour in two languages
    kinds = stock(owner)
    assert kinds[("Bambu Lab", "Gray")]["bambulab_id"] == "10103"
    assert kinds[("Sunlu", "Gray")]["bambulab_id"] == ""                                  # another brand: nothing to look up


def test_what_a_roll_holds_is_never_replaced_by_the_library(owner):
    make(owner, "/api/spools", {**ROLL, "bambulab_id": "10999"})
    make(owner, "/api/filament-library", BASIC_GREY)
    assert stock(owner)[("Bambu Lab", "Gray")]["bambulab_id"] == "10999"


def test_a_barcode_finds_the_entry_before_the_name_does(owner):
    make(owner, "/api/spools", {**ROLL, "colour": "Something else", "barcode": "EAN-9"})
    make(owner, "/api/filament-library", {**BASIC_GREY, "colour": "Lichtgrijs", "filament_id": "10104", "sku": "A00-D2", "barcode": "EAN-9"})
    assert stock(owner)[("Bambu Lab", "Something else")]["bambulab_id"] == "10104"


def test_entries_that_disagree_give_no_bambu_lab_id(owner):
    """Two different numbers for one name is the library not being sure, and so is the stock."""
    make(owner, "/api/spools", {**ROLL, "colour": "Red"})
    make(owner, "/api/filament-library", {**BASIC_GREY, "colour": "Red", "filament_id": "10200", "sku": "A00-R0-REFILL", "refill": True})
    make(owner, "/api/filament-library", {**BASIC_GREY, "colour": "Red", "filament_id": "10299", "sku": "A00-R0-SPOOL", "refill": False})
    assert stock(owner)[("Bambu Lab", "Red")]["bambulab_id"] == ""


def test_the_screen_of_a_calculation_gets_the_same_ids(owner):
    make(owner, "/api/spools", ROLL)
    make(owner, "/api/filament-library", BASIC_GREY)
    editor = {(g["brand"], g["colour"]): g["bambulab_id"] for g in owner.get("/api/model-editor").get_json()["stock"]["groups"]}
    assert editor == {("Bambu Lab", "Gray"): "10103"}


# --- what a colour in a sliced file is ----------------------------------------------------------------------------

def test_a_colour_is_the_roll_on_the_shelf_with_exactly_that_colour_and_material(owner):
    make(owner, "/api/spools", {**ROLL, "colour": "Jadewit", "colour_hex": "#FFFFFF", "bambulab_id": "10100"})   # the shelf says it in Dutch: the name comes back in English
    assert identities(owner, ("PLA", "#FFFFFF", "GFA00")) == [who("Jade White", "10100")]


def test_a_roll_without_an_id_takes_the_libraries_for_the_file_too(owner):
    make(owner, "/api/spools", {**ROLL, "colour": "Gray", "colour_hex": "#9e9e9e"})
    make(owner, "/api/filament-library", BASIC_GREY)
    assert identities(owner, ("PLA", "#9e9e9e", "GFA00")) == [who("Gray", "10103")]


def test_the_material_and_the_colour_have_to_be_the_same(owner):
    make(owner, "/api/spools", {**ROLL, "colour": "Jade White", "colour_hex": "#ffffff", "bambulab_id": "10100"})
    assert identities(owner, ("PETG", "#ffffff", "GFG00"), ("PLA", "#fefefe", "GFA00")) == [None, None]        # another material; a colour that is only close


def test_a_colour_that_two_filaments_share_is_not_identified(owner):
    """A black PLA Basic and a black PLA Matte have one colour code: which one the file means cannot be told, so it is not named."""
    make(owner, "/api/spools", {**ROLL, "colour": "Black", "colour_hex": "#000000", "bambulab_id": "10101"})
    make(owner, "/api/spools", {**ROLL, "product_type": "Matte", "colour": "Charcoal", "colour_hex": "#000000", "bambulab_id": "11101"})
    assert identities(owner, ("PLA", "#000000", "GFA00")) == [None]


def test_the_brand_of_the_slicers_profile_narrows_the_roll_down(owner):
    make(owner, "/api/spools", {**ROLL, "colour": "Black", "colour_hex": "#000000", "bambulab_id": "10101"})
    make(owner, "/api/spools", {**ROLL, "brand": "Sunlu", "product_type": "", "colour": "Dark", "colour_hex": "#000000"})
    assert identities(owner, ("PLA", "#000000", "")) == [None]                                          # no code: both rolls could be it
    assert identities(owner, ("PLA", "#000000", "GFA00")) == [who("Black", "10101")]
    assert identities(owner, ("PLA", "#000000", "GFL99")) == [None]                                     # a generic profile says nothing about a brand


def test_a_roll_of_another_brand_is_named_and_keeps_the_number_it_holds(owner):
    make(owner, "/api/spools", {**ROLL, "brand": "Sunlu", "product_type": "", "colour": "Dark", "colour_hex": "#101010", "bambulab_id": "10101"})
    make(owner, "/api/spools", {**ROLL, "brand": "Sunlu", "product_type": "", "colour": "Fog", "colour_hex": "#202020"})
    make(owner, "/api/filament-library", {**BASIC_GREY, "brand": "Sunlu", "colour": "Fog", "filament_id": "10103", "sku": "S-1"})      # a number in the library is Bambu Lab's only
    assert identities(owner, ("PLA", "#101010", ""), ("PLA", "#202020", "")) == [who("Dark", "10101", "Sunlu", ""), who("Fog", "", "Sunlu", "")]


def test_the_library_answers_when_the_shelf_has_nothing(owner):
    make(owner, "/api/filament-library", {**BASIC_GREY, "colour": "Gray", "colour_hex": "#9e9e9e"})
    assert identities(owner, ("PLA", "#9e9e9e", "")) == [who("Gray", "10103")]
    assert identities(owner, ("PETG", "#9e9e9e", "")) == [None]                                         # the same colour code in another material is another filament
    make(owner, "/api/filament-library", {**BASIC_GREY, "brand": "Sunlu", "colour": "Haze", "colour_hex": "#303030", "filament_id": "10555", "sku": "S-2"})
    assert identities(owner, ("PLA", "#303030", "")) == [who("Haze", "", "Sunlu")]                       # named, but another supplier's number is not a Bambu Lab ID


def test_spoolmandb_names_a_bambu_colour_that_only_one_filament_has(owner):
    """Nothing on the shelf or in the library: for a Bambu Lab profile SpoolmanDB says what ABS with colour 000000 is. A colour of several lines (white PLA) is not named."""
    assert identities(owner, ("ABS", "#000000", "GFB00"), ("PLA", "#ffffff", "GFA00")) == [who("Black", "", line=""), None]
    assert identities(owner, ("ABS", "#000000", "")) == [None]                                          # without a brand SpoolmanDB (hundreds of them) is not asked


def test_a_filament_without_a_colour_or_material_is_left_alone(owner):
    assert identities(owner, ("", "#000000", "GFB00"), ("ABS", "", "GFB00")) == [None, None]


def test_the_answer_is_never_stored(owner, app):
    from tests.conftest import connect
    make(owner, "/api/spools", {**ROLL, "colour": "Jade White", "colour_hex": "#ffffff"})
    assert identities(owner, ("PLA", "#ffffff", "GFA00"))[0]["colour"] == "Jade White"
    with connect(app.config["APP_CONFIG"].database_path) as conn:
        assert "identity" not in conn.execute("SELECT analysis FROM print_files").fetchone()[0]


def test_a_profile_code_says_a_brand_only_when_bambu_lab_ships_it():
    assert [filament_ids.brand_of(c) for c in ("GFA00", "gfb00", "GFG01", "GFL99", "GFB99", "P1234", "", None)] == ["Bambu Lab"] * 3 + [None] * 5
