"""The evaluations handed in, as Évaluations lists them (R23): their mark once Claude
has graded them (T8), contests included, the mark of the evaluation that a retake
retakes, and the retake that follows a chapter under 80 % (R19) or a final exam with an
objective not acquired yet (R20).
"""

import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Literal

from bosh_mow.exams.formats import Kind
from bosh_mow.exams.marking import graded_questions
from bosh_mow.exams.planning import Key
from bosh_mow.exams.scoring import Results, objectives_to_retake, results

type RetakeState = Literal["planned", "done"]


@dataclass(frozen=True)
class Past:
    """An evaluation handed in, as the student sees it."""

    id: int
    subject_id: int
    subject: str
    kind: Kind
    attempt: int
    chapter_number: int | None  # a chapter's own evaluation
    chapter_title: str | None
    day: date  # handed in
    minutes: int
    percent: int | None  # None while Claude grades it (T8)
    passed: bool | None  # 80 % (R19)
    points_added: int  # by its contests accepted (T8)
    previous_percent: int | None  # a retake: the mark of the evaluation it retakes
    retake: RetakeState | None  # the retake that follows it: done once handed in


def retake_of(key: Key, passed: bool, objectives_weak: bool) -> Key | None:
    """The retake that follows an evaluation graded: the next attempt of a chapter under
    80 % (R19); the retake of a final exam with an objective not acquired yet, even at
    80 % or more, as it is centred on those objectives (R20)."""
    kind, chapter_id, attempt = key
    if kind == "chapter" and not passed:
        return ("chapter", chapter_id, attempt + 1)
    if kind == "final" and objectives_weak:
        return ("retake", None, 1)
    return None


def retaken(key: Key) -> Key | None:
    """The evaluation that a retake retakes: the attempt before for a chapter, the
    final exam for its retake."""
    kind, chapter_id, attempt = key
    if kind == "chapter" and attempt > 1:
        return ("chapter", chapter_id, attempt - 1)
    if kind == "retake":
        return ("final", None, 1)
    return None


def past_evaluations(connection: sqlite3.Connection) -> list[Past]:
    """The evaluations of the active subjects handed in, the latest first."""
    rows = connection.execute(
        "SELECT e.id, e.subject_id, s.name, e.kind, e.chapter_id, e.attempt,"
        " c.number, c.title, e.minutes, date(e.handed_in_at, 'localtime'),"
        " e.graded_at IS NOT NULL"
        " FROM evaluation e JOIN subject s ON s.id = e.subject_id"
        " LEFT JOIN chapter c ON c.id = e.chapter_id"
        " WHERE s.status = 'active' ORDER BY e.handed_in_at DESC, e.id DESC"
    ).fetchall()
    handed_in: set[tuple[int, Key]] = set()
    marks: dict[tuple[int, Key], Results] = {}
    for row in rows:
        evaluation_id, subject_id, _, kind, chapter_id, attempt, *_, day, graded = row
        key = (subject_id, (kind, chapter_id, attempt))
        if day is not None:
            handed_in.add(key)
        if graded:
            marks[key] = results(graded_questions(connection, evaluation_id))
    found = []
    for row in rows:
        evaluation_id, subject_id, name, kind, chapter_id, attempt = row[:6]
        number, title, minutes, day, _ = row[6:]
        if day is None:
            continue
        own: Key = (kind, chapter_id, attempt)
        marked = marks.get((subject_id, own))
        before = retaken(own)
        previous = marks.get((subject_id, before)) if before else None
        retake: RetakeState | None = None
        if marked:
            weak = bool(objectives_to_retake(marked))
            follower = retake_of(own, marked.total.passed, weak)
            if follower:
                retake = "done" if (subject_id, follower) in handed_in else "planned"
        found.append(
            Past(
                evaluation_id,
                subject_id,
                name,
                kind,
                attempt,
                number,
                title,
                date.fromisoformat(day),
                minutes,
                marked.total.percent if marked else None,
                marked.total.passed if marked else None,
                _points_added(connection, evaluation_id),
                previous.total.percent if previous else None,
                retake,
            )
        )
    return found


def _points_added(connection: sqlite3.Connection, evaluation_id: int) -> int:
    (added,) = connection.execute(
        "SELECT COALESCE(SUM(a.points_added), 0) FROM evaluation_answer a"
        " JOIN evaluation_question q ON q.id = a.question_id"
        " WHERE q.evaluation_id = ?",
        (evaluation_id,),
    ).fetchone()
    return int(added)
