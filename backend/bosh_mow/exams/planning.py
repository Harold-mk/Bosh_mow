"""Which evaluations come and when (R19, R20), what Claude composes them on, in the
background two days before their day (T7), and how they are announced, never late
(R27).

An evaluation is saved once its composition is asked. Until then, its day is computed
from the exam date of its subject and from the study of its chapters, so that it
follows them. Only the notions studied are asked, even by an early final exam.
"""

import json
import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.tasks import Handler, add_task
from bosh_mow.exams.composition import compose_practical, compose_questions
from bosh_mow.exams.dates import (
    chapter_day,
    final_day,
    midterm_day,
    shown_day,
    to_compose,
)
from bosh_mow.exams.formats import FORMATS, PRACTICAL_POINTS, Kind, Role, allocate
from bosh_mow.exams.repository import create_evaluation, save_evaluation_questions

COMPOSE_TASK = "t7"  # compose an evaluation, part by part

type Key = tuple[Kind, int | None, int]  # one evaluation: kind, chapter, attempt


@dataclass(frozen=True)
class ChapterStudy:
    id: int
    role: Role
    studied: dict[int, date | None]  # its notions: the day each was first studied

    @property
    def notions_studied(self) -> list[int]:
        return [notion for notion, day in self.studied.items() if day is not None]


@dataclass(frozen=True)
class SubjectStudy:
    id: int
    created: date
    exam: date
    chapters: list[ChapterStudy]  # in the order of the course


@dataclass(frozen=True)
class Plan:
    """An evaluation to come, not composed yet."""

    kind: Kind
    day: date  # the day it can be taken from
    chapter_id: int | None = None  # a chapter's own evaluation
    attempt: int = 1

    @property
    def key(self) -> Key:
        return (self.kind, self.chapter_id, self.attempt)


@dataclass(frozen=True)
class Part:
    """A part of an evaluation, composed by Claude in one call: `count` questions on
    notions studied of one chapter, or its practical part."""

    chapter_id: int
    notions: list[int]
    count: int
    practical: bool = field(default=False, kw_only=True)


@dataclass(frozen=True)
class Upcoming:
    """An evaluation to come, as the student sees it."""

    id: int | None  # None until its composition is asked
    subject_id: int
    subject: str
    kind: Kind
    attempt: int
    chapter_number: int | None  # a chapter's own evaluation
    chapter_title: str | None
    day: date  # announced, never in the past (R27)
    minutes: int
    questions: int  # its practical part aside
    practical: bool  # a solo problem, or a case with its data
    ready: bool  # composed: it can be taken from its day


def plans(subject: SubjectStudy, composed: Collection[Key], today: date) -> list[Plan]:
    """The evaluations of a subject to come that are not composed yet: of each chapter
    whose notions are all studied (R19), then the mid-term and the final exam, until
    the exam (R20). A mid-term not composed by the time the final is, is dropped: the
    final covers it."""
    found = []
    for chapter in subject.chapters:
        day = chapter_day(list(chapter.studied.values()))
        if day is not None:
            found.append(Plan("chapter", day, chapter.id))
    if today <= subject.exam:
        final = final_day(subject.exam)
        midterm = midterm_day(subject.created, subject.exam)
        if midterm is not None and not to_compose(final, today):
            found.append(Plan("midterm", midterm))
        found.append(Plan("final", final))
    return [plan for plan in found if plan.key not in composed]


def composition(plan: Plan, chapters: Sequence[ChapterStudy]) -> list[Part]:
    """What Claude composes an evaluation on, part by part (T7): its questions shared
    among the chapters with notions studied, a core chapter counting double, then its
    practical part; [] while nothing is studied."""
    covered = [
        chapter
        for chapter in chapters
        if chapter.notions_studied
        and (plan.chapter_id is None or chapter.id == plan.chapter_id)
    ]
    if not covered:
        return []
    counts = allocate(
        FORMATS[plan.kind].questions,
        [(chapter.id, chapter.role) for chapter in covered],
    )
    parts = [
        Part(chapter.id, chapter.notions_studied, counts[chapter.id])
        for chapter in covered
        if chapter.id in counts
    ]
    if plan.kind in PRACTICAL_POINTS:
        chosen = _practical_chapter(covered)
        parts.append(Part(chosen.id, chosen.notions_studied, 1, practical=True))
    return parts


def request_compositions(connection: sqlite3.Connection, today: date) -> None:
    """Ask Claude to compose in the background each evaluation whose day is two days
    away or closer, once something is studied to ask (T7); and to compose again, from
    the next day, one that failed (its day then moves, R27)."""
    for subject in _subjects(connection):
        composed = _composed(connection, subject.id)
        for plan in plans(subject, composed, today):
            parts = composition(plan, subject.chapters)
            if not (to_compose(plan.day, today) and parts):
                continue
            evaluation_id = create_evaluation(
                connection,
                subject.id,
                plan.kind,
                plan.day,
                FORMATS[plan.kind].minutes,
                plan.chapter_id,
                plan.attempt,
            )
            data = {
                "evaluation_id": evaluation_id,
                "parts": [asdict(part) for part in parts],
            }
            add_task(connection, COMPOSE_TASK, data, subject.id)
    failed = connection.execute(
        "SELECT t.subject_id, t.input FROM ai_task t"
        " JOIN subject s ON s.id = t.subject_id AND s.status = 'active'"
        " WHERE t.kind = ? AND t.status = 'failed'"
        " AND date(t.updated_at, 'localtime') < ? AND t.id = (SELECT MAX(id)"
        " FROM ai_task WHERE kind = t.kind"
        " AND json_extract(input, '$.evaluation_id')"
        " = json_extract(t.input, '$.evaluation_id'))",
        (COMPOSE_TASK, today.isoformat()),
    ).fetchall()
    for subject_id, data in failed:
        add_task(connection, COMPOSE_TASK, json.loads(data), subject_id)


def composition_handler(gateway: Gateway) -> Handler:
    """The background task COMPOSE_TASK: an evaluation, composed part by part, each
    part saved as soon as it keeps the rules of T7. A composition cut short resumes
    at its first part missing."""

    def run(connection: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
        evaluation_id = data["evaluation_id"]
        for part in (Part(**raw) for raw in data["parts"]):
            if _has_part(connection, evaluation_id, part):
                continue
            if part.practical:
                questions = [
                    compose_practical(connection, gateway, evaluation_id, part.notions)
                ]
            else:
                questions = compose_questions(
                    connection, gateway, evaluation_id, part.notions, part.count
                )
            save_evaluation_questions(connection, evaluation_id, questions)
        (saved,) = connection.execute(
            "SELECT COUNT(*) FROM evaluation_question WHERE evaluation_id = ?",
            (evaluation_id,),
        ).fetchone()
        return {"questions": saved}

    return run


def evaluations_to_come(connection: sqlite3.Connection, today: date) -> list[Upcoming]:
    """The evaluations to come, composed or not, by the day they are announced for: an
    evaluation not ready on its day moves to the next day (T7, R27)."""
    found = []
    for subject in _subjects(connection):
        name, chapters = _names(connection, subject.id)
        rows = connection.execute(
            "SELECT id, kind, chapter_id, attempt, day FROM evaluation"
            " WHERE subject_id = ?",
            (subject.id,),
        ).fetchall()
        for evaluation_id, kind, chapter_id, attempt, day in rows:
            plan = Plan(kind, date.fromisoformat(day), chapter_id, attempt)
            ready = _status(connection, evaluation_id) == "done"
            found.append(
                _upcoming(evaluation_id, subject.id, name, chapters, plan, ready, today)
            )
        composed = {
            (kind, chapter_id, attempt) for _, kind, chapter_id, attempt, _ in rows
        }
        for plan in plans(subject, composed, today):
            found.append(
                _upcoming(None, subject.id, name, chapters, plan, False, today)
            )
    order = list(FORMATS)
    return sorted(
        found,
        key=lambda u: (u.day, u.subject, order.index(u.kind), u.chapter_number or 0),
    )


def _practical_chapter(chapters: Sequence[ChapterStudy]) -> ChapterStudy:
    """The chapter of the practical part: a core one, with the most notions studied;
    the later one on a tie (max keeps the first it meets, read from the end)."""
    return max(
        reversed(chapters),
        key=lambda chapter: (chapter.role == "core", len(chapter.notions_studied)),
    )


def _subjects(connection: sqlite3.Connection) -> list[SubjectStudy]:
    """The active subjects, with the study of the notions of their chapters, each day
    as it is lived, in local time."""
    subjects = connection.execute(
        "SELECT id, date(created_at, 'localtime'), exam_date FROM subject"
        " WHERE status = 'active' ORDER BY exam_date, id"
    ).fetchall()
    found = []
    for subject_id, created, exam in subjects:
        chapters: dict[int, ChapterStudy] = {}
        rows = connection.execute(
            "SELECT c.id, c.role, n.id, date(n.studied_at, 'localtime')"
            " FROM chapter c LEFT JOIN notion n ON n.chapter_id = c.id"
            " WHERE c.subject_id = ? ORDER BY c.number, n.number",
            (subject_id,),
        )
        for chapter_id, role, notion_id, studied in rows:
            chapter = chapters.setdefault(
                chapter_id, ChapterStudy(chapter_id, role, {})
            )
            if notion_id is not None:
                chapter.studied[notion_id] = (
                    date.fromisoformat(studied) if studied else None
                )
        found.append(
            SubjectStudy(
                subject_id,
                date.fromisoformat(created),
                date.fromisoformat(exam),
                list(chapters.values()),
            )
        )
    return found


def _composed(connection: sqlite3.Connection, subject_id: int) -> set[Key]:
    rows = connection.execute(
        "SELECT kind, chapter_id, attempt FROM evaluation WHERE subject_id = ?",
        (subject_id,),
    )
    return {(kind, chapter_id, attempt) for kind, chapter_id, attempt in rows}


def _has_part(connection: sqlite3.Connection, evaluation_id: int, part: Part) -> bool:
    (found,) = connection.execute(
        "SELECT EXISTS (SELECT 1 FROM evaluation_question q"
        " JOIN notion n ON n.id = q.notion_id"
        " WHERE q.evaluation_id = ? AND n.chapter_id = ? AND q.practical = ?)",
        (evaluation_id, part.chapter_id, part.practical),
    ).fetchone()
    return bool(found)


def _status(connection: sqlite3.Connection, evaluation_id: int) -> str | None:
    """Where the last composition of an evaluation stands."""
    row = connection.execute(
        "SELECT status FROM ai_task WHERE kind = ?"
        " AND json_extract(input, '$.evaluation_id') = ? ORDER BY id DESC LIMIT 1",
        (COMPOSE_TASK, evaluation_id),
    ).fetchone()
    return row[0] if row else None


def _names(
    connection: sqlite3.Connection, subject_id: int
) -> tuple[str, dict[int, tuple[int, str]]]:
    """The name of a subject, and the number and title of each of its chapters."""
    (name,) = connection.execute(
        "SELECT name FROM subject WHERE id = ?", (subject_id,)
    ).fetchone()
    rows = connection.execute(
        "SELECT id, number, title FROM chapter WHERE subject_id = ?", (subject_id,)
    )
    return name, {chapter_id: (number, title) for chapter_id, number, title in rows}


def _upcoming(
    evaluation_id: int | None,
    subject_id: int,
    subject: str,
    chapters: dict[int, tuple[int, str]],
    plan: Plan,
    ready: bool,
    today: date,
) -> Upcoming:
    number, title = chapters[plan.chapter_id] if plan.chapter_id else (None, None)
    shape = FORMATS[plan.kind]
    return Upcoming(
        evaluation_id,
        subject_id,
        subject,
        plan.kind,
        plan.attempt,
        number,
        title,
        shown_day(plan.day, ready, today),
        shape.minutes,
        shape.questions,
        plan.kind in PRACTICAL_POINTS,
        ready,
    )
