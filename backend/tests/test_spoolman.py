"""Spoolman as the source of the rolls and of what is used: the sync, a roll that is one row wherever it was entered, what a mirrored roll may and
may not do, and that nothing is booked from a calculation while there is a Spoolman."""
import dataclasses
from urllib.parse import unquote

import pytest
import requests

from app import config as config_module
from app.config import ConfigError
from tests.test_auth_api import H, post
from tests.test_domain_api import make, owner, sheet_payload  # noqa: F401  (fixture)
from tests.test_filament_library import shop  # noqa: F401  (fixture: the Bambu Lab web shop is never reached; the invoice import looks the barcodes up there)
from tests.test_users import join_with_passkey, sql

URL = "http://spoolman.test:7912"
NL = {"X-Lang": "nl"}


def spool(number, *, vendor="Bambu Lab", name="Zwart", material="PLA", remaining=800.0, initial=1000.0, price=19.5, archived=False, location=None, **filament):
    return {"id": number, "archived": archived, "price": price, "remaining_weight": remaining, "initial_weight": initial, "used_weight": 0,
            "comment": "", "location": location, "filament": {"id": number, "name": name, "material": material, "vendor": {"name": vendor}, "diameter": 1.75,
                                       "color_hex": "1A1A1A", "article_number": f"EAN-{number}", "settings_extruder_temp": 220,
                                       "settings_bed_temp": 55, **filament}}


class Reply:
    def __init__(self, status=200, body=b"[]"):
        self.status_code, self.body = status, body

    def iter_content(self, size):
        yield self.body

    def close(self):
        pass


class Spoolman:
    """A stand-in for the Spoolman server: it holds spools, answers the pages, and takes the use calls. A test never reaches a real one."""

    def __init__(self):
        self.vendors, self.filaments, self.created, self.made, self.spool_limit = [], [], [], [], None
        self.spools, self.used, self.down, self.answer, self.no_use = [], [], False, None, False
        self.patched, self.renamed, self.no_patch = [], [], False          # the locations that were set, those that were renamed, and a Spoolman that refuses both
        self.settings, self.setting_writes = {}, []                        # Spoolman's settings by key (the JSON text that is kept) and every write of one, as the value it holds
        self.fields, self.no_fields = {}, False                           # the extra fields Spoolman has per entity (`filament`, `spool`): [{"key", "field_type"}], and a Spoolman that cannot list them

    def _extra_is_known(self, entity, body):
        """Spoolman refuses an `extra` key that no field of that entity has: so does this stand-in."""
        for key in (body.get("extra") or {}):
            assert any(f["key"] == key for f in self.fields.get(entity, [])), f"Spoolman has no field {key} on {entity}"

    def request(self, method, url, params=None, json=None, **kwargs):
        import json as jsonlib
        assert url.startswith(URL + "/api/v1/") and kwargs["allow_redirects"] is False and kwargs["timeout"]
        if self.down:
            raise requests.ConnectionError("down")
        if self.answer:
            return self.answer
        path = url[len(URL + "/api/v1"):]
        if method == "GET" and path == "/health":
            return Reply(body=b'{"status": "healthy"}')
        if method == "GET" and path == "/spool":
            assert params["allow_archived"] == "true"
            page = self.spools[params["offset"]:params["offset"] + params["limit"]]
            return Reply(body=jsonlib.dumps(page).encode())
        if method == "GET" and path in ("/vendor", "/filament"):
            items = self.vendors if path == "/vendor" else self.filaments
            return Reply(body=jsonlib.dumps(items[params["offset"]:params["offset"] + params["limit"]]).encode())
        if method == "GET" and path.startswith("/field/"):
            if self.no_fields:
                return Reply(404, b"{}")
            return Reply(body=jsonlib.dumps(self.fields.get(path.split("/")[2], [])).encode())
        if method == "POST" and path in ("/vendor", "/filament"):
            if path == "/filament":
                self._extra_is_known("filament", json)
            made = {"id": 100 + len(self.created), **json}
            self.created.append((path, json))
            if path == "/vendor":
                self.vendors.append(made)
            else:
                vendor = next(v for v in self.vendors if v["id"] == json["vendor_id"])
                self.filaments.append({**made, "vendor": vendor})
            return Reply(body=jsonlib.dumps(made).encode())
        if method == "POST" and path == "/spool":
            if self.spool_limit is not None and len(self.made) >= self.spool_limit:
                raise requests.ConnectionError("down")
            self._extra_is_known("spool", json)
            filament = next(f for f in self.filaments if f["id"] == json["filament_id"])
            made = {"id": 500 + len(self.made), "archived": False, "filament": filament, "price": json.get("price"), "extra": json.get("extra", {}),
                    "remaining_weight": json["remaining_weight"], "initial_weight": json["initial_weight"], "comment": json.get("comment", ""),
                    "location": json.get("location")}
            self.made.append(json)
            self.spools.append(made)
            return Reply(body=jsonlib.dumps(made).encode())
        if path.startswith("/setting/"):
            key = path[len("/setting/"):]
            assert key == "locations", key
            if method == "POST":
                if self.no_patch:
                    raise requests.ConnectionError("down")
                assert isinstance(json, str), "a setting is sent as a JSON string that holds the JSON, as Spoolman's own page sends it"
                self.settings[key] = json
                self.setting_writes.append(jsonlib.loads(json))
            return Reply(body=jsonlib.dumps({"value": self.settings.get(key, "[]"), "is_set": key in self.settings, "type": "array"}).encode())
        if method == "PATCH" and path.startswith("/spool/"):
            if self.no_patch:
                raise requests.ConnectionError("down")
            number = int(path.split("/")[2])
            target = next((s for s in self.spools if s["id"] == number), None)
            if target is None:
                return Reply(404, b"{}")
            self.patched.append((number, json))
            target.update(json)
            return Reply(body=jsonlib.dumps(target).encode())
        if method == "PATCH" and path.startswith("/location/"):
            if self.no_patch:
                raise requests.ConnectionError("down")
            old = unquote(path[len("/location/"):])
            self.renamed.append((old, json["name"]))
            for target in self.spools:
                if str(target.get("location") or "").lower() == old.lower():
                    target["location"] = json["name"]
            return Reply(body=jsonlib.dumps(json["name"]).encode())
        if method == "PUT" and path.endswith("/use"):
            if self.no_use:
                raise requests.ConnectionError("down")
            number = int(path.split("/")[2])
            if number not in {s["id"] for s in self.spools}:
                return Reply(404, b"{}")
            self.used.append((number, json["use_weight"]))
            return Reply(body=b"{}")
        raise AssertionError((method, path))


@pytest.fixture
def stand_in(monkeypatch):
    """A Spoolman that no address points to yet."""
    fake = Spoolman()
    monkeypatch.setattr(requests, "request", fake.request)
    return fake


@pytest.fixture
def server(app, stand_in):
    """A Spoolman at the address `.env` gives."""
    app.config["APP_CONFIG"] = dataclasses.replace(app.config["APP_CONFIG"], spoolman_url=URL)
    return stand_in


def sync(owner):
    return owner.post("/api/spoolman/sync", json={}, headers=H)


def rolls(owner):
    return {r["spoolman_id"]: r for r in owner.get("/api/spools").get_json() if r["spoolman_id"]}


# --- configuration -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [("", ""), ("http://spoolman:8000", "http://spoolman:8000"), (" https://s.example.org/ ", "https://s.example.org")])
def test_the_address_is_read_from_the_environment(monkeypatch, value, expected):
    monkeypatch.setenv("SPOOLMAN_URL", value)
    assert config_module._spoolman_url() == expected


@pytest.mark.parametrize("value", ["spoolman:8000", "ftp://spoolman", "http://user:pw@spoolman:8000", "http://spoolman:8000?x=1", "http://", "http://spoolman:0",
                                   "http://spoolman:99999", "http://spoolman:8000#x", "http://" + "a" * 300])
def test_an_address_that_is_not_plain_http_or_https_is_refused(monkeypatch, value):
    monkeypatch.setenv("SPOOLMAN_URL", value)
    with pytest.raises(ConfigError):
        config_module._spoolman_url()


def test_without_an_address_there_is_no_spoolman(owner):
    assert owner.get("/api/spoolman").get_json() == {"enabled": False, "can_sync": True, "url": "", "from_env": False}
    assert sync(owner).status_code == 400


# --- the address, typed in the app ----------------------------------------------------------------------------------

def save_address(owner, url):
    return owner.put("/api/spoolman/settings", json={"url": url}, headers={**H, **NL})


def test_an_administrator_types_the_address_and_it_is_used(owner, stand_in):
    assert save_address(owner, URL + "/").status_code == 200
    status = owner.get("/api/spoolman").get_json()
    assert status["enabled"] and status["url"] == URL and status["from_env"] is False and status["host"] == "spoolman.test:7912"
    stand_in.spools = [spool(1)]
    assert sync(owner).get_json()["created"] == 1
    assert owner.post("/api/spoolman/test", json={}, headers=H).get_json() == {"ok": True}


def test_a_path_in_the_address_is_kept_for_spoolman_behind_a_proxy(owner, stand_in, monkeypatch):
    seen = []
    original = stand_in.request

    def request(method, url, **kwargs):
        seen.append(url)
        return original(method, url.replace("/spoolman/api", "/api").replace("http://spoolman.test:7912", URL), **kwargs)
    monkeypatch.setattr(requests, "request", request)
    save_address(owner, URL + "/spoolman")
    owner.post("/api/spoolman/test", json={}, headers=H)
    assert seen == [URL + "/spoolman/api/v1/health"]


@pytest.mark.parametrize("bad", ["spoolman:8000", "ftp://x", "http://u:p@x", "http://x?y=1", "http://", 5, None, ["http://x"]])
def test_an_address_that_is_not_one_is_refused_and_nothing_is_saved(owner, stand_in, bad):
    assert save_address(owner, bad).status_code == 400
    assert owner.get("/api/spoolman").get_json()["enabled"] is False


def test_clearing_the_address_switches_spoolman_off(owner, stand_in):
    save_address(owner, URL)
    assert save_address(owner, "").get_json()["enabled"] is False
    assert sync(owner).status_code == 400


def test_the_address_in_env_wins_and_cannot_be_changed_in_the_app(owner, server):
    res = save_address(owner, "http://other.test:1")
    assert res.status_code == 409 and "SPOOLMAN_URL" in res.get_json()["error"]
    status = owner.get("/api/spoolman").get_json()
    assert status["from_env"] is True and status["url"] == URL


def test_the_test_says_when_spoolman_is_not_there_and_only_the_verdict_is_passed_on(owner, stand_in):
    assert owner.post("/api/spoolman/test", json={}, headers=H).status_code == 400
    save_address(owner, URL)
    stand_in.down = True
    assert owner.post("/api/spoolman/test", json={}, headers=H).status_code == 502
    stand_in.down = False
    stand_in.answer = Reply(200, b'{"secret": "x"}')
    assert owner.post("/api/spoolman/test", json={}, headers=H).get_json() == {"ok": True}


@pytest.mark.parametrize("code", [404, 500])
def test_an_error_status_from_spoolman_is_a_502_that_names_the_status(owner, server, code):
    """`status` is `ApiError`'s own first argument, so the text parameter for it must not be called that: it used to end in the generic 500."""
    server.answer = Reply(code)
    res = owner.post("/api/spoolman/test", json={}, headers={**H, "X-Lang": "en"})
    assert res.status_code == 502
    assert f"status {code}" in res.get_json()["error"]


def test_the_address_is_not_in_a_backup(owner, stand_in, app):
    save_address(owner, URL)
    assert sql(app, "SELECT url FROM spoolman_settings")[0]["url"] == URL
    assert "spoolman.test" not in owner.get("/api/backup").get_data(as_text=True)


def test_a_regular_user_does_not_get_the_address(app, owner, server):
    member = join_with_passkey(app, owner)
    status = member.get("/api/spoolman").get_json()
    assert status["url"] is None and status["can_sync"] is False and status["host"] == "spoolman.test:7912"
    assert member.put("/api/spoolman/settings", json={"url": URL}, headers=H).status_code == 403


# --- the sync ----------------------------------------------------------------------------------------------------

def test_a_sync_makes_a_roll_of_every_spool_and_the_status_says_so(owner, server):
    server.spools = [spool(1), spool(2, vendor="Prusament", name="Oranje", material="PETG", remaining=None, price=None, color_hex=None, weight=750.0, article_number="")]
    server.spools[1]["initial_weight"] = None
    server.spools[1]["used_weight"] = 250.0
    server.spools[1]["filament"]["price"] = 24.99
    res = sync(owner)
    assert res.status_code == 200 and res.get_json() == {"created": 2, "linked": 0, "updated": 0, "archived": 0, "skipped": 0, "total": 2, "groups": 0, "sent": 0, "dropped": 0}
    black, orange = rolls(owner)[1], rolls(owner)[2]
    assert (black["brand"], black["colour"], black["material"], black["colour_hex"], black["barcode"]) == ("Bambu Lab", "Zwart", "PLA", "#1a1a1a", "EAN-1")
    assert (black["roll_weight_g"], black["remaining_g"], black["price"], black["diameter_mm"], black["print_temp_c"], black["bed_temp_c"]) == \
        ("1000.0", "800.0", "19.50", "1.75", 220, 55)
    assert (orange["brand"], orange["roll_weight_g"], orange["remaining_g"], orange["price"], orange["colour_hex"], orange["barcode"]) == \
        ("Prusament", "750.0", "500.0", "24.99", "", "")
    status = owner.get("/api/spoolman").get_json()
    assert status["enabled"] and status["host"] == "spoolman.test:7912" and status["rolls"] == 2 and status["pending"] == 0 and status["last_sync"]
    assert status["can_sync"] is True


def test_a_second_sync_updates_the_roll_instead_of_adding_one_and_keeps_what_is_the_apps(owner, server):
    server.spools = [spool(1)]
    sync(owner)
    roll = rolls(owner)[1]
    assert owner.patch(f"/api/spools/{roll['id']}", json={"notify_low": True}, headers=H).status_code == 200
    server.spools[0]["remaining_weight"] = 640.5
    res = sync(owner).get_json()
    assert (res["created"], res["updated"]) == (0, 1)
    after = rolls(owner)[1]
    assert after["id"] == roll["id"] and after["remaining_g"] == "640.5" and after["notify_low"] is True
    assert (sync(owner).get_json()["updated"]) == 0
    assert len(owner.get("/api/spools").get_json()) == 1


def test_an_archived_spool_is_archived_here_and_one_that_was_never_here_is_not_added(owner, server):
    server.spools = [spool(1), spool(2, archived=True)]
    assert sync(owner).get_json()["created"] == 1
    server.spools[0]["archived"] = True
    sync(owner)
    assert rolls(owner)[1]["archived"] is True and 2 not in rolls(owner)


def test_a_spool_that_is_gone_from_spoolman_is_archived_here_and_never_deleted(owner, server):
    server.spools = [spool(1), spool(2)]
    sync(owner)
    server.spools = [spool(2)]
    assert sync(owner).get_json()["archived"] == 1
    assert rolls(owner)[1]["archived"] is True and rolls(owner)[2]["archived"] is False


def test_a_roll_typed_in_by_hand_is_left_alone(owner, server):
    mine = make(owner, "/api/spools", {"brand": "Eigen", "roll_weight_g": 1000, "price": 10, "remaining_g": 400})
    server.spools = [spool(1)]
    sync(owner)
    server.spools = []
    sync(owner)
    assert [r for r in owner.get("/api/spools").get_json() if r["id"] == mine["id"]][0]["archived"] is False


# --- one roll, one row: a spool that a roll typed in here already is -------------------------------------------------

def grey_spool(number, **values):
    """The spool that `hand_roll` is: the same vendor and article number."""
    return spool(number, name="Basic Grijs", article_number="43992833229019", **values)


def test_a_spool_that_a_roll_typed_in_here_already_is_becomes_that_roll_and_not_a_second_one(owner, server):
    mine = hand_roll(owner)
    assert owner.patch(f"/api/spools/{mine['id']}", json={"notify_low": True}, headers=H).status_code == 200
    server.spools = [grey_spool(1, remaining=600.0)]
    res = sync(owner).get_json()
    assert (res["created"], res["linked"], res["updated"]) == (0, 1, 0)
    everything = owner.get("/api/spools").get_json()
    assert len(everything) == 1                                        # one roll on the shelf, one row on the screen
    roll = everything[0]
    assert roll["id"] == mine["id"] and roll["spoolman_id"] == 1      # the same row, so calculations still point at it
    assert (roll["remaining_g"], roll["colour"], roll["notify_low"]) == ("600.0", "Basic Grijs", True)     # Spoolman's details, the app's own setting
    again = sync(owner).get_json()
    assert (again["created"], again["linked"], again["updated"]) == (0, 0, 0) and len(owner.get("/api/spools").get_json()) == 1
    assert owner.get("/api/spoolman").get_json()["rolls"] == 1


def test_without_a_barcode_the_brand_name_and_material_say_it_is_the_same_roll(owner, server):
    mine = hand_roll(owner, barcode="")
    other = hand_roll(owner, barcode="", material="PETG")              # the same name in another material is another filament
    server.spools = [spool(1, vendor="BAMBU LAB", name="basic grijs", article_number="")]
    assert sync(owner).get_json()["linked"] == 1
    assert rolls(owner)[1]["id"] == mine["id"]
    assert [r for r in owner.get("/api/spools").get_json() if r["id"] == other["id"]][0]["spoolman_id"] is None


def test_a_roll_is_one_spool_and_a_spool_is_one_roll(owner, server):
    mine = hand_roll(owner)
    server.spools = [grey_spool(1), grey_spool(2)]                     # two spools of the kind, one roll typed in: the second spool is a new roll
    res = sync(owner).get_json()
    assert (res["created"], res["linked"]) == (1, 1) and len(owner.get("/api/spools").get_json()) == 2
    assert rolls(owner)[1]["id"] == mine["id"]


def test_of_two_rolls_of_a_kind_the_one_nearest_in_weight_is_the_spool(owner, server):
    nearly_empty = hand_roll(owner, remaining_g=120)
    nearly_full = hand_roll(owner, remaining_g=900)
    server.spools = [grey_spool(1, remaining=880.0)]
    assert sync(owner).get_json()["linked"] == 1
    assert rolls(owner)[1]["id"] == nearly_full["id"]
    left = [r for r in owner.get("/api/spools").get_json() if r["id"] == nearly_empty["id"]][0]
    assert left["spoolman_id"] is None and left["remaining_g"] == "120.0" and left["archived"] is False


def test_a_roll_that_is_archived_or_has_no_name_or_barcode_is_nobodys_twin(owner, server):
    archived = hand_roll(owner)
    owner.patch(f"/api/spools/{archived['id']}", json={"archived": True}, headers=H)
    make(owner, "/api/spools", {"brand": "Prusament", "material": "PETG", "roll_weight_g": 1000, "price": 10, "remaining_g": 500})
    server.spools = [grey_spool(1), spool(2, vendor="Prusament", name="", material="PETG", article_number="")]
    res = sync(owner).get_json()
    assert (res["created"], res["linked"]) == (2, 0) and len(owner.get("/api/spools").get_json()) == 4


def test_a_vendor_that_is_not_text_does_not_end_the_sync(owner, server):
    hand_roll(owner)
    server.spools = [grey_spool(1)]
    server.spools[0]["filament"]["vendor"] = {"name": 12}
    assert sync(owner).get_json()["created"] == 1


def test_more_than_a_page_is_read_and_a_spool_that_is_not_one_is_skipped(owner, server):
    server.spools = [spool(n) for n in range(1, 251)] + ["junk", {"id": "x"}, {"id": True}]
    res = sync(owner).get_json()
    assert (res["created"], res["skipped"], res["total"]) == (250, 3, 250)


def test_a_spool_with_nonsense_in_it_is_clamped_rather_than_refused(owner, server):
    server.spools = [spool(1, vendor=None, name="x" * 500, diameter=500, settings_extruder_temp=9999, settings_bed_temp=-5, color_hex="zzz",
                           weight=-4)]
    server.spools[0].update(remaining_weight=-20, initial_weight=0, price=-1, comment="c" * 5000)
    server.spools[0]["filament"]["vendor"] = None
    assert sync(owner).status_code == 200
    roll = rolls(owner)[1]
    assert roll["brand"] == "Spoolman" and len(roll["colour"]) == 40 and roll["diameter_mm"] == "1.75" and roll["print_temp_c"] is None
    assert roll["bed_temp_c"] is None and roll["colour_hex"] == "" and roll["remaining_g"] == "0.0" and roll["roll_weight_g"] == "1000.0"
    assert roll["price"] == "0.00" and len(roll["notes"]) == 1000


def test_a_sync_that_cannot_reach_spoolman_says_so_and_changes_nothing(owner, server):
    server.spools = [spool(1)]
    sync(owner)
    server.down = True
    res = owner.post("/api/spoolman/sync", json={}, headers={**H, **NL})
    assert res.status_code == 502 and "niet bereikbaar" in res.get_json()["error"]
    server.down = False
    server.answer = Reply(302, b"")
    assert sync(owner).status_code == 502
    server.answer = Reply(500, b"")
    assert sync(owner).get_json()["error"]
    server.answer = Reply(200, b"<html>")
    assert sync(owner).status_code == 502
    server.answer = Reply(200, b"{}")
    assert sync(owner).status_code == 502
    assert len(rolls(owner)) == 1


# --- the library to Spoolman ---------------------------------------------------------------------------------------

GREY = {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "colour_hex": "#8e9089", "barcode": "43992833229019",
        "roll_weight_g": 1000, "diameter_mm": "1.75", "print_temp_c": 220, "bed_temp_c": 55, "price": "19.32"}


def push(owner, dry=False):
    return owner.post("/api/spoolman/push-library" + ("?dry_run=1" if dry else ""), json={}, headers=H)


def test_the_library_is_put_in_spoolman_as_vendors_and_filaments(owner, server):
    make(owner, "/api/filament-library", GREY)
    make(owner, "/api/filament-library", {"brand": "Bambu Lab", "material": "PETG", "colour": "Zwart", "roll_weight_g": 1000, "diameter_mm": "1.75"})
    res = push(owner)
    assert res.status_code == 200 and res.get_json() == {"created": 2, "existing": 0, "vendors": 1, "skipped": 0, "left": 0}
    assert [path for path, _ in server.created] == ["/vendor", "/filament", "/filament"]
    assert server.created[0][1] == {"name": "Bambu Lab"}
    grey = server.created[1][1]
    assert grey == {"name": "Grijs", "vendor_id": 100, "material": "PLA Basic", "price": 19.32, "density": 1.24, "diameter": 1.75, "weight": 1000.0,
                    "article_number": "43992833229019", "settings_extruder_temp": 220, "settings_bed_temp": 55, "color_hex": "8E9089"}
    assert server.created[2][1]["density"] == 1.27 and "price" not in server.created[2][1]


def test_pushing_again_adds_nothing_and_a_dry_run_changes_nothing(owner, server):
    make(owner, "/api/filament-library", GREY)
    assert push(owner, dry=True).get_json()["created"] == 1 and server.created == []
    push(owner)
    again = push(owner).get_json()
    assert (again["created"], again["existing"], again["vendors"]) == (0, 1, 0) and len(server.created) == 2


def test_a_filament_spoolman_already_has_is_left_as_it_is(owner, server):
    server.vendors = [{"id": 5, "name": "BAMBU LAB"}]
    server.filaments = [{"id": 9, "name": "iets anders", "material": "pla", "article_number": "43992833229019", "price": 1.0, "vendor": server.vendors[0]},
                        {"id": 10, "name": "basic grijs", "material": "PETG", "article_number": "", "vendor": server.vendors[0]}]
    make(owner, "/api/filament-library", GREY)                                                  # same vendor and article number
    make(owner, "/api/filament-library", {**GREY, "material": "PETG", "barcode": "other"})     # same vendor, name and material
    res = push(owner).get_json()
    assert (res["created"], res["existing"], res["vendors"]) == (0, 2, 0) and server.created == []
    assert server.filaments[0]["price"] == 1.0


def test_an_entry_that_is_the_same_filament_twice_in_spoolman_terms_is_made_once(owner, server):
    make(owner, "/api/filament-library", {**GREY, "refill": True, "barcode": "", "sku": "A1"})
    make(owner, "/api/filament-library", {**GREY, "refill": False, "barcode": "", "sku": "A2"})
    assert push(owner).get_json()["created"] == 1


def test_the_library_is_not_changed_by_a_push_and_a_missing_spoolman_is_reported(owner, server):
    entry = make(owner, "/api/filament-library", GREY)
    push(owner)
    assert owner.get("/api/filament-library").get_json()[0]["id"] == entry["id"]
    server.down = True
    assert push(owner).status_code == 502


def test_a_push_is_refused_without_spoolman(owner):
    assert push(owner).status_code == 400
    assert owner.post("/api/spoolman/push-rolls", json={}, headers=H).status_code == 400


def test_a_big_library_goes_over_in_runs(owner, server, monkeypatch):
    from app import spoolman
    monkeypatch.setattr(spoolman, "MAX_CREATED", 2)
    for n in range(5):
        make(owner, "/api/filament-library", {**GREY, "colour": f"K{n}", "barcode": f"B{n}"})
    assert push(owner).get_json()["left"] == 3
    assert push(owner).get_json()["left"] == 1
    assert push(owner).get_json()["left"] == 0 and len(server.filaments) == 5


# --- the rolls to Spoolman ---------------------------------------------------------------------------------------

def push_rolls(owner, dry=False):
    return owner.post("/api/spoolman/push-rolls" + ("?dry_run=1" if dry else ""), json={}, headers=H)


def hand_roll(owner, **values):
    return make(owner, "/api/spools", {"brand": "Bambu Lab", "product_type": "Basic", "material": "PLA", "colour": "Grijs", "colour_hex": "#8e9089",
                                       "barcode": "43992833229019", "roll_weight_g": 1000, "price": 19.32, "remaining_g": 640, "notes": "plank 2", **values})


def test_a_roll_typed_in_here_becomes_a_spool_in_spoolman_and_stays_one_roll(owner, server):
    roll = hand_roll(owner)
    res = push_rolls(owner)
    assert res.status_code == 200 and res.get_json() == {"created": 1, "linked": 0, "filaments": 1, "vendors": 1, "skipped": 0, "left": 0}
    assert [path for path, _ in server.created] == ["/vendor", "/filament"]
    assert server.made == [{"filament_id": 101, "initial_weight": 1000.0, "remaining_weight": 640.0, "price": 19.32, "comment": "plank 2"}]
    assert server.created[1][1]["name"] == "Grijs" and server.created[1][1]["material"] == "PLA Basic"
    assert server.created[1][1]["article_number"] == "43992833229019"
    assert "comment" not in server.created[1][1]                                                  # the roll's notes are the spool's
    linked = [r for r in owner.get("/api/spools").get_json() if r["id"] == roll["id"]][0]
    assert linked["spoolman_id"] == 500
    sync(owner)                                                                                    # the spool comes back as the same roll
    assert len(owner.get("/api/spools").get_json()) == 1 and rolls(owner)[500]["id"] == roll["id"]
    assert push_rolls(owner).get_json()["created"] == 0 and len(server.made) == 1


def test_a_dry_run_of_the_rolls_changes_nothing_here_or_in_spoolman(owner, server):
    hand_roll(owner)
    assert push_rolls(owner, dry=True).get_json() == {"created": 1, "linked": 0, "filaments": 1, "vendors": 1, "skipped": 0, "left": 0}
    assert server.created == [] and server.made == [] and rolls(owner) == {}


def test_a_roll_uses_the_filament_spoolman_has_and_two_rolls_of_one_kind_make_it_once(owner, server):
    server.vendors = [{"id": 5, "name": "Bambu Lab"}]
    server.filaments = [{"id": 9, "name": "iets anders", "material": "PLA", "article_number": "43992833229019", "vendor": server.vendors[0]}]
    hand_roll(owner)
    hand_roll(owner, remaining_g=900)
    res = push_rolls(owner).get_json()
    assert res == {"created": 2, "linked": 0, "filaments": 0, "vendors": 0, "skipped": 0, "left": 0} and server.created == []
    assert [m["filament_id"] for m in server.made] == [9, 9]
    hand_roll(owner, barcode="", colour="Blauw")
    hand_roll(owner, barcode="", colour="Blauw", remaining_g=100)
    res = push_rolls(owner).get_json()
    assert (res["created"], res["filaments"]) == (2, 1) and len([c for c in server.created if c[0] == "/filament"]) == 1


def test_rolls_that_are_archived_from_spoolman_or_without_a_name_are_left_alone(owner, server):
    server.spools = [spool(1)]
    sync(owner)
    hand = hand_roll(owner)
    owner.patch(f"/api/spools/{hand['id']}", json={"archived": True}, headers=H)
    make(owner, "/api/spools", {"brand": "Naamloos", "roll_weight_g": 1000, "price": 10, "remaining_g": 500})
    assert push_rolls(owner).get_json() == {"created": 0, "linked": 0, "filaments": 0, "vendors": 0, "skipped": 1, "left": 0}
    assert server.made == []


def test_more_remaining_than_the_roll_weighs_is_sent_as_a_full_roll(owner, server):
    hand_roll(owner, remaining_g=1500)
    push_rolls(owner)
    assert server.made[0]["remaining_weight"] == 1000.0


def test_a_failure_half_way_keeps_the_links_so_a_second_run_does_not_make_the_first_spool_again(owner, server):
    hand_roll(owner, barcode="A", colour="Een")
    hand_roll(owner, barcode="B", colour="Twee")
    server.spool_limit = 1
    assert push_rolls(owner).status_code == 502
    assert len(rolls(owner)) == 1 and len(server.made) == 1
    server.spool_limit = None
    assert push_rolls(owner).get_json()["created"] == 1 and len(server.made) == 2 and len(rolls(owner)) == 2


def test_the_rolls_go_over_in_runs(owner, server, monkeypatch):
    from app import spoolman
    monkeypatch.setattr(spoolman, "MAX_CREATED", 1)
    hand_roll(owner, barcode="A", colour="Een")
    hand_roll(owner, barcode="B", colour="Twee")
    assert push_rolls(owner).get_json()["left"] == 1
    assert push_rolls(owner).get_json() == {"created": 1, "linked": 0, "filaments": 1, "vendors": 0, "skipped": 0, "left": 0}


def test_a_roll_spoolman_already_has_as_a_spool_is_linked_to_it_and_not_made_there_again(owner, server):
    server.spools = [grey_spool(1, remaining=600.0)]                   # in Spoolman already, never read here
    roll = hand_roll(owner)
    assert push_rolls(owner, dry=True).get_json() == {"created": 0, "linked": 1, "filaments": 0, "vendors": 0, "skipped": 0, "left": 0}
    assert rolls(owner) == {}                                          # a dry run links nothing
    assert push_rolls(owner).get_json()["linked"] == 1
    assert server.made == [] and server.created == []                 # no second spool, so no second roll at the next sync
    linked = rolls(owner)[1]
    assert linked["id"] == roll["id"] and linked["remaining_g"] == "600.0"
    assert sync(owner).get_json()["created"] == 0 and len(owner.get("/api/spools").get_json()) == 1


def test_a_second_roll_of_a_kind_spoolman_has_one_spool_of_is_still_made_there(owner, server):
    hand_roll(owner, remaining_g=120)
    nearly_full = hand_roll(owner, remaining_g=900)
    server.spools = [grey_spool(1, remaining=890.0)]
    res = push_rolls(owner).get_json()
    assert (res["created"], res["linked"]) == (1, 1) and len(server.made) == 1 and server.made[0]["remaining_weight"] == 120.0
    assert rolls(owner)[1]["id"] == nearly_full["id"]
    assert sync(owner).get_json()["created"] == 0 and len(owner.get("/api/spools").get_json()) == 2


# --- a roll from Spoolman is Spoolman's ----------------------------------------------------------------------------

def test_a_mirrored_roll_can_only_have_its_own_setting_changed(owner, server):
    server.spools = [spool(1)]
    sync(owner)
    roll = rolls(owner)[1]
    for body in ({"remaining_g": 1}, {"archived": True}, {"colour": "Rood"}, {"notify_low": True, "notes": "x"}):
        res = owner.patch(f"/api/spools/{roll['id']}", json=body, headers={**H, **NL})
        assert res.status_code == 409 and "Spoolman" in res.get_json()["error"], body
    assert owner.patch(f"/api/spools/{roll['id']}", json={"notify_low": True}, headers=H).status_code == 200
    assert owner.delete(f"/api/spools/{roll['id']}", headers=H).status_code == 409
    assert rolls(owner)[1]["colour"] == "Zwart"


def test_copying_product_details_to_rolls_with_the_same_barcode_skips_mirrored_ones(owner, server):
    server.spools = [spool(1, article_number="SAME")]
    sync(owner)
    mine = make(owner, "/api/spools", {"brand": "Eigen", "barcode": "SAME", "roll_weight_g": 1000, "price": 10, "remaining_g": 400})
    assert owner.get(f"/api/spools/{mine['id']}/siblings").get_json() == {"count": 0}
    res = post(owner, f"/api/spools/{mine['id']}/propagate", {"fields": ["brand"]})
    assert res.get_json() == {"updated": 0} and rolls(owner)[1]["brand"] == "Bambu Lab"


# --- what is used is Spoolman's to keep ------------------------------------------------------------------------------

def booked(owner, server):
    server.spools = [spool(7, remaining=500.0)]
    sync(owner)
    roll = rolls(owner)[7]
    project = make(owner, "/api/projects", sheet_payload(roll["id"]))
    return roll, project


def test_with_a_spoolman_a_calculation_books_nothing(owner, server, app):
    roll, project = booked(owner, server)
    res = post(owner, f"/api/projects/{project['id']}/book-stock", headers={**H, **NL})
    assert res.status_code == 409 and "Spoolman" in res.get_json()["error"]
    assert server.used == [] and rolls(owner)[7]["remaining_g"] == "500.0"
    assert owner.get(f"/api/projects/{project['id']}").get_json()["stock_booked_at"] is None
    assert sql(app, "SELECT count(*) AS n FROM spoolman_pending_use")[0]["n"] == 0


def test_a_roll_typed_in_by_hand_is_not_booked_either_while_there_is_a_spoolman(owner, server):
    mine = make(owner, "/api/spools", {"brand": "Eigen", "roll_weight_g": 1000, "price": 10, "remaining_g": 500})
    project = make(owner, "/api/projects", sheet_payload(mine["id"]))
    assert post(owner, f"/api/projects/{project['id']}/book-stock").status_code == 409
    assert [r for r in owner.get("/api/spools").get_json() if r["id"] == mine["id"]][0]["remaining_g"] == "500.0"


def test_once_spoolman_is_switched_off_a_calculation_books_again(owner, stand_in):
    mine = make(owner, "/api/spools", {"brand": "Eigen", "roll_weight_g": 1000, "price": 10, "remaining_g": 500})
    project = make(owner, "/api/projects", sheet_payload(mine["id"]))
    save_address(owner, URL)
    assert post(owner, f"/api/projects/{project['id']}/book-stock").status_code == 409
    save_address(owner, "")
    assert post(owner, f"/api/projects/{project['id']}/book-stock").status_code == 200
    assert owner.get("/api/spools").get_json()[0]["remaining_g"] == "430.0"


# --- what was booked while the app still reported it -------------------------------------------------------------

def test_what_was_booked_before_is_still_sent_by_the_next_sync(owner, server, app):
    server.spools = [spool(7, remaining=500.0)]
    sync(owner)
    sql(app, "INSERT INTO spoolman_pending_use (spoolman_id, grams) VALUES (7, 70)")
    assert owner.get("/api/spoolman").get_json()["pending"] == 1
    res = sync(owner).get_json()
    assert res["sent"] == 1 and server.used == [(7, 70.0)]
    assert owner.get("/api/spoolman").get_json()["pending"] == 0


def test_a_sync_that_cannot_send_what_is_owed_does_not_read_the_shelf_either(owner, server, app):
    server.spools = [spool(7, remaining=500.0)]
    sync(owner)
    sql(app, "INSERT INTO spoolman_pending_use (spoolman_id, grams) VALUES (7, 70)")
    server.spools[0]["remaining_weight"] = 300.0
    server.no_use = True
    assert sync(owner).status_code == 502
    assert rolls(owner)[7]["remaining_g"] == "500.0" and owner.get("/api/spoolman").get_json()["pending"] == 1
    server.no_use = False
    assert sync(owner).get_json()["sent"] == 1


def test_what_is_still_owed_is_taken_off_the_weight_spoolman_reports(owner, server, app, monkeypatch):
    from app import spoolman
    server.spools = [spool(1, remaining=800.0)]
    monkeypatch.setattr(spoolman, "flush", lambda *, wait: (0, 0))        # not sent yet when the shelf is written
    sql(app, "INSERT INTO spoolman_pending_use (spoolman_id, grams) VALUES (1, 30)")
    sync(owner)
    assert rolls(owner)[1]["remaining_g"] == "770.0"


def test_a_use_that_spoolman_refuses_for_good_is_dropped_and_not_retried_forever(owner, server, app):
    sql(app, "INSERT INTO spoolman_pending_use (spoolman_id, grams) VALUES (99, 5)")        # no such spool in Spoolman
    server.spools = [spool(1)]
    res = sync(owner).get_json()
    assert res["dropped"] == 1 and res["sent"] == 0
    assert owner.get("/api/spoolman").get_json()["pending"] == 0


# --- backup ------------------------------------------------------------------------------------------------------

def test_a_backup_keeps_a_restored_roll_linked_to_its_spool(owner, server, app):
    server.spools = [spool(1), spool(2)]
    sync(owner)
    doc = owner.get("/api/backup").get_json()
    assert sorted(s["spoolman_id"] for s in doc["spools"]) == [1, 2]
    assert "spoolman_pending_use" not in str(doc) and "spoolman_synced_at" not in str(doc)
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert sorted(rolls(owner)) == [1, 2]
    assert sync(owner).get_json()["created"] == 0                  # linked, so nothing is added a second time


@pytest.mark.parametrize("bad", ["1", 0, -3, True, 2 ** 31])
def test_a_backup_with_a_bad_spoolman_number_is_refused(owner, server, bad):
    server.spools = [spool(1)]
    sync(owner)
    doc = owner.get("/api/backup").get_json()
    doc["spools"][0]["spoolman_id"] = bad
    assert post(owner, "/api/backup/restore", doc).status_code == 400


def test_two_rolls_cannot_share_a_spoolman_number_in_a_backup(owner, server):
    server.spools = [spool(1), spool(2)]
    sync(owner)
    doc = owner.get("/api/backup").get_json()
    doc["spools"][1]["spoolman_id"] = doc["spools"][0]["spoolman_id"]
    assert post(owner, "/api/backup/restore", doc).status_code == 400


# --- who may --------------------------------------------------------------------------------------------------------

def test_everybody_may_read_the_status_but_only_an_administrator_may_sync(app, owner, server):
    member = join_with_passkey(app, owner)
    assert member.get("/api/spoolman").get_json()["can_sync"] is False
    assert member.post("/api/spoolman/sync", json={}, headers=H).status_code == 403


# --- the state of the connection, for the badge on its card -------------------------------------------------------

def connection(client, lang="en"):
    res = client.get("/api/spoolman/connection", headers={"X-Lang": lang})
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def test_the_connection_is_off_without_an_address_and_active_while_spoolman_answers(owner, stand_in):
    assert connection(owner) == {"state": "off", "message": None}
    save_address(owner, URL)
    assert connection(owner) == {"state": "active", "message": None}


def test_the_connection_is_offline_and_says_why_when_spoolman_does_not_answer(owner, server):
    server.down = True
    state = connection(owner)
    assert state["state"] == "offline" and "cannot be reached" in state["message"]
    assert "onbereikbaar" in connection(owner, "nl")["message"] or "niet bereikbaar" in connection(owner, "nl")["message"]
    server.down, server.answer = False, Reply(500, b"{}")
    assert "status 500" in connection(owner)["message"]                         # the answer of PR 135: the code is a parameter of its own
    server.answer = Reply(302, b"")
    assert "redirects" in connection(owner)["message"]


def test_the_connection_passes_on_a_verdict_and_nothing_of_what_spoolman_said(owner, server):
    server.answer = Reply(200, b'{"secret": "x"}')
    assert connection(owner) == {"state": "active", "message": None}


def test_everybody_signed_in_may_ask_for_the_state_and_nobody_else(app, owner, server):
    assert connection(join_with_passkey(app, owner))["state"] == "active"
    assert app.test_client().get("/api/spoolman/connection").status_code == 401


# --- the name of a filament in Spoolman: "material + type" and the colour alone ---------------------------------------

BAMBU_ID_ON = {"filament": [{"key": "bambulab_id", "field_type": "text"}]}
BAMBU_ID_ON_SPOOL = {"spool": [{"key": "bambulab_id", "field_type": "text"}]}


@pytest.mark.parametrize("text,expected", [
    ("PLA Matte", ("PLA", "Matte")), ("PLA", ("PLA", "")), ("PETG HF", ("PETG", "HF")), ("PLA+ Silk", ("PLA+", "Silk")), ("PLA-CF", ("PLA-CF", "")),
    ("pla  matte", ("pla", "matte")), ("PA12-CF Black Edition", ("PA12-CF", "Black Edition")), ("Support for PLA", ("Support for PLA", "")),
    ("Silk PLA", ("Silk PLA", "")), ("PLAIN", ("PLAIN", "")), ("", ("", "")), (None, ("", ""))])
def test_the_material_of_spoolman_is_split_into_material_and_type(text, expected):
    from app import spoolman
    assert spoolman.split_material(text) == expected


@pytest.mark.parametrize("text", ["PLA Matte", "PLA", "PETG HF", "PLA+ Silk", "TPU 95A", "ABS", "Support for PLA", "PA12-CF Black Edition", ""])
def test_split_and_join_round_trip(text):
    from app import spoolman
    assert spoolman.join_material(*spoolman.split_material(text)) == text


def test_a_sync_splits_material_into_material_and_type(owner, server):
    server.spools = [spool(1, name="Black", material="PLA Matte"), spool(2, name="Grey", material="PLA+ Silk"), spool(3, name="Red", material="Support for PLA"),
                     spool(4, name="White", material="PLA")]
    assert sync(owner).status_code == 200
    got = rolls(owner)
    assert [(got[n]["material"], got[n]["product_type"], got[n]["colour"]) for n in (1, 2, 3, 4)] == [
        ("PLA", "Matte", "Black"), ("PLA+", "Silk", "Grey"), ("Support for PLA", "", "Red"), ("PLA", "", "White")]
    server.spools[0]["filament"]["material"] = "PETG"                                   # and what Spoolman changes comes through, the type included
    sync(owner)
    assert (rolls(owner)[1]["material"], rolls(owner)[1]["product_type"]) == ("PETG", "")


def test_the_old_form_is_read_as_it_stands(owner, server):
    server.spools = [spool(1, name="Matte Black", material="PLA")]
    sync(owner)
    assert (rolls(owner)[1]["colour"], rolls(owner)[1]["product_type"], rolls(owner)[1]["material"]) == ("Matte Black", "", "PLA")


def test_the_old_form_is_recognised_and_never_rewritten(owner, server):
    server.vendors = [{"id": 5, "name": "BAMBU LAB"}]
    server.filaments = [{"id": 9, "name": "Matte Black", "material": "PLA", "article_number": "", "vendor": server.vendors[0]}]
    make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Matte", "material": "PLA", "colour": "Black", "roll_weight_g": 1000, "diameter_mm": "1.75"})
    res = push(owner).get_json()
    assert (res["created"], res["existing"]) == (0, 1) and server.created == []          # the filament it has is the one meant
    assert server.filaments[0]["name"] == "Matte Black" and server.filaments[0]["material"] == "PLA"
    make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Silk", "material": "PLA", "colour": "Gold", "roll_weight_g": 1000, "diameter_mm": "1.75"})
    server.filaments.append({"id": 10, "name": "Gold", "material": "PLA Silk", "article_number": "", "vendor": server.vendors[0]})       # and the new form is found too
    again = push(owner).get_json()
    assert (again["created"], again["existing"]) == (0, 2) and server.created == []


def test_a_roll_typed_in_here_is_linked_to_a_spool_in_either_form(owner, server):
    first = hand_roll(owner, product_type="Matte", material="PLA", colour="Black", barcode="")
    second = hand_roll(owner, product_type="Silk", material="PLA", colour="Gold", barcode="")
    server.spools = [spool(1, name="Matte Black", material="PLA", article_number=""), spool(2, name="Gold", material="PLA Silk", article_number="")]
    assert sync(owner).get_json()["linked"] == 2
    assert rolls(owner)[1]["id"] == first["id"] and rolls(owner)[2]["id"] == second["id"]


# --- the Bambu Lab ID, in Spoolman's own field `bambulab_id` ----------------------------------------------------------

def test_the_bambulab_id_is_read_from_the_spool_or_else_the_filament(owner, server):
    on_spool = spool(1)
    on_spool["extra"] = {"bambulab_id": '"20202"'}
    server.spools = [on_spool, spool(2, extra={"bambulab_id": '"10101"'}), spool(3, extra={"bambulab_id": "30303"}), spool(4, extra={"bambulab_id": "12"}),
                     spool(5), spool(6, extra={"bambulab_id": '"' + "9" * 40 + '"'})]
    sync(owner)
    got = rolls(owner)
    assert [got[n]["filament_id"] for n in (1, 2, 3, 4, 5)] == ["20202", "10101", "30303", "12", ""]
    assert got[6]["filament_id"] == "9" * 20                                                  # clamped like every other value from Spoolman


def test_a_sync_without_a_bambulab_id_keeps_the_local_one_and_one_from_spoolman_wins(owner, server):
    roll = hand_roll(owner, filament_id="10101")
    push_rolls(owner)
    assert "extra" not in server.made[0]                                                      # Spoolman has no such field here: nothing is sent, and that is no error
    sync(owner)
    assert rolls(owner)[500]["id"] == roll["id"] and rolls(owner)[500]["filament_id"] == "10101"
    server.spools[0]["extra"] = {"bambulab_id": '"20202"'}
    sync(owner)
    assert rolls(owner)[500]["filament_id"] == "20202"
    server.spools[0]["extra"] = {}
    sync(owner)
    assert rolls(owner)[500]["filament_id"] == "20202"                                        # Spoolman not giving one is not Spoolman wiping it


def test_the_bambulab_id_goes_with_a_new_filament_where_spoolman_has_the_field(owner, server):
    server.fields = BAMBU_ID_ON
    hand_roll(owner, filament_id="10101")
    push_rolls(owner)
    assert server.created[1][1]["extra"] == {"bambulab_id": '"10101"'} and "extra" not in server.made[0]


def test_the_bambulab_id_goes_with_a_new_spool_where_the_field_is_on_spools(owner, server):
    server.fields = BAMBU_ID_ON_SPOOL
    hand_roll(owner, filament_id="10101")
    push_rolls(owner)
    assert "extra" not in server.created[1][1] and server.made[0]["extra"] == {"bambulab_id": '"10101"'}


def test_the_filament_wins_when_both_have_the_field_and_a_roll_without_an_id_sends_nothing(owner, server):
    server.fields = {**BAMBU_ID_ON, **BAMBU_ID_ON_SPOOL}
    hand_roll(owner, filament_id="10101")
    hand_roll(owner, colour="Zwart", barcode="2", filament_id="")
    push_rolls(owner)
    assert server.created[1][1]["extra"] == {"bambulab_id": '"10101"'} and "extra" not in server.created[2][1]
    assert all("extra" not in made for made in server.made)


def test_a_number_field_takes_a_numeric_id_only(owner, server):
    server.fields = {"filament": [{"key": "bambulab_id", "field_type": "integer"}]}
    hand_roll(owner, filament_id="10101")
    hand_roll(owner, colour="Zwart", barcode="2", filament_id="A00")
    push_rolls(owner)
    assert server.created[1][1]["extra"] == {"bambulab_id": "10101"} and "extra" not in server.created[2][1]


def test_a_spoolman_that_cannot_list_its_fields_still_gets_the_roll(owner, server):
    server.no_fields = True
    hand_roll(owner, filament_id="10101")
    assert push_rolls(owner).get_json()["created"] == 1 and "extra" not in server.created[1][1]


def test_the_library_goes_with_the_bambulab_id_too(owner, server):
    server.fields = BAMBU_ID_ON
    make(owner, "/api/filament-library", {**GREY, "filament_id": "10101"})
    push(owner)
    assert server.created[1][1]["extra"] == {"bambulab_id": '"10101"'}


def test_a_roll_keeps_a_bambulab_id_of_at_most_20_characters(owner):
    roll = make(owner, "/api/spools", {"brand": "Bambu Lab", "material": "PLA", "colour": "Black", "roll_weight_g": 1000, "price": 15, "remaining_g": 1000,
                                       "filament_id": "10101"})
    assert roll["filament_id"] == "10101"
    assert owner.patch(f"/api/spools/{roll['id']}", json={"filament_id": "10102"}, headers=H).get_json()["filament_id"] == "10102"
    assert owner.post("/api/spools", json={"brand": "x", "roll_weight_g": 1, "price": 1, "remaining_g": 1, "filament_id": "x" * 21}, headers=H).status_code == 400


# --- an invoice that puts rolls in the stock, and on to Spoolman ------------------------------------------------------

def invoice_rolls(client, only=None, **body):
    """Read the synthetic Bambu Lab invoice and apply it with as many rolls as were bought on each line (or on the colours named)."""
    from tests.bambu_invoices import invoice_pdf
    from tests.test_filament_library import upload
    lines = upload(client, invoice_pdf()).get_json()["lines"]
    lines = [{**line, "rolls": line["quantity"]} if only is None or line["colour"] in only else line for line in lines]
    return client.post("/api/filament-library/invoice/apply", json={"order_number": "EN000000000000000001", "lines": lines, **body}, headers=H)


def test_invoice_rolls_are_pushed_as_new_spools_and_linked(owner, server, shop):
    res = invoice_rolls(owner).get_json()
    assert (res["rolls"], res["spoolman"]["pushed"], res["spoolman"]["created"]) == (4, 4, 4) and "error" not in res["spoolman"]
    filaments = [body for path, body in server.created if path == "/filament"]
    assert sorted((f["name"], f["material"]) for f in filaments) == [("Gray", "PLA Basic"), ("Plum", "PLA Matte"), ("Red", "PLA Basic")]       # three filaments for four rolls
    assert len(server.made) == 4
    made = rolls(owner)
    assert sorted(made) == [500, 501, 502, 503] and all(r["notes"].startswith("Bambu Lab bestelling EN000000000000000001") for r in made.values())
    assert len(owner.get("/api/spools").get_json()) == 4
    done = sync(owner).get_json()                                                                  # the spools come back as the rolls that made them
    assert (done["created"], done["linked"], len(owner.get("/api/spools").get_json())) == (0, 0, 4)
    red = [r for r in rolls(owner).values() if r["colour"] == "Red"]
    assert [(r["product_type"], r["material"], r["filament_id"]) for r in red] == [("Basic", "PLA", "10200")] * 2      # "PLA Basic" read back as material and type


def test_the_bambulab_id_of_an_invoice_roll_goes_to_spoolman(owner, server, shop):
    server.fields = BAMBU_ID_ON
    invoice_rolls(owner)
    ids = {body["name"]: body["extra"] for path, body in server.created if path == "/filament"}
    assert ids == {"Gray": {"bambulab_id": '"10103"'}, "Red": {"bambulab_id": '"10200"'}, "Plum": {"bambulab_id": '"11204"'}}


def test_a_new_invoice_roll_is_never_linked_to_an_old_spool_of_the_same_filament(owner, server, shop):
    server.vendors = [{"id": 5, "name": "Bambu Lab"}]
    server.filaments = [{"id": 9, "name": "Red", "material": "PLA Basic", "article_number": "43000000000004", "vendor": server.vendors[0]}]
    server.spools = [{"id": 1, "archived": False, "price": 10.0, "remaining_weight": 210.0, "initial_weight": 1000.0, "used_weight": 790.0, "comment": "",
                      "location": None, "filament": server.filaments[0]}]                          # an old, half-used spool that no roll here is yet
    res = invoice_rolls(owner, only={"Red"}).get_json()
    assert (res["rolls"], res["spoolman"]["created"], res["spoolman"]["linked"], len(server.made)) == (2, 2, 0, 2)
    assert 1 not in rolls(owner)                                                                   # the old spool is not one of them
    sync(owner)
    assert sorted(r["remaining_g"] for r in rolls(owner).values()) == ["1000.0", "1000.0", "210.0"]


def test_a_failed_push_keeps_the_rolls_here(owner, server, shop):
    server.down = True
    res = invoice_rolls(owner)
    assert res.status_code == 200
    answer = res.get_json()
    assert answer["rolls"] == 4 and answer["spoolman"]["pushed"] == 0 and answer["spoolman"]["error"]
    assert len(owner.get("/api/spools").get_json()) == 4 and not rolls(owner)                      # here, typed in as they are, not linked
    server.down = False
    assert push_rolls(owner).get_json()["created"] == 4                                            # and *Rollen naar Spoolman* does it later


def test_only_the_rolls_of_the_invoice_are_pushed(owner, server, shop):
    hand_roll(owner, colour="Zwart", barcode="2")                                                  # a roll typed in before, waiting for *Rollen naar Spoolman*
    invoice_rolls(owner)
    assert len(server.made) == 4 and len(owner.get("/api/spools").get_json()) == 5
    assert push_rolls(owner).get_json()["created"] == 1


def test_nothing_goes_to_spoolman_for_somebody_who_is_no_administrator_or_without_spoolman(app, owner, server, shop):
    member = join_with_passkey(app, owner)
    res = invoice_rolls(member).get_json()
    assert res["rolls"] == 4 and res["spoolman"] is None and server.created == [] and server.made == []
    server.spools = []
    server.down = True
    assert invoice_rolls(owner, only={"Red"}).get_json()["spoolman"]["error"]                      # an administrator is told when it fails, nobody else


def test_without_spoolman_the_invoice_rolls_stay_here(owner, stand_in, shop):
    res = invoice_rolls(owner).get_json()
    assert res["rolls"] == 4 and res["spoolman"] is None and stand_in.created == []


def test_a_type_without_a_material_stays_in_the_name_and_is_never_a_material(owner, server):
    make(owner, "/api/filament-library", {"brand": "Bambu Lab", "product_type": "Matte", "colour": "Black", "roll_weight_g": 1000, "diameter_mm": "1.75"})
    push(owner)
    made = server.created[1][1]
    assert made["name"] == "Matte Black" and "material" not in made                          # nothing to put "Matte" behind
