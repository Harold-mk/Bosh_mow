"""Tests of the evenings of the Planning screen read from the database (R36): those gone
from the history, today with what is done, those to come from what is left to study
and from the evaluations announced."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_sessions import make_subject

from bosh_mow.api import create_app
from bosh_mow.exams.repository import create_evaluation
from bosh_mow.paths import DataFolder
from bosh_mow.settings import Settings, save_settings
from bosh_mow.study.week import SlotView, evenings_between

MONDAY = date(2027, 1, 4)
TODAY = date(2027, 1, 6)  # a Wednesday


def utc(day: date, hour: int, minute: int) -> str:
    """A local time of a day, as the database keeps it."""
    local = datetime(day.year, day.month, day.day, hour, minute).astimezone()
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def session(
    db: sqlite3.Connection,
    kind: str,
    day: date,
    start: tuple[int, int],
    end: tuple[int, int],
    notion_id: int | None = None,
) -> None:
    db.execute(
        "INSERT INTO study_session (kind, notion_id, planned, day, started_at,"
        " ended_at, completed) VALUES (?, ?, ?, ?, ?, ?, 1)",
        (
            kind,
            notion_id,
            3 if kind == "queue" else None,
            day.isoformat(),
            utc(day, *start),
            utc(day, *end),
        ),
    )
    db.commit()


def shape(slots: list[SlotView]) -> list[tuple[str, str, int, str]]:
    return [
        (f"{s.start // 60}:{s.start % 60:02}", s.kind, s.minutes, s.state)
        for s in slots
    ]


@pytest.fixture
def studied(db: sqlite3.Connection) -> int:
    """The demo subject, its notion Variance studied on Monday evening after the daily
    queue; its second chapter, Quartiles, not cut yet."""
    save_settings(db, Settings(90, 180, "je rentre", "je lance la file du jour"))
    notion_id, _ = make_subject(db, exam=date(2027, 1, 15))  # final: Friday 8
    db.execute("UPDATE subject SET created_at = '2026-11-24T12:00:00Z'")
    db.execute("UPDATE notion SET studied_at = ?", (utc(MONDAY, 21, 40),))
    session(db, "queue", MONDAY, (20, 40), (20, 52))
    session(db, "notion", MONDAY, (21, 10), (21, 40), notion_id)
    return notion_id


def test_r36_the_evenings_gone_show_what_was_done_or_missed(
    db: sqlite3.Connection, studied: int
) -> None:
    monday, tuesday, *_ = evenings_between(db, MONDAY, MONDAY + timedelta(6), TODAY)

    assert monday.day == MONDAY
    assert shape(monday.slots) == [
        ("20:40", "queue", 12, "done"),
        ("21:10", "notion", 30, "done"),
    ]
    variance = monday.slots[1]
    assert (variance.notion_id, variance.notion_title) == (studied, "Variance")
    assert (variance.subject, variance.chapter_number) == ("Statistiques", 1)
    # No minimum session on Tuesday: its daily queue is missed, nothing late (R27).
    assert shape(tuesday.slots) == [("19:00", "queue", 15, "missed")]


def test_r36_the_evenings_to_come_hold_what_is_left_and_the_evaluations(
    db: sqlite3.Connection, studied: int
) -> None:
    week = evenings_between(db, MONDAY, MONDAY + timedelta(6), TODAY)
    _, _, wednesday, thursday, friday, saturday, _ = week

    # Today: the notion left, in the chapter not cut yet.
    assert shape(wednesday.slots) == [
        ("19:00", "queue", 15, "planned"),
        ("19:15", "notion", 30, "planned"),
    ]
    quartiles = wednesday.slots[1]
    assert (quartiles.notion_id, quartiles.chapter_number) == (None, 2)
    assert quartiles.chapter_title == "Quartiles"
    # The evaluation of chapter 1, not composed yet, then the final exam (R19, R20).
    assert shape(thursday.slots) == [
        ("19:00", "evaluation", 20, "planned"),
        ("19:20", "pause", 5, "planned"),
        ("19:25", "queue", 15, "planned"),
    ]
    assert (thursday.slots[0].evaluation_kind, thursday.slots[0].chapter_number) == (
        "chapter",
        1,
    )
    assert [s.kind for s in friday.slots] == ["evaluation", "pause", "queue"]
    assert friday.slots[0].evaluation_kind == "final"
    assert shape(saturday.slots) == [("10:00", "queue", 15, "planned")]


def test_today_shows_what_is_done(db: sqlite3.Connection, studied: int) -> None:
    session(db, "queue", TODAY, (18, 30), (18, 41))

    (today,) = evenings_between(db, TODAY, TODAY, TODAY)

    assert [(s.kind, s.state) for s in today.slots] == [
        ("queue", "done"),
        ("notion", "planned"),
    ]


def test_an_evaluation_handed_in_shows_at_its_hour(
    db: sqlite3.Connection, studied: int
) -> None:
    (subject_id,) = db.execute("SELECT id FROM subject").fetchone()
    tuesday = MONDAY + timedelta(days=1)
    taken = create_evaluation(db, subject_id, "midterm", tuesday, 45)
    db.execute(
        "UPDATE evaluation SET started_at = ?, handed_in_at = ? WHERE id = ?",
        (utc(tuesday, 19, 0), utc(tuesday, 19, 40), taken),
    )
    db.commit()

    (evening,) = evenings_between(db, tuesday, tuesday, TODAY)

    assert shape(evening.slots) == [
        ("19:00", "evaluation", 40, "done"),
        ("19:40", "queue", 15, "missed"),
    ]
    assert (evening.slots[0].evaluation_id, evening.slots[0].evaluation_kind) == (
        taken,
        "midterm",
    )


def test_nothing_is_missed_before_the_first_day_of_study(
    db: sqlite3.Connection, studied: int
) -> None:
    week = evenings_between(db, MONDAY - timedelta(7), MONDAY - timedelta(1), TODAY)

    assert [day.slots for day in week] == [[]] * 7


# The API


@pytest.fixture
def client(db: sqlite3.Connection, tmp_path: Path) -> TestClient:
    return TestClient(create_app(DataFolder(tmp_path)))


def test_the_planning_of_this_week(client: TestClient, db: sqlite3.Connection) -> None:
    save_settings(db, Settings(90, 180, "je rentre", "je lance la file du jour"))
    make_subject(db, exam=date.today() + timedelta(days=60))

    week = client.get("/api/planning").json()

    monday = date.today() - timedelta(days=date.today().weekday())
    assert [day["day"] for day in week] == [
        (monday + timedelta(days=k)).isoformat() for k in range(7)
    ]
    (today,) = [day for day in week if day["day"] == date.today().isoformat()]
    assert today["slots"][0]["kind"] == "queue"


def test_the_planning_of_some_days(client: TestClient, db: sqlite3.Connection) -> None:
    save_settings(db, Settings(90, 180, "je rentre", "je lance la file du jour"))
    tomorrow = date.today() + timedelta(days=1)

    days = client.get(
        "/api/planning", params={"first": tomorrow.isoformat(), "last": tomorrow}
    ).json()

    assert [day["day"] for day in days] == [tomorrow.isoformat()]
    assert (
        client.get(
            "/api/planning", params={"first": tomorrow, "last": date.today()}
        ).status_code
        == 400
    )
