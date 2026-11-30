"""Filaments that are one filament get one name ("Geel" and "Yellow"): which are one, which name stays, and what the merge changes in Spoolman, the rolls and the library.

Spoolman is a stand-in (`tests/test_spoolman.py`); a test never reaches a real one.
"""
import pytest
import requests

from app import filament_library, filament_names
from tests.test_auth_api import H
from tests.test_bambulab_id import GRAY, PINK, VENDOR, YELLOW, encoded, filament, has_fields
from tests.test_domain_api import make, owner  # noqa: F401  (fixture)
from tests.test_spoolman import hand_roll, rolls, server, spool, stand_in, sync  # noqa: F401  (fixtures and helpers)
from tests.test_users import join_with_passkey, sql


def merge(client, dry=False):
    return client.post("/api/spoolman/merge-names" + ("?dry_run=1" if dry else ""), json={}, headers=H)


def library(client):
    return {e["id"]: e for e in client.get("/api/filament-library").get_json()}


def colours(client):
    return sorted(e["colour"] for e in client.get("/api/filament-library").get_json())


def roll_colours(client):
    return {r["id"]: r["colour"] for r in client.get("/api/spools").get_json()}


# --- which name stays ------------------------------------------------------------------------------------------------

def test_the_english_name_that_most_have_stays_and_the_shortest_wins_a_tie():
    assert filament_names.canonical(["Geel", "Yellow"]) == "Yellow"
    assert filament_names.canonical(["Basic Gray", "Gray"]) == "Gray"                    # as SpoolmanDB names it
    assert filament_names.canonical(["Geel", "Yellow", "Yellow", "Basic Yellow"]) == "Yellow"
    assert filament_names.canonical(["Lichtgrijs", "Lichtgrijs", "Light Gray"]) == "Light Gray"      # one English name beats more Dutch ones
    assert filament_names.canonical(["Basic Grijs", "Grijs"]) == "Gray"                  # no English name in the group: the English of the most common
    assert filament_names.canonical(["", None]) == ""


# --- which are one filament ------------------------------------------------------------------------------------------

def things(*names, brand="Bambu Lab", material="PLA", number=""):
    return [{"brand": brand, "material": material, "name": n, "number": number} for n in names]


def groups_of(rows):
    found = filament_names.groups(rows, scope=lambda r: (r["brand"], r["material"]), kind=lambda r: filament_library.words("", r["name"]), ident=lambda r: r["number"])
    return sorted(sorted(r["name"] for r in g) for g in found)


def test_the_same_words_in_either_language_are_one_filament_and_other_colours_are_not():
    assert groups_of(things("Geel", "Yellow", "Basic Yellow", "Red", "Rood", "Matte Yellow")) == [["Basic Yellow", "Geel", "Yellow"], ["Red", "Rood"]]
    assert groups_of(things("Geel") + things("Yellow", material="PETG")) == []           # another material is another filament
    assert groups_of(things("Geel") + things("Yellow", brand="Prusament")) == []         # and another brand


def test_the_same_number_is_one_filament_whatever_it_is_called_and_being_one_is_passed_on():
    rows = things("Azure", number="1") + things("Sky Special", number="1") + things("Sky Special") + things("Cloud", number="1")
    assert groups_of(rows) == [["Azure", "Cloud", "Sky Special", "Sky Special"]]         # by number, by name (without a number), by number again


def test_two_different_numbers_are_two_filaments_even_when_they_are_called_the_same():
    assert groups_of(things("Sky Special", number="1") + things("Sky Special", number="2")) == []
    rows = things("Sky Special", number="1") + things("Sky Special", number="2") + things("Sky Special")      # the one without a number joins the first it meets, not both
    assert groups_of(rows) == [["Sky Special", "Sky Special"]]


# --- the merge, from the screen's side ---------------------------------------------------------------------------------

def test_geel_and_yellow_get_one_name_in_spoolman_and_in_the_library_after_the_list_is_shown(owner, server):
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel"), filament(3, "Gray")]
    make(owner, "/api/filament-library", YELLOW)
    make(owner, "/api/filament-library", {**YELLOW, "product_type": "", "colour": "Yellow", "filament_id": ""})
    plan = merge(owner, dry=True).get_json()
    assert (plan["spoolman"]["merged"], plan["library"]["renamed"], plan["library"]["merged"]) == (1, 1, 0)
    assert plan["changes"] == [{"where": "spoolman", "of": "Bambu Lab · PLA", "from": "Geel", "into": "Yellow", "to": "Yellow", "merged": True, "spools": 0},
                               {"where": "library", "of": "Bambu Lab · PLA", "from": "Geel", "to": "Yellow"}]
    assert server.deleted == [] and colours(owner) == ["Geel", "Yellow"]                # the list is only a list
    done = merge(owner)
    assert done.status_code == 200 and done.get_json()["changes"] == plan["changes"]     # and what was confirmed is what was done
    assert server.deleted == [2] and [f["name"] for f in server.filaments] == ["Yellow", "Gray"]
    assert colours(owner) == ["Yellow", "Yellow"]
    again = merge(owner).get_json()
    assert again["changes"] == [] and again["spoolman"]["merged"] == 0 and again["library"] == {"renamed": 0, "merged": 0, "skipped": 0}


# --- two filaments in Spoolman that are one filament become one ----------------------------------------------------------

def spool_on(number, on, **values):
    return {"id": number, "archived": False, "filament": on, "extra": {}, **values}


def test_the_spools_move_to_the_filament_that_stays_and_the_empty_one_is_deleted(owner, server):
    server.vendors = [VENDOR]
    yellow, geel = filament(1, "Yellow"), filament(2, "Geel")
    server.filaments = [yellow, geel]
    server.spools = [spool_on(7, geel), spool_on(8, geel, archived=True), spool_on(9, yellow)]
    plan = merge(owner, dry=True).get_json()
    assert plan["spoolman"] == {"renamed": 0, "merged": 1, "moved": 1, "kept": 0, "left": 0}      # Geel has two spools, Yellow one: Geel stays, one spool moves
    assert plan["changes"][0] == {"where": "spoolman", "of": "Bambu Lab · PLA", "from": "Yellow", "into": "Geel", "to": "Yellow", "merged": True, "spools": 1}
    assert server.moved == [] and server.deleted == [] and [f["name"] for f in server.filaments] == ["Yellow", "Geel"]
    done = merge(owner).get_json()
    assert done["spoolman"] == plan["spoolman"]
    assert server.moved == [(9, 2)] and server.deleted == [1]
    assert [f["name"] for f in server.filaments] == ["Yellow"] and server.filaments[0]["id"] == 2        # the one with most spools stayed and has the name
    assert {s["id"]: s["filament"]["id"] for s in server.spools} == {7: 2, 8: 2, 9: 2}


def test_archived_spools_move_too(owner, server):
    server.vendors = [VENDOR]
    keep, going = filament(1, "Yellow"), filament(2, "Geel")
    server.filaments = [keep, going]
    server.spools = [spool_on(7, keep), spool_on(8, keep), spool_on(9, going, archived=True)]
    assert merge(owner).get_json()["spoolman"]["moved"] == 1
    assert server.moved == [(9, 1)] and server.deleted == [2]                            # an archived spool is a spool: its filament is not deleted from under it


def test_with_nothing_to_tell_them_apart_the_oldest_stays(owner, server):
    server.vendors = [VENDOR]
    server.filaments = [filament(5, "Geel"), filament(3, "Yellow")]
    merge(owner)
    assert [(f["id"], f["name"]) for f in server.filaments] == [(3, "Yellow")]


def test_the_one_that_comes_from_spoolmandb_stays_before_the_one_with_more_spools(owner, server):
    server.vendors = [VENDOR]
    db, mine = filament(2, "Yellow", external_id="bambulab_pla_yellow_1000_175_c"), filament(1, "Geel")
    server.filaments = [mine, db]
    server.spools = [spool_on(7, mine), spool_on(8, mine)]
    merge(owner)
    assert [f["id"] for f in server.filaments] == [2] and server.moved == [(7, 2), (8, 2)]


def test_a_filament_with_a_tag_stays_and_two_with_a_tag_are_never_one(owner, server):
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Geel"), filament(2, "Yellow", tags=["04A2B3C4D5E6F7"])]
    merge(owner)
    assert [f["id"] for f in server.filaments] == [2]                                    # the tag would be unlinked with the filament that goes
    server.filaments = [filament(1, "Geel", tags=["AA"]), filament(2, "Yellow", tags=["BB"])]
    server.deleted.clear()
    merge(owner)
    assert server.deleted == [] and sorted(f["name"] for f in server.filaments) == ["Yellow", "Yellow"]     # both are given the name, neither goes


def test_the_survivor_takes_what_it_lacked_and_keeps_what_it_has(owner, server):
    server.vendors = [VENDOR]
    keep = filament(1, "Yellow", price=21.0, extra={"own": encoded("x")})
    going = filament(2, "Geel", price=19.0, article_number="EAN-1", color_hex="FFD500", settings_extruder_temp=220, comment="from the shop",
                     extra={"own": encoded("y"), "colour_family": encoded("yellow")})
    server.filaments = [keep, going]
    merge(owner)
    assert server.filament_patches == [(1, {"article_number": "EAN-1", "color_hex": "FFD500", "settings_extruder_temp": 220, "comment": "from the shop",
                                            "extra": {"own": encoded("x"), "colour_family": encoded("yellow")}})]       # its price and its own extra value are not replaced


def test_the_bambu_lab_id_of_the_one_that_goes_is_taken_by_the_survivor(owner, server):
    has_fields(server)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel", extra={"bambulab_id": encoded("10400")})]
    merge(owner)
    assert server.filaments[0]["id"] == 1 and server.filament_patches == [(1, {"extra": {"bambulab_id": encoded("10400")}})]


@pytest.mark.parametrize("other", [{"diameter": 2.85}, {"weight": 250.0}, {"spool_weight": 0.0}, {"external_id": "bambulab_pla_yellow_250_175_c"}])
def test_filaments_that_are_not_the_same_product_are_given_the_name_and_left_apart(owner, server, other):
    server.vendors = [VENDOR]
    same = {"diameter": 1.75, "weight": 1000.0, "spool_weight": 250.0, "external_id": "bambulab_pla_yellow_1000_175_c"}
    server.filaments = [filament(1, "Yellow", **same), filament(2, "Geel", **{**same, **other})]
    server.spools = [spool_on(7, server.filaments[1])]
    plan = merge(owner, dry=True).get_json()
    assert plan["spoolman"] == {"renamed": 1, "merged": 0, "moved": 0, "kept": 0, "left": 0}
    merge(owner)
    assert server.deleted == [] and server.moved == [] and [f["name"] for f in server.filaments] == ["Yellow", "Yellow"]


def test_a_number_that_only_one_has_is_no_objection_but_two_that_differ_among_three_make_two_filaments(owner, server):
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel", weight=1000.0), filament(3, "Yellow", weight=250.0)]
    merge(owner)
    assert [(f["id"], f.get("weight")) for f in server.filaments] == [(1, 1000.0), (3, 250.0)]      # 1 has none: it takes 2's weight; 3 is another product


def test_a_filament_is_deleted_only_when_spoolman_has_no_spool_left_on_it(owner, server):
    server.vendors = [VENDOR]
    keep, going = filament(1, "Yellow"), filament(2, "Geel")
    server.filaments = [keep, going]
    server.spools = [spool_on(7, keep), spool_on(8, going)]
    server.no_move = True                                                                # Spoolman says it moved the spool and has not
    res = merge(owner)
    assert res.status_code == 200 and res.get_json()["spoolman"]["kept"] == 1
    assert server.deleted == [] and [f["id"] for f in server.filaments] == [1, 2]
    server.no_move = False
    again = merge(owner).get_json()
    assert again["spoolman"]["kept"] == 0 and server.deleted == [2] and server.spools[1]["filament"]["id"] == 1


def test_a_spool_that_cannot_be_moved_stops_the_run_before_anything_is_deleted(owner, server, monkeypatch):
    server.vendors = [VENDOR]
    keep, going = filament(1, "Yellow"), filament(2, "Geel")
    server.filaments = [keep, going]
    server.spools = [spool_on(5, keep), spool_on(6, keep), spool_on(7, keep), spool_on(8, going), spool_on(9, going)]       # three on the one that stays, two to move
    original = server.request

    def flaky(method, url, **kwargs):
        if method == "PATCH" and url.endswith("/spool/9"):
            raise requests.ConnectionError("down")
        return original(method, url, **kwargs)

    monkeypatch.setattr(requests, "request", flaky)
    assert merge(owner).status_code == 502
    assert server.deleted == [] and server.moved == [(8, 1)]                             # the first spool moved; the filament it came from is still there
    monkeypatch.setattr(requests, "request", original)
    assert merge(owner).status_code == 200 and server.deleted == [2] and {s["filament"]["id"] for s in server.spools} == {1}


def test_a_filament_that_spoolman_refuses_to_delete_is_deleted_by_the_next_run(owner, server):
    server.vendors = [VENDOR]
    keep, going = filament(1, "Yellow"), filament(2, "Geel")
    server.filaments = [keep, going]
    server.spools = [spool_on(6, keep), spool_on(7, keep), spool_on(8, going)]
    server.delete_fails = True
    assert merge(owner).status_code == 502
    assert server.moved == [(8, 1)] and server.deleted == []                             # the spool is on the filament that stays; the empty one is left
    server.delete_fails = False
    assert merge(owner).status_code == 200
    assert [f["id"] for f in server.filaments] == [1] and server.deleted == [2]           # found again as a duplicate with no spool, and only deleted


def test_what_is_deleted_is_written_to_the_log_in_full(owner, server, caplog):
    import logging
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel", article_number="EAN-9", extra={"bambulab_id": encoded("10400")})]
    with caplog.at_level(logging.INFO, logger="app.spoolman"):
        merge(owner)
    line = next(r.getMessage() for r in caplog.records if "is deleted" in r.getMessage())
    assert "filament 2 is deleted, merged into 1" in line and "EAN-9" in line and "10400" in line      # enough to make it again


def test_spoolman_with_more_spools_than_are_read_is_only_renamed(owner, server, monkeypatch):
    from app import spoolman
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel")]

    def too_many():
        raise spoolman.SpoolmanError("spoolman.too_many", retry=False, max=1)

    monkeypatch.setattr(spoolman, "fetch_spools", too_many)
    assert merge(owner).get_json()["spoolman"] == {"renamed": 1, "merged": 0, "moved": 0, "kept": 0, "left": 0}
    assert server.deleted == [] and sorted(f["name"] for f in server.filaments) == ["Yellow", "Yellow"]


def test_the_rolls_get_the_name_too_but_a_roll_of_spoolman_keeps_its_own_until_the_next_sync(owner, server):
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel")]
    server.spools = [spool(1, name="Geel", article_number="")]
    sync(owner)                                                                          # Spoolman's roll first, so the one typed after it is not taken for it
    theirs = rolls(owner)[1]
    mine = hand_roll(owner, product_type="", colour="Geel", barcode="")
    assert theirs["colour"] == "Geel"
    assert merge(owner, dry=True).get_json()["rolls"]["renamed"] == 1                    # the roll typed here; not the one Spoolman owns
    merge(owner)
    assert roll_colours(owner) == {theirs["id"]: "Geel", mine["id"]: "Yellow"}
    server.spools[0]["filament"]["name"] = "Yellow"                                      # Spoolman has renamed its filament: a sync brings the name
    sync(owner)
    assert roll_colours(owner)[theirs["id"]] == "Yellow"


def test_a_roll_without_an_id_gets_the_librarys_in_the_same_run(owner, server):
    roll = make(owner, "/api/spools", {"brand": "Bambu Lab", "material": "PLA", "colour": "Hot Pink", "roll_weight_g": 1000, "price": 1, "remaining_g": 1000})
    assert roll["bambulab_id"] == ""                                                     # made before the library knew the filament
    make(owner, "/api/filament-library", PINK)
    plan = merge(owner, dry=True).get_json()
    assert plan["rolls"] == {"renamed": 0, "ids": 1} and owner.get("/api/spools").get_json()[0]["bambulab_id"] == ""
    merge(owner)
    assert owner.get("/api/spools").get_json()[0]["bambulab_id"] == "10204"


def test_rolls_of_one_kind_that_were_named_two_ways_become_one_kind_of_stock(owner, server):
    hand_roll(owner, product_type="", colour="Geel", barcode="")
    hand_roll(owner, product_type="", colour="Yellow", barcode="")
    assert [g["roll_count"] for g in owner.get("/api/spools/stock").get_json()["groups"]] == [1, 1]
    merge(owner)
    assert [g["roll_count"] for g in owner.get("/api/spools/stock").get_json()["groups"]] == [2]


# --- two entries of the library that become one ------------------------------------------------------------------------

def test_two_entries_that_are_one_filament_once_they_have_one_name_become_one_entry_with_what_both_had(owner, server):
    older = make(owner, "/api/filament-library", {**YELLOW, "notes": "mine"})
    newer = make(owner, "/api/filament-library", {**YELLOW, "colour": "Yellow", "filament_id": "", "sku": "A00-Y0-1.75-1000-SPL", "price": "19.00", "print_temp_c": 220})
    plan = merge(owner, dry=True).get_json()
    assert (plan["library"]["renamed"], plan["library"]["merged"]) == (0, 1)
    assert plan["changes"] == [{"where": "library", "of": "Bambu Lab · PLA", "from": "Geel", "to": "Yellow", "merged": True}]
    assert len(library(owner)) == 2
    merge(owner)
    entries = library(owner)
    assert list(entries) == [older["id"]] and newer["id"] not in entries                 # the older stays
    kept = entries[older["id"]]
    assert (kept["colour"], kept["filament_id"], kept["sku"], kept["price"], kept["print_temp_c"], kept["notes"]) == ("Yellow", "10400", "A00-Y0-1.75-1000-SPL", "19.00", 220, "mine")
    assert filament_library.first_clash(owner.get("/api/filament-library").get_json()) is None      # still a library that a backup of it restores from


def test_the_name_that_changes_is_the_one_listed_when_the_older_entry_already_has_the_english_one(owner, server):
    older = make(owner, "/api/filament-library", {**YELLOW, "colour": "Yellow", "filament_id": ""})       # the library itself refuses two entries with one number,
    make(owner, "/api/filament-library", YELLOW)                                                        # so a pair like this is one that lacks it
    plan = merge(owner, dry=True).get_json()
    assert plan["changes"] == [{"where": "library", "of": "Bambu Lab · PLA", "from": "Geel", "to": "Yellow", "merged": True}]
    merge(owner)
    assert list(library(owner)) == [older["id"]] and library(owner)[older["id"]]["filament_id"] == "10400"        # the older stays and has the number now


def test_a_refill_and_a_spool_are_two_entries_and_stay_two(owner, server):
    make(owner, "/api/filament-library", {**YELLOW, "refill": True})
    make(owner, "/api/filament-library", {**YELLOW, "colour": "Yellow", "refill": False})
    done = merge(owner).get_json()
    assert done["library"]["merged"] == 0 and colours(owner) == ["Yellow", "Yellow"]     # renamed, not merged: they are not copies of each other


def test_a_merge_that_would_copy_a_third_entry_is_left_undone(app, owner, server):
    older = make(owner, "/api/filament-library", YELLOW)
    newer = make(owner, "/api/filament-library", {**YELLOW, "colour": "Yellow", "filament_id": "", "barcode": "BC"})
    third = make(owner, "/api/filament-library", {**GRAY, "colour": "Red", "filament_id": "10200"})
    sql(app, "UPDATE filament_library SET barcode = 'BC' WHERE id = %s", (third["id"],))       # the barcode the survivor would take is another entry's already
    done = merge(owner).get_json()
    assert done["library"]["skipped"] == 1 and done["library"]["merged"] == 0
    assert set(library(owner)) == {older["id"], newer["id"], third["id"]} and library(owner)[older["id"]]["colour"] == "Geel"


# --- who may, and what it needs -----------------------------------------------------------------------------------

def test_it_needs_spoolman(owner, stand_in):
    assert merge(owner).status_code == 400 and merge(owner, dry=True).status_code == 400


def test_it_is_for_an_administrator(app, owner, server):
    member = join_with_passkey(app, owner)
    assert merge(member).status_code == 403 and merge(member, dry=True).status_code == 403
    assert merge(owner, dry=True).status_code == 200


def test_a_big_job_goes_over_in_runs(owner, server, monkeypatch):
    from app import spoolman
    monkeypatch.setattr(spoolman, "MAX_CREATED", 1)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel"), filament(3, "Red"), filament(4, "Rood")]
    assert merge(owner).get_json()["spoolman"] == {"renamed": 0, "merged": 1, "moved": 0, "kept": 0, "left": 1}
    assert merge(owner).get_json()["spoolman"] == {"renamed": 0, "merged": 1, "moved": 0, "kept": 0, "left": 0}
    assert sorted(f["name"] for f in server.filaments) == ["Red", "Yellow"]


def test_the_list_a_person_confirms_is_cut_short_and_not_the_work(owner, server, monkeypatch):
    from app import spoolman
    monkeypatch.setattr(spoolman, "MAX_SHOWN", 2)
    server.vendors = [VENDOR]
    server.filaments = [filament(n, name) for n, name in enumerate(["Yellow", "Geel", "Red", "Rood", "Blue", "Blauw"], 1)]
    plan = merge(owner, dry=True).get_json()
    assert len(plan["changes"]) == 2 and plan["more"] == 1 and plan["spoolman"]["merged"] == 3
    merge(owner)
    assert sorted(f["name"] for f in server.filaments) == ["Blue", "Red", "Yellow"]


def test_a_spoolman_that_cannot_be_reached_changes_nothing_here(owner, server):
    make(owner, "/api/filament-library", YELLOW)
    make(owner, "/api/filament-library", {**YELLOW, "colour": "Yellow", "filament_id": ""})
    server.down = True
    assert merge(owner).status_code == 502
    assert colours(owner) == ["Geel", "Yellow"]


def test_a_failure_half_way_is_finished_by_a_second_run(owner, server, monkeypatch):
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel"), filament(3, "Red"), filament(4, "Rood")]
    make(owner, "/api/filament-library", YELLOW)
    make(owner, "/api/filament-library", {**YELLOW, "product_type": "", "colour": "Yellow", "filament_id": ""})
    original = server.request

    def flaky(method, url, **kwargs):
        if method == "DELETE" and url.endswith("/filament/4"):
            raise requests.ConnectionError("down")
        return original(method, url, **kwargs)

    monkeypatch.setattr(requests, "request", flaky)
    assert merge(owner).status_code == 502
    assert colours(owner) == ["Geel", "Yellow"]                                          # Spoolman goes first: what is here was not touched
    assert server.deleted == [2]                                                         # what was done there stays done
    monkeypatch.setattr(requests, "request", original)
    assert merge(owner).status_code == 200
    assert sorted(f["name"] for f in server.filaments) == ["Red", "Yellow"] and colours(owner) == ["Yellow", "Yellow"]
