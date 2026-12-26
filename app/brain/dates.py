"""회의 발언 시점에 기한을 확정해 Jira 등록 때 날짜가 달라지지 않게 한다."""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

SEOUL = ZoneInfo("Asia/Seoul")
RELATIVE_DAYS = {"오늘": 0, "당일": 0, "내일": 1, "익일": 1, "다음 날": 1, "모레": 2}
WEEKDAYS = "월화수목금토일"
CLOCK = re.compile(
    r"\s*(?:(?:오전|오후)\s*)?\d{1,2}(?:시(?:\s*(?:\d{1,2}분|반))?|:\d{2})$|\s*(?:오전|오후)$"
)
WEEKDAY_NOTE = re.compile(r"\s*\([월화수목금토일]\)\s*$")
MONTH_DAY = re.compile(r"^(?:(\d{4})년\s*)?(\d{1,2})\s*(?:/|월)\s*(\d{1,2})(?:일)?$")


def spoken_date(timestamp):
    try:
        moment = datetime.fromisoformat(timestamp)
    except (TypeError, ValueError):
        return None
    return moment.astimezone(SEOUL).date() if moment.tzinfo else None


def due_date(text, today=None):
    """연도 없는 월일은 두 달 넘게 지났으면 내년으로 본다. 상대일에는 발언 날짜가 필요하다."""
    text = re.sub(r"\s*(?:까지|중)\s*$", "", (text or "").strip())
    # Jira stores the day only. A spoken deadline may also contain a time of day.
    text = WEEKDAY_NOTE.sub("", CLOCK.sub("", text)).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
        if today and text in RELATIVE_DAYS:
            return (today + timedelta(days=RELATIVE_DAYS[text])).isoformat()
        if today:
            offset = re.fullmatch(r"(\d+)일\s*(?:뒤|후|이내)", text)
            if offset:
                return (today + timedelta(days=int(offset[1]))).isoformat()
            weekday = re.fullmatch(r"(이번|다음)\s*주\s*([월화수목금토일])요일", text)
            if weekday:
                monday = today - timedelta(days=today.weekday())
                days = WEEKDAYS.index(weekday[2]) + (7 if weekday[1] == "다음" else 0)
                return (monday + timedelta(days=days)).isoformat()
        found = MONTH_DAY.fullmatch(text)
        if not found:
            return None
        year, month, day = found.groups()
        month, day = int(month), int(day)
        if year:
            return date(int(year), month, day).isoformat()
        today = today or datetime.now(SEOUL).date()
        cutoff = today - timedelta(days=60)
        # Choose the year before validating February 29 against its leap-year calendar.
        target_year = today.year
        if (target_year, month, day) < (cutoff.year, cutoff.month, cutoff.day):
            target_year += 1
        return date(target_year, month, day).isoformat()
    except (ValueError, OverflowError):
        return None
