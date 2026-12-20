"""The print planning: the plates of the orders in progress, their times, what cannot be read, and the start a person hangs on each."""
from io import BytesIO

from tests import printfiles as pf
from tests.test_auth_api import H
from tests.test_domain_api import make, owner, sheet_payload      # noqa: F401  (fixture)
from tests.test_orders import line, new_order


def upload(owner, content, name):
    res = owner.post("/api/print-files", data={"file": (BytesIO(content), name)}, headers=H, content_type="multipart/form-data")
    assert res.status_code in (200, 201), res.get_json()
    return res.get_json()["id"]


def model(owner, name, *files):
    return make(owner, "/api/projects", {**sheet_payload(), "name": name, "calc_files": list(files)})


def order_of(owner, lines, status="in_behandeling", **extra):
    return new_order(owner, lines, status=status, **extra)


def listed(owner):
    res = owner.get("/api/print-plan")
    assert res.status_code == 200, res.get_json()
    return res.get_json()["items"]


def test_every_plate_of_every_piece_of_a_model_in_progress_is_listed_with_its_own_time(owner):
    sliced = upload(owner, pf.sliced_3mf(), "lamp.3mf")
    lamp = model(owner, "Lamp", sliced)
    order = order_of(owner, [line("Lamp", 2, project_id=lamp["id"]), line("Verzending", 1, "6.05")])
    items = listed(owner)
    assert [(i["order_id"], i["copy"], i["plate"], i["quantity"], i["unknown"]) for i in items] == [
        (order["id"], 1, 1, 2, None), (order["id"], 1, 2, 2, None), (order["id"], 2, 1, 2, None), (order["id"], 2, 2, 2, None)]
    assert [i["hours"] for i in items] == [3.06, 1.0, 3.06, 1.0]               # 11000 s = 3.06 h and 3600 s = 1 h: a line of 2 is two entries, not one of double the time
    assert items[0]["project_name"] == "Lamp" and items[0]["filename"] == "lamp.3mf" and items[0]["planned_start"] is None


def test_only_orders_in_progress_count(owner):
    sliced = upload(owner, pf.sliced_3mf(), "lamp.3mf")
    lamp = model(owner, "Lamp", sliced)
    for status in ("nieuw", "verwerkt", "verstuurd", "afgehandeld", "geannuleerd"):
        order_of(owner, [line("Lamp", 1, project_id=lamp["id"])], status=status)
    assert listed(owner) == []


def test_what_cannot_be_read_is_listed_with_a_reason_and_no_hours(owner):
    stl = upload(owner, pf.stl_binary(), "kubus.stl")
    cube = model(owner, "Kubus", stl)
    bare = model(owner, "Zonder bestand")
    order_of(owner, [line("Kubus", 1, project_id=cube["id"]), line("Los", 1, project_id=bare["id"])])
    order_of(owner, [line("Verzending", 1, "6.05")], subject="Alleen verzending")
    got = {(i["project_name"], i["unknown"]): i["hours"] for i in listed(owner)}
    assert got == {("Kubus", "not_sliced"): None, ("Zonder bestand", "no_file"): None, ("", "no_model"): None}


def test_a_start_can_be_set_changed_and_cleared_and_it_is_checked(owner):
    sliced = upload(owner, pf.sliced_3mf(), "lamp.3mf")
    lamp = model(owner, "Lamp", sliced)
    order = order_of(owner, [line("Lamp", 1, project_id=lamp["id"])])
    entry = {"order_id": order["id"], "project_id": lamp["id"], "file_id": sliced, "plate": 2}
    assert owner.put("/api/print-plan", json={**entry, "planned_start": "2026-12-21T09:30"}, headers=H).get_json() == {"planned_start": "2026-12-21T09:30"}
    assert {i["plate"]: i["planned_start"] for i in listed(owner)} == {1: None, 2: "2026-12-21T09:30"}
    owner.put("/api/print-plan", json={**entry, "planned_start": "2026-12-22T08:00:30"}, headers=H)
    assert {i["plate"]: i["planned_start"] for i in listed(owner)}[2] == "2026-12-22T08:00"
    owner.put("/api/print-plan", json={**entry, "planned_start": None}, headers=H)
    assert {i["planned_start"] for i in listed(owner)} == {None}
    for bad in ("morgen", "2026-12-21T09:30+01:00", "1999-01-01T00:00"):
        assert owner.put("/api/print-plan", json={**entry, "planned_start": bad}, headers=H).status_code == 400
    assert owner.put("/api/print-plan", json={**entry, "order_id": "00000000-0000-4000-8000-000000000000", "planned_start": "2026-12-21T09:30"}, headers=H).status_code == 404


def test_each_piece_of_a_line_gets_its_own_start_and_a_start_from_before_the_pieces_is_the_first(owner):
    sliced = upload(owner, pf.sliced_3mf(), "lamp.3mf")
    lamp = model(owner, "Lamp", sliced)
    order = order_of(owner, [line("Lamp", 2, project_id=lamp["id"])])
    entry = {"order_id": order["id"], "project_id": lamp["id"], "file_id": sliced, "plate": 1}
    owner.put("/api/print-plan", json={**entry, "planned_start": "2026-12-21T09:30"}, headers=H)               # no `copy`: the first piece
    owner.put("/api/print-plan", json={**entry, "copy": 2, "planned_start": "2026-12-22T10:00"}, headers=H)
    assert {(i["copy"], i["plate"]): i["planned_start"] for i in listed(owner)} == {(1, 1): "2026-12-21T09:30", (1, 2): None, (2, 1): "2026-12-22T10:00", (2, 2): None}
    owner.put("/api/print-plan", json={**entry, "copy": 1, "planned_start": None}, headers=H)
    assert {(i["copy"], i["plate"]): i["planned_start"] for i in listed(owner)}[(2, 1)] == "2026-12-22T10:00"      # clearing one piece leaves the other
    assert owner.put("/api/print-plan", json={**entry, "copy": 0, "planned_start": "2026-12-21T09:30"}, headers=H).status_code == 400
    doc = owner.get("/api/backup").get_json()
    assert doc["print_plan"] == [{**entry, "copy": 2, "planned_start": "2026-12-22T10:00"}]


def test_a_start_goes_with_its_order(owner):
    stl = upload(owner, pf.stl_binary(), "kubus.stl")
    cube = model(owner, "Kubus", stl)
    order = order_of(owner, [line("Kubus", 1, project_id=cube["id"])])
    owner.put("/api/print-plan", json={"order_id": order["id"], "project_id": cube["id"], "file_id": stl, "plate": 0, "planned_start": "2026-12-21T09:30"}, headers=H)
    assert listed(owner)[0]["planned_start"] == "2026-12-21T09:30"          # an entry without a time can be planned as well
    assert owner.delete(f"/api/orders/{order['id']}", headers=H).status_code in (200, 204)
    assert listed(owner) == []


def test_the_planned_starts_survive_a_backup_and_a_restore_and_bad_rows_are_refused_or_let_go(owner):
    sliced = upload(owner, pf.sliced_3mf(), "lamp.3mf")
    lamp = model(owner, "Lamp", sliced)
    order = order_of(owner, [line("Lamp", 1, project_id=lamp["id"])])
    entry = {"order_id": order["id"], "project_id": lamp["id"], "file_id": sliced, "plate": 1}
    owner.put("/api/print-plan", json={**entry, "planned_start": "2026-12-21T09:30"}, headers=H)
    doc = owner.get("/api/backup").get_json()
    assert doc["print_plan"] == [{**entry, "copy": 1, "planned_start": "2026-12-21T09:30"}]
    owner.put("/api/print-plan", json={**entry, "planned_start": None}, headers=H)
    assert {i["planned_start"] for i in listed(owner)} == {None}
    assert owner.post("/api/backup/restore", json=doc, headers=H).status_code == 200
    assert {i["plate"]: i["planned_start"] for i in listed(owner)} == {1: "2026-12-21T09:30", 2: None}
    stray = {**doc["print_plan"][0], "order_id": "00000000-0000-4000-8000-000000000000"}               # an order that is not in the file: let go
    assert owner.post("/api/backup/restore", json={**doc, "print_plan": [stray, doc["print_plan"][0], doc["print_plan"][0]]}, headers=H).status_code == 200
    assert [i["planned_start"] for i in listed(owner)] == ["2026-12-21T09:30", None]
    assert owner.post("/api/backup/restore", json={**doc, "print_plan": [{**doc["print_plan"][0], "planned_start": "morgen"}]}, headers=H).status_code == 400
    old = {k: v for k, v in doc.items() if k != "print_plan"}
    old["format_version"] = 12                                                                      # from before there was a planning
    assert owner.post("/api/backup/restore", json=old, headers=H).status_code == 200 and {i["planned_start"] for i in listed(owner)} == {None}


NAMED_INFO = """<?xml version="1.0" encoding="UTF-8"?><config>
<plate><metadata key="index" value="1"/><metadata key="prediction" value="3600"/><metadata key="weight" value="10"/>
  <object identify_id="1" name="Vaas" skipped="false"/><object identify_id="2" name="Deksel" skipped="false"/><object identify_id="3" name="Vaas" skipped="false"/>
  <object identify_id="4" name="Gesneuveld" skipped="true"/>
  <filament id="1" type="PLA" color="#FFFFFF" used_m="1" used_g="10"/></plate>
<plate><metadata key="index" value="2"/><metadata key="prediction" value="7200"/><metadata key="weight" value="20"/>
  <filament id="1" type="PLA" color="#FFFFFF" used_m="2" used_g="20"/></plate></config>"""
NAMED_SETTINGS = ('<?xml version="1.0"?><config><plate><metadata key="plater_id" value="1"/><metadata key="plater_name" value="  Voorkant\n"/></plate>'
                  '<plate><metadata key="plater_id" value="2"/><metadata key="plater_name" value=""/></plate></config>')


def picture():
    from PIL import Image
    out = BytesIO()
    Image.new("RGB", (32, 32), (200, 0, 0)).save(out, "PNG")
    return out.getvalue()


def named_file():
    return pf.zip_bytes({"Metadata/slice_info.config": NAMED_INFO, "Metadata/model_settings.config": NAMED_SETTINGS, "Metadata/plate_1.png": picture()})


def test_a_plate_has_the_name_it_was_given_the_objects_on_it_and_whether_there_is_a_picture(owner):
    fid = upload(owner, named_file(), "set.gcode.3mf")
    lamp = model(owner, "Set", fid)
    order_of(owner, [line("Set", 1, project_id=lamp["id"])])
    first, second = listed(owner)
    assert (first["plate_name"], first["objects"], first["picture"]) == ("Voorkant", ["Vaas", "Deksel"], True)       # a skipped object and a repeat are left out
    assert (second["plate_name"], second["objects"], second["picture"]) == ("", [], False)                         # a plate without any of it says nothing
    assert owner.get(f"/api/print-files/{fid}/preview?plate=1").status_code == 200
    plates = owner.get(f"/api/print-files/{fid}").get_json()["analysis"]["plates"]
    assert [(p["name"], p["picture"]) for p in plates] == [("Voorkant", True), ("", False)]


def test_a_file_stored_before_the_names_were_read_gets_them_when_it_is_listed(owner, app):
    fid = upload(owner, named_file(), "set.gcode.3mf")
    lamp = model(owner, "Set", fid)
    order_of(owner, [line("Set", 1, project_id=lamp["id"])])
    from app.http import pool
    with app.app_context(), pool().connection() as conn:                                                  # what an older release stored: no name, objects or picture
        conn.execute("UPDATE print_files SET analysis = json_remove(json_remove(json_remove(json_remove(analysis, '$.plates[0].name'), '$.plates[0].objects'), "
                     "'$.plates[0].picture'), '$.plates[1].name')")
    first = listed(owner)[0]
    assert (first["plate_name"], first["objects"], first["picture"]) == ("Voorkant", ["Vaas", "Deksel"], True)
    with app.app_context(), pool().read() as conn:
        assert conn.execute("SELECT json_extract(analysis, '$.plates[0].name') AS n FROM print_files").fetchone()["n"] == "Voorkant"       # written back, so not read again


def test_a_file_without_slicer_names_lists_its_plates_without_them(owner):
    fid = upload(owner, pf.sliced_3mf(), "lamp.3mf")
    lamp = model(owner, "Lamp", fid)
    order_of(owner, [line("Lamp", 1, project_id=lamp["id"])])
    first = listed(owner)[0]
    assert (first["plate_name"], first["objects"], first["picture"]) == ("", ["USW rack-mount"], False)           # the objects are still the slicer's
