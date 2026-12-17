"""Tests of the mastery of the notions (R29) and of the retention, from the history of
the answers alone (R28)."""

from datetime import date, timedelta

from bosh_mow.stats.mastery import Answered, Rate, mastered_notions, proven, retention

DAY0 = date(2026, 11, 2)


def on(days: int, question_id: int = 1, correct: bool = True) -> Answered:
    return Answered(question_id, DAY0 + timedelta(days=days), correct, "sure")


def test_r29_a_question_right_7_days_after_its_previous_answer_is_proven() -> None:
    assert proven([on(0), on(7)]) == {1}


def test_r29_6_days_are_not_enough() -> None:
    assert proven([on(0), on(6)]) == set()


def test_r29_a_first_answer_right_proves_nothing() -> None:
    assert proven([on(0)]) == set()


def test_r29_the_interval_runs_from_the_previous_answer_even_a_wrong_one() -> None:
    assert proven([on(0), on(7, correct=False), on(10)]) == set()
    assert proven([on(0), on(7, correct=False), on(14)]) == {1}


def test_r29_a_wrong_answer_after_7_days_is_no_proof() -> None:
    assert proven([on(0), on(9, correct=False)]) == set()


def test_r29_once_proven_a_question_stays_proven() -> None:
    assert proven([on(0), on(7), on(8, correct=False)]) == {1}


def test_the_answers_may_come_in_any_order() -> None:
    assert proven([on(7, 2), on(7), on(0, 2), on(0)]) == {1, 2}


def test_r29_a_notion_is_mastered_when_all_its_questions_are_proven() -> None:
    questions = {10: [1, 2], 20: [3, 4], 30: []}

    assert mastered_notions(questions, {1, 2, 3}) == {10}


def test_the_retention_counts_the_answers_given_7_days_after_the_previous() -> None:
    answers = [
        on(0),
        on(8, correct=False),
        on(16),
        on(0, 2),
        on(2, 2),  # 2 days after: not a test of the memory
    ]

    assert retention(answers) == Rate(1, 2)


def test_a_rate_is_rounded_down_and_is_0_without_answers() -> None:
    assert Rate(6, 7).percent == 85
    assert Rate(0, 0).percent == 0
