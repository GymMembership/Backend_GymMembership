"""Needs an empty, migrated and seeded database, with ENABLE_MOCK_PAYMENTS=true."""
import hashlib
import hmac
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

V = "/api/v1"


def client(email=None, password="password123"):
    c = TestClient(app)
    if email:
        r = c.post(f"{V}/auth/login", json={"email": email, "password": password})
        if r.status_code != 200:
            r = c.post(f"{V}/auth/register",
                       json={"full_name": "Test Member", "email": email, "password": password})
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return c


def test_full_flow():
    anon, m = client(), client("m1@example.com")
    admin = client("admin@gym.example.com", os.environ["ADMIN_PASSWORD"])
    assert anon.get(f"{V}/members").status_code == 401
    assert m.get(f"{V}/members").status_code == 403
    assert m.get(f"{V}/members/1").status_code == 403
    uid = m.get(f"{V}/auth/me").json()["id"]
    assert m.put(f"{V}/members/{uid}", json={"role": "admin"}).status_code == 403
    assert m.put(f"{V}/members/{uid}", json={"phone": "+855 12 345 678"}).status_code == 200
    assert m.put(f"{V}/members/{uid}", json={"full_name": None}).status_code == 422
    assert len(anon.get(f"{V}/trainers").json()) == 3

    cls = anon.get(f"{V}/classes").json()["items"][0]["id"]
    assert m.post(f"{V}/classes/{cls}/book").status_code == 403  # no membership yet

    plan = anon.get(f"{V}/memberships/plans").json()[0]
    pay = m.post(f"{V}/memberships/subscribe", json={"plan_id": plan["id"]}).json()
    raw = json.dumps({"transaction_ref": pay["transaction_ref"], "status": "paid",
                      "amount": pay["amount"], "currency": "USD"}).encode()
    sig = hmac.new(settings.webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
    assert anon.post(f"{V}/payments/webhook", content=raw, headers={"X-Signature": "no"}).status_code == 401
    for _ in range(2):  # gateways retry: must stay one subscription
        assert anon.post(f"{V}/payments/webhook", content=raw,
                         headers={"X-Signature": sig}).status_code == 200
    mine = m.get(f"{V}/memberships/my-subscription").json()
    assert mine["current"] and not mine["upcoming"]

    renew = m.post(f"{V}/payments/checkout", json={"plan_id": plan["id"]}).json()
    assert m.post(f"{V}/payments/{renew['transaction_ref']}/mock-confirm", json={}).status_code == 200
    mine = m.get(f"{V}/memberships/my-subscription").json()
    assert mine["upcoming"][0]["start_date"] > mine["current"]["end_date"]
    assert m.get(f"{V}/payments/my-payments").json()["total"] == 2

    assert m.post(f"{V}/classes/{cls}/book").status_code == 201
    assert m.post(f"{V}/classes/{cls}/book").status_code == 409
    assert m.delete(f"{V}/classes/{cls}/book").status_code == 204
    assert anon.get(f"{V}/classes/{cls}").json()["enrolled_count"] == 0

    # two members race for the last seat
    assert admin.put(f"{V}/classes/{cls}", json={"capacity": 1}).status_code == 200
    m2 = client("m2@example.com")
    admin.post(f"{V}/payments", json={"user_id": m2.get(f"{V}/auth/me").json()["id"],
                                      "plan_id": plan["id"], "payment_method": "cash"})
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(lambda c: c.post(f"{V}/classes/{cls}/book").status_code, [m, m2]))
    assert codes == [201, 409]

    assert admin.get(f"{V}/admin/dashboard").json()["total_revenue"] == 3 * float(plan["price"])

    new_member = admin.post(f"{V}/members", json={
        "full_name": "Admin Created Member", "email": "admin-created@example.com",
        "password": "password123", "role": "member"
    }).json()
    subscription_start = date.today()
    sub = admin.post(f"{V}/memberships/subscriptions", json={
        "user_id": new_member["id"], "plan_id": plan["id"],
        "start_date": subscription_start.isoformat(),
        "end_date": (subscription_start + timedelta(days=90)).isoformat()
    })
    assert sub.status_code == 201
    sub_id = sub.json()["id"]
    assert admin.put(f"{V}/memberships/subscriptions/{sub_id}", json={
        "end_date": "2027-04-01"
    }).json()["end_date"] == "2027-04-01"
    assert admin.post(f"{V}/memberships/subscriptions/{sub_id}/cancel").status_code == 200

    trainer = admin.get(f"{V}/trainers/all").json()[0]
    created_class = admin.post(f"{V}/classes", json={
        "title": "Admin API Test Class", "category": "strength", "trainer_id": trainer["id"],
        "schedule_time": (datetime.now(timezone.utc) + timedelta(days=20)).isoformat(),
        "duration_minutes": 45, "studio": "Studio Test", "description": "API test",
        "capacity": 12
    })
    assert created_class.status_code == 201
    assert created_class.json()["studio"] == "Studio Test"
    class_id = created_class.json()["id"]
    assert admin.put(f"{V}/classes/{class_id}", json={
        "description": "Updated API test"
    }).json()["description"] == "Updated API test"
    assert admin.delete(f"{V}/classes/{class_id}").status_code == 204

    assert admin.delete(f"{V}/members/{uid}").status_code == 204
    assert m.get(f"{V}/auth/me").status_code == 401

    s = client("m3@example.com")
    old = s.cookies.get("refresh_token")
    assert s.post(f"{V}/auth/refresh").status_code == 200
    s2 = TestClient(app, cookies={"refresh_token": old})
    assert s2.post(f"{V}/auth/refresh").status_code == 401  # rotated token is dead
    assert s.post(f"{V}/auth/logout").status_code == 204
    r = anon.options(f"{V}/classes", headers={"Origin": "http://localhost:8080",
                                              "Access-Control-Request-Method": "GET"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:8080"
