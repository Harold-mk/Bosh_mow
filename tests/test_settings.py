"""Tests of the settings chosen at first launch (R11, R25), of the hour each evening
starts (R36) and of the interface."""

import sqlite3
from dataclasses import replace

import pytest

from bosh_mow.settings import Settings, get_settings, save_settings


def test_no_settings_before_the_first_launch(db: sqlite3.Connection) -> None:
    assert get_settings(db) is None


def test_saved_settings_replace_the_previous_ones(db: sqlite3.Connection) -> None:
    save_settings(db, Settings(90, 180, "je rentre", "je lance la file du jour"))
    save_settings(db, Settings(60, 120, "j'ai dîné", "je lance la file du jour"))

    assert get_settings(db) == Settings(
        60, 120, "j'ai dîné", "je lance la file du jour"
    )


def test_the_reduced_sidebar_is_remembered(db: sqlite3.Connection) -> None:
    settings = Settings(90, 180, "je rentre", "je lance la file du jour")
    assert settings.sidebar_collapsed is False

    save_settings(db, Settings(90, 180, "je rentre", "je lance la file du jour", True))

    saved = get_settings(db)
    assert saved is not None
    assert saved.sidebar_collapsed is True


def test_r36_each_evening_starts_at_its_hour(db: sqlite3.Connection) -> None:
    settings = Settings(90, 180, "je rentre", "je lance la file du jour")
    assert (settings.weekday_start, settings.weekend_start) == (19 * 60, 10 * 60)

    save_settings(db, replace(settings, weekday_start=20 * 60 + 30))

    saved = get_settings(db)
    assert saved is not None
    assert (saved.weekday_start, saved.weekend_start) == (20 * 60 + 30, 10 * 60)


def test_an_evening_starts_within_its_day(db: sqlite3.Connection) -> None:
    settings = Settings(90, 180, "je rentre", "je lance la file du jour")

    with pytest.raises(ValueError):
        save_settings(db, replace(settings, weekend_start=24 * 60))
    with pytest.raises(ValueError):
        save_settings(db, replace(settings, weekday_minutes=0))


def test_r25_the_reminder_is_off_until_it_is_switched_on(
    db: sqlite3.Connection,
) -> None:
    settings = Settings(90, 180, "je rentre", "je lance la file du jour")
    assert settings.reminder is False

    save_settings(db, replace(settings, reminder=True))

    saved = get_settings(db)
    assert saved is not None
    assert saved.reminder is True


def test_full_screen_and_the_sound_at_the_end_of_the_clocks(
    db: sqlite3.Connection,
) -> None:
    settings = Settings(90, 180, "je rentre", "je lance la file du jour")
    assert (settings.fullscreen, settings.sound) == (True, False)

    save_settings(db, replace(settings, fullscreen=False, sound=True))

    saved = get_settings(db)
    assert saved is not None
    assert (saved.fullscreen, saved.sound) == (False, True)
