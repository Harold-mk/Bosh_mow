"""The taking of an evaluation (R21): timed, without the course, any hint or any
correction before the end. The student moves freely among its questions; each answer
is saved as soon as it is given, with its confidence when the student gives one. The
clock runs from the start, even while the app is closed: at zero, the copy is handed
in as it stands. Handed in, it is graded by Claude in the background (T8).
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from bosh_mow.ai.tasks import add_task
from bosh_mow.content.repository import Format
from bosh_mow.exams.composition import composed
from bosh_mow.exams.formats import Kind
from bosh_mow.exams.marking import GRADE_TASK
from bosh_mow.exams.repository import (
    EvaluationQuestion,
    asked_order,
    get_evaluation_questions,
)
from bosh_mow.grading.closed import mcq_options
from bosh_mow.study.repository import Confidence
from bosh_mow.study.sessions import OptionToAsk

type State = Literal["composing", "ready", "started", "handed_in", "graded"]


@dataclass(frozen=True)
class ExamQuestion:
    """A question as it is asked: without its correction."""

    id: int
    number: int  # its place in the evaluation, from 1
    format: Format
    statement: str  # in English (R5)
    options: list[OptionToAsk]  # an MCQ: in an order drawn once for the question
    points: int  # its rubric (R22)
    practical: bool  # its solo problem, or the practical test of an exam
    case: str | None  # the practical test of an exam: its situation…
    data: str | None  # … and its data (R21)


@dataclass(frozen=True)
class GivenAnswer:
    question_id: int
    chosen_option: int | None  # an MCQ, from 1
    text: str | None  # the other formats
    confidence: Confidence | None  # given or not, it never blocks


@dataclass(frozen=True)
class Exam:
    id: int
    kind: Kind
    attempt: int
    subject: str
    chapter_number: int | None  # a chapter's own evaluation
    chapter_title: str | None
    day: date  # the day it can be taken from
    minutes: int
    state: State
    count: int  # its questions, its practical part included, once composed
    practical: bool
    points: int  # its rubric, once composed (R22)
    practical_points: int  # those of its practical part; 0 without
    early: bool  # a final composed before all was studied: only that is asked
    seconds_left: int | None  # while it is taken
    questions: list[ExamQuestion]  # while it is taken
    answers: list[GivenAnswer]  # while it is taken


def get_exam(connection: sqlite3.Connection, evaluation_id: int, now: datetime) -> Exam:
    """An evaluation as its screen shows it: before, during and after its taking. A
    copy whose time is up is handed in first."""
    hand_in_late(connection, now)
    row = connection.execute(
        "SELECT e.kind, e.attempt, s.name, c.number, c.title, e.day, e.minutes,"
        " e.started_at, e.handed_in_at, e.graded_at"
        " FROM evaluation e JOIN subject s ON s.id = e.subject_id"
        " LEFT JOIN chapter c ON c.id = e.chapter_id WHERE e.id = ?",
        (evaluation_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Evaluation {evaluation_id} does not exist.")
    kind, attempt, subject, number, title, day, minutes = row[:7]
    started, handed_in, graded = row[7:]
    asked = get_evaluation_questions(connection, evaluation_id)
    state: State
    if graded:
        state = "graded"
    elif handed_in:
        state = "handed_in"
    elif started:
        state = "started"
    else:
        state = "ready" if composed(connection, evaluation_id) else "composing"
    taking = state == "started"
    return Exam(
        evaluation_id,
        kind,
        attempt,
        subject,
        number,
        title,
        date.fromisoformat(day),
        minutes,
        state,
        len(asked),
        any(question.practical for question in asked),
        sum(question.points for question in asked),
        sum(question.points for question in asked if question.practical),
        kind == "final" and _early(connection, evaluation_id),
        _seconds_left(started, minutes, now) if taking else None,
        [_to_ask(number, question) for number, question in enumerate(asked, start=1)]
        if taking
        else [],
        _answers(connection, evaluation_id) if taking else [],
    )


def start_exam(
    connection: sqlite3.Connection, evaluation_id: int, today: date, now: datetime
) -> None:
    """Start an evaluation ready from its day on; its clock runs from now (R21)."""
    exam = get_exam(connection, evaluation_id, now)
    if exam.state != "ready":
        raise ValueError("Cette évaluation ne peut pas commencer.")
    if exam.day > today:
        raise ValueError("Cette évaluation n'est pas encore ouverte.")
    with connection:
        connection.execute(
            "UPDATE evaluation SET started_at = ? WHERE id = ?",
            (_iso(now), evaluation_id),
        )


def give_answer(
    connection: sqlite3.Connection,
    question_id: int,
    chosen_option: int | None,
    text: str | None,
    confidence: Confidence | None,
    now: datetime,
) -> None:
    """Save the answer to a question as it stands, with its confidence if given: a new
    answer replaces the last one; none, an empty one, leaves it unanswered."""
    row = connection.execute(
        "SELECT q.evaluation_id, q.format, q.content FROM evaluation_question q"
        " WHERE q.id = ?",
        (question_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Question {question_id} does not exist.")
    evaluation_id, form, content = row
    if get_exam(connection, evaluation_id, now).state != "started":
        raise ValueError("Le temps est écoulé : ta copie est rendue.")
    text = text.strip() if text and text.strip() else None
    if form == "mcq":
        if text is not None:
            raise ValueError("Choisis une option.")
        options = mcq_options(json.loads(content))
        if chosen_option is not None and not 1 <= chosen_option <= len(options):
            raise ValueError(f"There is no option {chosen_option}.")
    elif chosen_option is not None:
        raise ValueError("Écris ta réponse.")
    answered = chosen_option is not None or text is not None
    with connection:
        connection.execute(
            "INSERT OR REPLACE INTO evaluation_answer (question_id, chosen_option,"
            " answer_text, confidence, answered_at) VALUES (?, ?, ?, ?, ?)",
            (
                question_id,
                chosen_option,
                text,
                confidence,
                _iso(now) if answered else None,
            ),
        )


def hand_in(connection: sqlite3.Connection, evaluation_id: int, now: datetime) -> None:
    """Hand in a copy, answered or not; Claude grades it in the background (T8)."""
    exam = get_exam(connection, evaluation_id, now)
    if exam.state == "started":
        _hand_in(connection, evaluation_id, now)
    elif exam.state not in ("handed_in", "graded"):  # already in: at zero, or twice
        raise ValueError("Cette évaluation n'a pas commencé.")


def hand_in_late(connection: sqlite3.Connection, now: datetime) -> None:
    """Hand in the copies whose time is up, as they stand at zero: the clock runs even
    while the app is closed (R21)."""
    rows = connection.execute(
        "SELECT id, started_at, minutes FROM evaluation"
        " WHERE started_at IS NOT NULL AND handed_in_at IS NULL"
    ).fetchall()
    for evaluation_id, started, minutes in rows:
        if _seconds_left(started, minutes, now) == 0:
            _hand_in(connection, evaluation_id, _deadline(started, minutes))


def _hand_in(connection: sqlite3.Connection, evaluation_id: int, at: datetime) -> None:
    (subject_id,) = connection.execute(
        "SELECT subject_id FROM evaluation WHERE id = ?", (evaluation_id,)
    ).fetchone()
    with connection:
        connection.execute(
            "UPDATE evaluation SET handed_in_at = ? WHERE id = ?",
            (_iso(at), evaluation_id),
        )
    add_task(connection, GRADE_TASK, {"evaluation_id": evaluation_id}, subject_id)


def _early(connection: sqlite3.Connection, evaluation_id: int) -> bool:
    """Whether an evaluation was composed before every notion of its subject was
    studied, or before each of its chapters was split into notions."""
    (early,) = connection.execute(
        "SELECT EXISTS (SELECT 1 FROM evaluation e"
        " JOIN chapter c ON c.subject_id = e.subject_id"
        " LEFT JOIN notion n ON n.chapter_id = c.id"
        " WHERE e.id = ? AND (n.id IS NULL OR n.studied_at IS NULL"
        " OR n.studied_at > e.created_at))",
        (evaluation_id,),
    ).fetchone()
    return bool(early)


def _to_ask(number: int, question: EvaluationQuestion) -> ExamQuestion:
    content = question.content
    options = []
    if question.format == "mcq":
        texts = [option.text for option in mcq_options(content)]
        options = [
            OptionToAsk(k, texts[k - 1]) for k in asked_order(question.id, len(texts))
        ]
    return ExamQuestion(
        question.id,
        number,
        question.format,
        question.statement,
        options,
        question.points,
        question.practical,
        content.get("case"),
        content.get("data"),
    )


def _answers(connection: sqlite3.Connection, evaluation_id: int) -> list[GivenAnswer]:
    rows = connection.execute(
        "SELECT a.question_id, a.chosen_option, a.answer_text, a.confidence"
        " FROM evaluation_answer a"
        " JOIN evaluation_question q ON q.id = a.question_id"
        " WHERE q.evaluation_id = ? ORDER BY a.question_id",
        (evaluation_id,),
    )
    return [GivenAnswer(*row) for row in rows]


def _deadline(started: str, minutes: int) -> datetime:
    return datetime.fromisoformat(started) + timedelta(minutes=minutes)


def _seconds_left(started: str, minutes: int, now: datetime) -> int:
    return max(0, int((_deadline(started, minutes) - now).total_seconds()))


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
