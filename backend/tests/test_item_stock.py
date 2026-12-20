"""Stock of packaging, parts and accessories: added by an amount (never typed as a total), taken off by orders, given back by a change, a
cancellation or a deletion, kept in the backup, and shown in the overview."""
from decimal import Decimal

from tests.test_auth_api import H
from tests.test_domain_api import make, owner, sheet_payload      # noqa: F401  (fixture)
from tests.test_orders import line, new_order

BOX = {"name": "Doos klein", "price": "0.50"}
CABLE = {"name": "Kabel", "price": "1.00", "unit": "stuks"}


def stock_of(owner, path, item_id):
    return Decimal([i for i in owner.get(f"/api/{path}").get_json() if i["id"] == item_id][0]["stock"])


def item_line(kind, item, quantity=1, **extra):
    return line(item["name"], quantity, "1.00", "21", cost_price="1.00", margin_pct="0", stock_kind=kind, stock_item_id=item["id"], **extra)


def test_a_new_item_starts_with_the_amount_given_and_without_one_with_none(owner):
    assert make(owner, "/api/packaging", BOX)["stock"] in ("0", "0.000")
    with_stock = make(owner, "/api/packaging", {**BOX, "name": "Doos groot", "stock_delta": 20})
    assert Decimal(with_stock["stock"]) == 20


def test_stock_changes_by_an_amount_and_never_by_a_total(owner):
    box = make(owner, "/api/packaging", {**BOX, "stock_delta": 10})
    assert owner.patch(f"/api/packaging/{box['id']}", json={"stock_delta": 50}, headers=H).status_code == 200
    assert stock_of(owner, "packaging", box["id"]) == 60
    owner.patch(f"/api/packaging/{box['id']}", json={"stock_delta": -10}, headers=H)
    assert stock_of(owner, "packaging", box["id"]) == 50
    owner.patch(f"/api/packaging/{box['id']}", json={"stock": 5}, headers=H)             # a total is not a field: nothing to change
    assert stock_of(owner, "packaging", box["id"]) == 50


def test_writing_off_more_than_there_is_is_refused(owner):
    box = make(owner, "/api/packaging", {**BOX, "stock_delta": 3})
    res = owner.patch(f"/api/packaging/{box['id']}", json={"stock_delta": -4}, headers=H)
    assert res.status_code == 400
    assert stock_of(owner, "packaging", box["id"]) == 3


def test_parts_and_accessories_have_stock_too(owner):
    part = make(owner, "/api/parts", {"name": "Magneet", "price": "0.10", "unit": "stuks", "stock_delta": 7})
    cable = make(owner, "/api/accessories", {**CABLE, "stock_delta": 4})
    assert Decimal(part["stock"]) == 7 and Decimal(cable["stock"]) == 4


def test_an_order_takes_its_items_off_the_stock_and_a_change_moves_only_the_difference(owner):
    box = make(owner, "/api/packaging", {**BOX, "stock_delta": 10})
    order = new_order(owner, [item_line("packaging", box, 3, packaging=True)])
    assert stock_of(owner, "packaging", box["id"]) == 7
    body = {**order, "customer_id": order["customer_id"], "lines": [item_line("packaging", box, 5, packaging=True)]}
    assert owner.put(f"/api/orders/{order['id']}", json=body, headers=H).status_code == 200
    assert stock_of(owner, "packaging", box["id"]) == 5
    assert owner.put(f"/api/orders/{order['id']}", json=body, headers=H).status_code == 200      # saved again: nothing is booked twice
    assert stock_of(owner, "packaging", box["id"]) == 5


def test_cancelling_gives_back_and_uncancelling_takes_again(owner):
    box = make(owner, "/api/packaging", {**BOX, "stock_delta": 10})
    order = new_order(owner, [item_line("packaging", box, 4, packaging=True)])
    owner.patch(f"/api/orders/{order['id']}/status", json={"status": "geannuleerd"}, headers=H)
    assert stock_of(owner, "packaging", box["id"]) == 10
    owner.patch(f"/api/orders/{order['id']}/status", json={"status": "nieuw"}, headers=H)
    assert stock_of(owner, "packaging", box["id"]) == 6
    owner.patch(f"/api/orders/{order['id']}/status", json={"status": "verstuurd"}, headers=H)      # sent is still taken
    assert stock_of(owner, "packaging", box["id"]) == 6


def test_deleting_an_order_gives_the_items_back(owner):
    cable = make(owner, "/api/accessories", {**CABLE, "stock_delta": 5})
    order = new_order(owner, [item_line("accessory", cable, 2, optional=True)])
    assert stock_of(owner, "accessories", cable["id"]) == 3
    assert owner.delete(f"/api/orders/{order['id']}", headers=H).status_code == 200
    assert stock_of(owner, "accessories", cable["id"]) == 5


def test_a_copy_of_an_order_takes_its_items_again(owner):
    box = make(owner, "/api/packaging", {**BOX, "stock_delta": 10})
    order = new_order(owner, [item_line("packaging", box, 2, packaging=True)])
    assert owner.post(f"/api/orders/{order['id']}/duplicate", headers=H).status_code == 201
    assert stock_of(owner, "packaging", box["id"]) == 6


def test_the_parts_of_a_model_are_taken_per_piece(owner):
    part = make(owner, "/api/parts", {"name": "Magneet", "price": "0.10", "unit": "stuks", "stock_delta": 20})
    payload = sheet_payload()
    payload["data"]["parts"] = [{"group": "onderdeel", "part_id": part["id"], "label": "Magneet", "quantity": 4, "unit": "stuks", "unit_price": "0.10"}]
    project = owner.post("/api/projects", json=payload, headers=H).get_json()
    new_order(owner, [line(project["name"], 3, "10.00", "21", project_id=project["id"])])
    assert stock_of(owner, "parts", part["id"]) == 8


def test_an_item_that_is_no_item_or_a_bad_link_is_refused(owner):
    res = owner.post("/api/orders", json={"customer_id": new_order(owner)["customer_id"], "lines": [line(stock_kind="box", stock_item_id="x")]}, headers=H)
    assert res.status_code == 400


def test_an_order_can_take_more_than_there_is_and_the_stock_goes_below_zero(owner):
    box = make(owner, "/api/packaging", {**BOX, "stock_delta": 1})
    new_order(owner, [item_line("packaging", box, 3, packaging=True)])
    assert stock_of(owner, "packaging", box["id"]) == -2


def test_the_overview_lists_low_filament_and_every_item(owner):
    owner_roll = make(owner, "/api/spools", {"brand": "Bambu", "product_type": "PLA Basic", "material": "PLA", "colour": "Zwart", "roll_weight_g": 1000,
                                             "price": 20, "remaining_g": 400, "barcode": "111"})
    make(owner, "/api/spools", {"brand": "Bambu", "product_type": "PLA Basic", "material": "PLA", "colour": "Wit", "roll_weight_g": 1000,
                                "price": 20, "remaining_g": 900, "barcode": "222"})
    make(owner, "/api/spools", {"brand": "Bambu", "product_type": "PLA Basic", "material": "PLA", "colour": "Rood", "roll_weight_g": 1000,
                                "price": 20, "remaining_g": 1000, "barcode": "333"})
    make(owner, "/api/packaging", {**BOX, "stock_delta": 12})
    data = owner.get("/api/stock-overview").get_json()
    assert [k["colour"] for k in data["low_filament"]] == ["Zwart", "Wit"] and owner_roll["id"] in data["low_filament"][0]["spool_ids"]
    assert data["packaging"][0]["stock"] == "12" and data["parts"] == [] and data["limit_g"] == 1000


def test_a_backup_keeps_the_stock_and_what_orders_took(owner):
    box = make(owner, "/api/packaging", {**BOX, "stock_delta": 10})
    order = new_order(owner, [item_line("packaging", box, 4, packaging=True)])
    doc = owner.get("/api/backup").get_json()
    assert Decimal([i for i in doc["packaging"] if i["id"] == box["id"]][0]["stock"]) == 6
    assert doc["stock_bookings"][0]["order_id"] == order["id"] and Decimal(doc["stock_bookings"][0]["quantity"]) == 4
    assert doc["format_version"] >= 12
