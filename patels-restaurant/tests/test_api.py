from datetime import date, timedelta

import pytest

import app as appmod
from app import calc_bill, create_app

ADMIN = {"X-Staff-Key": "admin-key"}
SERVER = {"X-Staff-Key": "server-key"}
TOMORROW = (date.today() + timedelta(days=1)).isoformat()


@pytest.fixture
def client(tmp_path):
    a = create_app({"DATABASE": str(tmp_path / "t.db"), "ADMIN_KEY": "admin-key", "SERVER_KEY": "server-key",
                    "TESTING": True})
    return a.test_client()


def menu_id(client, name, channel="all"):
    return next(i["id"] for i in client.get(f"/api/menu?channel={channel}").get_json()["items"] if i["name"] == name)


def seat(client, n=5, adults=2, kids=1, **kw):
    return client.post(f"/api/staff/tables/{n}/seat", json={"adults": adults, "kids": kids, **kw}, headers=SERVER)


# ---------------------------------------------------------------- bill maths
def test_bill_small_party_no_gratuity():
    b = calc_bill(100, 4)
    assert b == {"subtotal": 100, "gratuity": 0, "tax": 13.0, "total": 113.0}


def test_bill_large_party_gratuity_then_tax():
    b = calc_bill(100, 6)
    assert b["gratuity"] == 18.0 and b["tax"] == round(118 * 0.13, 2) and b["total"] == round(118 + 15.34, 2)


# ---------------------------------------------------------------- menu & info
def test_menu_channels(client):
    takeout = {i["name"] for i in client.get("/api/menu").get_json()["items"]}
    assert "Gujarati Takeout Thali" in takeout and not any("Unlimited" in n for n in takeout)
    dinein = {i["name"] for i in client.get("/api/menu?channel=dinein").get_json()["items"]}
    assert any("Unlimited" in n for n in dinein) and "Extra Roti" in dinein and "Punjabi Thali" not in dinein


def test_info_has_today_thali_price(client):
    info = client.get("/api/info").get_json()
    assert info["thali_today"]["adult"] in (18.99, 21.99) and info["thali_today"]["kid"] == 9.99
    assert info["tables"] == list(range(1, 16))


# ---------------------------------------------------------------- takeout
def test_takeout_order_priced_on_server(client):
    tid = menu_id(client, "Gujarati Takeout Thali")
    r = client.post("/api/orders", json={"name": "Jenish", "phone": "4375550000", "mode": "delivery",
                                         "address": "1 Finch Ave", "diet": "Jain",
                                         "items": [{"id": tid, "quantity": 2, "price": 0.01}]})
    o = r.get_json()
    assert r.status_code == 201 and o["subtotal"] == 31.98 and o["delivery_fee"] == 4.99 and o["diet"] == "Jain"
    assert o["total"] == round(31.98 + 4.99 + round((31.98 + 4.99) * 0.13, 2), 2)


def test_takeout_cannot_order_dinein_thali(client):
    tid = menu_id(client, "Unlimited Gujarati Thali - Kids (5-10)")
    r = client.post("/api/orders/quote", json={"mode": "pickup", "items": [{"id": tid, "quantity": 1}]})
    assert r.status_code == 400


# ---------------------------------------------------------------- staff auth
def test_staff_keys_and_roles(client):
    assert client.get("/api/staff/tables").status_code == 401
    assert client.get("/api/staff/whoami", headers=SERVER).get_json()["role"] == "server"
    assert client.get("/api/staff/whoami", headers=ADMIN).get_json()["role"] == "admin"
    assert client.get("/api/admin/stats", headers=SERVER).status_code == 403
    assert client.get("/api/staff/tables", headers=ADMIN).status_code == 200


# ---------------------------------------------------------------- dine-in flow
def test_seat_adds_thalis_and_shows_on_floor(client):
    r = seat(client, 5, adults=2, kids=1, diet="Swaminarayan", server_name="Ravi")
    s = r.get_json()
    assert r.status_code == 201 and s["guests"] == 3
    names = {i["name"]: i["quantity"] for i in s["items"]}
    assert names["Unlimited Gujarati Thali - Kids (5-10)"] == 1
    assert sum(q for n, q in names.items() if "Adult" in n) == 2
    floor = client.get("/api/staff/tables", headers=SERVER).get_json()
    t5 = next(t for t in floor["tables"] if t["number"] == 5)
    assert t5["occupied"] and t5["session"]["server_name"] == "Ravi"
    assert floor["summary"]["open_tables"] == 1 and floor["summary"]["guests_seated"] == 3
    assert floor["summary"]["open_total"] == t5["session"]["bill"]["total"]


def test_cannot_double_seat(client):
    seat(client, 3)
    assert seat(client, 3).status_code == 409


def test_guest_orders_from_table_and_sees_bill(client):
    assert client.post("/api/tables/7/items", json={"items": [{"id": 1, "quantity": 1}]}).status_code == 409
    seat(client, 7, adults=2, kids=0)
    roti = menu_id(client, "Extra Roti")
    r = client.post("/api/tables/7/items", json={"items": [{"id": roti, "quantity": 4}], "note": "Jain"})
    v = r.get_json()
    assert r.status_code == 201 and any(i["source"] == "guest" and i["quantity"] == 4 for i in v["items"])
    assert "server_name" not in v                       # guests don't see staff-only fields
    bill = client.get("/api/tables/7/bill").get_json()["bill"]
    assert bill["subtotal"] == round(2 * client.get("/api/info").get_json()["thali_today"]["adult"] + 3.00, 2)


def test_gratuity_for_party_of_six(client):
    v = seat(client, 14, adults=6, kids=0).get_json()
    assert v["gratuity_applies"] and v["bill"]["gratuity"] == round(v["bill"]["subtotal"] * 0.18, 2)


def test_item_status_quantity_and_void(client):
    v = seat(client, 2, adults=1, kids=0).get_json()
    item = v["items"][0]["id"]
    v = client.patch(f"/api/staff/table-items/{item}", json={"status": "Served"}, headers=SERVER).get_json()
    assert v["items"][0]["status"] == "Served"
    v = client.patch(f"/api/staff/table-items/{item}", json={"quantity": 3}, headers=SERVER).get_json()
    assert v["items"][0]["quantity"] == 3
    v = client.patch(f"/api/staff/table-items/{item}", json={"quantity": 0}, headers=SERVER).get_json()
    assert v["items"] == [] and v["bill"]["total"] == 0


def test_close_bill_records_payment_and_frees_table(client):
    seat(client, 9, adults=2, kids=0)
    pid = menu_id(client, "Paneer Stuffed Tawa Paratha")
    client.post("/api/staff/tables/9/items", json={"items": [{"id": pid, "quantity": 1}]}, headers=SERVER)
    live = client.get("/api/staff/tables/9", headers=SERVER).get_json()["session"]["bill"]
    r = client.post("/api/staff/tables/9/close", json={"payment_method": "Debit"}, headers=SERVER)
    closed = r.get_json()
    assert closed["status"] == "paid" and closed["bill"] == live and closed["payment_method"] == "Debit"
    assert client.get("/api/staff/tables/9", headers=SERVER).get_json()["occupied"] is False
    bills = client.get("/api/staff/bills", headers=SERVER).get_json()["bills"]
    assert bills[0]["bill"]["total"] == live["total"]
    stats = client.get("/api/admin/stats", headers=ADMIN).get_json()
    assert stats["dinein"]["revenue"] == live["total"] and stats["payments"][0]["method"] == "Debit"


def test_close_requires_valid_payment(client):
    seat(client, 1, adults=1, kids=0)
    assert client.post("/api/staff/tables/1/close", json={"payment_method": "Bitcoin"}, headers=SERVER).status_code == 400


def test_void_table(client):
    seat(client, 4)
    assert client.delete("/api/staff/tables/4", headers=SERVER).status_code == 204
    assert client.get("/api/staff/tables/4", headers=SERVER).get_json()["occupied"] is False


def test_weekend_thali_price(client, monkeypatch):
    monkeypatch.setattr(appmod, "is_weekend", lambda d=None: True)
    v = seat(client, 6, adults=1, kids=0).get_json()
    assert v["items"][0]["unit_price"] == 21.99


# ---------------------------------------------------------------- reservations
def test_reservation_and_capacity(client):
    p = {"name": "Patel family", "phone": "647 555 0101", "date": TOMORROW, "time": "19:00", "party_size": 20}
    r = client.post("/api/reservations", json=p)
    assert r.status_code == 201 and r.get_json()["gratuity_note"] is True
    assert client.post("/api/reservations", json=p).status_code == 201
    assert client.post("/api/reservations", json=p | {"party_size": 1}).status_code == 409
    assert client.post("/api/reservations", json=p | {"time": "21:30"}).status_code == 400


def test_admin_menu_edit(client):
    rid = menu_id(client, "Rajma Chawal Combo")
    assert client.patch(f"/api/admin/menu/{rid}", json={"price": 17.49}, headers=ADMIN).get_json()["price"] == 17.49
    client.patch(f"/api/admin/menu/{rid}", json={"available": False}, headers=ADMIN)
    assert "Rajma Chawal Combo" not in {i["name"] for i in client.get("/api/menu").get_json()["items"]}
    assert client.patch(f"/api/admin/menu/{rid}", json={"price": 5}, headers=SERVER).status_code == 403


@pytest.mark.parametrize("path", ["/", "/server", "/admin"])
def test_pages_served(client, path):
    r = client.get(path)
    assert r.status_code == 200 and b"Patel" in r.data
