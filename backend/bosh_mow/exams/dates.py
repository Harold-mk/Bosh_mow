"""The days of the evaluations, computed from the exam date of their subject so that
they follow it when it changes (R20): the final exam, the mid-term, the retake, the
retests (R24); and for a chapter, from the study of its notions (R19).

There is no hour before the planning: an evaluation can be taken all day long from its
day on, and it is never announced in the past (R27).
"""

from collections.abc import Sequence
from datetime import date, timedelta

FINAL_BEFORE_EXAM = timedelta(days=7)  # R20
MIDTERM_SPAN = timedelta(days=14)  # shorter between creation and final: no mid-term
RETAKE_AFTER_FINAL = timedelta(days=4)  # R20: 3 to 5 days
RETESTS_AFTER_FINAL = (timedelta(days=30), timedelta(days=90))  # R24
CHAPTER_AFTER_STUDY = timedelta(days=2)  # after the study of its last notion
CHAPTER_RETAKE_AFTER = timedelta(days=3)  # after a chapter evaluation under 80 % (R19)
COMPOSED_BEFORE = timedelta(days=2)  # T7: ready even if Claude is away on the day


def final_day(exam: date) -> date:
    """The final exam: a week before the exam date of the subject (R20)."""
    return exam - FINAL_BEFORE_EXAM


def midterm_day(created: date, exam: date) -> date | None:
    """The short mid-term exam: halfway between the creation of the subject and its
    final exam (R20); none when they are less than two weeks apart."""
    span = final_day(exam) - created
    if span < MIDTERM_SPAN:
        return None
    return created + timedelta(days=span.days // 2)


def retake_day(final_taken: date) -> date:
    """The retake of the final exam, held if an objective is not acquired (R20)."""
    return final_taken + RETAKE_AFTER_FINAL


def retest_days(final_taken: date) -> tuple[date, date]:
    """The short retests, a month and three months after the final exam (R24)."""
    month, months = RETESTS_AFTER_FINAL
    return final_taken + month, final_taken + months


def chapter_day(studied: Sequence[date | None]) -> date | None:
    """The evaluation of a chapter: two days after the study of its last notion; None
    while a notion is left to study."""
    if not studied or None in studied:
        return None
    return max(day for day in studied if day is not None) + CHAPTER_AFTER_STUDY


def chapter_retake_day(graded: date) -> date:
    """The new evaluation of a chapter under 80 %, on its notions missed (R19)."""
    return graded + CHAPTER_RETAKE_AFTER


def to_compose(day: date, today: date) -> bool:
    """Whether an evaluation is composed now: two days before its day, or at once when
    its day is closer (T7)."""
    return today >= day - COMPOSED_BEFORE


def shown_day(day: date, ready: bool, today: date) -> date:
    """The day an evaluation is announced for, never in the past (R27): an evaluation
    ready whose day has come is for today; one not composed in time moves to the next
    day (T7)."""
    if ready or day > today:
        return max(day, today)
    return today + timedelta(days=1)
