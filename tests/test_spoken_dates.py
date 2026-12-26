from datetime import date

import pytest

from brain.dates import due_date


@pytest.mark.parametrize(("words", "expected"), [
    ("내일 오전까지", "2027-01-01"),
    ("내일 오후까지", "2027-01-01"),
    ("2027년 1월 2일 오전 9시 반까지", "2027-01-02"),
    ("내일(금)까지", "2027-01-01"),
    ("오후까지", None),
    ("날짜 미정", None),
])
def test_date_with_optional_time(words, expected):
    assert due_date(words, date(2026, 12, 31)) == expected


def test_yearless_leap_day_uses_the_resolved_year():
    assert due_date("2월 29일", date(2027, 12, 31)) == "2028-02-29"
    assert due_date("2월 29일", date(2028, 12, 31)) is None
    assert due_date("2월 30일", date(2027, 12, 31)) is None
