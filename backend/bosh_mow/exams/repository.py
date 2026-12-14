"""The evaluations once their composition is asked (T7), and their questions: never seen
before the evaluation (R21), each with its rubric and its objectives (R22, R23)."""

import json
import random
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from bosh_mow.content.repository import Format, Level, QuestionType
from bosh_mow.exams.formats import Kind


@dataclass(frozen=True)
class NewEvaluationQuestion:
    notion_id: int
    type: QuestionType
    level: Level
    format: Format
    difficulty: int  # 1 (easy) to 3 (hard)
    statement: str  # in English (R5)
    first_page: int
    last_page: int
    points: int  # its rubric (R22)
    objectives: list[int]  # the ids of the objectives it evaluates
    content: dict[str, Any]  # as a question's (migration 016)
    practical: bool = field(default=False, kw_only=True)  # its problem or case


@dataclass(frozen=True)
class EvaluationQuestion(NewEvaluationQuestion):
    id: int


def create_evaluation(
    connection: sqlite3.Connection,
    subject_id: int,
    kind: Kind,
    day: date,
    minutes: int,
    chapter_id: int | None = None,
    attempt: int = 1,
) -> int:
    """Note an evaluation whose composition starts; return its id."""
    with connection:
        cursor = connection.execute(
            "INSERT INTO evaluation (subject_id, kind, chapter_id, attempt, day,"
            " minutes) VALUES (?, ?, ?, ?, ?, ?)",
            (subject_id, kind, chapter_id, attempt, day.isoformat(), minutes),
        )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def save_evaluation_questions(
    connection: sqlite3.Connection,
    evaluation_id: int,
    questions: Sequence[NewEvaluationQuestion],
) -> None:
    """Save questions composed for an evaluation, a part of it at a time."""
    with connection:
        connection.executemany(
            "INSERT INTO evaluation_question (evaluation_id, notion_id, practical,"
            " type, level, format, difficulty, statement, first_page, last_page,"
            " points, objectives, content)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    evaluation_id,
                    question.notion_id,
                    question.practical,
                    question.type,
                    question.level,
                    question.format,
                    question.difficulty,
                    question.statement,
                    question.first_page,
                    question.last_page,
                    question.points,
                    json.dumps(question.objectives),
                    json.dumps(question.content, ensure_ascii=False),
                )
                for question in questions
            ],
        )


def get_evaluation_questions(
    connection: sqlite3.Connection, evaluation_id: int
) -> list[EvaluationQuestion]:
    """The questions of an evaluation, in the order they are asked: by chapter and by
    notion, its practical part last."""
    rows = connection.execute(
        "SELECT q.notion_id, q.type, q.level, q.format, q.difficulty, q.statement,"
        " q.first_page, q.last_page, q.points, q.objectives, q.content, q.practical,"
        " q.id FROM evaluation_question q JOIN notion n ON n.id = q.notion_id"
        " JOIN chapter c ON c.id = n.chapter_id WHERE q.evaluation_id = ?"
        " ORDER BY q.practical, c.number, n.number, q.id",
        (evaluation_id,),
    ).fetchall()
    return [
        EvaluationQuestion(
            *row[:9],
            objectives=json.loads(row[9]),
            content=json.loads(row[10]),
            practical=bool(row[11]),
            id=row[12],
        )
        for row in rows
    ]


def seen_statements(
    connection: sqlite3.Connection, notion_ids: Sequence[int]
) -> list[str]:
    """What the student has seen, or will see, on these notions, which an evaluation
    never asks again (R19, R21): their questions and exercises, and the questions of
    the evaluations composed before."""
    marks = ", ".join("?" * len(notion_ids))
    rows = connection.execute(
        f"SELECT statement FROM question WHERE notion_id IN ({marks})"
        " UNION ALL SELECT statement FROM evaluation_question"
        f" WHERE notion_id IN ({marks})",
        (*notion_ids, *notion_ids),
    )
    return [statement for (statement,) in rows]


def asked_order(question_id: int, options: int) -> list[int]:
    """The numbers of the options of an MCQ, from 1, in the order they are shown. T7
    writes the right option first: the order is drawn from the question's id, so that
    it stays the same each time the question is shown, then corrected."""
    order = list(range(1, options + 1))
    random.Random(question_id).shuffle(order)
    return order
