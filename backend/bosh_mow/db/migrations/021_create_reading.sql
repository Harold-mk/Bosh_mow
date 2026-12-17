-- Free reading (R37): the page where each file was left, the passages highlighted, and
-- the time spent reading, which counts in the statistics but never for the day (R26).
-- The file itself is never changed.
ALTER TABLE resource ADD COLUMN last_page INTEGER CHECK (last_page >= 1);
ALTER TABLE resource ADD COLUMN read_at TEXT;

-- A passage highlighted on a page of a PDF or a section of a Markdown file: its place
-- is counted in characters of the text of that page, as the reader shows it.
CREATE TABLE highlight (
    id          INTEGER PRIMARY KEY,
    resource_id INTEGER NOT NULL REFERENCES resource (id) ON DELETE CASCADE,
    page        INTEGER NOT NULL CHECK (page >= 1),
    start       INTEGER NOT NULL CHECK (start >= 0),
    stop        INTEGER NOT NULL CHECK (stop > start),
    text        TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX highlight_by_page ON highlight (resource_id, page);

-- A free reading of a file: the seconds the student was actually reading.
CREATE TABLE reading (
    id          INTEGER PRIMARY KEY,
    resource_id INTEGER NOT NULL REFERENCES resource (id) ON DELETE CASCADE,
    day         TEXT    NOT NULL, -- the local calendar day it counts for
    started_at  TEXT    NOT NULL,
    seconds     INTEGER NOT NULL DEFAULT 0 CHECK (seconds >= 0)
);
