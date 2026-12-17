-- A question written by the student (T4), from a passage of the reader or from the
-- Chapitre page. Claude completes it in the background with what its grading needs
-- (T6); it stays a draft until the student reviews it and adds it to the reviews,
-- in its own words or in the words Claude proposed. Claude's answer is the result of
-- its task (ai_task, kind t4).
CREATE TABLE user_question (
    id          INTEGER PRIMARY KEY,
    chapter_id  INTEGER NOT NULL REFERENCES chapter (id) ON DELETE CASCADE,
    statement   TEXT    NOT NULL CHECK (trim(statement) <> ''), -- as written (T4)
    resource_id INTEGER REFERENCES resource (id) ON DELETE CASCADE, -- of the passage
    page        INTEGER CHECK (page >= 1),  -- of the passage; NULL: the Chapitre page
    passage     TEXT,                       -- the text selected in the reader
    question_id INTEGER REFERENCES question (id) ON DELETE SET NULL, -- once added
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((resource_id IS NULL) = (page IS NULL))
);
CREATE INDEX user_question_by_chapter ON user_question (chapter_id);
