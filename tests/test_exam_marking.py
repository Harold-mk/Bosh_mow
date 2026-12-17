"""Tests of the grading of a copy (T8): closed questions by the code, open answers and
the practical part by Claude (a fake one here), the summary, the results (R23), and the
questions missed sent to the reviews."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fake_ai import FakeEngine
from fastapi.testclient import TestClient
from test_exam_composition import STATEMENTS
from test_exam_taking import START, composed_exam, started_exam

from bosh_mow.ai.gateway import EngineUnavailable, Gateway
from bosh_mow.ai.schemas import T8Summary
from bosh_mow.ai.tasks import RETRY_DELAY, latest_task, run_next_task
from bosh_mow.api import create_app
from bosh_mow.content.repository import get_questions
from bosh_mow.exams.marking import (
    GRADE_TASK,
    check_summary,
    get_report,
    grading_handler,
)
from bosh_mow.exams.planning import evaluations_to_come, request_compositions
from bosh_mow.exams.repository import asked_order
from bosh_mow.exams.taking import get_exam, give_answer, hand_in
from bosh_mow.paths import DataFolder
from bosh_mow.study.repository import get_card

HANDED_IN = START + timedelta(minutes=15)
OPEN = {
    "criteria": [
        {"met": True, "comment": "Tu dis ce que coupent les quartiles."},
        {"met": True, "comment": "La boîte contient bien la moitié centrale."},
        {"met": False, "comment": "Il manque le lien avec la dispersion."},
    ],
    "comment": "Bonne base ; relie la largeur de la boîte à la dispersion.",
}
PRACTICAL = {
    "criteria": [
        {"met": True, "comment": "Les quartiles sont justes."},
        {"met": False, "comment": "L'écart interquartile est faux."},
    ],
    "comment": "Revois le calcul de l'écart interquartile.",
}
SUMMARY = {
    "summary": "Tu situes bien les quartiles. Revois en priorité les boîtes à"
    " moustaches. Une erreur faite en étant sûr de toi est à reprendre."
}


def take(db: sqlite3.Connection, tmp_path: Path) -> None:
    """Take the evaluation of chapter 2 and hand it in: its questions, as asked, are
    1 open (3 points), 2 MCQ, 3 value, 4 MCQ (recall), 5 MCQ, 6 MCQ, 7 MCQ, 8 its solo
    problem (4 points); the right option of an MCQ is the first one."""
    q = started_exam(db, tmp_path)
    give_answer(db, q[0].id, None, "Q1, Q2 and Q3 cut the series.", "sure", START)
    give_answer(db, q[1].id, 1, None, "sure", START)
    give_answer(db, q[2].id, None, "8,0", "hesitant", START)
    give_answer(db, q[3].id, 2, None, "sure", START)  # wrong while sure
    give_answer(db, q[4].id, 1, None, "guess", START)
    give_answer(db, q[5].id, None, None, "sure", START)  # a confidence, no answer
    give_answer(db, q[6].id, 1, None, "sure", START)
    give_answer(db, q[7].id, None, "Q1 = 11, Q3 = 15, IQR = 3", "hesitant", START)
    hand_in(db, 1, HANDED_IN)


def grade(
    db: sqlite3.Connection, tmp_path: Path, *answers: dict[str, Any] | Exception
) -> FakeEngine:
    engine = FakeEngine([*answers])
    handler = grading_handler(Gateway(engine, tmp_path / "log"))
    run_next_task(db, {GRADE_TASK: handler}, datetime.now(UTC))
    return engine


def points(db: sqlite3.Connection) -> list[int]:
    return [
        p
        for (p,) in db.execute(
            "SELECT a.points FROM evaluation_answer a"
            " JOIN evaluation_question q ON q.id = a.question_id ORDER BY q.id"
        )
    ]


def test_t8_closed_questions_by_the_code_open_ones_by_claude_then_a_summary(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)

    engine = grade(db, tmp_path, OPEN, PRACTICAL, SUMMARY)

    assert engine.prompts[0].startswith("# T6: grade an open answer")
    assert engine.prompts[1].startswith("# T6: grade the written answer to an exercise")
    assert engine.prompts[2].startswith("# T8: sum up a graded evaluation")
    # In the order saved: the 7 questions as T7 wrote them, then the problem.
    assert points(db) == [2, 1, 1, 1, 0, 0, 1, 2]
    exam = get_exam(db, 1, HANDED_IN)
    assert exam.state == "graded"
    (summary,) = db.execute("SELECT summary FROM evaluation").fetchone()
    assert summary == SUMMARY["summary"]


def test_r23_the_results_of_a_copy(db: sqlite3.Connection, tmp_path: Path) -> None:
    take(db, tmp_path)
    grade(db, tmp_path, OPEN, PRACTICAL, SUMMARY)

    report = get_report(db, 1, HANDED_IN)

    assert (report.total.points, report.total.out_of, report.total.percent) == (
        8,
        13,
        61,
    )
    assert not report.passed
    # Under 80 %: its retake three days after the grading, done today (R19).
    assert (report.retake_day, report.retest_day) == (
        date.today() + timedelta(days=3),
        None,
    )
    (objective,) = report.objectives
    assert (objective.text, objective.status) == (
        "Être capable de mesurer la dispersion",
        "in_progress",
    )
    (chapter,) = report.chapters
    assert (chapter.number, chapter.title, chapter.score.points) == (2, "Quartiles", 8)
    levels = {result.level: result.score.points for result in report.levels}
    assert levels == {"explain": 2, "apply": 2, "recall": 0, "analyze": 4}
    calibration = {c.confidence: (c.right, c.given) for c in report.calibration}
    assert calibration == {"sure": (2, 4), "hesitant": (1, 2), "guess": (1, 1)}
    # The mistakes made while sure first (R10), then the questions in their order.
    assert [q.number for q in report.questions] == [1, 4, 2, 3, 5, 6, 7, 8]


def test_r23_each_question_comes_with_its_correction(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)
    grade(db, tmp_path, OPEN, PRACTICAL, SUMMARY)

    by_number = {q.number: q for q in get_report(db, 1, HANDED_IN).questions}

    explain = by_number[1]
    assert (explain.points, explain.out_of, explain.priority) == (2, 3, True)
    assert [c.met for c in explain.criteria] == [True, True, False]
    assert explain.criteria[2].criterion == "links the width of the box to the spread"
    assert explain.comment == OPEN["comment"]
    mcq = by_number[4]
    assert (mcq.chosen_option, mcq.confidence) == (2, "sure")
    assert sorted(o.number for o in mcq.options if o.correct) == [1]
    assert [o.number for o in mcq.options] == asked_order(mcq.id, 3)  # as shown
    value = by_number[3]
    assert (value.answer, value.expected) == ("8,0", "8")
    unanswered = by_number[6]
    assert (unanswered.chosen_option, unanswered.answer, unanswered.confidence) == (
        None,
        None,
        None,
    )
    problem = by_number[8]
    assert (problem.points, problem.out_of, problem.practical) == (2, 4, True)
    assert problem.solution == ["Q1 = 11 and Q3 = 15", "IQR = 15 − 11 = 4"]
    assert problem.first_page >= 10  # "Voir le cours" (R4)


def test_r23_the_questions_missed_enter_the_reviews_the_next_day(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)
    graded_at = datetime.now(UTC)
    grade(db, tmp_path, OPEN, PRACTICAL, SUMMARY)

    reviews = [
        question
        for notion_id in (2, 3)
        for question in get_questions(db, notion_id)
        if question.statement in STATEMENTS
    ]

    # The explanation (2 of 3 points), the MCQ missed while sure and the one left
    # unanswered; never the solo problem.
    assert [question.statement for question in reviews] == [
        STATEMENTS[0],
        STATEMENTS[4],
        STATEMENTS[5],
    ]
    assert all(question.role == "review" for question in reviews)
    for question in reviews:
        card = get_card(db, question.id)
        assert card is not None and card.due > graded_at + timedelta(hours=23)


def test_t8_a_grading_cut_short_resumes_where_it_stopped(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)

    grade(db, tmp_path, OPEN, EngineUnavailable("Limite du forfait"))
    assert get_exam(db, 1, HANDED_IN).state == "handed_in"  # « Correction en attente »

    engine = FakeEngine([PRACTICAL, SUMMARY])
    handler = grading_handler(Gateway(engine, tmp_path / "log"))
    run_next_task(db, {GRADE_TASK: handler}, datetime.now(UTC) + RETRY_DELAY)
    assert len(engine.prompts) == 2  # the problem and the summary only
    assert get_exam(db, 1, HANDED_IN).state == "graded"


def test_t8_the_mark_does_not_wait_for_a_summary_that_stays_invalid(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)
    long = {"summary": "Un. Deux. Trois. Quatre."}

    grade(db, tmp_path, OPEN, PRACTICAL, long, long)

    assert get_exam(db, 1, HANDED_IN).state == "graded"
    assert get_report(db, 1, HANDED_IN).summary is None


def test_t8_a_summary_has_three_sentences_at_most() -> None:
    def problems(text: str) -> list[str]:
        return check_summary(T8Summary(summary=text))

    assert problems("Tu maîtrises 0.5 et 2,5. Revois Q3 ! Bravo… pour le reste.") == []
    assert problems("Un. Deux. Trois. Quatre.") == ["Write 3 sentences at most, not 4."]
    assert problems("  ") == ["Write the summary."]


def test_r19_a_chapter_under_80_gets_a_retake_three_days_later(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    take(db, tmp_path)
    grade(db, tmp_path, OPEN, PRACTICAL, SUMMARY)  # 61 %
    today = date.today()

    retake = next(
        e
        for e in evaluations_to_come(db, today)
        if (e.kind, e.attempt) == ("chapter", 2)
    )
    assert (retake.chapter_number, retake.day) == (2, today + timedelta(days=3))

    request_compositions(db, today + timedelta(days=1))
    (attempt,) = db.execute(
        "SELECT attempt FROM evaluation WHERE kind = 'chapter' AND id > 1"
    ).fetchone()
    assert attempt == 2


# The API


@pytest.fixture
def client(db: sqlite3.Connection, tmp_path: Path) -> TestClient:
    return TestClient(create_app(DataFolder(tmp_path)))


def test_an_evaluation_is_taken_handed_in_and_its_result_read(
    client: TestClient, db: sqlite3.Connection, tmp_path: Path
) -> None:
    composed_exam(db, tmp_path)
    assert client.get("/api/evaluations/1").json()["state"] == "ready"

    started = client.post("/api/evaluations/1/start").json()

    assert started["state"] == "started"
    first = started["questions"][1]  # an MCQ
    assert "correct" not in first["options"][0]
    saved = client.put(
        f"/api/evaluation-questions/{first['id']}/answer",
        json={"chosen_option": 1, "confidence": "sure"},
    )
    assert saved.status_code == 204
    handed_in = client.post("/api/evaluations/1/hand-in").json()
    assert handed_in["state"] == "handed_in"
    assert client.get("/api/evaluations/1/result").status_code == 409

    grade(db, tmp_path, SUMMARY)  # nothing written: no grading by Claude
    result = client.get("/api/evaluations/1/result").json()
    assert (result["total"]["points"], result["total"]["out_of"]) == (1, 13)
    task = latest_task(db, GRADE_TASK, 1)
    assert task is not None and task.status == "done"
