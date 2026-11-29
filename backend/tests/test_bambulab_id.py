"""The Bambu Lab ID (the shop's number for a colour, "10204" is Hot Pink): on the roll, from the library, and in Spoolman's extra field `bambulab_id` on filaments and spools.

Spoolman is a stand-in (`tests/test_spoolman.py`); a test never reaches a real one. What each test pins is written as the sentence it must keep true.
"""
import json

from app import filament_library
from tests.test_auth_api import H
from tests.test_domain_api import make, owner  # noqa: F401  (fixture)
from tests.test_spoolman import grey_spool, hand_roll, push, push_rolls, rolls, server, spool, stand_in, sync  # noqa: F401  (fixtures and helpers)

FIELD = {"key": "bambulab_id", "field_type": "text"}
PINK = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Hot Pink", "filament_id": "10204", "roll_weight_g": 1000, "diameter_mm": "1.75"}
YELLOW = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Geel", "filament_id": "10400", "roll_weight_g": 1000, "diameter_mm": "1.75"}
GRAY = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "filament_id": "10103", "roll_weight_g": 1000, "diameter_mm": "1.75"}
VENDOR = {"id": 5, "name": "Bambu Lab"}


def has_fields(server, *, filament=True, spool_=True, kind="text"):
    """Spoolman with the extra field `bambulab_id` on the filament and / or the spool, as the owner makes it in Spoolman's settings."""
    field = {**FIELD, "field_type": kind}
    server.fields = {"filament": [field] if filament else [], "spool": [field] if spool_ else []}


def filament(number, name, **values):
    return {"id": number, "name": name, "material": "PLA", "vendor": VENDOR, "extra": {}, **values}


def encoded(text) -> str:
    return json.dumps(text)


# --- what counts as a Bambu Lab ID ------------------------------------------------------------------------------------

def test_only_a_plain_number_of_bambu_lab_is_a_bambu_lab_id():
    assert filament_library.shop_id("Bambu Lab", "10204") == "10204"
    assert filament_library.shop_id(" bambu lab ", " 10204 ") == "10204"
    assert filament_library.shop_id("Prusament", "10204") == ""                 # another supplier's number is not Bambu Lab's
    assert filament_library.shop_id("Bambu Lab", "A00-K0") == ""                # the RFID article code is not the shop's number
    assert filament_library.shop_id("Bambu Lab", "") == "" and filament_library.shop_id("Bambu Lab", None) == ""


def test_the_library_gives_the_id_of_a_filament_in_either_language_and_never_guesses():
    rows = [{**filament_library.BLANK, **GRAY}, {**filament_library.BLANK, **YELLOW}, {**filament_library.BLANK, **YELLOW, "refill": True}]
    roll = {"brand": "Bambu Lab", "product_type": "", "material": "PLA", "colour": "Yellow", "barcode": ""}
    assert filament_library.id_for(rows, roll) == "10400"                       # "Basic Geel" is "Yellow"; a refill and a spool share the number
    assert filament_library.id_for(rows, {**roll, "colour": "Gray"}) == "10103"
    assert filament_library.id_for(rows, {**roll, "colour": "Purple"}) == ""
    assert filament_library.id_for(rows, {**roll, "brand": "Prusament"}) == ""
    assert filament_library.id_for([*rows, {**filament_library.BLANK, **YELLOW, "filament_id": "10401"}], roll) == ""        # two numbers fit: not clear which


# --- the library to Spoolman -----------------------------------------------------------------------------------------

def test_a_filament_that_is_made_in_spoolman_has_the_id_when_spoolman_has_the_field(owner, server):
    has_fields(server)
    make(owner, "/api/filament-library", PINK)
    res = push(owner).get_json()
    assert res["created"] == 1 and res["no_field"] == []
    made = server.created[-1][1]
    assert made["extra"] == {"bambulab_id": encoded("10204")}                   # Spoolman keeps every extra value as JSON text


def test_a_field_that_holds_whole_numbers_gets_a_number(owner, server):
    has_fields(server, kind="integer")
    make(owner, "/api/filament-library", PINK)
    push(owner)
    assert server.created[-1][1]["extra"] == {"bambulab_id": "10204"}


def test_without_the_field_nothing_is_sent_and_the_push_says_where_it_is_missing(owner, server):
    make(owner, "/api/filament-library", PINK)
    res = push(owner).get_json()
    assert res["created"] == 1 and res["no_field"] == ["filament", "spool"] and "extra" not in server.created[-1][1]
    has_fields(server, spool_=False)
    assert push(owner, dry=True).get_json()["no_field"] == ["spool"]


def test_a_spoolman_without_extra_fields_is_not_an_error(owner, server):
    server.fields_status = 404                                                  # an old Spoolman does not know the route
    make(owner, "/api/filament-library", PINK)
    res = push(owner)
    assert res.status_code == 200 and res.get_json()["created"] == 1 and res.get_json()["no_field"] == ["filament", "spool"]
    server.down = True
    assert push(owner).status_code == 502                                       # one that cannot be reached still is


def test_every_filament_spoolman_has_gets_its_id_and_one_that_has_an_id_keeps_it(owner, server):
    has_fields(server)
    server.vendors = [VENDOR]
    server.filaments = [filament(9, "Hot Pink"), filament(10, "Yellow", extra={"bambulab_id": encoded("10400")}),
                        filament(11, "Gray", extra={"bambulab_id": encoded("99999")}), filament(12, "Hot Pink", material="PETG")]
    for entry in (PINK, YELLOW, GRAY):
        make(owner, "/api/filament-library", entry)
    plan = push(owner, dry=True).get_json()
    assert (plan["created"], plan["existing"], plan["completed"]) == (0, 3, 1) and server.extra_patches == []          # a dry run changes nothing
    res = push(owner).get_json()
    assert res["completed"] == 1 and res["without"] == 1                       # the PETG one is nobody's: the library knows no ID for it
    assert server.extra_patches == [("filament", 9, {"bambulab_id": encoded("10204")})]
    assert [f["extra"] for f in server.filaments] == [{"bambulab_id": encoded("10204")}, {"bambulab_id": encoded("10400")}, {"bambulab_id": encoded("99999")}, {}]
    assert push(owner).get_json()["completed"] == 0 and len(server.extra_patches) == 1             # and the next run has nothing left to do


def test_the_other_extra_fields_of_a_filament_survive_whichever_way_spoolman_treats_a_patch(owner, server):
    has_fields(server)
    server.vendors = [VENDOR]
    server.replace_extra = True                                                 # an earlier Spoolman replaces all of `extra`
    server.filaments = [filament(9, "Hot Pink", extra={"colour_family": encoded("pink")})]
    make(owner, "/api/filament-library", PINK)
    push(owner)
    assert server.extra_patches[0][2] == {"colour_family": encoded("pink"), "bambulab_id": encoded("10204")}
    assert server.filaments[0]["extra"] == {"colour_family": encoded("pink"), "bambulab_id": encoded("10204")}


def test_the_same_id_is_one_filament_even_under_another_name(owner, server):
    has_fields(server)
    server.vendors = [VENDOR]
    server.filaments = [filament(9, "Fuchsia", extra={"bambulab_id": encoded("10204")})]
    make(owner, "/api/filament-library", PINK)
    res = push(owner).get_json()
    assert (res["created"], res["existing"]) == (0, 1) and server.created == []        # the number says it is the filament, whatever Spoolman calls it


def test_the_spools_of_those_filaments_get_the_id_too(owner, server):
    has_fields(server)
    server.vendors = [VENDOR]
    pink = filament(9, "Hot Pink")
    server.filaments = [pink]
    server.spools = [{"id": 7, "archived": False, "filament": pink, "extra": {}},
                     {"id": 8, "archived": True, "filament": pink, "extra": {}},
                     {"id": 9, "archived": False, "filament": pink, "extra": {"bambulab_id": encoded("1")}},
                     {"id": 10, "archived": False, "filament": filament(77, "Unknown"), "extra": {}}]
    make(owner, "/api/filament-library", PINK)
    plan = push(owner, dry=True).get_json()
    assert (plan["completed"], plan["spools"]) == (1, 1) and server.extra_patches == []
    res = push(owner).get_json()
    assert (res["completed"], res["spools"]) == (1, 1)
    assert server.extra_patches == [("filament", 9, {"bambulab_id": encoded("10204")}), ("spool", 7, {"bambulab_id": encoded("10204")})]     # not the archived one, not the one that has an ID


def test_spools_are_left_alone_when_spoolman_has_no_field_for_them(owner, server):
    has_fields(server, spool_=False)
    server.vendors = [VENDOR]
    pink = filament(9, "Hot Pink")
    server.filaments = [pink]
    server.spools = [{"id": 7, "archived": False, "filament": pink, "extra": {}}]
    make(owner, "/api/filament-library", PINK)
    assert push(owner).get_json()["spools"] == 0
    assert [kind for kind, _, _ in server.extra_patches] == ["filament"]


def test_a_big_job_goes_over_in_runs(owner, server, monkeypatch):
    from app import spoolman
    monkeypatch.setattr(spoolman, "MAX_CREATED", 1)
    has_fields(server)
    server.vendors = [VENDOR]
    server.filaments = [filament(9, "Hot Pink"), filament(10, "Yellow")]
    make(owner, "/api/filament-library", PINK)
    make(owner, "/api/filament-library", YELLOW)
    assert push(owner).get_json()["left"] == 1
    assert push(owner).get_json()["left"] == 0 and all(f["extra"] for f in server.filaments)


# --- the rolls to Spoolman ------------------------------------------------------------------------------------------

def test_a_roll_with_an_id_makes_a_filament_and_a_spool_that_have_it(owner, server):
    has_fields(server)
    hand_roll(owner, colour="Hot Pink", barcode="", bambulab_id="10204")
    assert push_rolls(owner).get_json()["created"] == 1
    assert server.created[-1][1]["extra"] == {"bambulab_id": encoded("10204")}
    assert server.made[0]["extra"] == {"bambulab_id": encoded("10204")}


def test_a_roll_without_one_takes_the_librarys_when_it_is_pushed_and_keeps_it(owner, server):
    has_fields(server)
    roll = hand_roll(owner, colour="Hot Pink", barcode="")                      # made before the library knew the filament
    assert roll["bambulab_id"] == ""
    make(owner, "/api/filament-library", PINK)
    assert push_rolls(owner).get_json()["created"] == 1
    assert server.made[0]["extra"] == {"bambulab_id": encoded("10204")}
    assert [r for r in owner.get("/api/spools").get_json() if r["id"] == roll["id"]][0]["bambulab_id"] == "10204"


def test_a_spool_is_made_without_extra_where_spoolman_has_no_field(owner, server):
    hand_roll(owner, colour="Hot Pink", barcode="", bambulab_id="10204")
    push_rolls(owner)
    assert "extra" not in server.made[0] and "extra" not in server.created[-1][1]


# --- the sync ------------------------------------------------------------------------------------------------------

def test_a_sync_brings_the_id_of_the_spool_or_else_of_its_filament_into_the_roll(owner, server):
    server.spools = [spool(1, extra={"bambulab_id": encoded("10204")}), spool(2, extra={"bambulab_id": encoded("10400")}), spool(3), spool(4, extra={"bambulab_id": "10103"}),
                     spool(5, extra={"bambulab_id": "not json"}), spool(6, extra={"bambulab_id": "true"})]
    server.spools[1]["extra"] = {"bambulab_id": encoded("10401")}              # the spool's own value counts before its filament's
    sync(owner)
    ids = {n: r["bambulab_id"] for n, r in rolls(owner).items()}
    assert ids == {1: "10204", 2: "10401", 3: "", 4: "10103", 5: "", 6: ""}    # a number field's value is read as the number; what is no text or number is no ID


def test_a_roll_typed_in_here_keeps_its_id_when_it_becomes_a_spool_that_has_none(owner, server):
    mine = hand_roll(owner, bambulab_id="10204")
    server.spools = [grey_spool(1)]
    assert sync(owner).get_json()["linked"] == 1
    assert rolls(owner)[1]["id"] == mine["id"] and rolls(owner)[1]["bambulab_id"] == "10204"


def test_spoolmans_id_counts_when_it_has_one_and_a_later_sync_follows_it(owner, server):
    hand_roll(owner, bambulab_id="10204")
    server.spools = [grey_spool(1, extra={"bambulab_id": encoded("10205")})]
    sync(owner)
    assert rolls(owner)[1]["bambulab_id"] == "10205"
    server.spools[0]["filament"]["extra"] = {}                                  # cleared in Spoolman: a mirrored roll is Spoolman's, so it is cleared here too
    sync(owner)
    assert rolls(owner)[1]["bambulab_id"] == ""


def test_a_roll_that_spoolman_owns_cannot_be_given_another_id_here(owner, server):
    server.spools = [spool(1)]
    sync(owner)
    roll = rolls(owner)[1]
    res = owner.patch(f"/api/spools/{roll['id']}", json={"bambulab_id": "10204"}, headers=H)
    assert res.status_code == 409


# --- rolls that are added here ---------------------------------------------------------------------------------------

def new_roll(owner, **values):
    return make(owner, "/api/spools", {"brand": "Bambu Lab", "material": "PLA", "colour": "Yellow", "roll_weight_g": 1000, "price": 19.5, "remaining_g": 1000, **values})


def test_a_new_bambu_lab_roll_takes_the_id_the_library_knows(owner):
    make(owner, "/api/filament-library", YELLOW)
    assert new_roll(owner)["bambulab_id"] == "10400"                           # the roll says "Yellow", the library "Geel"
    assert new_roll(owner, bambulab_id="10999")["bambulab_id"] == "10999"      # what is typed is kept
    assert new_roll(owner, brand="Prusament")["bambulab_id"] == ""
    assert new_roll(owner, colour="Purple")["bambulab_id"] == ""


def test_every_roll_of_a_batch_has_the_id(owner):
    make(owner, "/api/filament-library", YELLOW)
    res = owner.post("/api/spools", json={"brand": "Bambu Lab", "material": "PLA", "colour": "Yellow", "roll_weight_g": 1000, "price": 19.5, "remaining_g": 1000,
                                          "count": 3}, headers=H)
    assert res.status_code == 201
    assert [r["bambulab_id"] for r in owner.get("/api/spools").get_json()] == ["10400"] * 3


def test_an_older_client_that_knows_no_such_field_still_adds_a_roll(owner):
    res = owner.post("/api/spools", json={"brand": "Eigen", "roll_weight_g": 1000, "price": 1, "remaining_g": 1000}, headers=H)
    assert res.status_code == 201 and res.get_json()["bambulab_id"] == ""


def test_scanning_a_barcode_of_the_library_brings_the_id_and_a_delivery_has_it(owner):
    make(owner, "/api/filament-library", {**PINK, "barcode": "B-PINK", "price": "19.99"})
    found = owner.get("/api/spools/from-barcode?barcode=B-PINK").get_json()
    assert found["source"] == "library" and found["roll"]["bambulab_id"] == "10204"
    res = owner.post("/api/spools/bulk", json={"items": [{"barcode": "B-PINK", "count": 2}]}, headers=H)
    assert res.status_code == 201, res.get_json()
    assert [r["bambulab_id"] for r in owner.get("/api/spools").get_json()] == ["10204", "10204"]
    again = owner.get("/api/spools/from-barcode?barcode=B-PINK").get_json()      # the next scan finds a roll now, which has it
    assert again["source"] == "roll" and again["roll"]["bambulab_id"] == "10204"


def test_scanning_a_barcode_of_a_roll_brings_the_id_that_roll_has_even_when_the_library_does_not_know_it(owner):
    new_roll(owner, colour="Neon", barcode="B-NEON", bambulab_id="10999")
    found = owner.get("/api/spools/from-barcode?barcode=B-NEON").get_json()
    assert found["source"] == "roll" and found["roll"]["bambulab_id"] == "10999"


def test_a_roll_added_to_the_library_gives_it_its_id(owner):
    res = owner.post("/api/spools", json={"brand": "Bambu Lab", "material": "PLA", "colour": "Cobalt", "roll_weight_g": 1000, "price": 1, "remaining_g": 1000,
                                          "bambulab_id": "10600", "add_to_library": True}, headers=H)
    assert res.status_code == 201
    entry = [e for e in owner.get("/api/filament-library").get_json() if e["colour"] == "Cobalt"][0]
    assert entry["filament_id"] == "10600"


def test_the_id_is_in_a_backup_and_comes_back_and_an_older_file_without_it_restores_with_none(owner):
    roll = new_roll(owner, bambulab_id="10204")
    doc = owner.get("/api/backup").get_json()
    assert [r["bambulab_id"] for r in doc["spools"]] == ["10204"]
    assert owner.delete(f"/api/spools/{roll['id']}", headers=H).status_code in (200, 204)
    assert owner.post("/api/backup/restore", json=doc, headers=H).status_code == 200
    assert [r["bambulab_id"] for r in owner.get("/api/spools").get_json()] == ["10204"]
    for item in doc["spools"]:                                                  # a file made before the field existed
        del item["bambulab_id"]
    assert owner.post("/api/backup/restore", json=doc, headers=H).status_code == 200
    assert [r["bambulab_id"] for r in owner.get("/api/spools").get_json()] == [""]
