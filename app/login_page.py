"""Public landing for a browser without a member session."""
from pathlib import Path

from fastapi.responses import HTMLResponse

from social_auth import provider_available


MESSAGES = {
    "unavailable": "로그인 연결을 준비 중이에요. 잠시 뒤 다시 시도해 주세요.",
    "canceled": "로그인을 취소했어요. 원하는 계정으로 다시 시작할 수 있어요.",
    "expired": "로그인 시간이 지났어요. 다시 시작해 주세요.",
    "failed": "로그인을 확인할 수 없어요. 다시 시도해 주세요.",
}


def login_page(request, signed_in=False):
    styles = next((Path(__file__).parent / "static/app/assets").glob("index-*.css"), None)
    stylesheet = f'<link rel="stylesheet" href="/meeting/static/app/assets/{styles.name}">' if styles else ""
    choices = []
    for provider, label in (("google", "Google로 계속하기"), ("naver", "네이버로 계속하기")):
        if provider_available(provider):
            choices.append(f'<a class="login-btn {provider}" href="/meeting/auth/{provider}/start">'
                           f'<img src="/meeting/static/login/{provider}.png" alt="">{label}</a>')
        else:
            choices.append(f'<button class="login-btn" disabled>{label} · 연결 준비 중</button>')
    message = MESSAGES.get(request.query_params.get("login_error"))
    if signed_in:
        choices.append('<a href="/meeting/">기존 계정의 장부로 돌아가기</a>')
    feedback = f'<p role="alert">{message}</p>' if message else ""
    return HTMLResponse(f"""<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>로그인 · SKALabubu</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Dela+Gothic+One&text=SKALabubu&display=swap">
{stylesheet}
<style>.login a{{color:inherit;text-decoration:none}}.login-btn img{{height:20px;width:auto}}.naver img{{height:32px}}</style>
<header class="solo-bar"><span class="brand"><span class="brand-mark" aria-hidden="true"></span>SKALabubu</span></header>
<main class="login"><h1>로그인</h1><p>여러분의 시간과 비용을 지켜줄 AI 회의 플랫폼</p>
{feedback}<div class="login-btns">{''.join(choices)}</div>
<small>처음 로그인하면 나만의 연습 장부가 생겨요. 회사 장부는 초대를 받은 뒤 열 수 있어요.</small>
<p><a style="text-decoration:underline" href="/meeting/tour">로그인 없이 둘러보기</a></p></main>
<script src="/meeting/static/manual/manual.js" defer></script></html>""",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
