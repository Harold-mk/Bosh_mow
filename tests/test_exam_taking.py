"""Tests of the taking of an evaluation (R21): from its day, timed, each answer saved at
once, handed in by the student or at zero, even with the app closed."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fake_ai import FakeEngine
from test_exam_composition import chapter_studied
from test_exam_planning import answers, run_task, studied_on

from bosh_mow.ai.tasks import latest_task
from bosh_mow.exams.marking import GRADE_TASK
from bosh_mow.exams.planning import evaluations_to_come, request_compositions
from bosh_mow.exams.taking import (
    ExamQuestion,
    get_exam,
    give_answer,
    hand_in,
    start_exam,
)

DAY = date(2026, 12, 5)  # the day of the evaluation of chapter 2
START = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


def composed_exam(db: sqlite3.Connection, tmp_path: Path) -> list[int]:
    """The evaluation of chapter 2 of the demo subject, composed for December 5: its 7
    questions and its solo problem. Return its notions."""
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    request_compositions(db, date(2026, 12, 3))
    run_task(db, FakeEngine(answers(notions)), tmp_path)
    return notions


def started_exam(db: sqlite3.Connection, tmp_path: Path) -> list[ExamQuestion]:
    """The evaluation of chapter 2, started on December 5 at 9:00: its questions."""
    composed_exam(db, tmp_path)
    start_exam(db, 1, DAY, START)
    return get_exam(db, 1, START).questions


def test_r21_an_evaluation_starts_once_from_its_day_and_is_timed(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    composed_exam(db, tmp_path)
    before = get_exam(db, 1, START)
    assert (before.state, before.count, before.practical, before.minutes) == (
        "ready",
        8,
        True,
        20,
    )
    assert before.questions == []  # nothing is shown before the start
    with pytest.raises(ValueError):
        start_exam(db, 1, DAY - timedelta(days=1), START)

    start_exam(db, 1, DAY, START)

    taken = get_exam(db, 1, START + timedelta(minutes=5))
    assert (taken.state, taken.seconds_left) == ("started", 15 * 60)
    assert [q.number for q in taken.questions] == list(range(1, 9))
    assert [q.practical for q in taken.questions][-1]
    assert taken.questions[0].points == 3  # an open answer: a point per criterion
    with pytest.raises(ValueError):
        start_exam(db, 1, DAY, START)


def test_r21_its_intro_says_what_it_is_on_and_what_it_is_worth(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    composed_exam(db, tmp_path)

    exam = get_exam(db, 1, START)

    assert (exam.subject, exam.chapter_number, exam.chapter_title) == (
        "Statistiques",
        2,
        "Quartiles",
    )
    # 3 for the open answer, 1 for each of the 6 others, 4 for its solo problem.
    assert (exam.points, exam.practical_points) == (13, 4)
    assert not exam.early  # a chapter's evaluation is only on its chapter


def test_a_final_composed_before_the_end_of_the_study_says_so(
    db: sqlite3.Connection,
) -> None:
    """Only the notions studied are asked, even by an early final: its intro says so."""
    _, notions = chapter_studied(db)
    (first,) = db.execute(
        "SELECT id FROM notion WHERE id NOT IN (?, ?)", notions
    ).fetchone()
    studied_on(db, [first, *notions], "2026-12-01", "2026-12-01", "2026-12-03")
    db.execute(
        "INSERT INTO evaluation (subject_id, kind, day, minutes, created_at) VALUES"
        " (1, 'final', '2027-01-08', 120, '2026-12-02T12:00:00Z'),"
        " (1, 'final', '2027-01-08', 120, '2026-12-04T12:00:00Z')"
    )
    db.commit()

    early, complete = get_exam(db, 1, START), get_exam(db, 2, START)

    assert early.early  # a notion was studied after its composition
    assert not complete.early
    assert (complete.subject, complete.chapter_number) == ("Statistiques", None)
    assert (complete.points, complete.practical_points) == (0, 0)  # not composed


def test_an_evaluation_being_composed_cannot_start(db: sqlite3.Connection) -> None:
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    request_compositions(db, date(2026, 12, 3))

    assert get_exam(db, 1, START).state == "composing"
    with pytest.raises(ValueError):
        start_exam(db, 1, DAY, START)


def test_the_options_of_an_mcq_keep_the_order_drawn_for_it(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    questions = started_exam(db, tmp_path)
    again = get_exam(db, 1, START).questions

    mcqs = [q for q in questions if q.format == "mcq"]
    assert [q.options for q in mcqs] == [q.options for q in again if q.format == "mcq"]
    assert sorted(option.number for option in mcqs[0].options) == [1, 2, 3]
    orders = {tuple(option.number for option in q.options) for q in mcqs}
    assert orders != {(1, 2, 3)}  # the right option is not always first


def test_r21_each_answer_is_saved_at_once_and_can_change(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    questions = started_exam(db, tmp_path)
    mcq = next(q for q in questions if q.format == "mcq")
    value = next(q for q in questions if q.format == "value")

    give_answer(db, mcq.id, 2, None, "sure", START)
    give_answer(db, mcq.id, 1, None, None, START)  # the confidence never blocks
    give_answer(db, value.id, None, " 8 ", "hesitant", START)
    give_answer(db, value.id, None, "  ", "hesitant", START)  # left unanswered

    saved = {a.question_id: a for a in get_exam(db, 1, START).answers}
    assert (saved[mcq.id].chosen_option, saved[mcq.id].confidence) == (1, None)
    assert (saved[value.id].text, saved[value.id].confidence) == (None, "hesitant")
    with pytest.raises(ValueError):
        give_answer(db, mcq.id, None, "the first one", "sure", START)
    with pytest.raises(ValueError):
        give_answer(db, mcq.id, 4, None, "sure", START)
    with pytest.raises(ValueError):
        give_answer(db, value.id, 1, None, "sure", START)


def test_r21_the_copy_is_handed_in_at_zero_even_with_the_app_closed(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    questions = started_exam(db, tmp_path)
    give_answer(db, questions[1].id, 1, None, "sure", START)

    later = get_exam(db, 1, START + timedelta(hours=3))

    assert later.state == "handed_in"
    (handed_in,) = db.execute("SELECT handed_in_at FROM evaluation").fetchone()
    assert handed_in == "2026-12-05T09:20:00Z"  # at zero
    task = latest_task(db, GRADE_TASK, 1)
    assert task is not None and task.status == "pending"
    with pytest.raises(ValueError):
        give_answer(db, questions[1].id, 2, None, "sure", START + timedelta(hours=3))


def test_a_copy_handed_in_is_graded_once(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    started_exam(db, tmp_path)

    hand_in(db, 1, START + timedelta(minutes=12))
    hand_in(db, 1, START + timedelta(minutes=13))  # a second click

    assert get_exam(db, 1, START).state == "handed_in"
    (tasks,) = db.execute(
        "SELECT COUNT(*) FROM ai_task WHERE kind = ?", (GRADE_TASK,)
    ).fetchone()
    assert tasks == 1


def test_an_evaluation_taken_is_shown_as_started_then_leaves_those_to_come(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    started_exam(db, tmp_path)
    first = evaluations_to_come(db, DAY)[0]
    assert (first.id, first.started) == (1, True)

    hand_in(db, 1, START + timedelta(minutes=12))

    assert [e.id for e in evaluations_to_come(db, DAY)] == [None, None]  # mid, final
