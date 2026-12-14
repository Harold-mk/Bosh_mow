-- A contest (R22, T8): a question answered and graded without all its points can be
-- contested once, within 7 days, with the student's argument. Claude re-examines it
-- point by point in a separate call, in the background; points are only ever added,
-- and the grading itself is kept as it was.
ALTER TABLE evaluation_answer ADD COLUMN argument TEXT; -- in the student's words
ALTER TABLE evaluation_answer ADD COLUMN contested_at TEXT;
ALTER TABLE evaluation_answer ADD COLUMN contest_status TEXT
    CHECK (contest_status IN ('pending', 'accepted', 'maintained', 'failed'));
-- JSON once judged: each point re-examined, met or not, with Claude's answer on it,
-- and Claude's answer to the student; or why it failed.
ALTER TABLE evaluation_answer ADD COLUMN contest TEXT;
ALTER TABLE evaluation_answer ADD COLUMN points_added INTEGER NOT NULL DEFAULT 0
    CHECK (points_added >= 0);
