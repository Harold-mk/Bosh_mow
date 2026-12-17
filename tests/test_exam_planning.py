"""Tests of the planning of the evaluations: which come and when (R19, R20), what
Claude composes them on, in the background two days before (T7), and how they are
announced, never late (R27)."""

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fake_ai import FakeEngine
from fastapi.testclient import TestClient
from test_exam_composition import chapter_studied, practical, seven
from test_sessions import make_subject

from bosh_mow.ai.gateway import EngineUnavailable, Gateway
from bosh_mow.ai.tasks import RETRY_DELAY, run_next_task
from bosh_mow.api import create_app
from bosh_mow.content.repository import mark_studied
from bosh_mow.exams.formats import Kind, Role
from bosh_mow.exams.planning import (
    COMPOSE_TASK,
    ChapterStudy,
    Outcome,
    Part,
    Plan,
    SubjectStudy,
    change_exam_date,
    composition,
    composition_handler,
    evaluations_to_come,
    plans,
    request_compositions,
)
from bosh_mow.exams.repository import create_evaluation, get_evaluation_questions
from bosh_mow.paths import DataFolder
from bosh_mow.subjects.repository import create_draft_subject

EXAM = date(2027, 1, 15)  # the final exam: January 8
CREATED = date(2026, 11, 24)  # the mid-term: December 16
NOW = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)


def chapter(
    chapter_id: int, *studied: date | None, role: Role = "core"
) -> ChapterStudy:
    """A chapter whose notions, numbered 10 × its id + 1, 2…, were studied on these
    days (None: not yet)."""
    notions = {chapter_id * 10 + k: day for k, day in enumerate(studied, start=1)}
    return ChapterStudy(chapter_id, role, notions)


def subject(*chapters: ChapterStudy) -> SubjectStudy:
    return SubjectStudy(1, CREATED, EXAM, list(chapters))


# Which evaluations come, and when (R19, R20)


def test_r19_a_chapter_is_evaluated_two_days_after_its_last_notion() -> None:
    studied = subject(chapter(1, date(2026, 12, 1), date(2026, 12, 3)))

    assert plans(studied, set(), date(2026, 12, 3)) == [
        Plan("chapter", date(2026, 12, 5), 1),
        Plan("midterm", date(2026, 12, 16)),
        Plan("final", date(2027, 1, 8)),
    ]


def test_r19_no_chapter_evaluation_while_a_notion_is_left_to_study() -> None:
    left = subject(chapter(1, date(2026, 12, 1), None), chapter(2))

    assert [plan.kind for plan in plans(left, set(), date(2026, 12, 3))] == [
        "midterm",
        "final",
    ]


def test_an_evaluation_composed_is_not_planned_again() -> None:
    studied = subject(chapter(1, date(2026, 12, 1)))
    composed = {("chapter", 1, 1), ("midterm", None, 1)}

    assert plans(studied, composed, date(2026, 12, 3)) == [
        Plan("final", date(2027, 1, 8))
    ]


def test_the_midterm_is_dropped_once_the_final_is_composed() -> None:
    late = subject(chapter(1, None))  # nothing to ask at the mid-term

    assert [plan.kind for plan in plans(late, set(), date(2027, 1, 5))] == [
        "midterm",
        "final",
    ]
    assert plans(late, set(), date(2027, 1, 6)) == [Plan("final", date(2027, 1, 8))]


def test_no_midterm_nor_final_once_the_exam_is_past() -> None:
    assert plans(subject(chapter(1, None)), set(), date(2027, 1, 16)) == []


# What Claude composes them on: the notions studied (T7)


def test_t7_a_chapter_evaluation_is_on_its_notions_with_a_solo_problem() -> None:
    studied = chapter(1, date(2026, 12, 1), date(2026, 12, 3))

    assert composition(Plan("chapter", date(2026, 12, 5), 1), [studied]) == [
        Part(1, [11, 12], 7),
        Part(1, [11, 12], 1, practical=True),
    ]


def test_t7_the_final_shares_its_questions_among_the_chapters_studied() -> None:
    day = date(2026, 12, 1)
    chapters = [
        chapter(1, day, day),
        chapter(2, day, None, role="secondary"),  # its studied notion only
        chapter(3, None),  # nothing to ask
    ]

    assert composition(Plan("final", date(2027, 1, 8)), chapters) == [
        Part(1, [11, 12], 13),  # a core chapter counts double
        Part(2, [21], 7),
        Part(1, [11, 12], 1, practical=True),
    ]


def test_t7_the_practical_test_is_on_the_core_chapter_most_studied() -> None:
    day = date(2026, 12, 1)
    chapters = [
        chapter(1, day, day, day, role="secondary"),
        chapter(2, day),
        chapter(3, day, day),
        chapter(4, day, day),  # on a tie, the later chapter
    ]

    *_, last = composition(Plan("midterm", date(2026, 12, 16)), chapters)

    assert last == Part(4, [41, 42], 1, practical=True)


def test_t7_nothing_is_composed_before_a_notion_is_studied() -> None:
    assert composition(Plan("final", date(2027, 1, 8)), [chapter(1, None)]) == []


# What follows an evaluation graded (R19, R20, R24)


def outcome(
    kind: Kind,
    chapter_id: int | None = None,
    passed: bool = False,
    missed: tuple[int, ...] = (),
    weak: tuple[int, ...] = (),
) -> Outcome:
    """An evaluation handed in on December 5 and graded on December 6."""
    handed_in, graded = date(2026, 12, 5), date(2026, 12, 6)
    return Outcome(
        kind, chapter_id, 1, handed_in, graded, passed, frozenset(missed), weak
    )


def test_r19_a_chapter_under_80_is_evaluated_again_on_its_notions_missed() -> None:
    day = date(2026, 12, 1)
    chapters = [chapter(1, day, day)]
    failed = SubjectStudy(
        1, CREATED, EXAM, chapters, [outcome("chapter", 1, missed=(12,))]
    )

    (retake,) = [
        plan
        for plan in plans(failed, {("chapter", 1, 1)}, date(2026, 12, 6))
        if plan.kind == "chapter"
    ]

    assert retake == Plan("chapter", date(2026, 12, 9), 1, 2, notions=frozenset({12}))
    assert composition(retake, chapters) == [
        Part(1, [12], 7),
        Part(1, [12], 1, practical=True),
    ]


def test_r19_a_chapter_validated_is_not_evaluated_again() -> None:
    day = date(2026, 12, 1)
    passed = SubjectStudy(
        1, CREATED, EXAM, [chapter(1, day)], [outcome("chapter", 1, passed=True)]
    )

    assert [p.kind for p in plans(passed, {("chapter", 1, 1)}, date(2026, 12, 6))] == [
        "midterm",
        "final",
    ]


def test_r20_r24_after_the_final_its_retake_then_the_retests() -> None:
    weak = SubjectStudy(1, CREATED, EXAM, [], [outcome("final", weak=(101,))])
    strong = SubjectStudy(1, CREATED, EXAM, [], [outcome("final", passed=True)])
    composed = {("final", None, 1)}
    today = date(2027, 1, 9)

    assert plans(weak, composed, today) == [
        Plan("retake", date(2026, 12, 9), objectives=(101,)),
        Plan("retest", date(2027, 1, 4), attempt=1),
        Plan("retest", date(2027, 3, 5), attempt=2),
    ]
    assert [plan.kind for plan in plans(strong, composed, today)] == [
        "retest",
        "retest",
    ]


def test_r20_the_retake_keeps_to_the_chapters_of_its_objectives() -> None:
    day = date(2026, 12, 1)
    chapters = [
        ChapterStudy(1, "core", {11: day}, frozenset({101})),
        ChapterStudy(2, "core", {21: day, 22: day}, frozenset({102})),
        ChapterStudy(3, "secondary", {31: day}),  # serves every objective
    ]

    parts = composition(Plan("retake", day, objectives=(101,)), chapters)

    assert parts == [
        Part(1, [11], 13, objectives=[101]),
        Part(3, [31], 7, objectives=[101]),
        Part(1, [11], 1, practical=True, objectives=[101]),
    ]


def test_r24_the_second_retest_starts_with_the_chapters_the_first_did_not_ask() -> None:
    day = date(2026, 12, 1)
    chapters = [chapter(number, day) for number in range(1, 11)]

    first = composition(Plan("retest", day), chapters)
    second = composition(
        Plan("retest", day, attempt=2), chapters, {p.chapter_id for p in first}
    )

    assert [part.chapter_id for part in first] == [1, 2, 3, 4, 5, 6]
    assert [part.chapter_id for part in second] == [7, 8, 9, 10, 1, 2]


# The composition in the background, two days before (T7)


def studied_on(db: sqlite3.Connection, notions: list[int], *days: str) -> None:
    """Note the subject as created on November 24 and its notions as studied at noon
    on these days."""
    db.execute("UPDATE subject SET created_at = '2026-11-24T12:00:00Z'")
    for notion_id, day in zip(notions, days, strict=True):
        db.execute(
            "UPDATE notion SET studied_at = ? WHERE id = ?",
            (f"{day}T12:00:00Z", notion_id),
        )
    db.commit()


def evaluations(db: sqlite3.Connection) -> list[tuple[str, str, int]]:
    """The evaluations composed or being composed: (kind, day, minutes)."""
    return db.execute(
        "SELECT kind, day, minutes FROM evaluation ORDER BY id"
    ).fetchall()


def task_input(db: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = db.execute(
        "SELECT input FROM ai_task WHERE kind = ? ORDER BY id", (COMPOSE_TASK,)
    )
    return [json.loads(data) for (data,) in rows]


def answers(notions: list[int]) -> list[dict[str, Any] | Exception]:
    """Claude's answers for the evaluation of the chapter of these two notions: its 7
    questions, then its solo problem."""
    steps = [
        {"text": "Q1 = 11 and Q3 = 15", "points": 2, "given": False},
        {"text": "IQR = 15 − 11 = 4", "points": 2, "given": False},
    ]
    problem = practical(
        notion=notions[1], case=None, data=None, steps=steps, expected_answer="4"
    )
    return [{"questions": seven((notions[0], notions[1]), (1,))}, problem]


def run_task(db: sqlite3.Connection, engine: FakeEngine, tmp_path: Path) -> None:
    handler = composition_handler(Gateway(engine, tmp_path / "log"))
    run_next_task(db, {COMPOSE_TASK: handler}, NOW)


def test_t7_a_chapter_evaluation_is_composed_once_its_notions_are_studied(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    chapter_id, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")

    request_compositions(db, date(2026, 12, 3))

    assert evaluations(db) == [("chapter", "2026-12-05", 20)]  # not the others yet
    assert task_input(db) == [
        {
            "evaluation_id": 1,
            "parts": [
                {
                    "chapter_id": chapter_id,
                    "notions": notions,
                    "count": 7,
                    "practical": False,
                    "objectives": [],
                },
                {
                    "chapter_id": chapter_id,
                    "notions": notions,
                    "count": 1,
                    "practical": True,
                    "objectives": [],
                },
            ],
        }
    ]
    engine = FakeEngine(answers(notions))
    run_task(db, engine, tmp_path)
    asked = get_evaluation_questions(db, 1)
    assert (len(asked), asked[-1].practical, asked[-1].points) == (8, True, 4)


def test_t7_the_midterm_is_composed_two_days_before_on_what_is_studied(
    db: sqlite3.Connection,
) -> None:
    chapter_id, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    request_compositions(db, date(2026, 12, 3))

    request_compositions(db, date(2026, 12, 13))
    assert [kind for kind, *_ in evaluations(db)] == ["chapter"]

    request_compositions(db, date(2026, 12, 14))
    assert evaluations(db)[1] == ("midterm", "2026-12-16", 45)
    midterm = {"chapter_id": chapter_id, "notions": notions, "objectives": []}
    assert task_input(db)[1]["parts"] == [
        {**midterm, "count": 12, "practical": False},
        {**midterm, "count": 1, "practical": True},
    ]


def test_a_composition_is_asked_once(db: sqlite3.Connection) -> None:
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")

    request_compositions(db, date(2026, 12, 3))
    request_compositions(db, date(2026, 12, 4))

    assert len(evaluations(db)) == len(task_input(db)) == 1


def test_t7_a_final_is_not_composed_while_nothing_is_studied(
    db: sqlite3.Connection,
) -> None:
    make_subject(db)  # its notion is not studied

    request_compositions(db, date(2027, 1, 7))

    assert evaluations(db) == []


def test_t7_a_composition_cut_short_resumes_where_it_stopped(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    request_compositions(db, date(2026, 12, 3))
    questions, problem = answers(notions)

    run_task(
        db, FakeEngine([questions, EngineUnavailable("Limite du forfait")]), tmp_path
    )
    assert len(get_evaluation_questions(db, 1)) == 7  # kept

    engine = FakeEngine([problem])
    handler = composition_handler(Gateway(engine, tmp_path / "log"))
    run_next_task(db, {COMPOSE_TASK: handler}, NOW + RETRY_DELAY)
    assert len(engine.prompts) == 1  # its problem alone
    assert len(get_evaluation_questions(db, 1)) == 8


def test_t7_a_composition_that_failed_is_asked_again_the_next_day(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    request_compositions(db, date(2026, 12, 3))
    run_task(db, FakeEngine([{"questions": []}, {"questions": []}]), tmp_path)
    db.execute("UPDATE ai_task SET updated_at = '2026-12-03T17:00:00Z'")
    db.commit()

    request_compositions(db, date(2026, 12, 3))
    assert [data["evaluation_id"] for data in task_input(db)] == [1]

    request_compositions(db, date(2026, 12, 4))
    first, again = task_input(db)
    assert again == first
    assert len(evaluations(db)) == 1


# How they are announced (R27)


def test_the_evaluations_to_come_with_their_day_and_their_format(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    request_compositions(db, date(2026, 12, 3))
    run_task(db, FakeEngine(answers(notions)), tmp_path)

    first, midterm, final = evaluations_to_come(db, date(2026, 12, 3))

    assert (first.id, first.kind, first.day, first.ready) == (
        1,
        "chapter",
        date(2026, 12, 5),
        True,
    )
    assert (first.subject, first.chapter_number, first.chapter_title) == (
        "Statistiques",
        2,
        "Quartiles",
    )
    assert (first.minutes, first.questions, first.practical) == (20, 7, True)
    assert (midterm.id, midterm.kind, midterm.day, midterm.ready) == (
        None,
        "midterm",
        date(2026, 12, 16),
        False,
    )
    assert (final.kind, final.minutes, final.questions) == ("final", 120, 20)
    assert final.chapter_number is None


def test_r27_an_evaluation_not_ready_on_its_day_is_announced_for_the_next(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    request_compositions(db, date(2026, 12, 3))

    waiting = evaluations_to_come(db, date(2026, 12, 5))[0]
    assert (waiting.day, waiting.ready) == (date(2026, 12, 6), False)

    run_task(db, FakeEngine(answers(notions)), tmp_path)
    ready = evaluations_to_come(db, date(2026, 12, 9))[0]
    assert (ready.day, ready.ready) == (date(2026, 12, 9), True)  # never in the past


def test_an_archived_subject_has_no_evaluation(db: sqlite3.Connection) -> None:
    _, notions = chapter_studied(db)
    studied_on(db, notions, "2026-12-01", "2026-12-03")
    db.execute("UPDATE subject SET status = 'archived'")
    db.commit()

    request_compositions(db, date(2026, 12, 3))

    assert evaluations(db) == []
    assert evaluations_to_come(db, date(2026, 12, 3)) == []


def days_of(db: sqlite3.Connection) -> list[tuple[str, str]]:
    return db.execute("SELECT kind, day FROM evaluation ORDER BY id").fetchall()


def test_r20_the_final_and_the_midterm_follow_the_exam_date(
    db: sqlite3.Connection,
) -> None:
    make_subject(db, exam=EXAM)
    (subject_id,) = db.execute("SELECT id FROM subject").fetchone()
    db.execute("UPDATE subject SET created_at = '2026-11-24T12:00:00Z'")
    create_evaluation(db, subject_id, "final", date(2027, 1, 8), 120)
    create_evaluation(db, subject_id, "midterm", date(2026, 12, 16), 45)

    change_exam_date(db, subject_id, date(2027, 2, 12))

    (exam,) = db.execute("SELECT exam_date FROM subject").fetchone()
    assert exam == "2027-02-12"
    # Composed but not started, they move: the final a week before the exam, the
    # mid-term halfway from the creation of the subject (R20).
    assert days_of(db) == [("final", "2027-02-05"), ("midterm", "2026-12-30")]


def test_an_evaluation_started_keeps_its_day(db: sqlite3.Connection) -> None:
    make_subject(db, exam=EXAM)
    (subject_id,) = db.execute("SELECT id FROM subject").fetchone()
    started = create_evaluation(db, subject_id, "final", date(2027, 1, 8), 120)
    db.execute(
        "UPDATE evaluation SET started_at = '2027-01-08T18:00:00Z' WHERE id = ?",
        (started,),
    )

    change_exam_date(db, subject_id, date(2027, 2, 12))

    assert days_of(db) == [("final", "2027-01-08")]


def test_the_exam_date_of_a_draft_is_changed_with_its_name(
    db: sqlite3.Connection,
) -> None:
    draft = create_draft_subject(db, "Statistiques", EXAM)

    with pytest.raises(ValueError):
        change_exam_date(db, draft, date(2027, 2, 12))


# The API


@pytest.fixture
def client(db: sqlite3.Connection, tmp_path: Path) -> TestClient:
    return TestClient(create_app(DataFolder(tmp_path)))


def test_the_evaluations_are_listed_and_their_composition_asked(
    client: TestClient, db: sqlite3.Connection
) -> None:
    notion_id, _ = make_subject(db, exam=date.today() + timedelta(days=365))
    mark_studied(db, notion_id)  # chapter 1 is studied today

    listed = client.get("/api/evaluations").json()

    first = listed[0]
    assert (first["kind"], first["chapter_number"], first["ready"]) == (
        "chapter",
        1,
        False,
    )
    assert first["day"] == (date.today() + timedelta(days=2)).isoformat()
    assert [e["kind"] for e in listed[1:]] == ["midterm", "final"]
    assert len(task_input(db)) == 1  # its composition is asked


def test_the_exam_date_of_a_subject_is_changed(
    client: TestClient, db: sqlite3.Connection
) -> None:
    make_subject(db, exam=EXAM)
    (subject_id,) = db.execute("SELECT id FROM subject").fetchone()

    changed = client.put(
        f"/api/subjects/{subject_id}/exam-date", json={"exam_date": "2027-02-12"}
    )

    assert changed.status_code == 200
    assert changed.json()["exam_date"] == "2027-02-12"
