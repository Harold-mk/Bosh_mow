-- Each evening starts at its hour, the hour of the plan "si… alors…" (R25, R36): in
-- minutes after midnight, on weekdays and at the weekend.
ALTER TABLE settings
    ADD COLUMN weekday_start INTEGER NOT NULL DEFAULT 1140
        CHECK (weekday_start BETWEEN 0 AND 1439);
ALTER TABLE settings
    ADD COLUMN weekend_start INTEGER NOT NULL DEFAULT 600
        CHECK (weekend_start BETWEEN 0 AND 1439);
