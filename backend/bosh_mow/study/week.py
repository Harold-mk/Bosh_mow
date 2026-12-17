"""The evenings of the Planning screen (R36), and the next ones that the home screen and
the report announce: those gone read from the history, today with what is already
done, those to come computed from what is left to study and from the evaluations
announced. Nothing is stored: changing an hour or a duration changes them at once."""

import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from bosh_mow.exams.formats import Kind
from bosh_mow.exams.planning import evaluations_to_come
from bosh_mow.settings import Settings, get_settings
from bosh_mow.stats.activity import session_seconds
from bosh_mow.study.days import after_absence, successful_days
from bosh_mow.study.repository import courses_left, day_sessions
from bosh_mow.study.timetable import (
    Done,
    Evening,
    Evenings,
    Slot,
    SlotKind,
    SlotState,
    Topic,
    past_evening,
    plan,
)

MAX_DAYS = 42  # six weeks at most in one request
DEFAULT = Settings(90, 180, "", "")  # before the first launch is completed


@dataclass(frozen=True)
class SlotView:
    """A slot as the planning shows it: its hour, its kind, its subject, its length."""

    start: int  # minutes after midnight
    minutes: int
    kind: SlotKind
    state: SlotState
    subject: str | None = None
    chapter_number: int | None = None
    chapter_title: str | None = None
    notion_id: int | None = None  # None: its chapter is not cut into notions yet
    notion_number: int | None = None
    notion_title: str | None = None
    evaluation_id: int | None = None  # None until its composition is asked
    evaluation_kind: Kind | None = None
    attempt: int | None = None  # of an evaluation


@dataclass(frozen=True)
class EveningView:
    day: date
    slots: list[SlotView]


@dataclass(frozen=True)
class _Taking:
    """An evaluation of an evening: to come, with its length; or handed in, with its
    hour and how long it was taken."""

    id: int | None
    subject_id: int
    kind: Kind
    attempt: int
    chapter_number: int | None
    minutes: int
    start: int = 0  # handed in: when it was started, in minutes after midnight


def evenings_between(
    connection: sqlite3.Connection, first: date, last: date, today: date
) -> list[EveningView]:
    """The evenings from the first day to the last: gone, today, or to come."""
    if last < first or (last - first).days >= MAX_DAYS:
        raise ValueError(f"De 1 à {MAX_DAYS} jours à la fois.")
    settings = get_settings(connection) or DEFAULT
    evenings = Evenings(
        Evening(settings.weekday_start, settings.weekday_minutes),
        Evening(settings.weekend_start, settings.weekend_minutes),
    )
    names = dict(connection.execute("SELECT id, name FROM subject").fetchall())
    titles = {
        (subject_id, number): title
        for subject_id, number, title in connection.execute(
            "SELECT subject_id, number, title FROM chapter"
        )
    }
    sessions = day_sessions(connection)
    successful = successful_days(sessions)
    first_study = min((session.day for session in sessions), default=None)
    # What is done: on the days gone asked, and today, which the days to come follow.
    since, until = min(first, today), min(last, today)
    done, studied = _sessions_done(connection, since, until)
    handed_in = _handed_in(connection, since, until)

    found: dict[date, tuple[list[Slot], list[_Taking]]] = {}
    day = first
    while day < today and day <= last:
        takings = handed_in[day]
        slots = done[day] + [
            Slot(t.start, t.minutes, "evaluation", evaluation=rank, state="done")
            for rank, t in enumerate(takings)
        ]
        # Nothing is missed before the first day of study.
        counted = first_study is not None and day >= first_study
        successful_day = day in successful or not counted
        found[day] = (
            past_evening(evenings.of(day).start, slots, successful_day),
            takings,
        )
        day += timedelta(days=1)
    if last >= today:
        to_come: defaultdict[date, list[_Taking]] = defaultdict(list)
        to_come[today] = list(handed_in[today])
        for upcoming in evaluations_to_come(connection, today):
            to_come[upcoming.day].append(
                _Taking(
                    upcoming.id,
                    upcoming.subject_id,
                    upcoming.kind,
                    upcoming.attempt,
                    upcoming.chapter_number,
                    upcoming.minutes,
                )
            )
        today_done = Done(
            queue=today in successful,
            notions=studied[today],
            evaluations=set(range(len(handed_in[today]))),
            back=after_absence(successful, first_study, today),
        )
        planned = plan(
            today,
            last,
            evenings,
            {day: [t.minutes for t in takings] for day, takings in to_come.items()},
            courses_left(connection),
            today_done,
        )
        for day, slots in planned.items():
            if day >= first:
                found[day] = (slots, to_come[day])
    return [
        EveningView(day, [_view(slot, takings, names, titles) for slot in slots])
        for day, (slots, takings) in sorted(found.items())
    ]


def _sessions_done(
    connection: sqlite3.Connection, first: date, last: date
) -> tuple[defaultdict[date, list[Slot]], defaultdict[date, list[Topic]]]:
    """The sessions completed on these days, at their hour: their slots, and the
    notions studied in their order."""
    slots: defaultdict[date, list[Slot]] = defaultdict(list)
    studied: defaultdict[date, list[Topic]] = defaultdict(list)
    rows = connection.execute(
        """
        SELECT s.day, s.kind, s.started_at, s.ended_at,
               (SELECT MAX(answered_at) FROM answer WHERE session_id = s.id),
               c.subject_id, c.number, n.id, n.number, n.title
        FROM study_session s
        LEFT JOIN notion n ON n.id = s.notion_id
        LEFT JOIN chapter c ON c.id = n.chapter_id
        WHERE s.completed = 1 AND s.day BETWEEN ? AND ?
        ORDER BY s.id
        """,
        (first.isoformat(), last.isoformat()),
    )
    for day, kind, started, ended, last_at, subject_id, *notion in rows:
        moment = datetime.fromisoformat(started)
        seconds = session_seconds(
            moment,
            datetime.fromisoformat(ended) if ended else None,
            datetime.fromisoformat(last_at) if last_at else None,
        )
        topic = Topic(subject_id, *notion) if subject_id is not None else None
        on = date.fromisoformat(day)
        slots[on].append(
            Slot(_minute(moment), max(1, seconds // 60), kind, topic, state="done")
        )
        if topic is not None:
            studied[on].append(topic)
    return slots, studied


def _handed_in(
    connection: sqlite3.Connection, first: date, last: date
) -> defaultdict[date, list[_Taking]]:
    """The evaluations started on these days and handed in, at their hour."""
    found: defaultdict[date, list[_Taking]] = defaultdict(list)
    rows = connection.execute(
        """
        SELECT e.id, e.subject_id, e.kind, e.attempt, c.number, e.minutes,
               e.started_at, e.handed_in_at
        FROM evaluation e LEFT JOIN chapter c ON c.id = e.chapter_id
        WHERE e.handed_in_at IS NOT NULL
          AND date(e.started_at, 'localtime') BETWEEN ? AND ?
        ORDER BY e.started_at
        """,
        (first.isoformat(), last.isoformat()),
    )
    for (
        evaluation_id,
        subject_id,
        kind,
        attempt,
        number,
        minutes,
        started,
        ended,
    ) in rows:
        start = datetime.fromisoformat(started)
        taken = int((datetime.fromisoformat(ended) - start).total_seconds()) // 60
        found[start.astimezone().date()].append(
            _Taking(
                evaluation_id,
                subject_id,
                kind,
                attempt,
                number,
                min(minutes, max(1, taken)),
                _minute(start),
            )
        )
    return found


def _minute(moment: datetime) -> int:
    """The local hour of a moment, in minutes after midnight."""
    local = moment.astimezone()
    return local.hour * 60 + local.minute


def _view(
    slot: Slot,
    takings: list[_Taking],
    names: dict[int, str],
    titles: dict[tuple[int, int], str],
) -> SlotView:
    if slot.topic is not None:
        topic = slot.topic
        return SlotView(
            slot.start,
            slot.minutes,
            slot.kind,
            slot.state,
            names.get(topic.subject_id),
            topic.chapter_number,
            titles.get((topic.subject_id, topic.chapter_number)),
            topic.notion_id,
            topic.number,
            topic.title,
        )
    if slot.evaluation is not None:
        taking = takings[slot.evaluation]
        return SlotView(
            slot.start,
            slot.minutes,
            slot.kind,
            slot.state,
            names.get(taking.subject_id),
            taking.chapter_number,
            titles.get((taking.subject_id, taking.chapter_number or 0)),
            evaluation_id=taking.id,
            evaluation_kind=taking.kind,
            attempt=taking.attempt,
        )
    return SlotView(slot.start, slot.minutes, slot.kind, slot.state)
