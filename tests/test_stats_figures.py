"""Tests of the figures read from the history (R28, R29): the Statistiques page, the
study days, the key figures of a subject (S9), the report of a session and their API."""

import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fsrs import Card, State
from test_sessions import make_subject

from bosh_mow.api import create_app
from bosh_mow.content.repository import get_questions, report_question
from bosh_mow.paths import DataFolder
from bosh_mow.stats.activity import Due
from bosh_mow.stats.figures import (
    MasteryView,
    NotionStudied,
    RateView,
    StudyDay,
    session_report,
    statistics,
    study_days,
    subject_figures,
)
from bosh_mow.study.repository import Confidence, minutes_studied, save_card

TODAY = date(2026, 12, 17)


def local(days: int, hour: int, minute: int = 0) -> str:
    """A local moment, `days` from today, as the database keeps it: in UTC."""
    day = TODAY + timedelta(days=days)
    moment = datetime.combine(day, time(hour)) + timedelta(minutes=minute)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def session(
    db: sqlite3.Connection,
    days: int,
    start: int,
    end: int | None,
    notion_id: int | None = None,
    planned: int | None = 3,
) -> int:
    """A session of a day from 18:00 + `start` minutes to `end`, None: cut by closing
    the app; with a notion, a notion session."""
    with db:
        return db.execute(
            "INSERT INTO study_session"
            " (kind, notion_id, planned, day, started_at, ended_at, completed)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "notion" if notion_id else "queue",
                notion_id,
                None if notion_id else planned,
                (TODAY + timedelta(days=days)).isoformat(),
                local(days, 18, start),
                None if end is None else local(days, 18, end),
                end is not None,
            ),
        ).lastrowid


def answered(
    db: sqlite3.Connection,
    question_id: int,
    days: int,
    minute: int,
    correct: bool = True,
    confidence: Confidence | None = "sure",
    session_id: int | None = None,
) -> None:
    with db:
        db.execute(
            "INSERT INTO answer (question_id, session_id, answered_at, correct,"
            " confidence, seconds) VALUES (?, ?, ?, ?, ?, 20)",
            (question_id, session_id, local(days, 18, minute), correct, confidence),
        )


def reviews(db: sqlite3.Connection, notion_id: int) -> list[int]:
    """The review questions of a notion, those that come back (R29)."""
    return [q.id for q in get_questions(db, notion_id) if q.dated]


def test_r28_the_statistics_of_four_weeks(db: sqlite3.Connection) -> None:
    notion_id, (q1, q2, q3) = make_subject(db)
    queue = session(db, -3, 0, 15)
    answered(db, q1, -3, 5, session_id=queue)
    answered(db, q2, -3, 6, correct=False, session_id=queue)
    answered(db, q3, -3, 7, confidence="guess", session_id=queue)
    session(db, -3, 20, 50, notion_id)
    old = session(db, -40, 0, 10, planned=1)
    answered(db, q1, -40, 5, session_id=old)

    stats = statistics(db, "four_weeks", TODAY)

    assert (stats.first_day, stats.days, stats.minutes) == (
        TODAY - timedelta(27),
        28,
        45,
    )
    assert (stats.successful_days, stats.answers) == (1, RateView(2, 3, 66))
    (line,) = stats.subjects
    assert (line.name, line.minutes, line.answers) == (
        "Statistiques",
        45,
        RateView(2, 3, 66),
    )
    assert [(c.confidence, c.right, c.given) for c in stats.calibration] == [
        ("sure", 1, 2),
        ("guess", 1, 1),
    ]
    since_the_start = statistics(db, "all", TODAY)
    assert (since_the_start.first_day, since_the_start.days) == (
        TODAY - timedelta(40),
        41,
    )
    assert (since_the_start.minutes, since_the_start.successful_days) == (55, 2)
    assert since_the_start.answers == RateView(3, 4, 75)


def test_short_sessions_add_up_before_the_minutes_are_rounded_down(
    db: sqlite3.Connection,
) -> None:
    for days in (-2, -1):  # 40 seconds each: nothing on either day, 1 minute in all
        with db:
            db.execute(
                "INSERT INTO study_session (kind, planned, day, started_at, ended_at)"
                " VALUES ('queue', 1, ?, ?, ?)",
                (
                    (TODAY + timedelta(days)).isoformat(),
                    local(days, 18),
                    local(days, 18)[:-3] + "40Z",
                ),
            )

    assert statistics(db, "four_weeks", TODAY).minutes == 1


def test_r9_the_time_of_the_queue_is_shared_between_the_subjects(
    db: sqlite3.Connection,
) -> None:
    _, (statistics_question, *_) = make_subject(db)
    _, (python_question, *_) = make_subject(db, "Python", date(2027, 2, 1))
    queue = session(db, 0, 0, 10)
    answered(db, statistics_question, 0, 2, session_id=queue)
    answered(db, python_question, 0, 3, session_id=queue)

    lines = statistics(db, "four_weeks", TODAY).subjects

    assert [(line.name, line.minutes) for line in lines] == [
        ("Statistiques", 5),
        ("Python", 5),
    ]


def test_r29_a_chapter_not_cut_yet_counts_as_nothing_mastered(
    db: sqlite3.Connection,
) -> None:
    notion_id, _ = make_subject(db)  # 2 chapters of 6 pages: only the first is cut
    for question_id in reviews(db, notion_id):
        answered(db, question_id, -10, 0)
    assert statistics(db, "all", TODAY).subjects[0].mastery == MasteryView(
        0, 0, 1, 1, 2, False
    )

    for question_id in reviews(db, notion_id):
        answered(db, question_id, -2, 0)

    mastery = statistics(db, "all", TODAY).subjects[0].mastery
    assert mastery == MasteryView(50, 1, 1, 1, 2, False)


def test_r29_a_reported_question_is_not_needed_to_master_its_notion(
    db: sqlite3.Connection,
) -> None:
    notion_id, _ = make_subject(db)
    first, *others = reviews(db, notion_id)
    report_question(db, first)
    for question_id in others:
        answered(db, question_id, -10, 0)
        answered(db, question_id, -2, 0)

    assert statistics(db, "all", TODAY).subjects[0].mastery.mastered == 1


def test_a_session_cut_by_closing_the_app_counts_until_its_last_answer(
    db: sqlite3.Connection,
) -> None:
    _, (q1, *_) = make_subject(db)
    yesterday = session(db, -1, 0, 15, planned=1)
    answered(db, q1, -1, 5, session_id=yesterday)
    cut = session(db, 0, 0, None)
    answered(db, q1, 0, 12, session_id=cut)

    assert study_days(db) == [
        StudyDay(TODAY - timedelta(1), 15, 0, 0, True),
        StudyDay(TODAY, 12, 0, 0, False),
    ]
    assert minutes_studied(db, TODAY) == 12


def test_s9_the_key_figures_of_a_subject(db: sqlite3.Connection) -> None:
    notion_id, (q1, q2, _) = make_subject(db)
    answered(db, q1, -10, 0)
    answered(db, q1, -2, 0, correct=False)  # 8 days later: forgotten
    answered(db, q2, -10, 0, confidence="hesitant")
    answered(db, q2, -1, 0)  # 9 days later: remembered
    session(db, -2, 0, 20, notion_id)

    figures = subject_figures(db, 1)

    assert (figures.retention, figures.minutes) == (RateView(1, 2, 50), 20)
    assert figures.mastery == MasteryView(0, 0, 1, 1, 2, False)
    assert [(c.confidence, c.right, c.given) for c in figures.calibration] == [
        ("sure", 2, 3),
        ("hesitant", 1, 1),
    ]


def test_the_distractions_of_the_period(db: sqlite3.Connection) -> None:
    notion_id, _ = make_subject(db)
    studied = session(db, 0, 0, 60, notion_id)
    with db:
        for hour, minute in [(20, 10), (20, 40), (21, 5)]:
            db.execute(
                "INSERT INTO mind_wandering (session_id, at) VALUES (?, ?)",
                (studied, local(0, hour, minute)),
            )
        db.execute(
            "INSERT INTO thought (session_id, text, noted_at) VALUES (?, ?, ?)",
            (studied, "Appeler la banque", local(0, 18, 30)),
        )

    stats = statistics(db, "four_weeks", TODAY)

    assert (stats.wanderings, stats.thoughts, stats.fragile_hour) == (3, 1, 20)


def test_the_report_of_a_sitting(db: sqlite3.Connection) -> None:
    notion_id, (q1, q2, q3) = make_subject(db)
    queue = session(db, 0, 0, 15)
    answered(db, q1, 0, 2, session_id=queue)
    answered(db, q2, 0, 3, correct=False, session_id=queue)  # a mistake while sure
    answered(db, q3, 0, 4, confidence="guess", session_id=queue)
    studied = session(db, 0, 20, 50, notion_id)
    (pretest, *_) = [q.id for q in get_questions(db, notion_id) if q.role == "pretest"]
    answered(db, pretest, 0, 22, correct=False, session_id=studied)
    answered(db, q1, 0, 40, session_id=studied)
    answered(db, q2, 0, 41, session_id=studied)
    tomorrow = datetime.fromisoformat(local(1, 18))
    for question_id in (q1, q2):  # q3 has no card: it does not come back
        card = Card(
            card_id=question_id, state=State.Review, stability=1.0, due=tomorrow
        )
        save_card(db, card)

    report = session_report(db, [queue, studied], TODAY)

    assert (report.minutes, report.queue_answers, report.notion_answers) == (45, 3, 3)
    assert report.answers == RateView(4, 6, 66)
    assert report.notions == [
        NotionStudied(notion_id, "Statistiques", 1, 1, "Variance", RateView(2, 2, 100))
    ]
    assert report.next_reviews == [Due(TODAY + timedelta(1), None, 2, 1)]
    assert (report.today_minutes, report.minimum_done, report.successful_days) == (
        45,
        True,
        1,
    )


@pytest.fixture
def client(db: sqlite3.Connection, tmp_path: Path) -> TestClient:
    return TestClient(create_app(DataFolder(tmp_path)))


def test_the_api_of_the_statistics(client: TestClient, db: sqlite3.Connection) -> None:
    notion_id, (q1, *_) = make_subject(db)
    queue = session(db, 0, 0, 15)
    answered(db, q1, 0, 5, session_id=queue)

    page = client.get("/api/stats", params={"period": "all"}).json()
    assert (page["period"], page["subjects"][0]["name"]) == ("all", "Statistiques")
    assert client.get("/api/stats", params={"period": "year"}).status_code == 422
    assert client.get("/api/stats/days").status_code == 200
    assert client.get("/api/subjects/1/figures").json()["mastery"]["chapters"] == 2
    assert client.get("/api/subjects/9/figures").status_code == 404
    report = client.get("/api/sessions/report", params={"ids": [queue]}).json()
    assert report["queue_answers"] == 1
    assert client.get("/api/sessions/report").status_code == 422
