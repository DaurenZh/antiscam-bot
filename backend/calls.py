import os
from datetime import datetime
from typing import Annotated, Literal, Optional
from uuid import UUID, uuid4

import psycopg
from fastapi import HTTPException
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, StringConstraints

Language = Literal["kk", "ru", "en"]
CallClass = Literal["fraud", "legitimate", "unclear"]
Researcher = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Utterance = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
MAX_TURNS = 30


class NewCall(BaseModel):
    id: Optional[UUID] = None
    language: Language
    intended_class: CallClass
    researcher: Researcher


class Prediction(BaseModel):
    label: CallClass
    model: str
    created_at: datetime


class Call(BaseModel):
    id: UUID
    language: Language
    intended_class: CallClass
    researcher: Researcher
    status: Literal["created", "active", "finished", "reviewed"]
    created_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    confirmed_class: Optional[CallClass]
    reviewer: Optional[Researcher]
    reviewed_at: Optional[datetime]
    prediction: Optional[Prediction]


class Turn(BaseModel):
    id: UUID
    position: int
    transcript: str
    reply: str
    caller_started_at: datetime
    caller_ended_at: datetime
    bot_started_at: datetime
    bot_ended_at: datetime
    corrected_transcript: Optional[str]
    corrected_reply: Optional[str]


class CallDetail(Call):
    turns: list[Turn]


class Correction(BaseModel):
    id: UUID
    transcript: Utterance
    reply: Utterance


class Review(BaseModel):
    confirmed_class: CallClass
    reviewer: Researcher
    turns: list[Correction] = Field(min_length=1, max_length=MAX_TURNS)


def connect() -> Connection:
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise HTTPException(status_code=503, detail="DATABASE_URL is not configured.")
    return psycopg.connect(database_url, row_factory=dict_row, connect_timeout=5)


def list_calls():
    with connect() as connection:
        return connection.execute(
            "SELECT * FROM antiscam.calls ORDER BY created_at DESC, id DESC"
        ).fetchall()


def create_call(call: NewCall):
    call_id = call.id or uuid4()
    with connect() as connection:
        created = connection.execute(
            """
            INSERT INTO antiscam.calls (id, language, intended_class, researcher)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            RETURNING *
            """,
            (call_id, call.language, call.intended_class, call.researcher),
        ).fetchone()
        if created is not None:
            return created

        existing = connection.execute(
            "SELECT * FROM antiscam.calls WHERE id = %s", (call_id,)
        ).fetchone()
        if existing and (
            existing["language"], existing["intended_class"], existing["researcher"]
        ) == (call.language, call.intended_class, call.researcher):
            return existing
        raise HTTPException(status_code=409, detail="This call ID already belongs to another record.")


def read_call(connection: Connection, call_id: UUID) -> CallDetail:
    # Writers take an exclusive lock on the call before changing its transcript.
    call = connection.execute(
        "SELECT * FROM antiscam.calls WHERE id = %s FOR SHARE", (call_id,)
    ).fetchone()
    if call is None:
        raise HTTPException(status_code=404, detail="call_not_found")
    turns = connection.execute(
        "SELECT * FROM antiscam.call_turns WHERE call_id = %s ORDER BY position", (call_id,)
    ).fetchall()
    return CallDetail(**call, turns=turns)


def get_call(call_id: UUID) -> CallDetail:
    with connect() as connection:
        return read_call(connection, call_id)


def lock_call(connection: Connection, call_id: UUID) -> CallDetail:
    connection.execute("SELECT id FROM antiscam.calls WHERE id = %s FOR UPDATE", (call_id,))
    return read_call(connection, call_id)


def check_turn(call: CallDetail, expected_turn: Optional[int]) -> None:
    if call.ended_at is not None:
        raise HTTPException(status_code=409, detail="call_finished")
    if expected_turn is not None and expected_turn != len(call.turns):
        raise HTTPException(status_code=409, detail="call_changed")
    if len(call.turns) >= MAX_TURNS:
        raise HTTPException(status_code=409, detail="call_limit")


def save_turn(call: CallDetail, turn: Turn) -> Turn:
    with connect() as connection:
        current = lock_call(connection, call.id)
        existing = next((item for item in current.turns if item.id == turn.id), None)
        if existing:
            return existing
        check_turn(current, turn.position)
        if current.started_at is None:
            connection.execute(
                "UPDATE antiscam.calls SET status = 'active', started_at = %s WHERE id = %s",
                (turn.caller_started_at, call.id),
            )
        connection.execute(
            """
            INSERT INTO antiscam.call_turns (
                call_id, id, position, transcript, reply, caller_started_at, caller_ended_at,
                bot_started_at, bot_ended_at
            ) VALUES (
                %(call_id)s, %(id)s, %(position)s, %(transcript)s, %(reply)s, %(caller_started_at)s,
                %(caller_ended_at)s, %(bot_started_at)s, %(bot_ended_at)s
            )
            """,
            {"call_id": call.id, **turn.model_dump()},
        )
        return turn


def finish_call(call_id: UUID) -> CallDetail:
    with connect() as connection:
        call = lock_call(connection, call_id)
        if call.ended_at is not None:
            return call
        if not call.turns:
            raise HTTPException(status_code=409, detail="call_empty")
        connection.execute(
            """
            UPDATE antiscam.calls SET status = 'finished', ended_at = greatest(clock_timestamp(), %s)
            WHERE id = %s
            """,
            (call.turns[-1].bot_ended_at, call_id),
        )
        return read_call(connection, call_id)


def review_call(call_id: UUID, review: Review) -> CallDetail:
    with connect() as connection:
        call = lock_call(connection, call_id)
        edits = {turn.id: turn for turn in review.turns}
        if call.ended_at is None:
            raise HTTPException(status_code=409, detail="call_active")
        if len(edits) != len(review.turns) or edits.keys() != {turn.id for turn in call.turns}:
            raise HTTPException(status_code=422, detail="invalid_review")
        if call.reviewed_at is not None:
            if (
                review.confirmed_class == call.confirmed_class and review.reviewer == call.reviewer
                and all(
                    edits[t.id].transcript == (t.corrected_transcript or t.transcript)
                    and edits[t.id].reply == (t.corrected_reply or t.reply)
                    for t in call.turns
                )
            ):
                return call
            raise HTTPException(status_code=409, detail="call_reviewed")

        connection.execute(
            """
            UPDATE antiscam.call_turns AS turn
            SET corrected_transcript = nullif(edit.transcript, turn.transcript),
                corrected_reply = nullif(edit.reply, turn.reply)
            FROM jsonb_to_recordset(%s) AS edit(id uuid, transcript text, reply text)
            WHERE turn.call_id = %s AND turn.id = edit.id
            """,
            (Jsonb([edit.model_dump(mode="json") for edit in review.turns]), call_id),
        )
        connection.execute(
            """
            UPDATE antiscam.calls
            SET status = 'reviewed', confirmed_class = %s, reviewer = %s, reviewed_at = clock_timestamp()
            WHERE id = %s
            """,
            (review.confirmed_class, review.reviewer, call_id),
        )
        return read_call(connection, call_id)


def save_prediction(call_id: UUID, prediction: Prediction) -> CallDetail:
    with connect() as connection:
        connection.execute(
            "UPDATE antiscam.calls SET prediction = %s WHERE id = %s AND prediction IS NULL",
            (Jsonb(prediction.model_dump(mode="json")), call_id),
        )
        return read_call(connection, call_id)


def reviewed_calls() -> list[CallDetail]:
    with connect() as connection:
        # One snapshot keeps the export consistent while the team is annotating calls.
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        rows = connection.execute(
            """
            SELECT c.*, coalesce(jsonb_agg(to_jsonb(t) ORDER BY t.position), '[]'::jsonb) AS turns
            FROM antiscam.calls AS c JOIN antiscam.call_turns AS t ON t.call_id = c.id
            WHERE c.status = 'reviewed'
            GROUP BY c.id
            ORDER BY c.created_at, c.id
            """
        ).fetchall()
        return [CallDetail.model_validate(row) for row in rows]
