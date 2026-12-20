CREATE SCHEMA IF NOT EXISTS antiscam;

CREATE TABLE antiscam.calls (
    id uuid PRIMARY KEY,
    language text NOT NULL CHECK (language IN ('kk', 'ru', 'en')),
    intended_class text NOT NULL CHECK (intended_class IN ('fraud', 'legitimate', 'unclear')),
    researcher text NOT NULL CHECK (char_length(btrim(researcher)) BETWEEN 1 AND 60),
    status text NOT NULL DEFAULT 'created' CHECK (status = 'created'),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX calls_created_at_idx ON antiscam.calls (created_at DESC, id DESC);
