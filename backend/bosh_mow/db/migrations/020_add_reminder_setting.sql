-- The reminder of the plan (R25): off until it is switched on in the planning, since
-- it asks Windows for scheduled tasks.
ALTER TABLE settings
    ADD COLUMN reminder INTEGER NOT NULL DEFAULT 0 CHECK (reminder IN (0, 1));
