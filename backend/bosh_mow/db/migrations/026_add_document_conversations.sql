-- The assistant may also be asked about the document being read, with no passage
-- selected (T10, R33): the passage of a conversation becomes optional. Each exchange
-- keeps the page read when it was asked and the notion whose pages hold it (R35): on
-- a passage, those of the passage.
CREATE TABLE conversation_new (
    id          INTEGER PRIMARY KEY,
    resource_id INTEGER NOT NULL REFERENCES resource (id) ON DELETE CASCADE,
    page        INTEGER NOT NULL CHECK (page >= 1), -- of the passage, or where it began
    passage     TEXT    CHECK (trim(passage) <> ''), -- NULL: on the document
    notion_id   INTEGER REFERENCES notion (id) ON DELETE SET NULL, -- of the passage
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
INSERT INTO conversation_new (id, resource_id, page, passage, notion_id, created_at)
    SELECT id, resource_id, page, passage, notion_id, created_at FROM conversation;
-- The migrations run with the foreign keys off: the exchanges stay, and refer to the
-- new table once it has the name of the old one.
DROP TABLE conversation;
ALTER TABLE conversation_new RENAME TO conversation;

ALTER TABLE exchange ADD COLUMN page INTEGER CHECK (page >= 1); -- read when asked
ALTER TABLE exchange
    ADD COLUMN notion_id INTEGER REFERENCES notion (id) ON DELETE SET NULL;
UPDATE exchange SET
    page = (SELECT c.page FROM conversation c WHERE c.id = exchange.conversation_id),
    notion_id = (
        SELECT c.notion_id FROM conversation c WHERE c.id = exchange.conversation_id
    );
