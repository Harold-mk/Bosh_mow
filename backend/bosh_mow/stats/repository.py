"""Reading the history for the statistics (R28): the answers, the sessions, the notions
and their review questions, the distractions. Days and hours are local, as lived."""

import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from bosh_mow.stats.activity import Sitting, SubjectTime, session_seconds
from bosh_mow.stats.mastery import (
    Answered,
    ChapterProgress,
    Rate,
    mastered_notions,
    proven,
)
from bosh_mow.study.days import SessionKind


@dataclass(frozen=True)
class NotionTest:
    """A notion studied in a session, with its questions answered there."""

    id: int
    subject: str
    chapter_number: int
    number: int  # in its chapter
    title: str
    test: Rate


# The answers of the active subjects; `a` is the answer, `c` the chapter.
_ANSWERS = """
    SELECT a.question_id, date(a.answered_at, 'localtime'), a.correct, a.confidence
    FROM answer a
    JOIN question q ON q.id = a.question_id
    JOIN notion n ON n.id = q.notion_id
    JOIN chapter c ON c.id = n.chapter_id
    JOIN subject s ON s.id = c.subject_id
    WHERE s.status = 'active'
"""

# A session and its end: its own, or its last answer when the app was closed first.
_SESSIONS = """
    SELECT s.id, s.day, s.kind, s.started_at, s.ended_at,
           (SELECT MAX(answered_at) FROM answer WHERE session_id = s.id),
           (SELECT c.subject_id FROM notion n JOIN chapter c ON c.id = n.chapter_id
            WHERE n.id = s.notion_id)
    FROM study_session s
    WHERE 1
"""


def answers(
    connection: sqlite3.Connection,
    since: date | None = None,
    subject_id: int | None = None,
    session_ids: Sequence[int] = (),
) -> list[Answered]:
    """The answers given since a day, of a subject, or in some sessions."""
    sql, parameters = _ANSWERS, list[object]()
    if since is not None:
        sql += " AND date(a.answered_at, 'localtime') >= ?"
        parameters.append(since.isoformat())
    if subject_id is not None:
        sql += " AND c.subject_id = ?"
        parameters.append(subject_id)
    if session_ids:
        sql += f" AND a.session_id IN ({_marks(session_ids)})"
        parameters.extend(session_ids)
    rows = connection.execute(sql + " ORDER BY a.answered_at, a.id", parameters)
    return [
        Answered(question_id, date.fromisoformat(day), bool(correct), confidence)
        for question_id, day, correct, confidence in rows
    ]


def sittings(
    connection: sqlite3.Connection,
    since: date | None = None,
    session_ids: Sequence[int] = (),
) -> list[Sitting]:
    """The sessions since a day, with the free readings, or some sessions, with how
    long each lasted."""
    studied = [
        Sitting(row.day, row.kind, row.seconds)
        for row in _sessions(connection, since, session_ids)
    ]
    if session_ids:
        return studied
    read = [
        Sitting(day, "reading", seconds)
        for day, seconds, _ in _readings(connection, since)
    ]
    return studied + read


def subject_times(
    connection: sqlite3.Connection, since: date | None = None
) -> list[SubjectTime]:
    """The sessions since a day, as their time is shared between the subjects."""
    answering: defaultdict[int, dict[int, int]] = defaultdict(dict)
    rows = connection.execute(
        """
        SELECT a.session_id, c.subject_id, SUM(a.seconds)
        FROM answer a
        JOIN question q ON q.id = a.question_id
        JOIN notion n ON n.id = q.notion_id
        JOIN chapter c ON c.id = n.chapter_id
        JOIN subject s ON s.id = c.subject_id
        WHERE s.status = 'active' AND a.session_id IS NOT NULL
        GROUP BY a.session_id, c.subject_id
        """
    )
    for session_id, subject_id, seconds in rows:
        answering[session_id][subject_id] = seconds
    return [
        SubjectTime(row.seconds, row.notion_subject, answering.get(row.id, {}))
        for row in _sessions(connection, since, ())
    ] + [
        SubjectTime(seconds, subject_id, {})
        for _, seconds, subject_id in _readings(connection, since)
    ]


def first_study_day(connection: sqlite3.Connection) -> date | None:
    """The day of the first session or reading, if there was one."""
    (day,) = connection.execute(
        "SELECT MIN(day) FROM (SELECT day FROM study_session"
        " UNION ALL SELECT day FROM reading)"
    ).fetchone()
    return date.fromisoformat(day) if day else None


def active_subjects(connection: sqlite3.Connection) -> list[tuple[int, str]]:
    """The active subjects (id, name), the closest exam first."""
    return connection.execute(
        "SELECT id, name FROM subject WHERE status = 'active' ORDER BY exam_date, name"
    ).fetchall()


def chapter_progress(
    connection: sqlite3.Connection, subject_id: int
) -> list[ChapterProgress]:
    """Each chapter of a subject: its pages, its notions and those mastered (R29)."""
    pages = connection.execute(
        """
        SELECT c.id, COALESCE(SUM(cs.last_page - cs.first_page + 1), 0)
        FROM chapter c LEFT JOIN chapter_source cs ON cs.chapter_id = c.id
        WHERE c.subject_id = ?
        GROUP BY c.id ORDER BY c.number
        """,
        (subject_id,),
    ).fetchall()
    # The review questions of each notion: neither its pretests, nor its worked example
    # or problem to complete, which do not come back, nor those reported.
    by_notion: defaultdict[int, list[int]] = defaultdict(list)
    chapter_of: dict[int, int] = {}
    rows = connection.execute(
        """
        SELECT n.chapter_id, n.id, q.id
        FROM notion n
        JOIN chapter c ON c.id = n.chapter_id
        LEFT JOIN question q ON q.notion_id = n.id AND q.role = 'review'
             AND q.reported_at IS NULL AND (q.exercise IS NULL OR q.exercise = 'solo')
        WHERE c.subject_id = ?
        """,
        (subject_id,),
    )
    for chapter_id, notion_id, question_id in rows:
        chapter_of[notion_id] = chapter_id
        if question_id is not None:
            by_notion[notion_id].append(question_id)
        else:
            by_notion.setdefault(notion_id, [])
    mastered = mastered_notions(
        by_notion, proven(answers(connection, subject_id=subject_id))
    )
    return [
        ChapterProgress(
            count,
            sum(1 for notion in chapter_of.values() if notion == chapter_id),
            sum(1 for notion in mastered if chapter_of[notion] == chapter_id),
        )
        for chapter_id, count in pages
    ]


def answers_by_kind(
    connection: sqlite3.Connection, session_ids: Sequence[int]
) -> tuple[int, int]:
    """The answers given in the daily queue, then in the notions."""
    rows = dict(
        connection.execute(
            "SELECT s.kind, COUNT(a.id) FROM study_session s"
            " JOIN answer a ON a.session_id = s.id"
            f" WHERE s.id IN ({_marks(session_ids)}) GROUP BY s.kind",
            list(session_ids),
        ).fetchall()
    )
    return rows.get("queue", 0), rows.get("notion", 0)


def notion_tests(
    connection: sqlite3.Connection, session_ids: Sequence[int]
) -> list[NotionTest]:
    """The notions of the sessions, each with its questions answered in its session:
    neither its pretests nor the warm-up, which is a question of another notion."""
    rows = connection.execute(
        f"""
        SELECT n.id, sub.name, c.number, n.number, n.title,
               COALESCE(SUM(a.correct), 0), COUNT(a.id)
        FROM study_session s
        JOIN notion n ON n.id = s.notion_id
        JOIN chapter c ON c.id = n.chapter_id
        JOIN subject sub ON sub.id = c.subject_id
        LEFT JOIN question q ON q.notion_id = n.id AND q.role = 'review'
        LEFT JOIN answer a ON a.question_id = q.id AND a.session_id = s.id
        WHERE s.id IN ({_marks(session_ids)}) AND s.kind = 'notion'
        GROUP BY s.id ORDER BY s.id
        """,
        list(session_ids),
    ).fetchall()
    return [
        NotionTest(notion_id, subject, chapter, number, title, Rate(right, count))
        for notion_id, subject, chapter, number, title, right, count in rows
    ]


def dues(
    connection: sqlite3.Connection, session_ids: Sequence[int]
) -> list[tuple[date, bool]]:
    """The questions answered in the sessions that come back, each with its due day
    and whether it was a mistake made while sure (R10)."""
    rows = connection.execute(
        f"""
        SELECT date(c.due, 'localtime'),
               MAX(a.confidence = 'sure' AND a.correct = 0)
        FROM answer a JOIN card c ON c.question_id = a.question_id
        WHERE a.session_id IN ({_marks(session_ids)})
        GROUP BY a.question_id
        """,
        list(session_ids),
    ).fetchall()
    return [(date.fromisoformat(day), bool(priority)) for day, priority in rows]


def subject_exists(connection: sqlite3.Connection, subject_id: int) -> bool:
    return (
        connection.execute(
            "SELECT 1 FROM subject WHERE id = ? AND status = 'active'", (subject_id,)
        ).fetchone()
        is not None
    )


def wanderings(
    connection: sqlite3.Connection,
    since: date | None = None,
    session_ids: Sequence[int] = (),
) -> list[datetime]:
    """When the mind wandered (R18), in local time, since a day or in some sessions."""
    sql, parameters = (
        "SELECT datetime(at, 'localtime') FROM mind_wandering WHERE 1",
        list[object](),
    )
    if since is not None:
        sql += " AND date(at, 'localtime') >= ?"
        parameters.append(since.isoformat())
    if session_ids:
        sql += f" AND session_id IN ({_marks(session_ids)})"
        parameters.extend(session_ids)
    return [datetime.fromisoformat(at) for (at,) in connection.execute(sql, parameters)]


def thoughts_noted(connection: sqlite3.Connection, since: date) -> int:
    """The thoughts put aside in the parking since a day (R17)."""
    (count,) = connection.execute(
        "SELECT COUNT(*) FROM thought WHERE date(noted_at, 'localtime') >= ?",
        (since.isoformat(),),
    ).fetchone()
    return count


@dataclass(frozen=True)
class _Session:
    id: int
    day: date
    kind: SessionKind
    seconds: int
    notion_subject: int | None  # a notion: its subject


def _sessions(
    connection: sqlite3.Connection, since: date | None, session_ids: Sequence[int]
) -> list[_Session]:
    sql, parameters = _SESSIONS, list[object]()
    if since is not None:
        sql += " AND s.day >= ?"
        parameters.append(since.isoformat())
    if session_ids:
        sql += f" AND s.id IN ({_marks(session_ids)})"
        parameters.extend(session_ids)
    rows = connection.execute(sql + " ORDER BY s.id", parameters)
    return [
        _Session(
            session_id,
            date.fromisoformat(day),
            kind,
            session_seconds(
                datetime.fromisoformat(started_at), _moment(ended_at), _moment(last_at)
            ),
            subject_id,
        )
        for session_id, day, kind, started_at, ended_at, last_at, subject_id in rows
    ]


def _readings(
    connection: sqlite3.Connection, since: date | None
) -> list[tuple[date, int, int]]:
    """The free readings since a day, as the sessions: (day, seconds, subject)."""
    rows = connection.execute(
        "SELECT g.day, g.seconds, r.subject_id FROM reading g"
        " JOIN resource r ON r.id = g.resource_id"
        " WHERE g.day >= ? ORDER BY g.id",
        ((since or date.min).isoformat(),),
    )
    return [
        (date.fromisoformat(day), seconds, subject) for day, seconds, subject in rows
    ]


def _moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


def _marks(values: Sequence[object]) -> str:
    return ", ".join("?" * len(values))
