"""Colours that a person picks in the library become one: in the library, among the rolls on the shelf, and (only while Spoolman is in use) in Spoolman.

Spoolman is a stand-in (`tests/test_spoolman.py`); a test never reaches a real one.
"""
import pytest
import requests

from tests.test_auth_api import H
from tests.test_bambulab_id import GRAY, PINK, VENDOR, YELLOW, encoded, filament
from tests.test_domain_api import make, owner  # noqa: F401  (fixture)
from tests.test_filament_names import colours, library, roll_colours, spool_on
from tests.test_spoolman import hand_roll, rolls, server, spool, stand_in, sync  # noqa: F401  (fixtures and helpers)
from tests.test_users import join_with_passkey, sql

GEEL = {**YELLOW, "filament_id": ""}                               # the same filament as YELLOW, without the shop's number
URL = "/api/filament-library/merge-colours"


def merge(client, ids, colour=None, dry=False):
    body = {"ids": ids, **({} if colour is None else {"colour": colour})}
    return client.post(URL + ("?dry_run=1" if dry else ""), json=body, headers=H)


def pair(owner, **second):
    """Two entries of one filament under two names: the older "Geel", the newer "Yellow"."""
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel"})
    two = make(owner, "/api/filament-library", {**GEEL, "colour": "Yellow", "product_type": "", **second})
    return one["id"], two["id"]


# --- without Spoolman -----------------------------------------------------------------------------------------------

def test_it_works_without_spoolman_and_the_list_comes_first(owner):
    one, two = pair(owner)
    plan = merge(owner, [one, two], dry=True).get_json()
    assert plan["colour"] == "Yellow" and plan["chosen"] == 2                           # the app proposes the English name
    assert plan["spoolman"] == {"enabled": False, "renamed": 0, "merged": 0, "moved": 0, "kept": 0, "left": 0}
    assert plan["library"] == {"renamed": 1, "merged": 0, "skipped": 0} and colours(owner) == ["Geel", "Yellow"]        # a list, nothing done
    done = merge(owner, [one, two], "Yellow")
    assert done.status_code == 200 and done.get_json()["changes"] == plan["changes"]       # what was shown is what was done
    assert colours(owner) == ["Yellow", "Yellow"]


def test_the_name_may_be_one_that_nobody_had(owner):
    one, two = pair(owner)
    merge(owner, [one, two], "  Zonnegeel  ")
    assert colours(owner) == ["Zonnegeel", "Zonnegeel"]


def test_the_rolls_on_the_shelf_get_the_name_and_become_one_kind(owner):
    one, two = pair(owner)
    geel = hand_roll(owner, product_type="", colour="Geel", barcode="")
    yellow = hand_roll(owner, product_type="", colour="Yellow", barcode="")
    gray = hand_roll(owner, product_type="", colour="Grijs", barcode="")
    other_brand = hand_roll(owner, brand="Prusament", product_type="", colour="Geel", barcode="")
    other_material = hand_roll(owner, material="PETG", product_type="", colour="Geel", barcode="")
    assert [g["roll_count"] for g in owner.get("/api/spools/stock").get_json()["groups"] if g["brand"] == "Bambu Lab" and g["material"] == "PLA" and g["colour"] != "Grijs"] == [1, 1]
    plan = merge(owner, [one, two], dry=True).get_json()
    assert plan["rolls"] == {"renamed": 1} and roll_colours(owner)[geel["id"]] == "Geel"
    merge(owner, [one, two], "Yellow")
    names = roll_colours(owner)
    assert (names[geel["id"]], names[yellow["id"]], names[gray["id"]]) == ("Yellow", "Yellow", "Grijs")
    assert (names[other_brand["id"]], names[other_material["id"]]) == ("Geel", "Geel")        # another brand or material is another filament
    groups = [g for g in owner.get("/api/spools/stock").get_json()["groups"] if g["brand"] == "Bambu Lab" and g["material"] == "PLA" and g["colour"] == "Yellow"]
    assert [g["roll_count"] for g in groups] == [2]


def test_a_roll_is_of_the_filament_by_its_barcode_whatever_it_is_called(owner):
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel", "barcode": "B-1"})            # no Bambu Lab ID: the barcode is all there is to go by
    two = make(owner, "/api/filament-library", {**GEEL, "colour": "Yellow", "product_type": "", "refill": True})
    by_barcode = hand_roll(owner, product_type="", colour="Sunshine", barcode="B-1")
    other = hand_roll(owner, product_type="", colour="Canary", barcode="B-2")
    assert by_barcode["bambulab_id"] == "" and other["bambulab_id"] == ""
    merge(owner, [one["id"], two["id"]], "Yellow")
    names = roll_colours(owner)
    assert (names[by_barcode["id"]], names[other["id"]]) == ("Yellow", "Canary")


def test_a_roll_is_of_the_filament_by_its_bambu_lab_id_whatever_it_is_called(owner):
    one = make(owner, "/api/filament-library", {**YELLOW, "colour": "Geel"})
    two = make(owner, "/api/filament-library", {**GEEL, "colour": "Yellow", "product_type": "", "refill": True})
    by_number = hand_roll(owner, product_type="", colour="Canary", barcode="", bambulab_id="10400")
    unrelated = hand_roll(owner, product_type="", colour="Canary", barcode="", bambulab_id="10999")
    merge(owner, [one["id"], two["id"]], "Yellow")
    names = roll_colours(owner)
    assert (names[by_number["id"]], names[unrelated["id"]]) == ("Yellow", "Canary")


def test_a_roll_with_a_spool_number_is_a_roll_like_any_other_while_spoolman_is_not_in_use(app, owner):
    one, two = pair(owner)
    roll = hand_roll(owner, product_type="", colour="Geel", barcode="")
    sql(app, "UPDATE filament_spools SET spoolman_id = 5 WHERE id = %s", (roll["id"],))
    merge(owner, [one, two], "Yellow")
    assert roll_colours(owner)[roll["id"]] == "Yellow"


def test_entries_that_are_one_filament_afterwards_become_one_even_one_that_was_not_picked(owner):
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel"})["id"]                       # the same line, so that a copy is what it becomes
    two = make(owner, "/api/filament-library", {**GEEL, "colour": "Yellow", "sku": "A00-Y0-1.75-1000-SPL", "price": "19.00"})["id"]
    plan = merge(owner, [one], "Yellow", dry=True).get_json()                           # only "Geel" is picked, "Yellow" is the same filament once it is called that
    assert plan["library"]["merged"] == 1
    assert plan["changes"] == [{"where": "library", "of": "Bambu Lab · PLA", "from": "Geel", "to": "Yellow", "merged": True}]
    merge(owner, [one], "Yellow")
    entries = library(owner)
    assert list(entries) == [one] and entries[one]["sku"] == "A00-Y0-1.75-1000-SPL" and entries[one]["price"] == "19.00"       # the older stays, and takes what the other had


def test_one_entry_picked_is_a_rename_that_the_rolls_follow(owner):
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel"})["id"]
    roll = hand_roll(owner, product_type="Basic", colour="Geel", barcode="")
    merge(owner, [one], "Yellow")
    assert colours(owner) == ["Yellow"] and roll_colours(owner)[roll["id"]] == "Yellow"


def test_nothing_changes_when_the_colour_is_already_the_name(owner):
    one, two = pair(owner)
    merge(owner, [one, two], "Yellow")
    again = merge(owner, [one, two], "Yellow", dry=True).get_json()
    assert again["changes"] == [] and again["library"] == {"renamed": 0, "merged": 0, "skipped": 0} and again["rolls"] == {"renamed": 0}


# --- what is refused ------------------------------------------------------------------------------------------------

def test_what_is_not_one_brand_one_material_and_one_line_is_not_one_colour(owner):
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel"})["id"]
    for other in ({"brand": "Prusament"}, {"material": "PETG"}, {"product_type": "Matte"}):
        two = make(owner, "/api/filament-library", {**GEEL, "colour": "Yellow", **{"product_type": "", **other}})["id"]
        res = merge(owner, [one, two], "Yellow")
        assert res.status_code == 400 and "één merk" in res.get_json()["error"], other
        sql_ids = [one, two]
        assert colours(owner).count("Geel") == 1 and merge(owner, sql_ids, "Yellow", dry=True).status_code == 400
        assert owner.delete(f"/api/filament-library/{two}", headers=H).status_code in (200, 204)


def test_basic_and_no_line_are_one_line(owner):
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel", "product_type": "Basic"})["id"]
    two = make(owner, "/api/filament-library", {**GEEL, "colour": "Yellow", "product_type": ""})["id"]
    assert merge(owner, [one, two], "Yellow").status_code == 200


@pytest.mark.parametrize("body", [{}, {"ids": []}, {"ids": "x"}, {"ids": [1]}, {"ids": ["nope"]}, {"ids": ["a"] * 101}, {"ids": ["x"], "colour": 5}])
def test_a_request_that_names_nothing_real_is_refused_and_changes_nothing(owner, body):
    pair(owner)
    assert owner.post(URL, json=body, headers=H).status_code == 400
    assert colours(owner) == ["Geel", "Yellow"]


def test_an_id_that_is_not_in_the_library_refuses_the_whole_request(owner):
    one, two = pair(owner)
    assert merge(owner, [one, two, "not-an-entry"], "Yellow").status_code == 400
    assert colours(owner) == ["Geel", "Yellow"]


def test_a_name_that_is_too_long_is_refused(owner):
    one, two = pair(owner)
    res = merge(owner, [one, two], "x" * 41)
    assert res.status_code == 400 and "40" in res.get_json()["error"] and colours(owner) == ["Geel", "Yellow"]


def test_it_is_for_an_administrator(app, owner):
    one, two = pair(owner)
    member = join_with_passkey(app, owner)
    assert merge(member, [one, two], "Yellow").status_code == 403 and merge(member, [one, two], dry=True).status_code == 403
    assert colours(owner) == ["Geel", "Yellow"]


def test_the_rest_of_the_library_stays_open_to_everybody(app, owner):
    pair(owner)
    member = join_with_passkey(app, owner)
    assert member.get("/api/filament-library").status_code == 200


# --- while Spoolman is in use ---------------------------------------------------------------------------------------

def test_the_filaments_of_spoolman_that_are_those_filaments_get_the_name_and_become_one(owner, server):
    one, two = pair(owner)
    server.vendors = [VENDOR]
    geel, yellow = filament(1, "Geel"), filament(2, "Yellow")
    other_colour, other_brand = filament(3, "Gray"), filament(4, "Geel", vendor={"id": 6, "name": "Prusament"})
    server.filaments = [geel, yellow, other_colour, other_brand]
    server.spools = [spool_on(7, geel), spool_on(8, geel), spool_on(9, yellow)]
    plan = merge(owner, [one, two], "Yellow", dry=True).get_json()
    assert plan["spoolman"] == {"enabled": True, "renamed": 0, "merged": 1, "moved": 1, "kept": 0, "left": 0}
    assert [c for c in plan["changes"] if c["where"] == "spoolman"] == [{"where": "spoolman", "of": "Bambu Lab · PLA", "from": "Yellow", "into": "Geel", "to": "Yellow", "merged": True, "spools": 1}]
    assert server.moved == [] and server.deleted == []
    merge(owner, [one, two], "Yellow")
    assert server.deleted == [2] and server.moved == [(9, 1)]                           # Geel has two spools, so it stays and takes the name
    assert [(f["id"], f["name"]) for f in server.filaments] == [(1, "Yellow"), (3, "Gray"), (4, "Geel")]          # another colour and another brand are not touched
    assert colours(owner) == ["Yellow", "Yellow"]


def test_a_filament_of_spoolman_that_has_the_article_number_but_is_another_material_is_not_touched(owner, server):
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel", "barcode": "B-1"})["id"]
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Geel"), filament(2, "Something else", material="PETG", article_number="B-1")]
    merge(owner, [one], "Yellow")
    assert [(f["id"], f["name"]) for f in server.filaments] == [(1, "Yellow"), (2, "Something else")] and server.deleted == []


def test_the_name_in_spoolman_has_the_line_before_it_except_basic(owner, server):
    one = make(owner, "/api/filament-library", {**GEEL, "colour": "Geel", "product_type": "Matte"})["id"]
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Matte Geel", diameter=1.75), filament(2, "Geel"), filament(3, "Matte Yellow", diameter=2.85)]
    merge(owner, [one], "Yellow")
    assert sorted(f["name"] for f in server.filaments) == ["Geel", "Matte Yellow", "Matte Yellow"]            # the Basic one has nothing to do with the Matte entry
    assert [f["id"] for f in server.filaments if f["name"] == "Geel"] == [2]


def test_basic_has_no_line_in_spoolman(owner, server):
    one, two = pair(owner)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Basic Geel"), filament(2, "Geel")]
    merge(owner, [one, two], "Yellow")
    assert [f["name"] for f in server.filaments] == ["Yellow"]                          # not "Basic Yellow": SpoolmanDB leaves Basic out of the name


def test_filaments_that_are_not_the_same_product_are_only_given_the_name(owner, server):
    one, two = pair(owner)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Geel", diameter=1.75), filament(2, "Yellow", diameter=2.85)]
    plan = merge(owner, [one, two], "Yellow", dry=True).get_json()
    assert plan["spoolman"]["renamed"] == 1 and plan["spoolman"]["merged"] == 0
    merge(owner, [one, two], "Yellow")
    assert server.deleted == [] and sorted(f["name"] for f in server.filaments) == ["Yellow", "Yellow"]


def test_a_roll_that_spoolman_owns_keeps_its_name_until_the_next_sync(owner, server):
    one, two = pair(owner)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Geel")]
    server.spools = [spool(1, name="Geel", article_number="")]
    sync(owner)
    theirs = rolls(owner)[1]
    mine = hand_roll(owner, product_type="", colour="Geel", barcode="")
    merge(owner, [one, two], "Yellow")
    assert roll_colours(owner)[theirs["id"]] == "Geel" and roll_colours(owner)[mine["id"]] == "Yellow"
    server.spools[0]["filament"]["name"] = "Yellow"
    sync(owner)
    assert roll_colours(owner)[theirs["id"]] == "Yellow"


def test_it_is_the_same_rule_as_the_automatic_merge_for_what_is_deleted(owner, server):
    one, two = pair(owner)
    server.vendors = [VENDOR]
    keep, going = filament(1, "Yellow"), filament(2, "Geel")
    server.filaments = [keep, going]
    server.spools = [spool_on(5, keep), spool_on(6, keep), spool_on(7, going)]
    server.no_move = True                                                                # Spoolman says it moved the spool and has not
    res = merge(owner, [one, two], "Yellow")
    assert res.status_code == 200 and res.get_json()["spoolman"]["kept"] == 1 and server.deleted == []
    assert colours(owner) == ["Yellow", "Yellow"]


def test_a_spoolman_that_cannot_be_reached_changes_nothing_here(owner, server):
    one, two = pair(owner)
    roll = hand_roll(owner, product_type="", colour="Geel", barcode="")
    server.down = True
    assert merge(owner, [one, two], "Yellow").status_code == 502
    assert colours(owner) == ["Geel", "Yellow"] and roll_colours(owner)[roll["id"]] == "Geel"


def test_a_failure_half_way_in_spoolman_is_finished_by_a_second_run(owner, server, monkeypatch):
    one, two = pair(owner)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel")]
    original = server.request

    def flaky(method, url, **kwargs):
        if method == "DELETE" and url.endswith("/filament/2"):
            raise requests.ConnectionError("down")
        return original(method, url, **kwargs)

    monkeypatch.setattr(requests, "request", flaky)
    assert merge(owner, [one, two], "Yellow").status_code == 502
    assert colours(owner) == ["Geel", "Yellow"]
    monkeypatch.setattr(requests, "request", original)
    assert merge(owner, [one, two], "Yellow").status_code == 200
    assert [f["id"] for f in server.filaments] == [1] and colours(owner) == ["Yellow", "Yellow"]


def test_the_bambu_lab_id_of_the_filament_that_goes_is_taken_by_the_one_that_stays(owner, server):
    one = make(owner, "/api/filament-library", {**YELLOW, "colour": "Geel"})["id"]
    two = make(owner, "/api/filament-library", {**GRAY, "colour": "Yellow", "filament_id": "", "product_type": "Basic", "material": "PLA", "brand": "Bambu Lab"})["id"]
    server.fields = {"filament": [{"key": "bambulab_id", "field_type": "text"}], "spool": []}
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel", extra={"bambulab_id": encoded("10400")})]
    merge(owner, [one, two], "Yellow")
    assert server.filaments[0]["id"] == 1 and server.filament_patches == [(1, {"extra": {"bambulab_id": encoded("10400")}})]


def test_the_list_is_cut_short_and_not_the_work(owner, server, monkeypatch):
    from app import spoolman
    monkeypatch.setattr(spoolman, "MAX_SHOWN", 1)
    one, two = pair(owner)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel")]
    plan = merge(owner, [one, two], "Yellow", dry=True).get_json()
    assert len(plan["changes"]) == 1 and plan["more"] == 1
    merge(owner, [one, two], "Yellow")
    assert [f["name"] for f in server.filaments] == ["Yellow"] and colours(owner) == ["Yellow", "Yellow"]
