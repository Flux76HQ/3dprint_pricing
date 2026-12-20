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


def test_every_plate_of_a_model_in_progress_is_listed_with_its_time_times_the_quantity(owner):
    sliced = upload(owner, pf.sliced_3mf(), "lamp.3mf")
    lamp = model(owner, "Lamp", sliced)
    order = order_of(owner, [line("Lamp", 2, project_id=lamp["id"]), line("Verzending", 1, "6.05")])
    items = listed(owner)
    assert [(i["order_id"], i["plate"], i["quantity"], i["unknown"]) for i in items] == [(order["id"], 1, 2, None), (order["id"], 2, 2, None)]
    assert [i["hours"] for i in items] == [6.12, 2.0]                          # 11000 s = 3.06 h and 3600 s = 1 h, each twice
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
    assert doc["print_plan"] == [{**entry, "planned_start": "2026-12-21T09:30"}]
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
