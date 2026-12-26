import csv
import io
import os
from pathlib import Path
from uuid import UUID, uuid4

import psycopg

from psycopg.types.json import Jsonb

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

import accounts
import round_archive
from round_archive import report_digest, summary_inputs
import meeting
from jira_api import router as jira_router
import social_auth
from judge_tour import router as tour_router
from login_page import login_page
from admin import require_pm, router as admin_router
from brain import Unavailable, agenda, summary
from meeting import router as meeting_router
from meeting_voice import router as voice_router
from speaker_embedding import router as speaker_router

app = FastAPI(title="psh-19")
app.include_router(meeting_router)
app.include_router(voice_router)
app.include_router(speaker_router)
app.include_router(admin_router)
app.include_router(jira_router)
app.include_router(accounts.router)
app.include_router(social_auth.router)
app.include_router(tour_router)
ASSETS = Path(__file__).resolve().parent


@app.get("/meeting", include_in_schema=False)
def canonical_meeting():
    return RedirectResponse("/meeting/", status_code=303)


@app.get("/meeting/", include_in_schema=False)
def meeting_page(request: Request):
    try:
        accounts.identity(request)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        return login_page(request)
    if request.query_params.get("login_error"):
        return login_page(request, signed_in=True)
    return FileResponse(ASSETS / "meeting.html", media_type="text/html", headers={"Cache-Control": "no-store"})


@app.get("/meeting/meeting_ui.js", include_in_schema=False)
def meeting_client():
    return FileResponse(ASSETS / "meeting_ui.js", media_type="application/javascript")


@app.get("/meeting/microphone.js", include_in_schema=False)
def microphone_client():
    return FileResponse(ASSETS / "microphone.js", media_type="application/javascript")


@app.get("/meeting/alert.wav", include_in_schema=False)
def meeting_alert():
    return FileResponse(ASSETS / "meeting_alert.wav", media_type="audio/wav")


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    field = ".".join(str(part) for part in exc.errors()[0]["loc"] if part not in ("body", "path", "query"))
    message = f"{field} 입력값을 확인해 주세요." if field else "요청 형식을 확인해 주세요."
    return JSONResponse({"detail": message}, status_code=422)


assets = StaticFiles(directory=ASSETS / "static", check_dir=False)


@app.get("/meeting/static/{path:path}", include_in_schema=False)
async def meeting_static(path: str, request: Request):
    response = await assets.get_response(path, request.scope)
    if response.media_type == "text/html":
        return RedirectResponse("/meeting/", status_code=303)
    return response


def front_page(filename, title):
    path = ASSETS / "static" / filename
    if path.is_file():
        return FileResponse(path, media_type="text/html")
    return HTMLResponse(f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>{title}</title>'
                        f'<h1>{title}</h1><p>팀 화면을 연결하고 있습니다.</p><a href="/meeting/">회의로 돌아가기</a></html>')


@app.get("/meeting/ledger", include_in_schema=False)
def ledger_page(request: Request):
    try:
        accounts.identity(request)
    except HTTPException as exc:
        if exc.status_code == 401:
            return RedirectResponse("/meeting/", status_code=303)
        raise
    return front_page("ledger.html", "결정 장부")


@app.get("/meeting/admin", include_in_schema=False)
def admin_page(request: Request):
    try:
        require_pm(request)
    except HTTPException as exc:
        if exc.status_code == 401:
            return RedirectResponse("/meeting/", status_code=303)
        raise
    return front_page("admin.html", "제공사 PM")


session_api = APIRouter(prefix="/meeting/api", dependencies=[
    Depends(meeting.same_origin_json), Depends(meeting.no_store),
])


class Topic(meeting.MeetingTurn):
    topic: str = Field(min_length=1, max_length=300)


@session_api.post("/agenda")
def suggest_agenda(body: Topic, request: Request):
    topic = body.topic.strip()
    if not topic:
        raise HTTPException(422, "회의 주제를 입력해 주세요.")
    owner = meeting.owner_hash(request)
    key = os.getenv("OPENAI_API_KEY")
    with meeting.database() as conn:
        current = meeting.project(conn, owner)
        body.check(current)
        if key:
            meeting.reserve_calls(conn, current)
    try:
        items = agenda.suggest(topic, meeting.approved_decisions(current), api_key=key)
    except Unavailable:
        raise HTTPException(503, "안건을 추천할 수 없습니다.") from None
    with meeting.database() as conn:
        latest = meeting.project(conn, owner)
        if (latest["meeting_number"], latest["revision"], latest["agenda"]) != (
            current["meeting_number"], current["revision"], current["agenda"]
        ):
            raise HTTPException(409, "안건을 추천하는 동안 회의 정보가 바뀌었습니다. 다시 요청해 주세요.")
    return {"items": items, "meeting_number": current["meeting_number"]}


@session_api.put("/agenda")
def confirm_agenda(body: meeting.AgendaItems, request: Request):
    owner = meeting.owner_hash(request)
    with meeting.database() as conn:
        body.check(meeting.project(conn, owner))
        conn.execute("UPDATE meeting_demo_projects SET agenda=%s WHERE owner_hash=%s", (body.items, owner))
    return {"items": body.items}


def jira_csv(tasks):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Summary", "Assignee", "Due Date", "Description"))
    for task in tasks:
        fields = [str(task.get(key) or "") for key in ("title", "owner", "due", "evidence")]
        writer.writerow(["'" + field if field.lstrip().startswith(("=", "+", "-", "@")) else field for field in fields])
    return output.getvalue()


@session_api.post("/rounds/{number}/close")
def close_meeting(number: int, body: round_archive.CloseRound, request: Request):
    owner = meeting.owner_hash(request)
    with meeting.database() as conn:
        current = meeting.project(conn, owner)
        digest = report_digest(number, summary_inputs(conn, owner, number))
        round_archive.close(conn, current, number, body, digest)
    return {"closed": True}


class EndMeeting(meeting.MeetingTurn):
    transcript_only: bool = False


@session_api.post("/end")
def end_meeting(request: Request, body: EndMeeting | None = None):
    owner = meeting.owner_hash(request)
    with meeting.database() as conn:
        current = meeting.project(conn, owner)
        if body is not None:
            body.check(current)
        number = current["meeting_number"]
        round_archive.require_analysis_finished(conn, owner, number)
        inputs = summary_inputs(conn, owner, number)
        digest = report_digest(number, inputs)
        cached = conn.execute("SELECT report FROM meeting_demo_exports WHERE owner_hash=%s AND input_hash=%s",
                              (owner, digest)).fetchone()
        if cached:
            return cached["report"]
        try:
            summary.model_material(*inputs)
        except summary.InputTooLong as exc:
            if not body or not body.transcript_only:
                raise HTTPException(413, str(exc)) from None
            result = summary.summarize([], inputs[1], api_key=None)
            result["summary"] = "회의 원문과 승인한 결정을 보관했습니다. 길이 한도를 넘어 AI 요약과 할 일 추출은 생략했습니다."
            return store_report(conn, owner, digest, result)
        # This connection-scoped lock is released on close, even when the provider or worker fails.
        acquired = conn.execute("SELECT pg_try_advisory_lock(hashtext(%s), %s) AS held",
                                (owner, number)).fetchone()["held"]
        if not acquired:
            raise HTTPException(409, "이미 이 회의를 정리하고 있습니다.")
        key = os.getenv("OPENAI_API_KEY")
        if key and inputs[0]:
            meeting.reserve_calls(conn, current)
        conn.commit()  # Release the project row lock before waiting for the provider.
        try:
            result = summary.summarize(*inputs, api_key=key)
        except Unavailable:
            raise HTTPException(503, "회의를 정리할 수 없습니다.") from None
        if meeting.project(conn, owner)["meeting_number"] != number or inputs != summary_inputs(conn, owner, number):
            raise HTTPException(409, "정리 중 회의 내용이 바뀌었습니다. 현재 회의를 다시 정리해 주세요.")
        round_archive.require_analysis_finished(conn, owner, number)
        return store_report(conn, owner, digest, result)


def store_report(conn, owner, digest, result):
    export_id = uuid4()
    report = {**result, "export_url": f"/meeting/api/exports/{export_id}.csv"}
    conn.execute("""
        INSERT INTO meeting_demo_exports (id,owner_hash,csv_text,input_hash,report) VALUES (%s,%s,%s,%s,%s)
    """, (export_id, owner, jira_csv(result["tasks"]), digest, Jsonb(report)))
    return report


@session_api.get("/exports/{export_id}.csv")
def download_export(export_id: UUID, request: Request):
    owner = meeting.owner_hash(request)
    with meeting.database() as conn:
        meeting.project(conn, owner)
        row = conn.execute("SELECT csv_text FROM meeting_demo_exports WHERE owner_hash=%s AND id=%s",
                           (owner, export_id)).fetchone()
    if not row:
        raise HTTPException(404, "이 회의의 내보내기 파일을 찾을 수 없습니다.")
    return Response(row["csv_text"].encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="meeting-tasks.csv"', "Cache-Control": "no-store"})


app.include_router(session_api)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/")
def root(request: Request):
    if "text/html" in request.headers.get("accept", ""):
        return RedirectResponse("/meeting/", status_code=303)
    return {"team": "psh-19", "message": "hello from hack2026-team19.pre-skala.com"}


@app.get("/db")
def db():
    """RDS 연결과 pgvector 확인"""
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "데이터베이스 연결이 설정되지 않았습니다.")
    try:
        with psycopg.connect(dsn, connect_timeout=5) as conn:
            version = conn.execute("select version()").fetchone()[0]
            vector = conn.execute(
                "select extversion from pg_extension where extname = 'vector'"
            ).fetchone()
    except psycopg.Error:
        raise HTTPException(503, "데이터베이스 상태를 확인할 수 없습니다.") from None
    return {"postgres": version.split(",")[0], "pgvector": vector[0] if vector else None}
