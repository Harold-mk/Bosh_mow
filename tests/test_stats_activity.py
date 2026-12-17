"""Tests of the study time, the periods, the most fragile moment and the reviews to come
of a session report, from the history alone (R28)."""

from datetime import UTC, date, datetime, timedelta

from bosh_mow.stats.activity import (
    Due,
    Sitting,
    StudyTime,
    SubjectTime,
    fragile_hour,
    next_reviews,
    period_start,
    session_seconds,
    study_minutes,
    time_by_subject,
)

TODAY = date(2026, 12, 17)
START = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)


def after(minutes: int) -> datetime:
    return START + timedelta(minutes=minutes)


def test_a_session_lasts_from_its_start_to_its_end() -> None:
    assert session_seconds(START, after(15), after(12)) == 900


def test_a_session_cut_by_closing_the_app_lasts_until_its_last_answer() -> None:
    assert session_seconds(START, None, after(12)) == 720


def test_a_session_cut_before_any_answer_counts_nothing() -> None:
    assert session_seconds(START, None, None) == 0


def test_the_study_time_of_each_day_splits_reviews_and_new_notions() -> None:
    yesterday = TODAY - timedelta(days=1)
    sittings = [
        Sitting(TODAY, "queue", 900),
        Sitting(TODAY, "notion", 1800),
        Sitting(TODAY, "queue", 70),
        Sitting(yesterday, "notion", 600),
    ]

    minutes = study_minutes(sittings)

    assert minutes == {TODAY: StudyTime(16, 30), yesterday: StudyTime(0, 10)}
    assert minutes[TODAY].total == 46


def test_four_weeks_end_today() -> None:
    assert period_start("four_weeks", date(2026, 9, 1), TODAY) == date(2026, 11, 20)


def test_since_the_start_begins_on_the_first_day_of_study() -> None:
    assert period_start("all", date(2026, 9, 1), TODAY) == date(2026, 9, 1)
    assert period_start("all", None, TODAY) == TODAY


def test_the_most_fragile_moment_is_the_hour_with_the_most_wanderings() -> None:
    times = [after(130), after(170), after(185), after(10)]

    assert fragile_hour(times) == 20


def test_a_tie_gives_the_earliest_hour() -> None:
    assert fragile_hour([after(0), after(30), after(180), after(190)]) == 18


def test_under_3_wanderings_there_is_no_fragile_moment() -> None:
    assert fragile_hour([after(130), after(170)]) is None


def test_the_reviews_to_come_day_by_day_within_a_week_then_by_week() -> None:
    def due(days: int, priority: bool = False) -> tuple[date, bool]:
        return TODAY + timedelta(days=days), priority

    dues = [due(1), due(1, True), due(2), due(7), due(8), due(12, True), due(15)]

    assert next_reviews(dues, TODAY) == [
        Due(TODAY + timedelta(days=1), None, 2, 1),
        Due(TODAY + timedelta(days=2), None, 1, 0),
        Due(TODAY + timedelta(days=7), None, 1, 0),
        Due(None, 2, 2, 1),
        Due(None, 3, 1, 0),
    ]


def test_a_question_due_again_today_is_counted_today() -> None:
    assert next_reviews([(TODAY, False), (TODAY - timedelta(days=1), True)], TODAY) == [
        Due(TODAY, None, 2, 1)
    ]


def test_the_time_of_a_notion_goes_to_the_subject_of_the_notion() -> None:
    assert time_by_subject([SubjectTime(1800, 1, {1: 200, 2: 60})]) == {1: 1800}


def test_r9_the_time_of_the_queue_is_shared_as_the_time_spent_answering() -> None:
    sessions = [SubjectTime(900, None, {1: 100, 2: 200}), SubjectTime(600, 2, {})]

    assert time_by_subject(sessions) == {1: 300, 2: 1200}


def test_a_queue_without_answers_gives_time_to_no_subject() -> None:
    assert time_by_subject([SubjectTime(300, None, {})]) == {}
