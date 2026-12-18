-- The assistant of the reader (T10, R30-R35): a conversation on a passage, tied to the
-- notion whose pages hold it (R35), and its exchanges. Claude answers each request at
-- once, or the local model when Claude cannot (D6). The student may answer the
-- question of verification of an exchange, graded like an open answer (T6), and add
-- it to the queue: it becomes a question written by the student, to review (T4).
CREATE TABLE conversation (
    id          INTEGER PRIMARY KEY,
    resource_id INTEGER NOT NULL REFERENCES resource (id) ON DELETE CASCADE,
    page        INTEGER NOT NULL CHECK (page >= 1), -- of the passage
    passage     TEXT    NOT NULL CHECK (trim(passage) <> ''),
    notion_id   INTEGER REFERENCES notion (id) ON DELETE SET NULL, -- NULL: in none
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE exchange (
    id              INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversation (id) ON DELETE CASCADE,
    action          TEXT    NOT NULL CHECK (action IN
        ('explain', 'why', 'example', 'step_by_step', 'code', 'develop', 'free')),
    question        TEXT,   -- the student's own words, for the action free
    status          TEXT    NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'done', 'failed')),
    reply           TEXT,   -- once done: the answer of T10, as JSON
    local           INTEGER NOT NULL DEFAULT 0 CHECK (local IN (0, 1)), -- D6
    detail          TEXT,   -- why it failed
    answer_text     TEXT,   -- the student's answer to its question of verification
    grading         TEXT,   -- its grading (T6), as JSON, once done
    grading_detail  TEXT,   -- why its grading failed
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((action = 'free') = (question IS NOT NULL))
);
CREATE INDEX exchange_by_conversation ON exchange (conversation_id);

-- "Ajouter à ma file": the question of verification of an exchange, taken as it is.
ALTER TABLE user_question
    ADD COLUMN exchange_id INTEGER REFERENCES exchange (id) ON DELETE SET NULL;
