"""요금 화면이 열리고, 화면이 보내는 이름이 요금 계산 주소가 받는 이름과 맞는지 본다."""
import json
import re
from pathlib import Path

from member_helpers import member_client

API = "/meeting/api/pricing/"
SCREEN = Path(__file__).resolve().parents[1] / "web/src/pages/Pricing.tsx"


def sent(name):
    """화면 소스의 `const NAME = { ... }` 를 그대로 읽는다. 화면은 이 값을 펼쳐서 보낸다."""
    literal = re.search(rf"^const {name} = (\{{.*\}})$", SCREEN.read_text(encoding="utf-8"), re.M).group(1)
    return json.loads(re.sub(r"(\w+):", r'"\1":', literal))


def test_old_address_leads_to_the_pricing_screen(isolated_db):
    page = member_client(is_pm=True).get("/meeting/admin")
    assert page.status_code == 200 and "제공사 PM" in page.text and "/meeting/#/pricing" in page.text


def test_pricing_screen_sends_what_the_api_accepts(isolated_db):
    client = member_client(is_pm=True)
    need, plan = sent("NEED"), sent("PLAN")
    assert set(need) == {"hours", "ledgers", "voice"}
    assert set(plan) == {"teams", "price", "limit_hours", "demand_hours", "text_per_day", "fx"}
    # 주소는 모르는 이름을 거절한다(422). 화면이 보내는 값 그대로 불러 본다.
    recommended = client.post(API + "recommend", json={**need, "limit_hours": plan["limit_hours"], "price": plan["price"]})
    assert recommended.status_code == 200 and recommended.json()["recommended_plan"] == "team"
    simulated = client.post(API + "simulate", json=plan)
    assert simulated.status_code == 200 and simulated.json()["margin"] == 47944
