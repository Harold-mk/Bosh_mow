-- The French translation of what Claude writes in English (T9): a statement, an option,
-- an expected answer, a criterion, a step… Each text is translated once by the local
-- model, whatever question, exercise or evaluation holds it, and kept.
CREATE TABLE translation (
    english    TEXT PRIMARY KEY,
    french     TEXT NOT NULL CHECK (trim(french) <> ''),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Questions shown in French, the English one click away (Paramètres): on by default.
ALTER TABLE settings
    ADD COLUMN translate INTEGER NOT NULL DEFAULT 1 CHECK (translate IN (0, 1));
