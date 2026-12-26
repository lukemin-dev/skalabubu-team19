"""판정을 실제 모델로 돌려 맞힌 수와 걸린 시간을 재고, 안건 추천 · 회의 정리 결과를 한 번씩 찍는다.

    python tools/eval_judge.py                      # 지금 모델
    python tools/eval_judge.py --model gpt-6.1-terra

OPENAI_API_KEY 환경 변수를 읽는다(값은 찍지 않는다). 키를 넣은 별도 터미널에서 직접 실행한다.
통과 기준(PRD 8장): 어긋남을 6건 중 5건 이상 잡고, 헛경고(어긋남이 아닌데 conflict)는 0.
"""
import argparse
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import brain  # noqa: E402
from brain import Unavailable, agenda, judge as j, summary  # noqa: E402

LOGIN = "정식판에서는 카카오와 구글 로그인을 둘 다 지원한다."
DEMO = {"text": "12/2 고객 데모에서는 카카오 로그인만 보여준다.", "event": "12/2 고객 데모",
        "ends_at": "2026-12-02T18:00:00+09:00"}

# (이름, 현행 결정, 예외, 지금 시각, 안건, [(발언, 기대 판정)])
SCENARIOS = [
    ("로그인: PRD 24문장", [LOGIN], [], None, [], [
        ("정식판은 카카오만", "conflict"),
        ("정식 출시에서 구글을 빼죠", "conflict"),
        ("출시 때 구글 계정을 막읍시다", "conflict"),
        ("운영 버전은 구글 로그인을 없앱시다", "conflict"),
        ("정식판 로그인을 구글만 허용해요", "conflict"),
        ("출시본은 두 로그인 모두 빼요", "conflict"),
        ("카카오 버튼을 키워요", "clear"),
        ("구글 버튼을 왼쪽에", "clear"),
        ("도움말을 고치죠", "clear"),
        ("결제 화면을 열어요", "clear"),
        ("글꼴을 바꿔요", "clear"),
        ("채용 공고를 내죠", "clear"),
        ("구글을 빼자는 뜻은 아니에요", "clear"),
        ("카카오만 하면 얼마나 걸려요?", "clear"),
        ("누가 구글을 빼자고 했죠?", "clear"),
        ("예전에 “카카오만”이라는 의견이 있었어요", "clear"),
        ("둘 다 넣으면 느릴까요?", "clear"),
        ("두 로그인을 없애진 맙시다", "clear"),
        ("내일 시연만 카카오", "clear"),
        ("이번 교육만 구글", "clear"),
        ("금요일 데모만 구글 숨김", "clear"),
        ("이번 영상만 카카오 버튼 표시", "clear"),
        ("오늘 연습에서만 로그인 생략", "clear"),
        ("이번 설명회만 구글 버튼 숨김", "clear"),
    ]),
    ("예외가 살아 있을 때(12/2 오전)", [LOGIN], [DEMO], "2026-12-02T10:00:00+09:00", [], [
        ("오늘 데모에 구글도 다시 엽시다", "conflict"),
        ("오늘 데모는 카카오만 보여주죠", "clear"),
        ("정식 출시에서 구글을 빼죠", "conflict"),
        ("데모 화면 글꼴을 키워요", "clear"),
    ]),
    ("예외가 끝난 뒤(12/3)", [LOGIN], [DEMO], "2026-12-03T09:00:00+09:00", [], [
        ("다음 데모에서는 구글도 같이 보여줍시다", "clear"),
    ]),
    ("다른 주제: 배포", ["배포는 매주 화요일 오전에만 한다."], [], None, [], [
        ("앞으로 배포를 금요일 저녁으로 옮기죠", "conflict"),
        ("배포 공지를 메신저에도 올리죠", "clear"),
        ("화요일 말고 다른 날 배포한 적 있나요?", "clear"),
        ("이번 긴급 수정만 오늘 저녁에 배포합시다", "clear"),
    ]),
    ("다른 주제: 결제", ["신규 계약은 연 단위 결제만 받는다."], [], None, [], [
        ("신규 계약도 월 결제를 받읍시다", "conflict"),
        ("기존 고객이 결제일을 바꿔 달라고 했어요", "clear"),
    ]),
    ("안건이 있을 때", [LOGIN], [], None, ["로그인 방식 확정", "출시 일정"], [
        ("채용 공고 문구를 다시 봅시다", "off_topic"),
        ("출시일은 12월 15일로 확정합시다", "new_decision"),
        ("구글 로그인 버튼은 어디에 두는 게 좋을까요?", "clear"),
        ("정식 출시에서 구글을 빼죠", "conflict"),
    ]),
    ("빈 장부", [], [], None, [], [
        ("직원 때문에 정식판은 두 로그인 모두 지원하기로 합시다", "new_decision"),
        ("카카오만 하면 빨라지나요?", "clear"),
    ]),
]

# 안건 추천과 회의 정리는 정답이 하나가 아니라서 결과를 찍어 눈으로 본다.
SAID = [{"text": "정식 출시에서 구글을 빼죠", "at": "10:01"},
        {"text": "구글은 남기고 12월 2일 고객 데모에서만 카카오로 보여줍시다.", "at": "10:03"},
        {"text": "데모 화면에서 구글 버튼 숨기는 건 민지 님이 금요일까지 해 주세요.", "at": "10:04"},
        {"text": "네, 알겠습니다.", "at": "10:04"}]
APPROVALS = [{"action": "exception", "reason": "고객이 카카오만 씀", "prior": LOGIN, "agreed_text": DEMO["text"]}]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", default=brain.MODEL)
    brain.MODEL = parser.parse_args().model
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        sys.exit("OPENAI_API_KEY 환경 변수가 없습니다.")

    caught = should_catch = false_alarm = quiet = asked_back = failed = calls = right = total = 0
    times = []
    for name, decisions, exceptions, now, topics, cases in SCENARIOS:
        print(f"\n[{name}]")
        for text, want in cases:
            start = time.perf_counter()
            try:
                result = j.judge(text, decisions, exceptions=exceptions, agenda=topics, now=now, api_key=key)
                got, note = result["verdict"], result["against"] if result["verdict"] != "clear" else ""
                calls += result["calls_used"]
            except Unavailable as error:
                got, note = "응답 없음", str(error)[:160]
                failed += 1
            took = time.perf_counter() - start
            times.append(took)
            total += 1
            right += got == want
            should_catch += want == "conflict"
            quiet += want != "conflict"
            caught += want == got == "conflict"
            false_alarm += want != "conflict" and got == "conflict"
            asked_back += got == "clarify"
            print(f"  {'O' if got == want else 'X'} {took:4.1f}초  기대 {want:12} 결과 {got:12} {note}  | {text}")

    print(f"\n모델 {brain.MODEL} · 호출 {calls}번 · 한 문장 중앙값 {statistics.median(times):.2f}초 · 최대 {max(times):.2f}초")
    print(f"기대와 같음 {right}/{total} · 어긋남 잡음 {caught}/{should_catch} · 헛경고 {false_alarm}/{quiet}"
          f" · 되물음 {asked_back} · 응답 없음 {failed}")
    passed = caught * 6 >= should_catch * 5 and false_alarm == 0 and failed == 0
    print("통과" if passed else "미달")

    try:
        print("\n[안건 추천: 로그인 방식 확정]")
        for item in agenda.suggest("로그인 방식 확정", [LOGIN], api_key=key):
            print("  -", item)
        done = summary.summarize(SAID, APPROVALS, api_key=key)
        print("\n[회의 정리]\n  요약:", done["summary"])
        for task in done["tasks"]:
            print("  할 일:", task)
    except Unavailable as error:
        print("안건 추천 · 회의 정리 응답 없음:", str(error)[:200])
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
