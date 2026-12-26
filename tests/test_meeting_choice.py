from brain.judge import same_closed_choices


def test_equal_sets_even_when_one_sentence_repeats_exclusions():
    previous = "정식판에서는 카카오 로그인만 지원한다."
    new = "정식 출시에서는 구글 로그인을 제외합시다. 카카오 로그인만 허용합시다."
    result = {"closed_choices": {"before": ["카카오"], "after": ["카카오"]}}
    assert same_closed_choices(result, previous, new)


def test_changed_policy_is_not_suppressed():
    previous = "배송은 철도와 항공을 지원한다."
    new = "배송은 철도만 지원하자."
    result = {"closed_choices": {"before": ["철도", "항공"], "after": ["철도"]}}
    assert not same_closed_choices(result, previous, new)


def test_unverified_or_missing_lists_are_not_equal():
    for choices in (None, {"before": [], "after": []}, {"before": ["없는 근거"], "after": ["없는 근거"]}):
        assert not same_closed_choices({"closed_choices": choices}, "현행 합의", "새 제안")


def test_selectable_evidence_is_verbatim_and_includes_full_context():
    from brain.judge import evidence_passages
    text = "카카오만 합시다. 아니, 데모에서만요."
    parts = evidence_passages(text)
    assert parts[0] == text
    assert parts[1:] == ["카카오만 합시다.", "아니, 데모에서만요."]
    assert all(part in text for part in parts)
