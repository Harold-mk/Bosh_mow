"""Settings chosen at first launch, study time per day (R11) and plan (R25), the hour
each evening starts (R36), its reminder, the language of the questions (T9), the full
screen and the sound of the sessions, and the choices that the interface remembers."""

import sqlite3
from dataclasses import dataclass

DAY_MINUTES = 24 * 60


@dataclass(frozen=True)
class Settings:
    weekday_minutes: int
    weekend_minutes: int
    plan_if: str  # "Si je rentre et que j'ai dîné…"
    plan_then: str  # "… alors je lance la file du jour à 19 h"
    sidebar_collapsed: bool = False
    weekday_start: int = 19 * 60  # minutes after midnight
    weekend_start: int = 10 * 60
    reminder: bool = False  # a Windows notification at the hour of the plan (R25)
    translate: bool = True  # questions shown in French, translated by Qwen (T9)
    fullscreen: bool = True  # a study session in full screen (R16)
    sound: bool = False  # a sound at the end of the clocks of a session


def get_settings(connection: sqlite3.Connection) -> Settings | None:
    """The saved settings, or None as long as the first launch is not completed."""
    row = connection.execute(
        "SELECT weekday_minutes, weekend_minutes, plan_if, plan_then,"
        " sidebar_collapsed, weekday_start, weekend_start, reminder, translate,"
        " fullscreen, sound FROM settings"
    ).fetchone()
    if row is None:
        return None
    weekday, weekend, plan_if, plan_then, collapsed, weekday_start, weekend_start = row[
        :7
    ]
    return Settings(
        weekday,
        weekend,
        plan_if,
        plan_then,
        bool(collapsed),
        weekday_start,
        weekend_start,
        *(bool(switch) for switch in row[7:]),
    )


def check_settings(settings: Settings) -> None:
    """Refuse a day without time, or an evening that does not start within its day."""
    if min(settings.weekday_minutes, settings.weekend_minutes) <= 0:
        raise ValueError("Le temps d'étude d'un jour doit être positif.")
    if not all(
        0 <= start < DAY_MINUTES
        for start in (settings.weekday_start, settings.weekend_start)
    ):
        raise ValueError("Une soirée commence entre 0 h et 23 h 59.")


def save_settings(connection: sqlite3.Connection, settings: Settings) -> None:
    """Save the settings, replacing the previous ones."""
    check_settings(settings)
    with connection:
        connection.execute(
            "INSERT OR REPLACE INTO settings (id, weekday_minutes, weekend_minutes,"
            " plan_if, plan_then, sidebar_collapsed, weekday_start, weekend_start,"
            " reminder, translate, fullscreen, sound)"
            " VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                settings.weekday_minutes,
                settings.weekend_minutes,
                settings.plan_if,
                settings.plan_then,
                settings.sidebar_collapsed,
                settings.weekday_start,
                settings.weekend_start,
                settings.reminder,
                settings.translate,
                settings.fullscreen,
                settings.sound,
            ),
        )
