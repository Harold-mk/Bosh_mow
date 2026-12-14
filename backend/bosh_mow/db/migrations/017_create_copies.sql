-- The taking of an evaluation (R21): it starts once and is timed; its clock runs on
-- while the app is closed, and its copy is handed in by the student or at zero.
ALTER TABLE evaluation ADD COLUMN started_at TEXT;
ALTER TABLE evaluation ADD COLUMN handed_in_at TEXT;
-- Its grading by Claude (T8), once done: a mark is given once, never provisional.
ALTER TABLE evaluation ADD COLUMN graded_at TEXT;
ALTER TABLE evaluation ADD COLUMN summary TEXT; -- in French, 3 sentences at most

-- The copy: the answer to each question, saved as soon as it is given, then its
-- points. A question left without an answer gets its row, with 0 point, at grading.
CREATE TABLE evaluation_answer (
    question_id   INTEGER PRIMARY KEY
                          REFERENCES evaluation_question (id) ON DELETE CASCADE,
    chosen_option INTEGER, -- an MCQ: the option chosen, from 1, as it is saved
    answer_text   TEXT,    -- the other formats
    confidence    TEXT CHECK (confidence IN ('sure', 'hesitant', 'guess')),
    answered_at   TEXT,    -- NULL: not answered
    points        INTEGER CHECK (points >= 0), -- once graded, out of its rubric (R22)
    grading       TEXT     -- JSON, an open answer once graded by Claude: each
                           -- criterion or step met or not, with its comment (T6)
);
