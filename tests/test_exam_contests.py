"""Tests of the contests (R22, T8): once per question without all its points, within 7
days, re-examined point by point by Claude (a fake one here), points only added, and
everything recomputed: a chapter validated has its retake cancelled."""

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fake_ai import FakeEngine
from fastapi.testclient import TestClient
from test_exam_marking import OPEN, PRACTICAL, SUMMARY, grade, take
from test_exam_taking import START, started_exam

from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.schemas import T8Contest
from bosh_mow.ai.tasks import latest_task, run_next_task
from bosh_mow.api import create_app
from bosh_mow.exams.contests import (
    CONTEST_TASK,
    check_contest,
    contest,
    contest_handler,
)
from bosh_mow.exams.marking import QuestionResult, get_report
from bosh_mow.exams.planning import evaluations_to_come, request_compositions
from bosh_mow.exams.repository import get_evaluation_questions
from bosh_mow.exams.taking import give_answer, hand_in
from bosh_mow.paths import DataFolder


def met(*points: bool) -> dict[str, Any]:
    """Claude's judgment of a contest: each point met or not."""
    return {
        "points": [
            {
                "met": ok,
                "response": "Ta réponse le dit." if ok else "Il manque ce point.",
            }
            for ok in points
        ],
        "response": "J'ai relu ta réponse point par point.",
    }


def graded(db: sqlite3.Connection, tmp_path: Path) -> list[int]:
    """The evaluation of chapter 2 taken and graded at 8 of 13 points: the ids of its
    questions, as asked (see test_exam_marking.take)."""
    take(db, tmp_path)
    grade(db, tmp_path, OPEN, PRACTICAL, SUMMARY)
    return [question.id for question in get_evaluation_questions(db, 1)]


def judge(
    db: sqlite3.Connection, tmp_path: Path, *answers: dict[str, Any]
) -> FakeEngine:
    engine = FakeEngine([*answers])
    handler = contest_handler(Gateway(engine, tmp_path / "log"))
    run_next_task(db, {CONTEST_TASK: handler}, datetime.now(UTC))
    return engine


def result(db: sqlite3.Connection, question_id: int, now: datetime) -> QuestionResult:
    (found,) = [q for q in get_report(db, 1, now).questions if q.id == question_id]
    return found


def sent(engine: FakeEngine) -> dict[str, Any]:
    (prompt,) = engine.prompts
    return json.loads(prompt.rsplit("<input>", 1)[1].split("</input>")[0])


def test_t8_a_criterion_found_met_adds_its_point_and_the_mark_follows(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    explain, *_ = graded(db, tmp_path)
    now = datetime.now(UTC)

    contest(
        db, explain, "J'ai dit que la boîte large veut dire des données étalées.", now
    )
    assert result(db, explain, now).contest.status == "pending"  # type: ignore[union-attr]
    engine = judge(db, tmp_path, met(True))

    assert engine.prompts[0].startswith("# T8: re-examine a graded question")
    given = sent(engine)
    assert given["points_to_check"] == [
        {
            "point": "links the width of the box to the spread",
            "worth": 1,
            "first_comment": "Il manque le lien avec la dispersion.",
        }
    ]
    assert given["answer"] == "Q1, Q2 and Q3 cut the series."
    corrected = result(db, explain, now)
    assert (corrected.points, corrected.out_of, corrected.can_contest) == (3, 3, False)
    assert corrected.contest is not None
    assert (corrected.contest.status, corrected.contest.added) == ("accepted", 1)
    assert corrected.contest.points[0].met
    assert get_report(db, 1, now).total.points == 9  # 8 + 1


def test_t8_a_contest_maintained_adds_nothing_and_is_not_made_twice(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    ids = graded(db, tmp_path)
    wrong_mcq = ids[3]
    now = datetime.now(UTC)

    contest(db, wrong_mcq, "La deuxième option est juste aussi.", now)
    engine = judge(db, tmp_path, met(False))

    given = sent(engine)
    assert (given["format"], given["answer"]) == ("mcq", "It is a convention")
    assert given["expected"]["right_option"] == "Because one degree of freedom is lost"
    assert given["points_to_check"][0]["worth"] == 1
    corrected = result(db, wrong_mcq, now)
    assert corrected.points == 0
    assert corrected.contest is not None and corrected.contest.status == "maintained"
    with pytest.raises(ValueError):
        contest(db, wrong_mcq, "J'insiste.", now)


def test_t8_the_practical_part_is_re_examined_step_by_step(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    problem = graded(db, tmp_path)[7]
    now = datetime.now(UTC)

    contest(db, problem, "J'ai arrondi l'écart, ma méthode est la bonne.", now)
    engine = judge(db, tmp_path, met(True))

    (step,) = sent(engine)["points_to_check"]
    assert (step["point"], step["worth"]) == ("IQR = 15 − 11 = 4", 2)
    assert "solution" in sent(engine)["expected"]
    assert result(db, problem, now).points == 4


def test_r22_what_cannot_be_contested(db: sqlite3.Connection, tmp_path: Path) -> None:
    ids = graded(db, tmp_path)
    now = datetime.now(UTC)
    right_mcq, unanswered, explain = ids[1], ids[5], ids[0]

    for question_id in (right_mcq, unanswered):  # all its points; nothing to defend
        assert not result(db, question_id, now).can_contest
        with pytest.raises(ValueError):
            contest(db, question_id, "Je conteste.", now)
    with pytest.raises(ValueError):
        contest(db, explain, "   ", now)
    late = now + timedelta(days=8)
    assert not result(db, explain, late).can_contest
    with pytest.raises(ValueError):
        contest(db, explain, "Je conteste.", late)


def test_t8_a_copy_not_graded_yet_cannot_be_contested(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    questions = started_exam(db, tmp_path)
    give_answer(db, questions[1].id, 2, None, "sure", START)
    hand_in(db, 1, START + timedelta(minutes=5))

    with pytest.raises(ValueError):
        contest(db, questions[1].id, "Je conteste.", START + timedelta(minutes=6))


def test_t8_a_contest_that_failed_can_be_made_again(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    explain = graded(db, tmp_path)[0]
    now = datetime.now(UTC)
    contest(db, explain, "Je conteste.", now)

    judge(db, tmp_path, met(True, True), met(True, True))  # one point, not two

    failed = result(db, explain, now)
    assert failed.contest is not None and failed.contest.status == "failed"
    assert failed.contest.detail is not None and failed.can_contest
    contest(db, explain, "Je conteste encore.", now)
    judge(db, tmp_path, met(True))
    assert result(db, explain, now).points == 3


def test_t8_a_contest_answers_every_point() -> None:
    def problems(raw: dict[str, Any], points: int = 1) -> list[str]:
        return check_contest(T8Contest.model_validate(raw), points)

    assert problems(met(True)) == []
    assert problems(met(True), 2) == [
        "Give one result per point to check, in their order: 2 results, not 1."
    ]
    assert problems({"points": [{"met": True, "response": " "}], "response": ""}) == [
        "Point 1: say to the student why it is met or not.",
        "Answer the student's argument.",
    ]


def test_r19_a_chapter_validated_after_a_contest_has_its_retake_cancelled(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    q = started_exam(db, tmp_path)
    give_answer(db, q[0].id, None, "Q1, Q2 and Q3 cut the series.", "sure", START)
    for question in q[1:7]:
        if question.format == "mcq":
            give_answer(db, question.id, 1, None, "sure", START)
        else:
            give_answer(db, question.id, None, "8", "sure", START)
    give_answer(db, q[7].id, None, "Q1 = 11, Q3 = 15, IQR = 3", "sure", START)
    hand_in(db, 1, START + timedelta(minutes=15))
    grade(db, tmp_path, OPEN, PRACTICAL, SUMMARY)  # 10 of 13: 76 %
    today = date.today()
    request_compositions(db, today + timedelta(days=1))  # its retake, composed
    retake = "SELECT id FROM evaluation WHERE kind = 'chapter' AND attempt = 2"
    (retake_id,) = db.execute(retake).fetchone()
    db.execute("UPDATE ai_task SET status = 'done' WHERE kind = 't7'")  # ready
    db.commit()

    contest(db, q[7].id, "Mon écart est juste à l'arrondi près.", datetime.now(UTC))
    judge(db, tmp_path, met(True))  # 12 of 13: validated

    assert db.execute(retake).fetchone() is None
    assert (
        db.execute(
            "SELECT 1 FROM ai_task WHERE kind = 't7'"
            " AND json_extract(input, '$.evaluation_id') = ?",
            (retake_id,),
        ).fetchone()
        is None
    )
    assert all(e.attempt == 1 for e in evaluations_to_come(db, today))


# The API


@pytest.fixture
def client(db: sqlite3.Connection, tmp_path: Path) -> TestClient:
    return TestClient(create_app(DataFolder(tmp_path)))


def test_a_question_is_contested_and_its_contest_read_in_the_result(
    client: TestClient, db: sqlite3.Connection, tmp_path: Path
) -> None:
    explain = graded(db, tmp_path)[0]
    url = f"/api/evaluation-questions/{explain}/contest"

    assert client.post(url, json={"text": " "}).status_code == 400
    made = client.post(url, json={"text": "Ma réponse relie la boîte à la dispersion."})

    assert (made.status_code, made.json()["status"]) == (202, "pending")
    task = latest_task(db, CONTEST_TASK, 1)
    assert task is not None and task.status == "pending"
    judge(db, tmp_path, met(True))
    questions = client.get("/api/evaluations/1/result").json()["questions"]
    contested = next(q for q in questions if q["id"] == explain)
    assert (contested["points"], contested["contest"]["status"]) == (3, "accepted")
