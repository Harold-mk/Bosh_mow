-- Paramètres, Sessions et rappels: a study session in full screen (R16), on by default,
-- and a sound at the end of its clocks, off by default.
ALTER TABLE settings
    ADD COLUMN fullscreen INTEGER NOT NULL DEFAULT 1 CHECK (fullscreen IN (0, 1));
ALTER TABLE settings
    ADD COLUMN sound INTEGER NOT NULL DEFAULT 0 CHECK (sound IN (0, 1));
