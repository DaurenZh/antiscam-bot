import csv
import io
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Optional
from uuid import UUID, uuid4

import psycopg
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

import calls
from access import require_access, session
from calls import Call, CallDetail, NewCall, Review, Turn
from dialogue import assess_call, reply_to_caller
from voice import MAX_AUDIO_BYTES, audio_duration, recognize, synthesize

load_dotenv(Path(__file__).with_name(".env"))

logger = logging.getLogger(__name__)
app = FastAPI(title="Antiscam Bot API")
if os.getenv("APP_SHARED_PASSWORD"):
    session_secret = os.getenv("APP_SESSION_SECRET", "")
    if len(session_secret) < 32:
        raise RuntimeError("APP_SESSION_SECRET must be set to a random string of at least 32 characters.")
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_secret,
        session_cookie="antiscam_session",
        max_age=43_200,
        same_site="strict",
        https_only=os.getenv("APP_INSECURE_LOCAL_COOKIE") != "1",
    )

router = APIRouter(prefix="/api/calls", dependencies=[Depends(require_access)])


class VoiceTurn(BaseModel):
    transcript: str
    reply: str
    reply_audio_base64: str = ""
    turn: Turn


class TurnRequest(BaseModel):
    turn_id: Optional[UUID] = None
    expected_turn: Optional[int] = None


@app.middleware("http")
async def prevent_data_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(psycopg.Error)
async def handle_database_error(_request: Request, error: psycopg.Error):
    logger.error("Database request failed: %s", type(error).__name__)
    return JSONResponse(status_code=503, content={"detail": "The call database is unavailable."})


router.add_api_route("", calls.list_calls, methods=["GET"], response_model=list[Call])
router.add_api_route("", calls.create_call, methods=["POST"], response_model=Call, status_code=201)


def csv_safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


@router.get("/export/{format}")
def export_calls(format: str):
    if format not in ("jsonl", "csv"):
        raise HTTPException(status_code=404)
    records = calls.reviewed_calls()
    headers = {"Content-Disposition": f'attachment; filename="antiscam-reviewed.{format}"'}
    if format == "jsonl":
        return Response(
            "".join(f"{record.model_dump_json()}\n" for record in records),
            media_type="application/x-ndjson",
            headers=headers,
        )

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow((
        "call_id", "language", "intended_class", "confirmed_class", "researcher", "reviewer",
        "position", "speaker", "started_at", "ended_at", "original_text", "reviewed_text",
        "model_label", "model_version",
    ))
    for record in records:
        prediction = record.prediction
        for turn in record.turns:
            utterances = (
                ("caller", turn.caller_started_at, turn.caller_ended_at, turn.transcript, turn.corrected_transcript),
                ("bot", turn.bot_started_at, turn.bot_ended_at, turn.reply, turn.corrected_reply),
            )
            for speaker, start, end, original, correction in utterances:
                writer.writerow(map(csv_safe, (
                    record.id, record.language, record.intended_class, record.confirmed_class,
                    record.researcher, record.reviewer, turn.position, speaker, start.isoformat(),
                    end.isoformat(), original, correction or original, prediction.label if prediction else None,
                    prediction.model if prediction else None,
                )))
    return Response(output.getvalue(), media_type="text/csv", headers=headers)


router.add_api_route("/{call_id}", calls.get_call, methods=["GET"], response_model=CallDetail)
router.add_api_route("/{call_id}/finish", calls.finish_call, methods=["PUT"], response_model=CallDetail)
router.add_api_route("/{call_id}/review", calls.review_call, methods=["PUT"], response_model=CallDetail)


@router.post("/{call_id}/assessment", response_model=CallDetail)
def model_assessment(call_id: UUID):
    call = calls.get_call(call_id)
    if call.ended_at is None:
        raise HTTPException(status_code=409, detail="call_active")
    if call.prediction is not None:
        return call
    return calls.save_prediction(call_id, assess_call(call))


def process_voice_turn(call_id: UUID, submission: TurnRequest, recording: bytes, received_at: datetime) -> VoiceTurn:
    duration = audio_duration(recording, incoming=True)
    call = calls.get_call(call_id)
    existing = next((turn for turn in call.turns if turn.id == submission.turn_id), None)
    if existing:
        return VoiceTurn(transcript=existing.transcript, reply=existing.reply, turn=existing)

    calls.check_turn(call, submission.expected_turn)
    transcript = recognize(call.language, recording)
    reply = reply_to_caller(call, transcript)
    try:
        spoken, reply_duration = synthesize(call.language, reply)
    except HTTPException:
        spoken, reply_duration = "", 0.0

    turn_id = submission.turn_id or uuid4()
    caller_started_at = max(call.created_at, received_at - timedelta(seconds=duration))
    bot_started_at = datetime.now(timezone.utc)
    turn = Turn(
        id=turn_id,
        position=len(call.turns),
        transcript=transcript,
        reply=reply,
        caller_started_at=caller_started_at,
        caller_ended_at=max(caller_started_at, received_at),
        bot_started_at=bot_started_at,
        bot_ended_at=bot_started_at + timedelta(seconds=reply_duration),
        corrected_transcript=None,
        corrected_reply=None,
    )
    saved = calls.save_turn(call, turn)
    return VoiceTurn(
        transcript=saved.transcript,
        reply=saved.reply,
        reply_audio_base64=spoken if saved == turn else "",
        turn=saved,
    )


@router.post("/{call_id}/voice-turn", response_model=VoiceTurn)
async def voice_turn(
    call_id: UUID, request: Request, turn_id: Optional[UUID] = None,
    expected_turn: Annotated[Optional[int], Query(ge=0)] = None,
):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "audio/wav":
        raise HTTPException(status_code=415, detail="invalid_audio")

    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="audio_too_long")
        audio.extend(chunk)

    return await run_in_threadpool(
        process_voice_turn, call_id, TurnRequest(turn_id=turn_id, expected_turn=expected_turn),
        bytes(audio), datetime.now(timezone.utc),
    )


app.include_router(session)
app.include_router(router)
