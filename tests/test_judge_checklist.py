"""Run the submitted HTTP scenarios against this checkout as a signed-out visitor."""
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from main import app


SCENARIOS = yaml.safe_load(
    (Path(__file__).resolve().parents[1] / "hackathon/scenarios.yaml").read_text(encoding="utf-8")
)["scenarios"]


@pytest.mark.parametrize("case", SCENARIOS, ids=[case["name"] for case in SCENARIOS])
def test_published_scenario(case, request):
    if case["path"] == "/db":
        request.getfixturevalue("isolated_db")
    with TestClient(app) as visitor:
        response = visitor.request(case["method"], case["path"], headers=case.get("headers", {}),
                                   json=case.get("body"), follow_redirects=False)
        assert response.status_code == case["expect_status"]
        required = case.get("expect_contains", [])
        for expected in [required] if isinstance(required, str) else required:
            assert expected in response.text
        if "expect_json_keys" in case:
            assert set(case["expect_json_keys"]) <= response.json().keys()


def test_judge_links_are_covered_by_the_submitted_checklist():
    targets = {case["path"].split("?")[0] for case in SCENARIOS if case["expect_status"] == 200}
    assert {"/meeting/", "/meeting/tour", "/meeting/tour/pricing"} <= targets


@pytest.mark.parametrize("path", ["/meeting/ledger", "/meeting/admin"])
def test_private_ui_sends_signed_out_judges_back_to_login(path):
    with TestClient(app) as visitor:
        first = visitor.get(path, follow_redirects=False)
        assert first.status_code == 303 and first.headers["location"] == "/meeting/"
        assert "로그인 없이 둘러보기" in visitor.get(first.headers["location"]).text
