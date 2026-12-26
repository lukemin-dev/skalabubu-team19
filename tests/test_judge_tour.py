from fastapi.testclient import TestClient

from brain import pricing
from main import app


def test_anonymous_tour_opens_replay_and_links_to_simulation():
    client = TestClient(app)
    login = client.get("/meeting/")
    assert 'href="/meeting/tour"' in login.text
    tour = client.get("/meeting/tour")
    assert tour.status_code == 200
    assert "회의 대화 다시 보기" in tour.text
    assert 'href="/meeting/tour/pricing"' in tour.text
    assert not client.cookies
    assert client.get("/meeting/api/state").status_code == 401
    assert client.get("/meeting/api/admin/policies").status_code == 401


def test_public_simulation_matches_provider_formula_and_never_creates_a_session():
    client = TestClient(app)
    for teams, hours in [(2, 40), (3, 12), (1, 0)]:
        page = client.get("/meeting/tour/pricing", params={"teams": teams, "hours": hours})
        expected = pricing.simulate(teams, 59000, 30, hours)
        assert page.status_code == 200
        for field in ("revenue", "margin", "cost"):
            assert f'{expected[field]:,}원' in page.text
        assert f'{expected["shortfall_hours"]:g}시간' in page.text
    assert "<strong>무료 요금제 · 월 0원</strong>" in client.get(
        "/meeting/tour/pricing?hours=2&ledgers=1&voice=false"
    ).text
    assert client.get("/meeting/tour/pricing?hours=-1").status_code == 422
    assert client.post("/meeting/tour/pricing", json={"teams": 2}).status_code == 405
    assert not client.cookies
