"""Tests of the questions at the end of a notion, in free reading (R37): 2 or 3 closed
questions of a notion already studied, optional, which count as a review."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from fsrs import Card, State
from test_sessions import make_subject, question_of

from bosh_mow.api import create_app
from bosh_mow.content.repository import mark_studied, report_question
from bosh_mow.paths import DataFolder
from bosh_mow.stats.figures import statistics
from bosh_mow.study.repository import get_card, minutes_studied, save_card
from bosh_mow.study.sessions import NotionEnd, answer, end_questions, notion_ends

NOW = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)
TODAY = date(2026, 12, 17)


def studied(db: sqlite3.Connection) -> tuple[int, int, list[int]]:
    """The notion of variance, studied, on pages 1 to 6 of its PDF: (file id, notion
    id, ids of its 4 closed review questions: 3 MCQs, then a value)."""
    notion_id, reviews = make_subject(db)
    mark_studied(db, notion_id)
    (resource_id,) = db.execute("SELECT id FROM resource").fetchone()
    return resource_id, notion_id, [*reviews, question_of(db, notion_id, "value")]


def due_in(db: sqlite3.Connection, question_id: int, days: float) -> None:
    save_card(
        db,
        Card(
            card_id=question_id,
            state=State.Review,
            stability=5.0,
            difficulty=5.0,
            due=NOW + timedelta(days=days),
        ),
    )


def test_r37_a_notion_not_studied_yet_has_no_questions_at_its_end(
    db: sqlite3.Connection,
) -> None:
    make_subject(db)
    (resource_id,) = db.execute("SELECT id FROM resource").fetchone()

    assert notion_ends(db, resource_id, TODAY) == []


def test_r37_a_notion_studied_ends_with_3_closed_questions_after_its_last_page(
    db: sqlite3.Connection,
) -> None:
    resource_id, notion_id, closed = studied(db)

    assert notion_ends(db, resource_id, TODAY) == [
        NotionEnd(notion_id, "Variance", 6, 3)
    ]
    asked = end_questions(db, notion_id, TODAY)
    assert len(asked) == 3
    assert {question.id for question in asked} <= set(closed)  # no pretest, no open one
    assert all(question.role == "review" for question in asked)


def test_the_questions_closest_to_being_forgotten_come_first(
    db: sqlite3.Connection,
) -> None:
    _, notion_id, closed = studied(db)
    for question_id, days in zip(closed, [3, -1, 1, 10], strict=True):
        due_in(db, question_id, days)

    asked = end_questions(db, notion_id, TODAY)

    assert [question.id for question in asked] == [closed[1], closed[2], closed[0]]


def test_a_question_answered_today_or_reported_is_not_asked(
    db: sqlite3.Connection,
) -> None:
    resource_id, notion_id, closed = studied(db)
    today = date.today()  # the answers are saved at the time they are given
    answer(db, None, closed[0], 1, "sure", 10, NOW)
    report_question(db, closed[1])

    asked = end_questions(db, notion_id, today)

    assert [question.id for question in asked] == closed[2:]
    assert notion_ends(db, resource_id, today) == [
        NotionEnd(notion_id, "Variance", 6, 2)
    ]
    answer(db, None, closed[2], 1, "sure", 10, NOW)
    assert notion_ends(db, resource_id, today) == []  # fewer than 2 to ask: no card


# The API


def test_the_reader_asks_the_end_of_a_notion_as_a_review_outside_any_session(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, notion_id, closed = studied(db)
    client = TestClient(create_app(DataFolder(tmp_path)))

    ends = client.get(f"/api/resources/{resource_id}/notion-ends")
    asked = client.get(f"/api/notions/{notion_id}/end-questions")
    question_id = asked.json()[0]["id"]
    corrected = client.post(
        "/api/answers",
        json={
            "question_id": question_id,
            "chosen_option": 1 if question_id != closed[3] else None,
            "answer_text": "4" if question_id == closed[3] else None,
            "confidence": "sure",
            "seconds": 12,
        },
    )

    assert ends.json() == [
        {"notion_id": notion_id, "title": "Variance", "last_page": 6, "questions": 3}
    ]
    assert len(asked.json()) == 3
    assert corrected.status_code == 200
    assert corrected.json()["correct"] is True
    (session,) = db.execute("SELECT session_id FROM answer").fetchone()
    assert session is None  # free reading: no session
    assert get_card(db, question_id) is not None  # a review: its next date is set
    assert statistics(db, "four_weeks", date.today()).answers.given == 1
    assert minutes_studied(db, date.today()) == 0  # never for the day (R26)
    assert client.get("/api/notions/99/end-questions").status_code == 404
