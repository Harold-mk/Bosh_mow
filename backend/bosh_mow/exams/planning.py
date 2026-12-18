"""Which evaluations come and when (R19, R20, R24), what Claude composes them on, in
the background two days before their day (T7), and how they are announced, never late
(R27).

An evaluation is saved once its composition is asked. Until then, its day is computed
from the exam date of its subject, from the study of its chapters and from the
evaluations graded, so that it follows them. Only the notions studied are asked, even
by an early final exam.
"""

import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.tasks import Handler, add_task, retry_failed
from bosh_mow.content.translation import queue_missing
from bosh_mow.exams.composition import (
    COMPOSE_TASK,
    compose_practical,
    compose_questions,
    composed,
)
from bosh_mow.exams.dates import (
    chapter_day,
    chapter_retake_day,
    final_day,
    midterm_day,
    retake_day,
    retest_days,
    shown_day,
    to_compose,
)
from bosh_mow.exams.formats import (
    FORMATS,
    PRACTICAL_POINTS,
    Key,
    Kind,
    Role,
    allocate,
)
from bosh_mow.exams.marking import GRADE_TASK, graded_questions
from bosh_mow.exams.repository import create_evaluation, save_evaluation_questions
from bosh_mow.exams.scoring import missed_notions, objectives_to_retake, results
from bosh_mow.exams.taking import hand_in_late


@dataclass(frozen=True)
class ChapterStudy:
    id: int
    role: Role
    studied: dict[int, date | None]  # its notions: the day each was first studied
    objectives: frozenset[int] = frozenset()  # those it serves; none: all of them

    @property
    def notions_studied(self) -> list[int]:
        return [notion for notion, day in self.studied.items() if day is not None]


@dataclass(frozen=True)
class Outcome:
    """An evaluation graded, as what follows it needs it (R19, R20, R24)."""

    kind: Kind
    chapter_id: int | None
    attempt: int
    handed_in: date
    graded: date
    passed: bool  # 80 % (R19)
    missed_notions: frozenset[int]  # those of its questions not fully right
    weak_objectives: tuple[int, ...]  # not acquired yet, under 80 % (R23)


@dataclass(frozen=True)
class SubjectStudy:
    id: int
    created: date
    exam: date
    chapters: list[ChapterStudy]  # in the order of the course
    outcomes: list[Outcome] = field(default_factory=list)


@dataclass(frozen=True)
class Plan:
    """An evaluation to come, not composed yet."""

    kind: Kind
    day: date  # the day it can be taken from
    chapter_id: int | None = None  # a chapter's own evaluation
    attempt: int = 1
    notions: frozenset[int] | None = None  # only these: a chapter's retake (R19)
    objectives: tuple[int, ...] = ()  # centred on these: the final's retake (R20)

    @property
    def key(self) -> Key:
        return (self.kind, self.chapter_id, self.attempt)


@dataclass(frozen=True)
class Part:
    """A part of an evaluation, composed by Claude in one call: `count` questions on
    notions studied of one chapter, or its practical part; centred on `objectives`
    if any."""

    chapter_id: int
    notions: list[int]
    count: int
    practical: bool = field(default=False, kw_only=True)
    objectives: list[int] = field(default_factory=list, kw_only=True)


@dataclass(frozen=True)
class Upcoming:
    """An evaluation to come, as the student sees it."""

    id: int | None  # None until its composition is asked
    subject_id: int
    subject: str
    kind: Kind
    attempt: int  # 2 and more: a chapter's retake; 2: the retest at J+90
    chapter_number: int | None  # a chapter's own evaluation
    chapter_title: str | None
    day: date  # announced, never in the past (R27)
    minutes: int
    questions: int  # its practical part aside
    practical: bool  # a solo problem, or a case with its data
    ready: bool  # composed: it can be taken from its day
    started: bool  # taken now: its clock runs (R21)


def plans(subject: SubjectStudy, composed: Collection[Key], today: date) -> list[Plan]:
    """The evaluations of a subject to come that are not composed yet: of each chapter
    whose notions are all studied, and its retake on the notions missed while it is
    under 80 % (R19); the mid-term and the final exam, until the exam (R20); after the
    final, its retake if an objective is not acquired (R20), and the retests (R24).
    A mid-term not composed by the time the final is, is dropped: the final covers
    it."""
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
    for outcome in subject.outcomes:
        if outcome.kind == "chapter" and not outcome.passed:
            found.append(
                Plan(
                    "chapter",
                    chapter_retake_day(outcome.graded),
                    outcome.chapter_id,
                    outcome.attempt + 1,
                    notions=outcome.missed_notions,
                )
            )
        if outcome.kind == "final":
            if outcome.weak_objectives:
                day = retake_day(outcome.handed_in)
                found.append(Plan("retake", day, objectives=outcome.weak_objectives))
            for attempt, day in enumerate(retest_days(outcome.handed_in), start=1):
                found.append(Plan("retest", day, attempt=attempt))
    return [plan for plan in found if plan.key not in composed]


def composition(
    plan: Plan, chapters: Sequence[ChapterStudy], asked_before: Collection[int] = ()
) -> list[Part]:
    """What Claude composes an evaluation on, part by part (T7): its questions shared
    among the chapters with notions studied, a core chapter counting double, then its
    practical part; [] while nothing is studied. A retake keeps to the notions missed
    of its chapter, or to the chapters that serve the objectives it targets; the
    second retest starts with the chapters that the first one did not ask
    (`asked_before`)."""
    covered = [
        chapter
        for chapter in chapters
        if _notions(chapter, plan)
        and (plan.chapter_id is None or chapter.id == plan.chapter_id)
        and _serves(chapter, plan.objectives)
    ]
    if not covered:
        return []
    covered.sort(key=lambda chapter: chapter.id in asked_before)  # stable
    counts = allocate(
        FORMATS[plan.kind].questions,
        [(chapter.id, chapter.role) for chapter in covered],
    )
    focus = list(plan.objectives)
    parts = [
        Part(chapter.id, _notions(chapter, plan), counts[chapter.id], objectives=focus)
        for chapter in covered
        if chapter.id in counts
    ]
    if plan.kind in PRACTICAL_POINTS:
        chosen = _practical_chapter(covered, plan)
        parts.append(
            Part(
                chosen.id,
                _notions(chosen, plan),
                1,
                practical=True,
                objectives=focus,
            )
        )
    return parts


def change_exam_date(
    connection: sqlite3.Connection, subject_id: int, exam: date
) -> None:
    """Move the exam date of an active subject: its final exam and its mid-term follow
    it, even once composed, as long as they are not started (R20)."""
    row = connection.execute(
        "SELECT date(created_at, 'localtime') FROM subject"
        " WHERE id = ? AND status = 'active'",
        (subject_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Subject {subject_id} is not active.")
    days = {
        "final": final_day(exam),
        "midterm": midterm_day(date.fromisoformat(row[0]), exam),
    }
    with connection:
        connection.execute(
            "UPDATE subject SET exam_date = ? WHERE id = ?",
            (exam.isoformat(), subject_id),
        )
        for kind, day in days.items():
            if day is not None:
                connection.execute(
                    "UPDATE evaluation SET day = ? WHERE subject_id = ? AND kind = ?"
                    " AND started_at IS NULL",
                    (day.isoformat(), subject_id, kind),
                )


def catch_up(connection: sqlite3.Connection, today: date, now: datetime) -> None:
    """What time brings, at the start of the app and on the list of the evaluations:
    copies whose time is up handed in (R21), compositions asked two days before (T7),
    and the compositions and gradings that failed asked again the next day."""
    hand_in_late(connection, now)
    request_compositions(connection, today)
    retry_failed(connection, GRADE_TASK, "evaluation_id", today)


def request_compositions(connection: sqlite3.Connection, today: date) -> None:
    """Ask Claude to compose in the background each evaluation whose day is two days
    away or closer, once something is studied to ask (T7); and to compose again, from
    the next day, one that failed (its day then moves, R27)."""
    for subject in _subjects(connection):
        for plan in plans(subject, _composed(connection, subject.id), today):
            if not to_compose(plan.day, today):
                continue
            asked_before = _first_retest_chapters(connection, subject.id, plan)
            parts = composition(plan, subject.chapters, asked_before)
            if not parts:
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
    retry_failed(connection, COMPOSE_TASK, "evaluation_id", today)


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
                    compose_practical(
                        connection,
                        gateway,
                        evaluation_id,
                        part.notions,
                        part.objectives,
                    )
                ]
            else:
                questions = compose_questions(
                    connection,
                    gateway,
                    evaluation_id,
                    part.notions,
                    part.count,
                    part.objectives,
                )
            save_evaluation_questions(connection, evaluation_id, questions)
            queue_missing(connection)  # translated into French by the local model (T9)
        (saved,) = connection.execute(
            "SELECT COUNT(*) FROM evaluation_question WHERE evaluation_id = ?",
            (evaluation_id,),
        ).fetchone()
        return {"questions": saved}

    return run


def evaluations_to_come(connection: sqlite3.Connection, today: date) -> list[Upcoming]:
    """The evaluations to come, composed or not, by the day they are announced for: an
    evaluation not ready on its day moves to the next day (T7, R27). Once handed in,
    an evaluation is past."""
    found = []
    for subject in _subjects(connection):
        name, chapters = _names(connection, subject.id)
        rows = connection.execute(
            "SELECT id, kind, chapter_id, attempt, day, started_at IS NOT NULL"
            " FROM evaluation WHERE subject_id = ? AND handed_in_at IS NULL",
            (subject.id,),
        ).fetchall()
        for evaluation_id, kind, chapter_id, attempt, day, started in rows:
            plan = Plan(kind, date.fromisoformat(day), chapter_id, attempt)
            ready = composed(connection, evaluation_id)
            found.append(
                _upcoming(
                    evaluation_id,
                    subject.id,
                    name,
                    chapters,
                    plan,
                    ready,
                    today,
                    bool(started),
                )
            )
        for plan in plans(subject, _composed(connection, subject.id), today):
            found.append(
                _upcoming(None, subject.id, name, chapters, plan, False, today)
            )
    order = list(FORMATS)
    return sorted(
        found,
        key=lambda u: (u.day, u.subject, order.index(u.kind), u.chapter_number or 0),
    )


def _notions(chapter: ChapterStudy, plan: Plan) -> list[int]:
    """The notions of a chapter that an evaluation asks: studied, and missed for a
    chapter's retake."""
    return [
        notion
        for notion in chapter.notions_studied
        if plan.notions is None or notion in plan.notions
    ]


def _serves(chapter: ChapterStudy, objectives: Collection[int]) -> bool:
    """Whether a chapter serves one of these objectives; any chapter serves none."""
    return (
        not objectives
        or not chapter.objectives
        or not chapter.objectives.isdisjoint(objectives)
    )


def _practical_chapter(chapters: Sequence[ChapterStudy], plan: Plan) -> ChapterStudy:
    """The chapter of the practical part: a core one, with the most notions asked; the
    later one on a tie (max keeps the first it meets, read from the end)."""
    return max(
        reversed(chapters),
        key=lambda chapter: (chapter.role == "core", len(_notions(chapter, plan))),
    )


def _subjects(connection: sqlite3.Connection) -> list[SubjectStudy]:
    """The active subjects, with the study of the notions of their chapters and their
    evaluations graded, each day as it is lived, in local time."""
    subjects = connection.execute(
        "SELECT id, date(created_at, 'localtime'), exam_date FROM subject"
        " WHERE status = 'active' ORDER BY exam_date, id"
    ).fetchall()
    found = []
    for subject_id, created, exam in subjects:
        served: dict[int, set[int]] = {}
        for chapter_id, objective_id in connection.execute(
            "SELECT co.chapter_id, co.objective_id FROM chapter_objective co"
            " JOIN chapter c ON c.id = co.chapter_id WHERE c.subject_id = ?",
            (subject_id,),
        ):
            served.setdefault(chapter_id, set()).add(objective_id)
        chapters: dict[int, ChapterStudy] = {}
        rows = connection.execute(
            "SELECT c.id, c.role, n.id, date(n.studied_at, 'localtime')"
            " FROM chapter c LEFT JOIN notion n ON n.chapter_id = c.id"
            " WHERE c.subject_id = ? ORDER BY c.number, n.number",
            (subject_id,),
        )
        for chapter_id, role, notion_id, studied in rows:
            chapter = chapters.setdefault(
                chapter_id,
                ChapterStudy(
                    chapter_id, role, {}, frozenset(served.get(chapter_id, ()))
                ),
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
                _outcomes(connection, subject_id),
            )
        )
    return found


def _outcomes(connection: sqlite3.Connection, subject_id: int) -> list[Outcome]:
    rows = connection.execute(
        "SELECT id, kind, chapter_id, attempt, date(handed_in_at, 'localtime'),"
        " date(graded_at, 'localtime') FROM evaluation"
        " WHERE subject_id = ? AND graded_at IS NOT NULL ORDER BY id",
        (subject_id,),
    ).fetchall()
    found = []
    for evaluation_id, kind, chapter_id, attempt, handed_in, graded in rows:
        questions = graded_questions(connection, evaluation_id)
        marked = results(questions)
        found.append(
            Outcome(
                kind,
                chapter_id,
                attempt,
                date.fromisoformat(handed_in),
                date.fromisoformat(graded),
                marked.total.passed,
                frozenset(missed_notions(questions)),
                tuple(objectives_to_retake(marked)),
            )
        )
    return found


def _first_retest_chapters(
    connection: sqlite3.Connection, subject_id: int, plan: Plan
) -> set[int]:
    """For the second retest, the chapters that the first one asked (R24)."""
    if plan.kind != "retest" or plan.attempt == 1:
        return set()
    rows = connection.execute(
        "SELECT DISTINCT n.chapter_id FROM evaluation e"
        " JOIN evaluation_question q ON q.evaluation_id = e.id"
        " JOIN notion n ON n.id = q.notion_id"
        " WHERE e.subject_id = ? AND e.kind = 'retest' AND e.attempt = ?",
        (subject_id, plan.attempt - 1),
    )
    return {chapter_id for (chapter_id,) in rows}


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
    started: bool = False,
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
        started,
    )
