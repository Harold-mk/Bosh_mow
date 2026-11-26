"""The days of the evaluations (R19, R20, R24, T7) and how they are announced (R27)."""

from datetime import date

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

EXAM = date(2027, 1, 15)  # the exam date of the subject
CREATED = date(2026, 11, 24)  # the day the subject was created


def test_r20_the_final_exam_is_a_week_before_the_exam() -> None:
    assert final_day(EXAM) == date(2027, 1, 8)


def test_r20_the_midterm_is_halfway_between_the_creation_and_the_final() -> None:
    assert midterm_day(CREATED, EXAM) == date(2026, 12, 16)  # 45 days, then 22


def test_r20_no_midterm_when_the_final_is_less_than_two_weeks_away() -> None:
    assert midterm_day(date(2026, 12, 26), EXAM) is None  # 13 days before the final
    assert midterm_day(date(2026, 12, 25), EXAM) == date(2027, 1, 1)  # 7 days each side


def test_r20_r24_the_retake_and_the_retests_follow_the_final() -> None:
    taken = date(2027, 1, 8)

    assert retake_day(taken) == date(2027, 1, 12)  # 3 to 5 days after: 4
    assert retest_days(taken) == (date(2027, 2, 7), date(2027, 4, 8))  # 30, 90 days


def test_a_chapter_is_evaluated_two_days_after_its_last_notion_is_studied() -> None:
    assert chapter_day([date(2026, 12, 3), date(2026, 12, 1)]) == date(2026, 12, 5)
    assert chapter_day([date(2026, 12, 1), None]) is None  # a notion is left to study
    assert chapter_day([]) is None


def test_r19_a_failed_chapter_is_evaluated_again_three_days_later() -> None:
    assert chapter_retake_day(date(2026, 12, 5)) == date(2026, 12, 8)


def test_t7_an_evaluation_is_composed_two_days_before_its_day() -> None:
    day = date(2026, 12, 16)

    assert not to_compose(day, date(2026, 12, 13))
    assert to_compose(day, date(2026, 12, 14))
    assert to_compose(day, date(2026, 12, 20))  # its day is past: at once


def test_r27_an_evaluation_is_never_announced_in_the_past() -> None:
    today = date(2026, 12, 16)

    assert shown_day(date(2026, 12, 20), ready=False, today=today) == date(2026, 12, 20)
    assert shown_day(date(2026, 12, 20), ready=True, today=today) == date(2026, 12, 20)
    assert shown_day(date(2026, 12, 10), ready=True, today=today) == today  # to take
    # Not composed in time, Claude away: moved to the next day, again and again (T7).
    assert shown_day(today, ready=False, today=today) == date(2026, 12, 17)
    assert shown_day(date(2026, 12, 10), ready=False, today=today) == date(2026, 12, 17)
