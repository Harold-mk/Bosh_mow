"""The timetable of the evenings (R36): what an evening holds within the time of its
day (R11), which notions go to which evening, counted back from the exam dates, and
what an evening gone shows: what was done, or its daily queue missed, without any
lateness counted (R27). Nothing is stored: the evenings to come are computed again on
each display, from what is left to study."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from fractions import Fraction
from math import ceil
from typing import Literal

QUEUE_MINUTES = 15  # the daily queue, the minimum session (R12)
NOTION_MINUTES = 30  # a notion: pretests, reading, test and exercises (R13, R14)
PAUSE_MINUTES = 5  # the fixed pause after a notion or an evaluation (R15)
PAGES_PER_NOTION = 6  # a notion is read in 10 minutes at most, about 6 pages (T1)

SlotKind = Literal["evaluation", "queue", "notion", "pause"]
SlotState = Literal["planned", "done", "missed"]


@dataclass(frozen=True)
class Evening:
    start: int  # minutes after midnight
    minutes: int  # the time of the day (R11)


@dataclass(frozen=True)
class Evenings:
    weekday: Evening
    weekend: Evening

    def of(self, day: date) -> Evening:
        return self.weekend if day.weekday() >= 5 else self.weekday


@dataclass(frozen=True)
class Topic:
    """A notion to study: one already cut, or one of a chapter not cut yet."""

    subject_id: int
    chapter_number: int
    notion_id: int | None  # None: its chapter is not cut into notions yet
    number: int | None
    title: str | None


@dataclass(frozen=True)
class Course:
    """What is left to study in a subject, in the order of the course, and the day of
    its final exam, before which it should be studied."""

    subject_id: int
    final: date
    topics: tuple[Topic, ...]


@dataclass(frozen=True)
class Slot:
    start: int  # minutes after midnight
    minutes: int
    kind: SlotKind
    topic: Topic | None = None  # the notion of a notion slot
    evaluation: int | None = None  # the evaluation of the day, by its rank
    state: SlotState = "planned"


@dataclass(frozen=True)
class Done:
    """What today already holds."""

    queue: bool = False  # the minimum session is done (R26)
    notions: Sequence[Topic] = ()  # studied today, in their order
    evaluations: Collection[int] = field(default_factory=frozenset)  # by rank
    back: bool = False  # the first day back after an absence: the minimum only (R27)


def chapter_topics(subject_id: int, chapter_number: int, pages: int) -> list[Topic]:
    """The notions of a chapter not cut yet: one for every 6 pages, at least one."""
    count = max(1, ceil(pages / PAGES_PER_NOTION))
    return [Topic(subject_id, chapter_number, None, None, None)] * count


def evening(start: int, budget: int, evaluations: Sequence[int] = ()) -> list[Slot]:
    """An evening from its start: the evaluations of the day, each followed by a
    pause, the daily queue, then notions with a pause between two, as long as a whole
    one fits within the time of the day. The evaluations and the daily queue are
    always there."""
    slots: list[Slot] = []
    clock = start

    def add(kind: SlotKind, minutes: int, rank: int | None = None) -> None:
        nonlocal clock
        slots.append(Slot(clock, minutes, kind, evaluation=rank))
        clock += minutes

    for rank, minutes in enumerate(evaluations):
        add("evaluation", minutes, rank)
        add("pause", PAUSE_MINUTES)
    add("queue", QUEUE_MINUTES)
    end = start + budget
    if clock + NOTION_MINUTES <= end:
        add("notion", NOTION_MINUTES)
        while clock + PAUSE_MINUTES + NOTION_MINUTES <= end:
            add("pause", PAUSE_MINUTES)
            add("notion", NOTION_MINUTES)
    return slots


def plan(
    today: date,
    last: date,
    evenings: Evenings,
    evaluations: Mapping[date, Sequence[int]],
    courses: Sequence[Course],
    done: Done | None = None,
) -> dict[date, list[Slot]]:
    """The evenings from today to the last day. Each notion slot goes to the subject
    furthest behind: the one with the most notions left per day before its final.
    Today keeps what it already holds; the first day back after an absence holds the
    minimum session only (R27)."""
    done = done or Done()
    left = {course.subject_id: list(course.topics) for course in courses}
    days: dict[date, list[Slot]] = {}
    day = today
    while day <= last:
        times = evenings.of(day)
        slots = evening(times.start, times.minutes, evaluations.get(day, ()))
        if day == today:
            slots = _today(slots, done)
        # The first day back holds no new notion: its free slots get none (R27).
        given = () if day == today and done.back else courses
        days[day] = _with_topics(slots, day, given, left)
        day += timedelta(days=1)
    return days


def past_evening(start: int, done: Sequence[Slot], successful: bool) -> list[Slot]:
    """An evening gone: what was done, at its hour; without the minimum session, its
    daily queue missed, at the start of the evening or after what took its hour (R26,
    R27)."""
    slots = sorted(done, key=lambda slot: slot.start)
    if not successful:
        missed = start
        for slot in slots:
            if (
                slot.start < missed + QUEUE_MINUTES
                and missed < slot.start + slot.minutes
            ):
                missed = slot.start + slot.minutes
        slots.append(Slot(missed, QUEUE_MINUTES, "queue", state="missed"))
        slots.sort(key=lambda slot: slot.start)
    return slots


def _today(slots: list[Slot], done: Done) -> list[Slot]:
    """Today's evening with what is done marked: the notions studied take the first
    notion slots."""
    studied = list(done.notions)
    marked = []
    for slot in slots:
        if slot.kind == "evaluation" and slot.evaluation in done.evaluations:
            slot = replace(slot, state="done")
        elif slot.kind == "queue" and done.queue:
            slot = replace(slot, state="done")
        elif slot.kind == "notion" and studied:
            slot = replace(slot, topic=studied.pop(0), state="done")
        marked.append(slot)
    return marked


def _with_topics(
    slots: list[Slot],
    day: date,
    courses: Sequence[Course],
    left: dict[int, list[Topic]],
) -> list[Slot]:
    """Give each notion slot still free a notion, from the subject furthest behind;
    a slot left without one goes, with the pause before it."""
    given: list[Slot] = []
    for slot in slots:
        if slot.kind == "notion" and slot.topic is None:
            course = _furthest_behind(day, courses, left)
            if course is None:
                if given and given[-1].kind == "pause":
                    given.pop()
                continue
            slot = replace(slot, topic=left[course.subject_id].pop(0))
        given.append(slot)
    return given


def by_urgency(day: date, courses: Sequence[Course]) -> list[Course]:
    """The subjects with notions left, the furthest behind its final first."""
    return sorted(
        (course for course in courses if course.topics),
        key=lambda course: _urgency(day, course, len(course.topics)),
        reverse=True,
    )


def _furthest_behind(
    day: date, courses: Sequence[Course], left: Mapping[int, list[Topic]]
) -> Course | None:
    behind = [course for course in courses if left[course.subject_id]]
    if not behind:
        return None
    return max(
        behind, key=lambda course: _urgency(day, course, len(left[course.subject_id]))
    )


def _urgency(day: date, course: Course, left: int) -> tuple[Fraction, int, int]:
    """How far behind its final a subject is: its notions left per day before its
    final, a final already past counting as one day left. On a tie, the closest final
    first."""
    days = max(1, (course.final - day).days)
    return (Fraction(left, days), -course.final.toordinal(), -course.subject_id)
