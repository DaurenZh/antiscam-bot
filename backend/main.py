import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal, Optional
from uuid import UUID, uuid4

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, StringConstraints
from starlette.concurrency import run_in_threadpool

from voice import MAX_AUDIO_BYTES, Language, VoiceTurn, create_voice_turn, validate_audio

load_dotenv(Path(__file__).with_name(".env"))

logger = logging.getLogger(__name__)
app = FastAPI(title="Antiscam Bot API")

CallClass = Literal["fraud", "legitimate", "unclear"]
Researcher = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class NewCall(BaseModel):
    id: Optional[UUID] = None
    language: Language
    intended_class: CallClass
    researcher: Researcher


class Call(BaseModel):
    id: UUID
    language: Language
    intended_class: CallClass
    researcher: str
    status: Literal["created"]
    created_at: datetime


def connect():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise HTTPException(status_code=503, detail="DATABASE_URL is not configured.")
    return psycopg.connect(database_url, row_factory=dict_row, connect_timeout=5)


@app.exception_handler(psycopg.Error)
async def handle_database_error(_request: Request, error: psycopg.Error):
    logger.error("Database request failed: %s", type(error).__name__)
    return JSONResponse(status_code=503, content={"detail": "The call database is unavailable."})


@app.get("/api/calls", response_model=list[Call])
def list_calls():
    with connect() as connection:
        return connection.execute(
            """
            SELECT id, language, intended_class, researcher, status, created_at
            FROM antiscam.calls
            ORDER BY created_at DESC, id DESC
            """
        ).fetchall()


@app.post("/api/calls", response_model=Call, status_code=201)
def create_call(call: NewCall):
    call_id = call.id or uuid4()
    with connect() as connection:
        created = connection.execute(
            """
            INSERT INTO antiscam.calls (id, language, intended_class, researcher)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            RETURNING id, language, intended_class, researcher, status, created_at
            """,
            (call_id, call.language, call.intended_class, call.researcher),
        ).fetchone()
        if created is not None:
            return created

        # A retry with the same ID should return the original call.
        existing = connection.execute(
            """
            SELECT id, language, intended_class, researcher, status, created_at
            FROM antiscam.calls
            WHERE id = %s
            """,
            (call_id,),
        ).fetchone()
        if existing and (
            existing["language"], existing["intended_class"], existing["researcher"]
        ) == (call.language, call.intended_class, call.researcher):
            return existing
        raise HTTPException(status_code=409, detail="This call ID already belongs to another record.")


def find_call_language(call_id: UUID) -> Language:
    with connect() as connection:
        call = connection.execute(
            "SELECT language FROM antiscam.calls WHERE id = %s", (call_id,)
        ).fetchone()
    if call is None:
        raise HTTPException(status_code=404, detail="call_not_found")
    return call["language"]


@app.post("/api/calls/{call_id}/voice-turn", response_model=VoiceTurn)
async def voice_turn(call_id: UUID, request: Request, response: Response):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "audio/wav":
        raise HTTPException(status_code=415, detail="invalid_audio")

    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="audio_too_long")
        audio.extend(chunk)

    recording = bytes(audio)
    validate_audio(recording)
    language = await run_in_threadpool(find_call_language, call_id)
    response.headers["Cache-Control"] = "no-store"
    return await run_in_threadpool(create_voice_turn, language, recording)
