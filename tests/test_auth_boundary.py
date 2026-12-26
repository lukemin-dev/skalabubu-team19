"""Ordinary visitor and member entry points must enforce the same login boundary."""
from fastapi.testclient import TestClient
from main import app


def test_visitor_sees_login_at_service_entry():
    client = TestClient(app)
    page = client.get("/meeting/")
    assert page.status_code == 200
    assert "Google로 계속하기" in page.text and "네이버로 계속하기" in page.text
    assert "no-store" in page.headers["Cache-Control"]
    assert client.get("/meeting/ledger", follow_redirects=False).status_code == 303


def test_visitor_cannot_open_customer_or_pm_data():
    client = TestClient(app)
    assert client.get("/meeting/api/state").status_code == 401
    assert client.post("/meeting/api/session", json={"company": "A"}).status_code == 401
    assert client.get("/meeting/api/admin/policies").status_code == 401
    assert client.post("/meeting/api/pricing/simulate", json={
        "teams": 2, "price": 59000, "limit_hours": 30, "demand_hours": 40
    }).status_code == 401
