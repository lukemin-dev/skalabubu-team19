import pytest
from brain import interventions, judge, teammate


def test_loaded_policy_goes_to_both_model_calls(monkeypatch):
    sent = []
    def fake(key, prompt, material, schema, **kwargs):
        sent.append(prompt)
        return {"verdict": "clear", "looping": False}
    monkeypatch.setattr(judge, "chat", fake)
    monkeypatch.setattr(teammate, "chat", fake)
    judge.follow_up("k", "검토합시다", [], ["배포"])
    teammate.loop_check(["배포"], ["오늘", "내일", "오늘", "내일"], api_key="k")
    assert interventions.section("off_topic") in sent[0]
    assert interventions.section("loop") in sent[1]


def test_off_topic_requires_current_agenda_and_whole_quote(monkeypatch):
    utterance = "어제 축구 경기 누가 이겼나요?"
    answer = {"verdict": "off_topic", "basis": "unrelated_nonwork", "quote": utterance, "checked_agenda": [1, 2]}
    monkeypatch.setattr(judge, "chat", lambda *a, **k: answer)
    assert judge.follow_up("k", utterance, [], ["로그인", "일정"]) == "off_topic"
    for patch in ({"quote": "축구"}, {"checked_agenda": [1]}, {"basis": "work_or_protected"}):
        monkeypatch.setattr(judge, "chat", lambda *a, **k: {**answer, **patch})
        assert judge.follow_up("k", utterance, [], ["로그인", "일정"]) == "clear"


def loop_answer():
    return {"looping": True, "basis": "unchanged_unresolved_alternatives",
            "options": ["오늘 배포", "내일 배포"], "evidence": [1, 2, 3, 4]}


TURNS = ["오늘 배포합시다", "내일 배포가 낫습니다", "다시 말해 오늘 배포입니다", "저는 내일 배포예요"]


@pytest.mark.parametrize("change", [
    {"basis": "new_evidence"}, {"basis": "already_decided"}, {"basis": "uncertain_or_protected"},
    {"options": ["오늘 배포", "비용 절감"]}, {"options": ["오늘 배포", "오늘 배포"]},
    {"evidence": [1, 2, 1, 4]}, {"evidence": [1, 2, 3, 5]}, {"evidence": [True, 2, 3, 4]},
])
def test_loop_discards_invalid_or_protected_claims(monkeypatch, change):
    monkeypatch.setattr(teammate, "chat", lambda *a, **k: {**loop_answer(), **change})
    assert not teammate.loop_check(["일정"], TURNS, api_key="k")["looping"]


def test_loop_uses_cited_options_and_fixed_neutral_message(monkeypatch):
    monkeypatch.setattr(teammate, "chat", lambda *a, **k: {**loop_answer(), "say": "누가 문제인지 지적해요"})
    result = teammate.loop_check(["일정"], TURNS, api_key="k")
    assert result["looping"] and result["options"] == ["오늘 배포", "내일 배포"] and "지적" not in result["say"]
    assert not teammate.loop_check(["일정"], TURNS + ["결정했어요"], api_key="k")["looping"]


def test_missing_policy_disables_interventions_but_preserves_decision(monkeypatch, tmp_path):
    monkeypatch.setattr(interventions, "POLICY_PATH", tmp_path / "missing.md")
    def unavailable(*args, **kwargs):
        pytest.fail("loop model should not run without policy")
    monkeypatch.setattr(teammate, "chat", unavailable)
    assert not teammate.loop_check(["일정"], TURNS, api_key="k")["looping"]
    monkeypatch.setattr(judge, "chat", lambda *a, **k: {"verdict": "new_decision"})
    assert judge.follow_up("k", "내일 출시로 정하죠", [], ["출시"]) == "new_decision"


def test_manual_teammate_reads_the_same_rubric_and_requires_a_quote(monkeypatch):
    response = {"basis": "criteria", "quote": "결정은 진행자가 내린다.", "reply": "진행자가 정해요.", "next": "결정할 항목을 정리해 보세요."}
    def fake(key, prompt, material, schema, **kwargs):
        assert interventions.read_policy() in prompt
        return response
    monkeypatch.setattr(teammate, "chat", fake)
    assert teammate.reply("누가 결정해?", [], [], api_key="x")["reply"] == "진행자가 정해요."
    response.update(basis="meeting", quote="임의로 만든 발언")
    assert "부족" in teammate.reply("뭘 정했지?", [], TURNS, api_key="x")["reply"]
    response.update(basis="personal")
    assert "사람의 태도" in teammate.reply("누가 방해했어?", [], TURNS, api_key="x")["reply"]


@pytest.mark.parametrize("text", [
    "새 공급업체의 견적서가 왔어요.", "농구 광고의 예산을 재검토해야 합니다.",
    "다음 분기 비용 자료를 재무팀에 보내주세요.",
])
def test_pure_nonwork_requires_positive_evidence_even_when_model_is_wrong(monkeypatch, text):
    monkeypatch.setattr(judge, "chat", lambda *a, **k: {"verdict": "off_topic", "quote": text,
                        "basis": "unrelated_nonwork", "checked_agenda": [1]})
    assert judge.follow_up("k", text, [], ["계정 로그인"]) == "clear"


@pytest.mark.parametrize("turn", [
    "다시 말해 오늘 배포는 제외해야 해요.", "오늘 배포하자는 의견을 들었어요.",
    "오늘 배포는 하지 말자는 뜻입니다.", "오늘 배포라고 누가 그랬죠?",
    "오늘 배포를 꼭 하자는 말은 아닙니다.", "오늘 배포 안 된대요.",
])
def test_loop_requires_endorsement_not_mention(monkeypatch, turn):
    monkeypatch.setattr(teammate, "chat", lambda *a, **k: loop_answer())
    assert not teammate.loop_check([], [*TURNS[:2], turn, TURNS[3]], api_key="k")["looping"]


@pytest.mark.parametrize("question,expected", [
    ("어떤 경우에 논의가 도돌이표라고 알려줘?", "두 대안"), ("언제 회의가 반복된다고 봐요?", "두 대안"),
    ("어떤 기준으로 딴 얘기라고 판단하나요?", "사담"),
])
def test_explicit_policy_question_gets_markdown_answer_without_meeting_history(monkeypatch, question, expected):
    monkeypatch.setattr(teammate, "chat", lambda *a, **k: pytest.fail("policy lookup needs no LLM"))
    result = teammate.reply(question, [], [], api_key="k")
    assert expected in result["reply"] and result["reply"] in interventions.read_policy()


def test_free_form_criteria_question_uses_validated_markdown_section(monkeypatch):
    monkeypatch.setattr(teammate, "chat", lambda *a, **k: {
        "basis": "criteria", "section": "loop", "quote": "", "reply": "지어낸 숫자", "next": "",
    })
    result = teammate.reply("이야기가 몇 차례 오가야 정리를 권하나요?", [], [], api_key="x")
    assert "각각 두 번" in result["reply"] and result["reply"] in interventions.read_policy()
