"""Tests of the evaluations handed in, as Évaluations lists them (R23): their mark once
graded (T8), what the contests added, the mark of the evaluation that a retake retakes,
and the retake that follows one (R19, R20)."""

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_exam_contests import graded, judge, met
from test_exam_marking import HANDED_IN, take

from bosh_mow.api import create_app
from bosh_mow.exams.contests import contest
from bosh_mow.exams.history import past_evaluations, retake_of, retaken
from bosh_mow.paths import DataFolder

# Which evaluation retakes which


def test_r19_a_chapter_under_80_is_followed_by_its_next_attempt() -> None:
    assert retake_of(("chapter", 3, 1), passed=False, objectives_weak=True) == (
        "chapter",
        3,
        2,
    )
    assert retake_of(("chapter", 3, 2), passed=False, objectives_weak=True) == (
        "chapter",
        3,
        3,
    )
    assert retake_of(("chapter", 3, 1), passed=True, objectives_weak=True) is None


def test_r20_the_final_is_retaken_while_an_objective_is_not_acquired() -> None:
    # Even at 80 % or more: the retake is centred on the objectives not acquired.
    assert retake_of(("final", None, 1), passed=True, objectives_weak=True) == (
        "retake",
        None,
        1,
    )
    assert retake_of(("final", None, 1), passed=False, objectives_weak=False) is None


def test_the_other_evaluations_are_not_retaken() -> None:
    for kind in ("midterm", "retake", "retest"):
        assert retake_of((kind, None, 1), passed=False, objectives_weak=True) is None


def test_a_retake_retakes_the_attempt_before_or_the_final() -> None:
    assert retaken(("chapter", 3, 2)) == ("chapter", 3, 1)
    assert retaken(("retake", None, 1)) == ("final", None, 1)
    assert retaken(("chapter", 3, 1)) is None
    for kind in ("midterm", "final", "retest"):
        assert retaken((kind, None, 1)) is None


# The evaluations handed in


def test_a_copy_handed_in_is_listed_while_claude_grades_it(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)

    (past,) = past_evaluations(db)

    assert (past.id, past.kind, past.attempt) == (1, "chapter", 1)
    assert (past.subject, past.chapter_number, past.chapter_title) == (
        "Statistiques",
        2,
        "Quartiles",
    )
    assert (past.day, past.minutes) == (HANDED_IN.astimezone().date(), 20)
    assert (past.percent, past.passed, past.retake) == (None, None, None)
    assert (past.points_added, past.previous_percent) == (0, None)


def test_r19_a_chapter_under_80_comes_with_its_mark_and_its_retake_planned(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    graded(db, tmp_path)  # 8 of 13 points

    (past,) = past_evaluations(db)

    assert (past.percent, past.passed, past.retake) == (61, False, "planned")


def test_t8_a_contest_accepted_raises_the_mark_listed(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    explain, *_ = graded(db, tmp_path)
    contest(
        db,
        explain,
        "J'ai dit que la boîte large veut dire des données étalées.",
        datetime.now(UTC),
    )
    judge(db, tmp_path, met(True))

    (past,) = past_evaluations(db)

    assert (past.percent, past.points_added) == (69, 1)  # 9 of 13 points


def test_r19_a_retake_handed_in_shows_the_first_mark_and_follows_it(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    graded(db, tmp_path)
    (chapter_id,) = db.execute("SELECT chapter_id FROM evaluation").fetchone()
    db.execute(
        "INSERT INTO evaluation"
        " (subject_id, kind, chapter_id, attempt, day, minutes, handed_in_at)"
        " VALUES (1, 'chapter', ?, 2, '2026-12-11', 20, '2026-12-11T09:20:00Z')",
        (chapter_id,),
    )
    db.commit()

    retake, first = past_evaluations(db)  # the latest first

    assert (retake.attempt, retake.previous_percent, retake.percent) == (2, 61, None)
    assert (first.attempt, first.retake) == (1, "done")


def test_an_evaluation_not_handed_in_nor_of_an_archived_subject_is_not_listed(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)
    db.execute(
        "INSERT INTO evaluation (subject_id, kind, day, minutes)"
        " VALUES (1, 'midterm', '2026-12-16', 45)"
    )
    db.commit()
    assert [past.id for past in past_evaluations(db)] == [1]

    db.execute("UPDATE subject SET status = 'archived'")
    db.commit()
    assert past_evaluations(db) == []


# The API


@pytest.fixture
def client(db: sqlite3.Connection, tmp_path: Path) -> TestClient:
    return TestClient(create_app(DataFolder(tmp_path)))


def test_the_evaluations_handed_in_are_listed(
    client: TestClient, db: sqlite3.Connection, tmp_path: Path
) -> None:
    assert client.get("/api/evaluations/past").json() == []

    graded(db, tmp_path)

    (past,) = client.get("/api/evaluations/past").json()
    assert (past["id"], past["percent"], past["retake"]) == (1, 61, "planned")
