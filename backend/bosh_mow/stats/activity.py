"""The study time, the periods of the statistics, the most fragile moment and the
reviews to come of a session report, from the history alone (R28)."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from bosh_mow.study.days import SessionKind

# What study time is made of: the sessions, and free reading (R37), which never makes
# the day successful (R26).
TimeKind = SessionKind | Literal["reading"]

type Period = Literal["four_weeks", "all"]  # 4 semaines, depuis le début

FOUR_WEEKS = 28  # days, today included
FRAGILE_FROM = 3  # wanderings: under, no moment stands out
WEEK = 7  # days: within, the reviews to come are shown day by day


@dataclass(frozen=True)
class Sitting:
    """A session or a free reading, as its time counts."""

    day: date  # the local calendar day it counts for
    kind: TimeKind
    seconds: int


@dataclass(frozen=True)
class StudyTime:
    """The minutes of a day: the daily queue, the new notions and free reading."""

    review: int
    notions: int
    reading: int = 0

    @property
    def total(self) -> int:
        return self.review + self.notions + self.reading


@dataclass(frozen=True)
class SubjectTime:
    """A session, as its time is shared between the subjects."""

    seconds: int
    notion_subject: int | None  # a notion or a reading: all its time to its subject
    answering: Mapping[int, int]  # the daily queue: the seconds answering, by subject


@dataclass(frozen=True)
class Due:
    """Questions of a session coming back: on a day of the week to come, or in about a
    number of weeks."""

    day: date | None
    weeks: int | None
    count: int
    priority: int  # of them, the mistakes made while sure (R10)


def session_seconds(
    started_at: datetime, ended_at: datetime | None, last_answer_at: datetime | None
) -> int:
    """How long a session lasted: until its end, or until its last answer when the app
    was closed first; nothing if it was closed before any answer."""
    end = ended_at or last_answer_at or started_at
    return max(0, int((end - started_at).total_seconds()))


def study_minutes(sittings: Iterable[Sitting]) -> dict[date, StudyTime]:
    """The study time of each day with a session or a reading, reviews, new notions
    and reading apart."""
    seconds: defaultdict[date, dict[TimeKind, int]] = defaultdict(
        lambda: {"queue": 0, "notion": 0, "reading": 0}
    )
    for sitting in sittings:
        seconds[sitting.day][sitting.kind] += sitting.seconds
    return {
        day: StudyTime(
            of_day["queue"] // 60, of_day["notion"] // 60, of_day["reading"] // 60
        )
        for day, of_day in seconds.items()
    }


def time_by_subject(sessions: Iterable[SubjectTime]) -> dict[int, int]:
    """The seconds of study of each subject: a notion's to its subject; the daily
    queue mixes the subjects (R9), so its time is shared as the time spent answering."""
    seconds: defaultdict[int, int] = defaultdict(int)
    for session in sessions:
        if session.notion_subject is not None:
            seconds[session.notion_subject] += session.seconds
            continue
        answering = sum(session.answering.values())
        if not answering:  # no answer, or none that took a second
            continue
        for subject_id, spent in session.answering.items():
            seconds[subject_id] += session.seconds * spent // answering
    return dict(seconds)


def period_start(period: Period, first_day: date | None, today: date) -> date:
    """The first day of a period: 4 weeks ending today, or the first day of study."""
    if period == "four_weeks":
        return today - timedelta(days=FOUR_WEEKS - 1)
    return first_day or today


def fragile_hour(times: Iterable[datetime]) -> int | None:
    """The hour of the day (local times given) when the mind wandered most often, the
    earliest of a tie; None under 3 wanderings."""
    hours = Counter(time.hour for time in times)
    if sum(hours.values()) < FRAGILE_FROM:
        return None
    most = max(hours.values())
    return min(hour for hour, count in hours.items() if count == most)


def next_reviews(dues: Iterable[tuple[date, bool]], today: date) -> list[Due]:
    """When the questions of a session come back, from their due day and whether each
    is a mistake made while sure: day by day within a week, then by week."""
    by_day: defaultdict[date, list[bool]] = defaultdict(list)
    by_week: defaultdict[int, list[bool]] = defaultdict(list)
    for day, priority in dues:
        days = max((day - today).days, 0)  # due again today, or overdue: today
        if days <= WEEK:
            by_day[today + timedelta(days=days)].append(priority)
        else:
            by_week[-(-days // WEEK)].append(priority)  # 8 to 14 days: in 2 weeks
    return [Due(day, None, len(of), sum(of)) for day, of in sorted(by_day.items())] + [
        Due(None, weeks, len(of), sum(of)) for weeks, of in sorted(by_week.items())
    ]
