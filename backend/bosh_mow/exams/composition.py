"""The composition of an evaluation by Claude (T7): its questions on the notions of each
chapter it covers, then its practical part, checked against the contract. Only notions
already studied are asked, and never what the student has seen (R19, R21)."""

import sqlite3
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.schemas import T7Answer, T7Practical, T7Question
from bosh_mow.content.preparation import (
    check_question,
    check_repetition,
    page_texts,
    question_content,
)
from bosh_mow.exams.formats import FORMATS, PRACTICAL_POINTS, Kind
from bosh_mow.exams.repository import NewEvaluationQuestion, seen_statements

COMPOSE_TASK = "t7"  # compose an evaluation, part by part (see exams.planning)
QUESTIONS_PROMPT = "t7_questions_v1"
PRACTICAL_PROMPT = "t7_practical_v1"
APPLIED = ("apply", "analyze")  # at least half of the points (R21)
PRACTICAL_DIFFICULTY = 3


@dataclass(frozen=True)
class Scope:
    """What a part of an evaluation is composed on: notions studied of one chapter."""

    notions: dict[int, tuple[int, int]]  # its notions: their first and last pages
    objectives: dict[int, int]  # the objectives of the chapter: number for Claude, id
    seen: list[str]  # the statements already seen on these notions (R19, R21)


def compose_questions(
    connection: sqlite3.Connection,
    gateway: Gateway,
    evaluation_id: int,
    notion_ids: Sequence[int],
    count: int,
    objectives: Sequence[int] = (),
) -> list[NewEvaluationQuestion]:
    """Ask Claude for `count` questions of an evaluation on these notions of one
    chapter (T7); return them as they are saved. A chapter evaluation asks to explain
    the central notion of its chapter (S5). The retake of the final exam is centred on
    the `objectives` it targets (R20).

    Raises EngineUnavailable if Claude cannot answer now; InvalidAnswer if the answer
    breaks the rules of T7 twice in a row.
    """
    kind, scope, data = _part(connection, evaluation_id, notion_ids, objectives)
    explain = kind == "chapter"
    data |= {"count": count, "explain_question": explain}
    answer = gateway.ask(
        QUESTIONS_PROMPT,
        data,
        T7Answer,
        check=lambda answer: check_evaluation_questions(answer, scope, count, explain),
    )
    return [
        NewEvaluationQuestion(
            question.notion,
            question.type,
            question.level,
            question.format,
            question.difficulty,
            question.statement,
            question.first_page,
            question.last_page,
            question_points(question),
            _objective_ids(question.objectives, scope),
            question_content(question),
        )
        for question in answer.questions
    ]


def check_evaluation_questions(
    answer: T7Answer, scope: Scope, count: int, explain: bool
) -> list[str]:
    """What breaks the rules of T7 in the questions of a part of an evaluation, in
    sentences for Claude; [] if nothing."""
    questions = answer.questions
    problems = []
    if len(questions) != count:
        problems.append(f"Write {count} questions, not {len(questions)}.")
    seen: list[tuple[str, str]] = []  # (where, statement) of the questions read so far
    for number, question in enumerate(questions, start=1):
        where = f"Question {number}"
        problems += check_question(where, question)
        problems += _check_place(where, question.notion, question, scope)
        problems += _check_objectives(where, question.objectives, scope)
        problems += check_repetition(where, question.statement, scope.seen, seen)
        seen.append((where, question.statement))
    points = [question_points(question) for question in questions]
    applied = sum(
        worth
        for question, worth in zip(questions, points, strict=True)
        if question.level in APPLIED
    )
    if applied * 2 < sum(points):
        problems.append(
            f"The apply and analyze questions weigh {applied} of the {sum(points)}"
            " points: they need half of them at least."
        )
    problems += _check_coverage(questions, scope, count)
    if explain and not any(
        question.format == "open" and question.level == "explain"
        for question in questions
    ):
        problems.append(
            "One open question, at the explain level, asks to explain the central"
            " notion of the chapter."
        )
    return problems


def compose_practical(
    connection: sqlite3.Connection,
    gateway: Gateway,
    evaluation_id: int,
    notion_ids: Sequence[int],
    objectives: Sequence[int] = (),
) -> NewEvaluationQuestion:
    """Ask Claude for the practical part of an evaluation on these notions of one
    chapter (T7): the solo problem of a chapter evaluation, the case with its data of
    the others (R21); return it as it is saved. The retake of the final exam is
    centred on the `objectives` it targets (R20).

    Raises EngineUnavailable if Claude cannot answer now; InvalidAnswer if the answer
    breaks the rules of T7 twice in a row.
    """
    kind, scope, data = _part(connection, evaluation_id, notion_ids, objectives)
    shape = FORMATS[kind]
    if kind not in PRACTICAL_POINTS:
        raise ValueError(f"A {kind} evaluation has no practical part.")
    points = PRACTICAL_POINTS[kind]
    data |= {
        "case": shape.case,
        "minutes": shape.practical_minutes,
        "points": list(points),
    }
    answer = gateway.ask(
        PRACTICAL_PROMPT,
        data,
        T7Practical,
        check=lambda answer: check_practical(answer, scope, shape.case, points),
    )
    return NewEvaluationQuestion(
        answer.notion,
        answer.type,
        answer.level,
        "open",  # the reasoning and the result, written
        PRACTICAL_DIFFICULTY,
        answer.statement,
        answer.first_page,
        answer.last_page,
        sum(step.points for step in answer.steps),
        _objective_ids(answer.objectives, scope),
        {
            "case": answer.case if shape.case else None,
            "data": answer.data if shape.case else None,
            "steps": [step.model_dump() for step in answer.steps],
            "expected_answer": answer.expected_answer,
        },
        practical=True,
    )


def check_practical(
    answer: T7Practical, scope: Scope, case: bool, points: tuple[int, int]
) -> list[str]:
    """What breaks the rules of T7 in the practical part of an evaluation, in sentences
    for Claude; [] if nothing. A `case` has its situation and its data; `points` are
    the lowest and the highest total of its steps."""
    where = "The practical part"
    problems = []
    if case and not ((answer.case or "").strip() and (answer.data or "").strip()):
        problems.append(
            f"{where} is a case: its situation in case, its numbers or facts in data."
        )
    if len(answer.steps) < 2:
        problems.append(f"{where} has two steps at least, the result last.")
    if any(step.given for step in answer.steps):
        problems.append(f"{where} gives no step: the student solves it alone.")
    if any(not 1 <= step.points <= 3 for step in answer.steps):
        problems.append(f"{where}: each step is worth 1 to 3 points.")
    total = sum(step.points for step in answer.steps)
    low, high = points
    if not low <= total <= high:
        problems.append(
            f"{where}: its steps total {total} points, not between {low} and {high}."
        )
    if not answer.expected_answer.strip():
        problems.append(f"{where} needs its expected answer.")
    problems += _check_place(where, answer.notion, answer, scope)
    problems += _check_objectives(where, answer.objectives, scope)
    problems += check_repetition(where, answer.statement, scope.seen, [])
    return problems


def composed(connection: sqlite3.Connection, evaluation_id: int) -> bool:
    """Whether the composition of an evaluation is done: it can be taken."""
    row = connection.execute(
        "SELECT status FROM ai_task WHERE kind = ?"
        " AND json_extract(input, '$.evaluation_id') = ? ORDER BY id DESC LIMIT 1",
        (COMPOSE_TASK, evaluation_id),
    ).fetchone()
    return row is not None and row[0] == "done"


def question_points(question: T7Question) -> int:
    """The rubric of a question (R22): 1 point, or 1 per criterion of an open one."""
    return len(question.criteria or []) if question.format == "open" else 1


def _part(
    connection: sqlite3.Connection,
    evaluation_id: int,
    notion_ids: Sequence[int],
    focus: Sequence[int],
) -> tuple[Kind, Scope, dict[str, Any]]:
    """What a part of an evaluation is composed on, and the input that Claude gets:
    the objectives of its chapter, or those of them in `focus` if any."""
    found = connection.execute(
        "SELECT kind, attempt FROM evaluation WHERE id = ?", (evaluation_id,)
    ).fetchone()
    if found is None:
        raise ValueError(f"Evaluation {evaluation_id} does not exist.")
    kind, attempt = found
    marks = ", ".join("?" * len(notion_ids))
    notions = connection.execute(
        "SELECT id, chapter_id, title, summary, resource_id, first_page, last_page"
        f" FROM notion WHERE id IN ({marks}) ORDER BY number",
        tuple(notion_ids),
    ).fetchall()
    chapters = {chapter_id for _, chapter_id, *_ in notions}
    if len(notions) != len(set(notion_ids)) or len(chapters) != 1:
        raise ValueError("A part of an evaluation is on notions of a single chapter.")
    (chapter_id,) = chapters
    title, role, subject_id, subject = connection.execute(
        "SELECT c.title, c.role, s.id, s.name FROM chapter c"
        " JOIN subject s ON s.id = c.subject_id WHERE c.id = ?",
        (chapter_id,),
    ).fetchone()
    objectives = [
        objective
        for objective in _objectives(connection, subject_id, chapter_id)
        if not focus or objective[1] in focus
    ]
    scope = Scope(
        {notion_id: (first, last) for notion_id, *_, first, last in notions},
        {number: objective_id for number, objective_id, _ in objectives},
        seen_statements(connection, [notion_id for notion_id, *_ in notions]),
    )
    data = {
        "subject": subject,
        "evaluation": describe(kind, attempt),
        "chapter": {
            "title": title,
            "role": role,
            "objectives": [
                {"number": number, "text": text} for number, _, text in objectives
            ],
        },
        "notions": [
            {
                "id": notion_id,
                "title": notion_title,
                "summary": summary,
                "first_page": first,
                "last_page": last,
                "pages": page_texts(connection, file_id, first, last),
            }
            for notion_id, _, notion_title, summary, file_id, first, last in notions
        ],
        "seen_statements": scope.seen,
    }
    return kind, scope, data


def _objectives(
    connection: sqlite3.Connection, subject_id: int, chapter_id: int
) -> list[tuple[int, int, str]]:
    """The objectives that a chapter serves, or all those of its subject if it serves
    none: (number among those of the subject, from 1; id; text)."""
    rows = connection.execute(
        "SELECT o.id, o.text, EXISTS (SELECT 1 FROM chapter_objective co"
        " WHERE co.chapter_id = ? AND co.objective_id = o.id)"
        " FROM objective o WHERE o.subject_id = ? ORDER BY o.position",
        (chapter_id, subject_id),
    ).fetchall()
    numbered = [
        (number, objective_id, text, served)
        for number, (objective_id, text, served) in enumerate(rows, start=1)
    ]
    chosen = [row for row in numbered if row[3]] or numbered
    return [(number, objective_id, text) for number, objective_id, text, _ in chosen]


def describe(kind: Kind, attempt: int) -> str:
    """Which evaluation it is, for Claude."""
    if kind == "chapter":
        if attempt > 1:
            return (
                "the new evaluation of a chapter, after one under 80 %, on the notions"
                " it found missed"
            )
        return "the evaluation of a chapter, which validates it from 80 %"
    return {
        "midterm": "a short mid-term exam, on the chapters studied so far",
        "final": "the final exam on the whole subject, a week before the real exam",
        "retake": "the retake of the final exam, on the objectives it found weak",
        "retest": "a short retest of what is retained, months after the final exam",
    }[kind]


def _check_place(
    where: str, notion_id: int, part: T7Question | T7Practical, scope: Scope
) -> list[str]:
    """A question is on a notion given, within its pages (R4)."""
    pages = scope.notions.get(notion_id)
    if pages is None:
        return [f"{where}: notion {notion_id} is not among the notions given."]
    first, last = pages
    if not first <= part.first_page <= part.last_page <= last:
        return [
            f"{where}: pages {part.first_page} to {part.last_page} are not in its"
            f" notion, pages {first} to {last}."
        ]
    return []


def _check_objectives(where: str, numbers: Sequence[int], scope: Scope) -> list[str]:
    if not scope.objectives:
        return []  # a subject without objectives
    if numbers and all(number in scope.objectives for number in numbers):
        return []
    return [
        f"{where}: give the numbers of the objectives it evaluates, among"
        f" {sorted(scope.objectives)}."
    ]


def _check_coverage(
    questions: Sequence[T7Question], scope: Scope, count: int
) -> list[str]:
    """Each objective has two questions when the count allows it, so that the result
    by objective means something (R23); the questions spread over the notions."""
    problems = []
    needed = min(2, count // len(scope.objectives)) if scope.objectives else 0
    asked = Counter(number for q in questions for number in set(q.objectives))
    for number in sorted(scope.objectives):
        if asked[number] < needed:
            problems.append(
                f"Objective {number} is evaluated by {asked[number]} questions, not"
                f" {needed} at least."
            )
    spread = min(len(scope.notions), (count + 1) // 2)
    notions = {question.notion for question in questions} & set(scope.notions)
    if len(notions) < spread:
        problems.append(
            f"Spread the questions over {spread} notions at least, not {len(notions)}."
        )
    return problems


def _objective_ids(numbers: Sequence[int], scope: Scope) -> list[int]:
    return [
        scope.objectives[number]
        for number in dict.fromkeys(numbers)
        if number in scope.objectives
    ]
