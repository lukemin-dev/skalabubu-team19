import json

import pytest

import brain
from brain import Unavailable, agenda, judge as j, summary

PRIOR = "정식판에서는 카카오와 구글 로그인을 둘 다 지원한다."
DEMO = {"text": "12/2 고객 데모에서는 카카오 로그인만 보여준다.", "event": "12/2 고객 데모",
        "ends_at": "2026-12-02T18:00:00+09:00"}
KEYS = {"verdict", "old_quote", "new_quote", "against", "say", "choices", "calls_used"}


def fake_ask(monkeypatch, *verdicts, closed=None, cite=None, follow=None):
    """네트워크 없이 분류 · 검증 답을 차례로 돌려준다. 받은 인자를 seen에 남긴다.

    follow: 조용한 발언에 한 번 더 물을 때의 답. 주지 않았는데 물으면 시험이 실패한다.
    """
    answers, seen = iter(verdicts), {}

    def ask(api_key, instruction, passages, text, exceptions=None, now=None):
        seen.update(passages=passages, exceptions=exceptions, now=now)
        return {"verdict": next(answers), "old_quote": cite or passages[0], "new_quote": text, "scope_quote": "",
                "closed_choices": closed if instruction == j.VERIFY else None}

    def follow_up(api_key, text, passages, agenda):
        assert follow, "물으면 안 되는 자리에서 한 번 더 물었다"
        seen.update(follow_agenda=agenda)
        return follow

    monkeypatch.setattr(j, "ask", ask)
    monkeypatch.setattr(j, "follow_up", follow_up)
    return seen


def test_clear_stops_after_one_call(monkeypatch):
    fake_ask(monkeypatch, "clear")
    result = j.judge("카카오 버튼을 키워요", [PRIOR], api_key="x")
    assert set(result) == KEYS
    assert (result["verdict"], result["calls_used"], result["say"], result["against"]) == ("clear", 1, "", "none")


def test_conflict_needs_both_passes(monkeypatch):
    fake_ask(monkeypatch, "conflict", "conflict")
    result = j.judge("정식 출시에서 구글을 빼죠", [PRIOR], api_key="x")
    assert (result["verdict"], result["calls_used"], result["against"]) == ("conflict", 2, "decision")
    assert result["old_quote"] == PRIOR and "구글을 빼죠" in result["say"]

    fake_ask(monkeypatch, "conflict", "clarify")
    result = j.judge("카카오만 하죠", [PRIOR], api_key="x")
    assert result["verdict"] == "clarify" and result["choices"] and result["say"] == ""

    fake_ask(monkeypatch, "conflict", "clear")
    assert j.judge("구글을 빼자는 뜻은 아니에요", [PRIOR], api_key="x")["verdict"] == "clear"


def test_same_choices_cancel_the_warning(monkeypatch):
    fake_ask(monkeypatch, "conflict", "conflict", closed={"before": ["철도"], "after": ["철도"]})
    assert j.judge("도로는 빼고 철도로만 보내죠", ["배송은 철도만 가능하다"], api_key="x")["verdict"] == "clear"


def test_blank_utterance_costs_no_call():
    assert j.judge("  ", [PRIOR], api_key="x")["calls_used"] == 0


def test_live_exception_is_a_standard_too(monkeypatch):
    seen = fake_ask(monkeypatch, "conflict", "conflict", cite=DEMO["text"])
    result = j.judge("오늘 데모에 구글도 다시 엽시다", [PRIOR], exceptions=[DEMO],
                     now="2026-12-02T10:00:00+09:00", api_key="x")
    assert seen["passages"] == [PRIOR, DEMO["text"]]
    assert seen["exceptions"] == {2: {"event": DEMO["event"], "ends_at": DEMO["ends_at"]}}
    assert (result["verdict"], result["against"], result["old_quote"]) == ("conflict", "exception", DEMO["text"])
    assert DEMO["event"] in result["say"]

    # 같은 예외가 살아 있어도 일반 결정과 어긋난 것이면 decision
    fake_ask(monkeypatch, "conflict", "conflict", cite=PRIOR)
    result = j.judge("정식 출시에서 구글을 빼죠", [PRIOR], exceptions=[DEMO],
                     now="2026-12-02T10:00:00+09:00", api_key="x")
    assert result["against"] == "decision" and DEMO["event"] not in result["say"]


def test_ended_exception_is_dropped(monkeypatch):
    seen = fake_ask(monkeypatch, "clear")
    j.judge("데모에서 구글도 엽시다", [PRIOR], exceptions=[DEMO], now="2026-12-02T18:00:00+09:00", api_key="x")
    assert seen["passages"] == [PRIOR] and not seen["exceptions"]


def test_quiet_utterance_is_checked_against_the_agenda(monkeypatch):
    seen = fake_ask(monkeypatch, "clear", follow="off_topic")
    result = j.judge("채용 공고 문구를 다시 봅시다", [PRIOR], agenda=["로그인 방식 확정", " "], api_key="x")
    assert seen["follow_agenda"] == ["로그인 방식 확정"]
    assert (result["verdict"], result["against"], result["calls_used"]) == ("off_topic", "agenda", 2)
    assert result["say"] and result["old_quote"] == "" and result["new_quote"] == "채용 공고 문구를 다시 봅시다"

    fake_ask(monkeypatch, "clear", follow="new_decision")
    result = j.judge("출시일은 12월 15일로 확정합시다", [PRIOR], agenda=["출시 일정"], api_key="x")
    assert (result["verdict"], result["against"], result["say"]) == ("new_decision", "none", "")
    assert result["new_quote"] == "출시일은 12월 15일로 확정합시다"

    fake_ask(monkeypatch, "clear", follow="clear")
    assert j.judge("구글 버튼은 어디가 좋을까요?", [PRIOR], agenda=["로그인 방식 확정"], api_key="x")["calls_used"] == 2


def test_conflict_path_never_spends_a_third_call(monkeypatch):
    fake_ask(monkeypatch, "conflict", "clear")  # follow를 주지 않았으므로 한 번 더 물으면 실패한다
    result = j.judge("구글을 빼자는 뜻은 아니에요", [PRIOR], agenda=["로그인 방식 확정"], api_key="x")
    assert (result["verdict"], result["calls_used"]) == ("clear", 2)


def test_empty_ledger_only_looks_for_a_first_decision(monkeypatch):
    fake_ask(monkeypatch, follow="new_decision")  # 분류를 부르면 next()가 터진다
    result = j.judge("정식판은 두 로그인 모두 지원하기로 합시다", [], api_key="x")
    assert (result["verdict"], result["calls_used"]) == ("new_decision", 1)


class FakeServer:
    """api.openai.com 대신 정해 둔 답을 돌려준다."""
    answer = {"finding": {"verdict": "conflict", "old_id": 1, "new_id": 1, "scope_id": 1}}
    status = 200
    finish = "stop"

    @classmethod
    def post(cls, path, body, headers, timeout, limit):
        cls.sent = json.loads(body)
        message = {"content": json.dumps(cls.answer)}
        return cls.status, json.dumps({"choices": [{"finish_reason": cls.finish, "message": message}]}).encode()


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(brain, "post", FakeServer.post)
    return lambda **changes: [monkeypatch.setattr(FakeServer, k, v) for k, v in changes.items()]


def test_ask_turns_numbers_into_quotes(server):
    passages = [PRIOR, "배송은 철도만 허용한다."]
    result = j.ask("x", j.CLASSIFY, passages, "정식 출시에서 구글을 빼죠")
    assert (result["verdict"], result["old_quote"], result["new_quote"]) == ("conflict", PRIOR, "정식 출시에서 구글을 빼죠")
    system, user = (m["content"] for m in FakeServer.sent["messages"])
    assert (FakeServer.sent["model"], FakeServer.sent["temperature"], FakeServer.sent["max_completion_tokens"]) == (brain.MODEL, 0, 480)
    assert system == j.CLASSIFY + j.EVIDENCE + j.NUMBERED_EVIDENCE
    assert set(json.loads(user)) == {"approved", "utterance"}

    server(answer={"finding": {"verdict": "conflict", "old_id": 9, "new_id": 1, "scope_id": 1}})
    with pytest.raises(Unavailable):  # 원문에 없는 번호는 믿지 않는다
        j.ask("x", j.CLASSIFY, passages, "정식 출시에서 구글을 빼죠")


def test_chat_refuses_what_it_cannot_trust(server):
    server(status=429)
    with pytest.raises(Unavailable, match="429"):
        brain.chat("x", "지시", {}, {})
    server(status=200, finish="length")
    with pytest.raises(Unavailable):
        brain.chat("x", "지시", {}, {})


def test_ask_tells_the_model_which_passages_are_exceptions(server):
    server(answer={"finding": {"verdict": "conflict", "old_id": 2, "new_id": 1, "scope_id": 1}})
    note = {2: {"event": DEMO["event"], "ends_at": DEMO["ends_at"]}}
    result = j.ask("x", j.VERIFY, [PRIOR, DEMO["text"]], "오늘 데모에 구글도 엽시다", note, "2026-12-02T10:00:00+09:00")
    system, user = (m["content"] for m in FakeServer.sent["messages"])
    assert result["old_quote"] == DEMO["text"]
    assert system == j.VERIFY + j.EVIDENCE + j.NUMBERED_EVIDENCE + j.EXCEPTION_RULE
    assert json.loads(user)["exceptions"] == {"2": note[2]} and json.loads(user)["now"].startswith("2026-12-02")


def test_follow_up_cannot_say_off_topic_without_an_agenda(server):
    server(answer={"verdict": "new_decision"})
    assert j.follow_up("x", "두 로그인 모두 지원하기로 합시다", [], []) == "new_decision"
    verdicts = FakeServer.sent["response_format"]["json_schema"]["schema"]["properties"]["verdict"]["enum"]
    assert "off_topic" not in verdicts

    j.follow_up("x", "채용 공고를 봅시다", [PRIOR], ["로그인 방식 확정"])
    verdicts = FakeServer.sent["response_format"]["json_schema"]["schema"]["properties"]["verdict"]["enum"]
    assert "off_topic" in verdicts and json.loads(FakeServer.sent["messages"][1]["content"])["agenda"] == ["로그인 방식 확정"]


def test_agenda_suggest(server):
    server(answer={"items": [" 지난 로그인 합의 확인 ", "", "출시 범위 정하기", "담당과 기한", "4", "5", "6", "7"]})
    items = agenda.suggest("로그인 방식 확정", [PRIOR], api_key="x")
    assert items == ["지난 로그인 합의 확인", "출시 범위 정하기", "담당과 기한", "4", "5", "6"]  # 빈 줄은 버리고 6개까지
    assert json.loads(FakeServer.sent["messages"][1]["content"]) == {"topic": "로그인 방식 확정", "approved": [PRIOR]}

    server(answer={"items": []})
    with pytest.raises(Unavailable):
        agenda.suggest("로그인 방식 확정", [], api_key="x")
    assert agenda.suggest("   ", [PRIOR], api_key="x") == []  # 주제가 없으면 묻지 않는다


def test_summary_grounds_tasks_in_what_was_said(server):
    said = [{"text": "구글 로그인은 민지 님이 금요일까지 점검해 주세요.", "at": "10:02"},
            {"text": "네, 알겠습니다.", "at": "10:03"}]
    approved = [{"action": "keep", "reason": "직원 접속", "prior": PRIOR, "agreed_text": None},
                {"action": "change", "reason": None, "prior": PRIOR, "agreed_text": "정식판은 카카오만 지원한다."}]
    server(answer={"summary": "로그인 점검을 맡겼다.", "tasks": [
        {"title": "구글 로그인 점검", "owner": "민지", "due": "금요일", "evidence_id": 1, "epic": "로그인",
         "role": "BE", "steps": ["콘솔 설정 확인", " ", "로그인 시험"], "story": "사용자는 구글로 로그인할 수 있다"},
        {"title": "지어낸 일", "owner": "", "due": "", "evidence_id": 7, "epic": ""}]})
    done = summary.summarize(said, approved, api_key="x")
    assert done["summary"] == "로그인 점검을 맡겼다."
    assert done["tasks"] == [{"title": "구글 로그인 점검", "owner": "민지", "due": "금요일", "evidence": said[0]["text"],
                             "epic": "로그인", "story": "사용자는 구글로 로그인할 수 있다",
                             "role": "BE", "steps": ["콘솔 설정 확인", "로그인 시험"]}]
    assert done["decisions"] == [{"text": PRIOR, "action": "keep", "reason": "직원 접속"},
                                 {"text": "정식판은 카카오만 지원한다.", "action": "change", "reason": ""}]
    assert json.loads(FakeServer.sent["messages"][1]["content"])["utterances"] == {"1": said[0]["text"], "2": said[1]["text"]}


def test_summary_freezes_relative_deadline_at_utterance_in_korea(server):
    said = [{"text": "표는 내일까지 점검해 주세요.", "at": "2025-12-31T16:15:00+00:00"},
            {"text": "검증팀이 같은 기한으로 맡겠습니다.", "at": "2026-01-01T15:05:00+00:00"}]
    server(answer={"summary": "", "tasks": [
        {"title": "표 점검", "owner": "검증팀", "due": "내일까지", "evidence_id": 2, "due_evidence_id": 1}]})
    task, = summary.summarize(said, [], api_key="x")["tasks"]
    assert task["due"] == "2026-01-02"


def test_summary_without_utterances_asks_nothing(monkeypatch):
    monkeypatch.setattr(summary, "chat", lambda *a, **k: pytest.fail("발언이 없는데 물었다"))
    assert summary.summarize([], [], api_key="x") == {"summary": "", "decisions": [], "tasks": []}


def test_spoken_conflict_starts_with_its_evidence(monkeypatch):
    prior = "정식판에서는 카드와 현금 결제를 모두 지원한다."
    text = "상용 서비스에서 현금 결제를 중단합시다."
    fake_ask(monkeypatch, "conflict", "conflict")
    result = j.judge(text, [prior], api_key="x")
    assert result["say"].startswith(f"지난 합의는 “{prior}”")
    assert text in result["say"]


def test_product_scope_aliases_keep_the_original_evidence(server):
    server(answer={"verdict": "same_scope_conflict", "closed_choices": None})
    prior = "출시본은 카드와 현금을 모두 허용한다."
    utterance = "운영 버전은 현금 결제를 중단합시다."
    result = j.ask("x", j.VERIFY, [prior], utterance)
    material = json.loads(FakeServer.sent["messages"][1]["content"])
    assert "출시본(일반 출시 범위일 수 있음)" in material["approved"]["1"]
    assert "운영 버전(일반 출시 범위일 수 있음)" in material["utterance"]["1"]
    assert (result["old_quote"], result["new_quote"]) == (prior, utterance)
    exception = "교육용 운영 버전에서만 현금 결제를 숨깁시다."
    j.ask("x", j.CLASSIFY, [prior], exception)
    material = json.loads(FakeServer.sent["messages"][1]["content"])
    assert material["utterance"]["1"] == exception


def test_independent_checks_overlap_only_when_no_agenda_followup_is_needed(monkeypatch):
    from threading import Barrier

    both_in_flight = Barrier(2, timeout=1)
    text = "출시 때 구글 계정을 막읍시다"

    def ask(key, instruction, passages, utterance, *rest):
        both_in_flight.wait()
        return {"verdict": "clear" if instruction == j.CLASSIFY else "conflict",
                "old_quote": passages[0], "new_quote": utterance}

    monkeypatch.setattr(j, "ask", ask)
    result = j.judge(text, [PRIOR], api_key="x")
    assert (result["verdict"], result["calls_used"]) == ("clear", 2)
    fake_ask(monkeypatch, "clear", follow="off_topic")
    result = j.judge(text, [PRIOR], agenda=["예산"], api_key="x")
    assert (result["verdict"], result["calls_used"]) == ("off_topic", 2)


@pytest.mark.parametrize(("prior", "text"), [
    (PRIOR, "운영 버전은 구글 로그인을 없앱시다."),
    ("정식판은 카드와 현금 결제를 모두 지원한다.", "상용 서비스에서는 현금 결제를 중단합시다."),
    ("출시본은 일괄 내보내기와 개별 내보내기를 모두 제공한다.", "정식판에서는 일괄 내보내기를 제거합시다."),
])
def test_explicitly_dropping_an_approved_option_has_a_grounded_contradiction(prior, text, monkeypatch):
    monkeypatch.setattr(j, "ask", lambda *args: pytest.fail("명시적인 모순을 모델에 묻지 않는다"))
    result = j.judge(text, [prior], api_key="x")
    assert (result["verdict"], result["calls_used"], result["against"]) == ("conflict", 0, "decision")
    assert (result["old_quote"], result["new_quote"]) == (prior, text)
    assert prior in result["say"] and text in result["say"]


@pytest.mark.parametrize("text", [
    "운영 버전은 구글 로그인을 없앱시다?",
    "운영 버전은 구글 로그인을 없애자는 뜻이 아니에요.",
    "운영 버전은 ‘구글 로그인을 없앱시다’라고 하셨어요.",
    "운영 버전은 이번 교육에서만 구글 로그인을 없앱시다.",
    "운영 버전 2에서는 구글 로그인을 없앱시다.",
    "운영 버전은 구글 로그인 버튼을 없앱시다.",
    "운영 버전은 구글 이메일을 없앱시다.",
])
def test_partial_scope_or_different_operation_is_left_to_the_model(text, monkeypatch):
    fake_ask(monkeypatch, "clear", "clear")
    result = j.judge(text, [PRIOR], api_key="x")
    assert result["verdict"] == "clear" and result["calls_used"] > 0


def test_conflicting_version_or_live_exception_is_not_proven_locally(monkeypatch):
    text = "운영 버전은 구글 로그인을 없앱시다."
    for decisions, exceptions in ((["정식판 1.0에서는 카카오와 구글 로그인을 둘 다 지원한다."], []),
                                 ([PRIOR], [DEMO])):
        fake_ask(monkeypatch, "clear", "clear")
        result = j.judge(text, decisions, exceptions=exceptions, now="2026-12-01T09:00:00+09:00", api_key="x")
        assert result["verdict"] == "clear" and result["calls_used"] > 0


@pytest.mark.parametrize("feature", ["구글 로그인 버튼", "구글 이메일"])
def test_shared_brand_with_a_different_feature_needs_clarification(feature, monkeypatch):
    fake_ask(monkeypatch, "conflict", "conflict")
    result = j.judge(f"운영 버전은 {feature}을 없앱시다.", [PRIOR], api_key="x")
    assert (result["verdict"], result["calls_used"], result["say"]) == ("clarify", 2, "")


@pytest.mark.parametrize(("prior", "proposal"), [
    ("정식판에서는 카카오 로그인과 구글 로그인을 둘 다 지원한다.", "출시본은 두 로그인 모두 빼요."),
    ("정식판은 카드 결제와 현금 결제를 모두 허용한다.", "상용 서비스에서는 두 결제를 모두 중단합시다."),
    ("정식판은 일괄 내보내기와 개별 내보내기를 모두 제공한다.", "운영 환경에서는 두 내보내기를 전부 제외합시다."),
])
def test_removing_both_approved_options_quotes_the_whole_pair(prior, proposal, monkeypatch):
    monkeypatch.setattr(j, "ask", lambda *args: pytest.fail("an explicit contradiction reached the model"))
    result = j.judge(proposal, [prior], api_key="x")
    assert (result["verdict"], result["calls_used"], result["old_quote"], result["new_quote"]) == (
        "conflict", 0, prior, proposal)


@pytest.mark.parametrize("proposal", [
    "출시본은 두 로그인 버튼을 모두 빼요.",
    "출시본은 두 로그인 모두 빼요?",
    "출시본은 두 로그인 모두 빼자는 뜻이 아니에요.",
    "출시본은 이번 교육에서만 두 로그인 모두 빼요.",
    "출시 때 신고된 구글 계정을 막읍시다.",
    "출시 때 구글 계정 생성을 막읍시다.",
])
def test_limited_or_different_feature_does_not_prove_a_contradiction(proposal, monkeypatch):
    fake_ask(monkeypatch, "clear", "clear")
    result = j.judge(proposal, [PRIOR], api_key="x")
    assert result["verdict"] == "clear" and result["calls_used"] > 0


@pytest.mark.parametrize("instruction", [j.CLASSIFY, j.VERIFY])
def test_one_pair_returns_scoped_verdict_without_repeating_fixed_evidence_ids(server, instruction):
    proposal = "출시 때 구글 계정을 막읍시다."
    answer = {"verdict": "same_scope_conflict"}
    if instruction == j.VERIFY:
        answer["closed_choices"] = None
    server(answer=answer)
    result = j.ask("x", instruction, [PRIOR], proposal)
    fields = FakeServer.sent["response_format"]["json_schema"]["schema"]["properties"]
    assert set(fields) == set(answer)
    assert set(fields["verdict"]["enum"]) == {"same_scope_conflict", "clarify", "clear"}
    assert (result["verdict"], result["old_quote"], result["new_quote"], result["scope_quote"]) == (
        "conflict", PRIOR, proposal, proposal)


def test_compact_verifier_preserves_grounded_equal_choice_veto(server):
    before = "출시본에서는 철도 배송만 허용한다."
    after = "정식판에서 도로 배송은 빼고 철도 배송만 허용하죠."
    choices = {"before": ["철도 배송"], "after": ["철도 배송"]}
    server(answer={"verdict": "same_scope_conflict", "closed_choices": choices})
    assert j.same_closed_choices(j.ask("x", j.VERIFY, [before], after), before, after)

@pytest.mark.parametrize(("prior", "proposal"), [
    ("정식판은 채팅과 구글 로그인을 모두 지원한다.", "출시본은 두 로그인 모두 빼요."),
    (PRIOR, "출시본은 두 로그인 모두 빼요."),
])
def test_an_omitted_category_requires_model_corroboration(prior, proposal, monkeypatch):
    fake_ask(monkeypatch, "clear", "clear")
    result = j.judge(proposal, [prior], api_key="x")
    assert (result["verdict"], result["calls_used"]) == ("clear", 2)


@pytest.mark.parametrize("proposal", [
    "정식판에서 두 로그인을 모두 빼면 어떨까요?",
    "고객이 ‘출시본은 두 로그인 모두 빼요’라고 말했어요.",
    "팀원이 “두 결제를 빼요”라고 했습니다.",
    "운영 버전에서는 두 로그인 버튼을 모두 빼요.",
])
def test_conditional_question_report_and_visual_controls_do_not_trigger_voice(proposal, monkeypatch):
    fake_ask(monkeypatch, "conflict", "conflict")
    result = j.judge(proposal, [PRIOR], api_key="x")
    assert result["say"] == "" and result["verdict"] in ("clear", "clarify")


def test_quoted_report_does_not_cancel_a_separate_explicit_proposal(monkeypatch):
    fake_ask(monkeypatch, "conflict", "conflict")
    proposal = "고객이 ‘버튼을 숨기자’고 말했어요. 정식판은 구글 로그인을 중단합시다."
    result = j.judge(proposal, [PRIOR], api_key="x")
    assert result["verdict"] == "conflict" and result["calls_used"] == 2
