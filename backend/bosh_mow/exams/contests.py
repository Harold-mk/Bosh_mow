"""Contests (R22, T8): a question answered and graded without all its points can be
contested once, within 7 days of the grading, with an argument. Claude re-examines in
a separate call, in the background, each point the answer did not get; the app adds the
points of those found met and never takes any away. Everything is then recomputed: a
chapter may become validated, and its retake, not started yet, is cancelled.
"""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from bosh_mow.ai.gateway import EngineTimeout, Gateway, InvalidAnswer
from bosh_mow.ai.schemas import T8Contest
from bosh_mow.ai.tasks import Handler, add_task
from bosh_mow.exams.composition import COMPOSE_TASK
from bosh_mow.exams.marking import full_statement, get_report, graded_questions
from bosh_mow.exams.repository import EvaluationQuestion, get_evaluation_questions
from bosh_mow.exams.scoring import contest_points, objectives_to_retake, results
from bosh_mow.grading.closed import mcq_options
from bosh_mow.grading.exercises import earned_points

CONTEST_TASK = "t8_contest"  # a contest judged by Claude, in the background
CONTEST_PROMPT = "t8_contest_v1"
RIGHT = "the answer is right"  # the one point of a closed question

type Point = tuple[str, int, str | None]  # what it is, what it is worth, its comment


def contest(
    connection: sqlite3.Connection, question_id: int, argument: str, now: datetime
) -> None:
    """Contest the grading of a question with an argument; Claude judges it in the
    background. A contest that failed can be made again."""
    row = connection.execute(
        "SELECT e.id, e.subject_id, e.graded_at FROM evaluation_question q"
        " JOIN evaluation e ON e.id = q.evaluation_id WHERE q.id = ?",
        (question_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Question {question_id} does not exist.")
    evaluation_id, subject_id, graded_at = row
    if graded_at is None:
        raise ValueError("La copie n'est pas encore corrigée.")
    if not argument.strip():
        raise ValueError("Écris ton argument.")
    (result,) = [
        question
        for question in get_report(connection, evaluation_id, now).questions
        if question.id == question_id
    ]
    if not result.can_contest:
        raise ValueError("Cette question ne peut pas être contestée.")
    with connection:
        connection.execute(
            "UPDATE evaluation_answer SET argument = ?, contested_at = ?,"
            " contest_status = 'pending', contest = NULL WHERE question_id = ?",
            (
                argument.strip(),
                now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                question_id,
            ),
        )
    add_task(connection, CONTEST_TASK, {"question_id": question_id}, subject_id)


def judge_contest(
    connection: sqlite3.Connection, gateway: Gateway, question_id: int
) -> None:
    """Ask Claude to re-examine the points that a contested answer did not get, and add
    the points of those it finds met. A contest that cannot be judged fails and says
    why; an engine unavailable raises EngineUnavailable, to be tried again later."""
    row = connection.execute(
        "SELECT q.evaluation_id, a.chosen_option, a.answer_text, a.points, a.grading,"
        " a.argument FROM evaluation_answer a"
        " JOIN evaluation_question q ON q.id = a.question_id"
        " WHERE a.question_id = ? AND a.contest_status = 'pending'",
        (question_id,),
    ).fetchone()
    if row is None:
        return  # judged already
    evaluation_id, chosen, text, earned, grading, argument = row
    (question,) = [
        asked
        for asked in get_evaluation_questions(connection, evaluation_id)
        if asked.id == question_id
    ]
    points = points_to_check(question, json.loads(grading) if grading else {})
    data = {
        "question": full_statement(question),
        "format": question.format,
        "answer": _answer(question, chosen, text),
        "expected": _expected(question, chosen),
        "points_to_check": [
            {"point": point, "worth": worth, "first_comment": comment}
            for point, worth, comment in points
        ],
        "argument": argument,
    }
    try:
        judged = gateway.ask(
            CONTEST_PROMPT,
            data,
            T8Contest,
            check=lambda answer: check_contest(answer, len(points)),
        )
    except (InvalidAnswer, EngineTimeout) as error:
        _save(connection, question_id, "failed", 0, {"detail": str(error)})
        return
    met = [point.met for point in judged.points]
    added = earned_points([worth for _, worth, _ in points], met)
    contest_points(earned, question.points, added)  # never more than its rubric
    _save(
        connection,
        question_id,
        "accepted" if added else "maintained",
        added,
        {
            "response": judged.response.strip(),
            "points": [
                {
                    "point": point,
                    "worth": worth,
                    "met": result.met,
                    "response": result.response.strip(),
                }
                for (point, worth, _), result in zip(points, judged.points, strict=True)
            ],
        },
    )
    if added:
        cancel_needless_retakes(connection, evaluation_id)


def contest_handler(gateway: Gateway) -> Handler:
    """The background task CONTEST_TASK: a contest judged by Claude (T8)."""

    def run(connection: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
        judge_contest(connection, gateway, data["question_id"])
        return {}

    return run


def check_contest(answer: T8Contest, points: int) -> list[str]:
    """What breaks the rules of T8 in a contest judged, for Claude; [] if nothing."""
    problems = []
    if len(answer.points) != points:
        problems.append(
            "Give one result per point to check, in their order:"
            f" {points} results, not {len(answer.points)}."
        )
    problems += [
        f"Point {number}: say to the student why it is met or not."
        for number, point in enumerate(answer.points, start=1)
        if not point.response.strip()
    ]
    if not answer.response.strip():
        problems.append("Answer the student's argument.")
    return problems


def points_to_check(
    question: EvaluationQuestion, grading: dict[str, Any]
) -> list[Point]:
    """The points that an answer did not get: the criteria of an open answer, a point
    each, or the steps of a practical part with their points; the answer itself for a
    closed question."""
    if question.format != "open":
        return [(RIGHT, question.points, None)]
    steps = question.content.get("steps")
    worths = [step["points"] for step in steps] if steps else None
    return [
        (result["criterion"], worths[k] if worths else 1, result["comment"])
        for k, result in enumerate(grading.get("criteria", []))
        if not result["met"]
    ]


def cancel_needless_retakes(connection: sqlite3.Connection, evaluation_id: int) -> None:
    """After a contest accepted, cancel the retake that the evaluation no longer needs,
    if it is not started: a chapter now validated (R19), a final whose objectives are
    now all acquired (R20). A retake still to come is planned no more."""
    kind, subject_id, chapter_id, attempt = connection.execute(
        "SELECT kind, subject_id, chapter_id, attempt FROM evaluation WHERE id = ?",
        (evaluation_id,),
    ).fetchone()
    marked = results(graded_questions(connection, evaluation_id))
    if kind == "chapter" and marked.total.passed:
        rows = connection.execute(
            "SELECT id FROM evaluation WHERE kind = 'chapter' AND chapter_id = ?"
            " AND attempt = ? AND started_at IS NULL",
            (chapter_id, attempt + 1),
        )
    elif kind == "final" and not objectives_to_retake(marked):
        rows = connection.execute(
            "SELECT id FROM evaluation WHERE subject_id = ? AND kind = 'retake'"
            " AND started_at IS NULL",
            (subject_id,),
        )
    else:
        return
    for (retake_id,) in rows.fetchall():
        with connection:
            connection.execute(
                "DELETE FROM ai_task WHERE kind = ?"
                " AND json_extract(input, '$.evaluation_id') = ?",
                (COMPOSE_TASK, retake_id),
            )
            connection.execute("DELETE FROM evaluation WHERE id = ?", (retake_id,))


def _answer(question: EvaluationQuestion, chosen: int | None, text: str | None) -> str:
    if question.format == "mcq" and chosen is not None:
        return mcq_options(question.content)[chosen - 1].text
    return text or ""


def _expected(question: EvaluationQuestion, chosen: int | None) -> dict[str, Any]:
    """What was expected of a question, as Claude re-examines it."""
    content = question.content
    if question.format == "mcq":
        options = mcq_options(content)
        right = next(option for option in options if option.correct)
        explanation = options[chosen - 1].explanation if chosen else None
        return {"right_option": right.text, "explanation_of_chosen": explanation}
    if question.format == "value":
        return {
            "value": content["value"],
            "tolerance": content["tolerance"],
            "explanation": content.get("explanation"),
        }
    if question.format == "short":
        return {
            "accepted_answers": content["accepted"],
            "explanation": content.get("explanation"),
        }
    expected: dict[str, Any] = {"model_answer": content["expected_answer"]}
    if "steps" in content:
        expected["solution"] = [step["text"] for step in content["steps"]]
    return expected


def _save(
    connection: sqlite3.Connection,
    question_id: int,
    status: str,
    added: int,
    judged: dict[str, Any],
) -> None:
    with connection:
        connection.execute(
            "UPDATE evaluation_answer SET contest_status = ?, points_added = ?,"
            " contest = ? WHERE question_id = ?",
            (status, added, json.dumps(judged, ensure_ascii=False), question_id),
        )
