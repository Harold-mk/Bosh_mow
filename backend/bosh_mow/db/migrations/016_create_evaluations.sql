-- The evaluations of a subject (R19 to R24), once their composition is asked (T7): of a
-- chapter, the mid-term, the final exam, its retake and the retests. Until then, their
-- day is computed from the subject and from the study of its chapters (R20).
CREATE TABLE evaluation (
    id         INTEGER PRIMARY KEY,
    subject_id INTEGER NOT NULL REFERENCES subject (id) ON DELETE CASCADE,
    kind       TEXT    NOT NULL
                       CHECK (kind IN ('chapter', 'midterm', 'final', 'retake', 'retest')),
    chapter_id INTEGER REFERENCES chapter (id) ON DELETE CASCADE, -- a chapter's own
    attempt    INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1), -- 2: a chapter's retake
    day        TEXT    NOT NULL, -- the day it can be taken from (R20)
    minutes    INTEGER NOT NULL CHECK (minutes > 0), -- timed (R21)
    created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((kind = 'chapter') = (chapter_id IS NOT NULL))
);
CREATE INDEX evaluation_subject ON evaluation (subject_id);

-- A question of an evaluation, never seen before it (R19, R21): the format of a
-- question (migration 008), its rubric and the objectives it evaluates (R22, R23). Its
-- practical part, a solo problem or a case with its data, is graded on the steps of its
-- solution, each with its points, as an exercise (migration 015).
CREATE TABLE evaluation_question (
    id            INTEGER PRIMARY KEY,
    evaluation_id INTEGER NOT NULL REFERENCES evaluation (id) ON DELETE CASCADE,
    notion_id     INTEGER NOT NULL REFERENCES notion (id) ON DELETE CASCADE,
    practical     INTEGER NOT NULL DEFAULT 0 CHECK (practical IN (0, 1)),
    type          TEXT    NOT NULL CHECK (type IN ('concept', 'calculation', 'code')),
    level         TEXT    NOT NULL
                          CHECK (level IN ('recall', 'explain', 'apply', 'analyze')),
    format        TEXT    NOT NULL CHECK (format IN ('mcq', 'value', 'short', 'open')),
    difficulty    INTEGER NOT NULL CHECK (difficulty BETWEEN 1 AND 3),
    statement     TEXT    NOT NULL, -- in English (R5)
    first_page    INTEGER NOT NULL,
    last_page     INTEGER NOT NULL CHECK (last_page >= first_page),
    points        INTEGER NOT NULL CHECK (points >= 1), -- its rubric (R22)
    objectives    TEXT    NOT NULL, -- JSON: the ids of the objectives it evaluates
    content       TEXT    NOT NULL  -- JSON: as a question's; a practical part's steps
);
CREATE INDEX evaluation_question_evaluation ON evaluation_question (evaluation_id);
