"""The figures each screen shows, computed on demand from the history (R28): the
Statistiques page, the study days of Accueil, the key figures of a subject (S9) and the
report of a session."""

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Self

from bosh_mow.stats.activity import (
    Due,
    Period,
    Sitting,
    StudyTime,
    fragile_hour,
    next_reviews,
    period_start,
    study_minutes,
    time_by_subject,
)
from bosh_mow.stats.calibration import CONFIDENCES, calibration, calibration_sentence
from bosh_mow.stats.mastery import (
    Answered,
    Rate,
    SubjectMastery,
    retention,
    subject_mastery,
)
from bosh_mow.stats.repository import (
    NotionTest,
    active_subjects,
    answers,
    answers_by_kind,
    chapter_progress,
    dues,
    first_study_day,
    notion_tests,
    sittings,
    subject_times,
    thoughts_noted,
    wanderings,
)
from bosh_mow.study.days import successful_days
from bosh_mow.study.repository import Confidence, day_sessions, minutes_studied


@dataclass(frozen=True)
class RateView:
    right: int
    given: int
    percent: int  # rounded down

    @classmethod
    def of(cls, rate: Rate) -> Self:
        return cls(rate.right, rate.given, rate.percent)


@dataclass(frozen=True)
class MasteryView:
    percent: int  # each chapter weighs its pages; one not cut yet counts nothing
    mastered: int  # notions mastered (R29)
    notions: int  # those of the chapters cut so far
    chapters_cut: int
    chapters: int
    reached: bool  # 80 % once every chapter is cut

    @classmethod
    def of(cls, mastery: SubjectMastery) -> Self:
        return cls(
            mastery.percent,
            mastery.mastered,
            mastery.notions,
            mastery.chapters_cut,
            mastery.chapters,
            mastery.reached,
        )


@dataclass(frozen=True)
class CalibrationLine:
    confidence: Confidence
    right: int
    given: int
    percent: int


@dataclass(frozen=True)
class SubjectLine:
    id: int
    name: str
    mastery: MasteryView
    answers: RateView  # over the period
    minutes: int  # over the period


@dataclass(frozen=True)
class Statistics:
    """The Statistiques page, over a period."""

    period: Period
    first_day: date
    days: int  # in the period, today included
    minutes: int
    successful_days: int  # the minimum session done (R26)
    answers: RateView
    subjects: list[SubjectLine]  # the closest exam first
    calibration: list[CalibrationLine]
    calibration_sentence: str
    wanderings: int  # "J'ai décroché" (R18)
    thoughts: int  # put in the parking (R17)
    fragile_hour: int | None  # the hour when the mind wandered most often


@dataclass(frozen=True)
class StudyDay:
    day: date
    review: int  # minutes of daily queue
    notions: int  # minutes of new notions
    reading: int  # minutes of free reading (R37)
    successful: bool  # the minimum session done (R26), never by reading


@dataclass(frozen=True)
class SubjectFigures:
    """The key figures of a subject (S9), since its start."""

    mastery: MasteryView
    retention: RateView  # right answers to questions asked again after 7 days or more
    minutes: int
    calibration: list[CalibrationLine]


@dataclass(frozen=True)
class NotionStudied:
    id: int
    subject: str
    chapter_number: int
    number: int  # in its chapter
    title: str
    test: RateView  # its questions answered in the session, its pretests aside

    @classmethod
    def of(cls, notion: NotionTest) -> Self:
        return cls(
            notion.id,
            notion.subject,
            notion.chapter_number,
            notion.number,
            notion.title,
            RateView.of(notion.test),
        )


@dataclass(frozen=True)
class SessionReport:
    """The report of a sitting: the daily queue, then the notions studied after it."""

    minutes: int
    queue_answers: int
    notion_answers: int
    answers: RateView
    notions: list[NotionStudied]
    calibration: list[CalibrationLine]
    next_reviews: list[Due]  # when its questions come back
    wanderings: int
    today_minutes: int  # toward the minimum of the day
    minimum_done: bool  # the day is successful (R26)
    successful_days: int  # since the start


def statistics(
    connection: sqlite3.Connection, period: Period, today: date
) -> Statistics:
    """The Statistiques page over 4 weeks, or since the first day of study."""
    start = period_start(period, first_study_day(connection), today)
    given = answers(connection, since=start)
    studied = sittings(connection, since=start)
    successful = successful_days(day_sessions(connection))
    seconds = time_by_subject(subject_times(connection, since=start))
    subjects = [
        SubjectLine(
            subject_id,
            name,
            MasteryView.of(subject_mastery(chapter_progress(connection, subject_id))),
            RateView.of(_rate(answers(connection, since=start, subject_id=subject_id))),
            seconds.get(subject_id, 0) // 60,
        )
        for subject_id, name in active_subjects(connection)
    ]
    lines = calibration(given)
    wandered = wanderings(connection, since=start)
    return Statistics(
        period,
        start,
        (today - start).days + 1,
        _minutes(studied),
        sum(1 for day in successful if start <= day <= today),
        RateView.of(_rate(given)),
        subjects,
        _lines(lines),
        calibration_sentence(lines),
        len(wandered),
        thoughts_noted(connection, start),
        fragile_hour(wandered),
    )


def study_days(connection: sqlite3.Connection) -> list[StudyDay]:
    """Every day with study time or done (R26), the oldest first: the regularity grid
    and the charts of study time."""
    minutes = study_minutes(sittings(connection))
    successful = successful_days(day_sessions(connection))
    none = StudyTime(0, 0)
    return [
        StudyDay(
            day,
            minutes.get(day, none).review,
            minutes.get(day, none).notions,
            minutes.get(day, none).reading,
            day in successful,
        )
        for day in sorted(set(minutes) | successful)
    ]


def subject_figures(connection: sqlite3.Connection, subject_id: int) -> SubjectFigures:
    """The key figures of a subject since its start (S9)."""
    given = answers(connection, subject_id=subject_id)
    seconds = time_by_subject(subject_times(connection)).get(subject_id, 0)
    return SubjectFigures(
        MasteryView.of(subject_mastery(chapter_progress(connection, subject_id))),
        RateView.of(retention(given)),
        seconds // 60,
        _lines(calibration(given)),
    )


def session_report(
    connection: sqlite3.Connection, session_ids: Sequence[int], today: date
) -> SessionReport:
    """The report of the sessions of a sitting: the daily queue and the notions."""
    given = answers(connection, session_ids=session_ids)
    queue, notion = answers_by_kind(connection, session_ids)
    successful = successful_days(day_sessions(connection))
    return SessionReport(
        _minutes(sittings(connection, session_ids=session_ids)),
        queue,
        notion,
        RateView.of(_rate(given)),
        [NotionStudied.of(test) for test in notion_tests(connection, session_ids)],
        _lines(calibration(given)),
        next_reviews(dues(connection, session_ids), today),
        len(wanderings(connection, session_ids=session_ids)),
        minutes_studied(connection, today),
        today in successful,
        len(successful),
    )


def _rate(given: Iterable[Answered]) -> Rate:
    listed = list(given)
    return Rate(sum(answer.correct for answer in listed), len(listed))


def _minutes(studied: Iterable[Sitting]) -> int:
    """The minutes of some sessions, their seconds added before rounding down: a few
    short sessions count, as they do in the time of their subject."""
    return sum(sitting.seconds for sitting in studied) // 60


def _lines(lines: Mapping[Confidence, Rate]) -> list[CalibrationLine]:
    return [
        CalibrationLine(confidence, rate.right, rate.given, rate.percent)
        for confidence in CONFIDENCES
        if (rate := lines.get(confidence)) is not None
    ]
