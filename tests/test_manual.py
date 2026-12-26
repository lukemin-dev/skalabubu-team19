"""사용법 안내가 가리키는 요소가 화면 소스에 실제로 있는지 본다. 화면의 class 를 바꾸면 여기서 걸린다."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app"


def test_every_step_points_at_something_the_screens_draw():
    targets = re.findall(r'element: "([^"]+)"', (APP / "static/manual/manual.js").read_text(encoding="utf-8"))
    sources = " ".join(p.read_text(encoding="utf-8") for p in (ROOT / "web/src").rglob("*.tsx"))
    drawn = {name for names in re.findall(r'className="([^"]+)"', sources) for name in names.split()}
    # The public login renders on the server before React receives a verified session.
    login = (APP / "login_page.py").read_text(encoding="utf-8")
    drawn.update(name for names in re.findall(r'class="([^"]+)"', login) for name in names.split())
    assert "/meeting/static/manual/manual.js" in login
    assert len(targets) >= 10 and len(targets) == len(set(targets))
    assert not {name for target in targets for name in re.findall(r"\.([\w-]+)", target)} - drawn
    # 안내 파일은 화면 파일이 불러야 뜬다. 화면 파일은 web/index.html 을 빌드한 것이다.
    for page in (ROOT / "web/index.html", APP / "meeting.html"):
        assert "/meeting/static/manual/manual.js" in page.read_text(encoding="utf-8")


def test_library_travels_with_the_app():
    vendor = APP / "static/manual/vendor"
    assert (vendor / "driver.js.iife.js").stat().st_size > 10_000
    assert (vendor / "driver.css").exists() and "MIT" in (vendor / "LICENSE-driver.js.txt").read_text(encoding="utf-8")
