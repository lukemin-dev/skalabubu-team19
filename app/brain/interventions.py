"""Read only the shipped meeting rubric. Missing sections disable proactive cards."""
import re
from pathlib import Path

POLICY_PATH = Path(__file__).with_name("intervention_criteria.md")


def read_policy():
    try:
        return POLICY_PATH.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def section(name, text=None):
    if name not in {"loop", "off_topic"}:
        return ""
    if text is None:
        text = read_policy()
    shared = text.partition("<!--")[0].strip()
    _, start, rest = text.partition(f"<!-- {name} -->")
    body, end, _ = rest.partition(f"<!-- end {name} -->")
    return f"{shared}\n\n{body.strip()}" if start and end and body.strip() else ""

def field(policy, label):
    prefix = "**" + label + "** "
    return next((line[len(prefix):].strip() for line in policy.splitlines() if line.startswith(prefix)), "")


def clearly_personal_topic(text, policy):
    personal = field(policy, "사담 단서").split(", ")
    protected = field(policy, "업무 보호 단서").split(", ")
    return (all(personal) and all(protected) and any(term in text for term in personal)
            and not any(term in text for term in protected))


def answer_for_section(topic, policy):
    answer = field(section(topic, policy), "짧은 답변")
    if answer:
        return {"reply": answer, "next": "실제 발언을 주시면 이 기준에 비춰 살펴볼 수 있어요."}
    return None


def policy_answer(question, policy):
    if not re.search(r"언제|어떤|기준|어떨\s*때|경우|요건|조건|어떻게\s*판단", question):
        return None
    if re.search(r"반복|되풀이|도돌이표|제자리|빙빙|같은\s*(?:말|이야기)", question):
        topic = "loop"
    elif re.search(r"사담|안건\s*(?:밖|이탈)|주제\s*이탈|딴\s*(?:얘기|이야기)|벗어", question):
        topic = "off_topic"
    else:
        return None
    return answer_for_section(topic, policy)
