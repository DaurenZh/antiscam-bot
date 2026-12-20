ALTER TABLE antiscam.calls
    DROP CONSTRAINT calls_status_check,
    ADD COLUMN started_at timestamptz,
    ADD COLUMN ended_at timestamptz,
    ADD COLUMN confirmed_class text CHECK (confirmed_class IN ('fraud', 'legitimate', 'unclear')),
    ADD COLUMN reviewer text CHECK (char_length(btrim(reviewer)) BETWEEN 1 AND 60),
    ADD COLUMN reviewed_at timestamptz,
    ADD COLUMN prediction jsonb,
    ADD CONSTRAINT calls_status_check CHECK (status IN ('created', 'active', 'finished', 'reviewed'));

CREATE TABLE antiscam.call_turns (
    call_id uuid NOT NULL REFERENCES antiscam.calls (id) ON DELETE CASCADE,
    id uuid NOT NULL,
    position integer NOT NULL CHECK (position >= 0),
    transcript text NOT NULL CHECK (char_length(btrim(transcript)) BETWEEN 1 AND 2000),
    reply text NOT NULL CHECK (char_length(btrim(reply)) BETWEEN 1 AND 2000),
    caller_started_at timestamptz NOT NULL,
    caller_ended_at timestamptz NOT NULL,
    bot_started_at timestamptz NOT NULL,
    bot_ended_at timestamptz NOT NULL,
    corrected_transcript text CHECK (char_length(btrim(corrected_transcript)) BETWEEN 1 AND 2000),
    corrected_reply text CHECK (char_length(btrim(corrected_reply)) BETWEEN 1 AND 2000),
    PRIMARY KEY (call_id, id),
    UNIQUE (call_id, position),
    CHECK (caller_started_at <= caller_ended_at AND caller_ended_at <= bot_started_at
           AND bot_started_at <= bot_ended_at)
);
