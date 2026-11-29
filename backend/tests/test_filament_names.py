"""Filaments that are one filament get one name ("Geel" and "Yellow"): which are one, which name stays, and what the merge changes in Spoolman, the rolls and the library.

Spoolman is a stand-in (`tests/test_spoolman.py`); a test never reaches a real one.
"""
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
    assert (plan["spoolman"]["renamed"], plan["library"]["renamed"], plan["library"]["merged"]) == (1, 1, 0)
    assert plan["changes"] == [{"where": "spoolman", "of": "Bambu Lab · PLA", "from": "Geel", "to": "Yellow"},
                               {"where": "library", "of": "Bambu Lab · PLA", "from": "Geel", "to": "Yellow"}]
    assert server.name_patches == [] and colours(owner) == ["Geel", "Yellow"]            # the list is only a list
    done = merge(owner)
    assert done.status_code == 200 and done.get_json()["changes"] == plan["changes"]     # and what was confirmed is what was done
    assert server.name_patches == [(2, "Yellow")] and [f["name"] for f in server.filaments] == ["Yellow", "Yellow", "Gray"]
    assert colours(owner) == ["Yellow", "Yellow"]
    again = merge(owner).get_json()
    assert again["changes"] == [] and again["spoolman"]["renamed"] == 0 and again["library"] == {"renamed": 0, "merged": 0, "skipped": 0}


def test_nothing_is_ever_deleted_in_spoolman(owner, server):
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Yellow"), filament(2, "Geel")]
    server.spools = [{"id": 7, "archived": False, "filament": server.filaments[1], "extra": {}}]
    assert merge(owner).get_json()["spoolman"]["renamed"] == 1                           # the stand-in answers a DELETE with an error, so none was sent
    assert len(server.filaments) == 2 and len(server.spools) == 1 and server.spools[0]["filament"]["id"] == 2


def test_the_same_number_brings_names_together_that_have_nothing_in_common_and_keeps_other_numbers_apart(owner, server):
    has_fields(server)
    server.vendors = [VENDOR]
    server.filaments = [filament(1, "Azure", extra={"bambulab_id": encoded("10600")}), filament(2, "Sky Special", extra={"bambulab_id": encoded("10600")}),
                        filament(3, "Sky Special", extra={"bambulab_id": encoded("10601")})]
    plan = merge(owner, dry=True).get_json()
    assert plan["changes"] == [{"where": "spoolman", "of": "Bambu Lab · PLA", "from": "Sky Special", "to": "Azure"}]
    merge(owner)
    assert server.name_patches == [(2, "Azure")] and [f["name"] for f in server.filaments] == ["Azure", "Azure", "Sky Special"]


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
    assert merge(owner).get_json()["spoolman"] == {"renamed": 1, "left": 1}
    assert merge(owner).get_json()["spoolman"] == {"renamed": 1, "left": 0}
    assert sorted(f["name"] for f in server.filaments) == ["Red", "Red", "Yellow", "Yellow"]


def test_the_list_a_person_confirms_is_cut_short_and_not_the_work(owner, server, monkeypatch):
    from app import spoolman
    monkeypatch.setattr(spoolman, "MAX_SHOWN", 2)
    server.vendors = [VENDOR]
    server.filaments = [filament(n, name) for n, name in enumerate(["Yellow", "Geel", "Red", "Rood", "Blue", "Blauw"], 1)]
    plan = merge(owner, dry=True).get_json()
    assert len(plan["changes"]) == 2 and plan["more"] == 1 and plan["spoolman"]["renamed"] == 3
    merge(owner)
    assert sorted(f["name"] for f in server.filaments) == ["Blue", "Blue", "Red", "Red", "Yellow", "Yellow"]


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
    sent = []

    def flaky(method, url, **kwargs):
        if method == "PATCH" and url.endswith("/filament/4"):
            raise requests.ConnectionError("down")
        sent.append((method, url))
        return original(method, url, **kwargs)

    monkeypatch.setattr(requests, "request", flaky)
    assert merge(owner).status_code == 502
    assert colours(owner) == ["Geel", "Yellow"]                                          # Spoolman goes first: what is here was not touched
    monkeypatch.setattr(requests, "request", original)
    assert merge(owner).status_code == 200
    assert sorted(f["name"] for f in server.filaments) == ["Red", "Red", "Yellow", "Yellow"] and colours(owner) == ["Yellow", "Yellow"]
