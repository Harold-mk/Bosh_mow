"""Tests of the mastery of the notions (R29) and of the retention, from the history of
the answers alone (R28)."""

from datetime import date, timedelta

from bosh_mow.stats.mastery import (
    Answered,
    ChapterProgress,
    Rate,
    SubjectMastery,
    mastered_notions,
    proven,
    retention,
    subject_mastery,
)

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


def test_each_chapter_weighs_its_pages_and_one_not_cut_yet_counts_nothing() -> None:
    chapters = [ChapterProgress(10, 4, 2), ChapterProgress(30, 0, 0)]

    assert subject_mastery(chapters) == SubjectMastery(12, 2, 4, 1, 2)


def test_a_subject_is_mastered_from_80_percent_once_every_chapter_is_cut() -> None:
    mastery = subject_mastery([ChapterProgress(50, 5, 5), ChapterProgress(50, 5, 3)])

    assert (mastery.percent, mastery.reached) == (80, True)


def test_a_chapter_not_cut_yet_keeps_the_subject_from_being_mastered() -> None:
    mastery = subject_mastery([ChapterProgress(90, 10, 10), ChapterProgress(10, 0, 0)])

    assert (mastery.percent, mastery.reached) == (90, False)


def test_a_subject_without_pages_is_not_mastered() -> None:
    assert subject_mastery([]) == SubjectMastery(0, 0, 0, 0, 0)
