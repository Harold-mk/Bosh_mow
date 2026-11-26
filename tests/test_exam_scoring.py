"""What an evaluation is worth (R19, R23, T8): the points of each question, the mark by
chapter, level and objective, the calibration, what follows it, and the contest."""

from datetime import UTC, datetime, timedelta

import pytest

from bosh_mow.content.repository import Level
from bosh_mow.exams.scoring import (
    Graded,
    Score,
    can_contest,
    contest_points,
    missed_notions,
    objectives_to_retake,
    results,
    to_review,
)
from bosh_mow.grading.exercises import earned_points
from bosh_mow.study.repository import Confidence


def graded(
    question_id: int,
    points: int,
    out_of: int = 1,
    *,
    chapter: int = 1,
    notion: int = 1,
    level: Level = "recall",
    objectives: tuple[int, ...] = (1,),
    confidence: Confidence | None = None,
    practical: bool = False,
) -> Graded:
    return Graded(
        question_id,
        notion,
        chapter,
        level,
        objectives,
        points,
        out_of,
        confidence,
        practical,
    )


def test_t8_a_question_is_worth_the_points_of_what_it_met() -> None:
    assert earned_points([1], [True]) == 1  # an MCQ, a value, a short answer
    assert earned_points([1, 1, 1], [True, False, True]) == 2  # an open answer
    assert earned_points([1, 3, 1], [True, True, False]) == 4  # a problem, by step
    with pytest.raises(ValueError):
        earned_points([1, 1], [True])


def test_r19_a_chapter_is_validated_from_80_percent() -> None:
    assert Score(16, 20).passed
    assert Score(16, 20).percent == 80
    assert not Score(15, 19).passed  # 78.9 %
    assert Score(15, 19).percent == 78  # rounded down: 80 % shown is 80 % reached


def test_r23_an_objective_is_acquired_from_80_percent_in_progress_from_50() -> None:
    assert Score(4, 5).status == "acquired"
    assert Score(3, 5).status == "in_progress"
    assert Score(1, 2).status == "in_progress"
    assert Score(2, 5).status == "not_acquired"


def test_r23_the_mark_by_chapter_by_level_and_by_objective() -> None:
    marked = results(
        [
            graded(1, 1, chapter=1, level="recall", objectives=(1,)),
            graded(2, 0, chapter=1, level="apply", objectives=(1, 2)),
            graded(3, 2, 3, chapter=2, level="apply", objectives=(2,)),
            graded(
                4, 4, 5, chapter=2, level="analyze", objectives=(2,), practical=True
            ),
        ]
    )

    assert marked.total == Score(7, 10)
    assert marked.chapters == {1: Score(1, 2), 2: Score(6, 8)}
    assert marked.levels == {
        "recall": Score(1, 1),
        "apply": Score(2, 4),
        "analyze": Score(4, 5),
    }
    assert marked.objectives == {1: Score(1, 2), 2: Score(6, 9)}  # each of them


def test_r23_the_calibration_puts_each_confidence_against_the_right_answers() -> None:
    marked = results(
        [
            graded(1, 1, confidence="sure"),
            graded(2, 0, confidence="sure"),
            graded(3, 2, 3, confidence="hesitant"),  # in part: not right
            graded(4, 1, confidence="guess"),
            graded(5, 0),  # no confidence given
        ]
    )

    assert marked.calibration == {
        "sure": Score(1, 2),
        "hesitant": Score(0, 1),
        "guess": Score(1, 1),
    }


def test_r10_a_mistake_made_while_sure_comes_first() -> None:
    assert graded(1, 0, confidence="sure").priority
    assert graded(1, 2, 3, confidence="sure").priority  # in part is a mistake too
    assert not graded(1, 1, confidence="sure").priority
    assert not graded(1, 0, confidence="hesitant").priority


def test_r23_the_missed_questions_go_to_the_queue_but_the_practical_test() -> None:
    questions = [
        graded(1, 1),
        graded(2, 0),
        graded(3, 2, 3),
        graded(4, 1, 5, practical=True),
    ]

    assert to_review(questions) == [2, 3]


def test_r19_a_chapter_retake_asks_the_notions_missed() -> None:
    questions = [
        graded(1, 1, notion=7),
        graded(2, 0, notion=8),
        graded(3, 1, 3, notion=9),
        graded(4, 1, notion=8),
    ]

    assert missed_notions(questions) == {8, 9}


def test_r20_the_retake_of_the_final_targets_the_objectives_under_80_percent() -> None:
    marked = results(
        [
            graded(1, 1, objectives=(1,)),
            graded(2, 1, objectives=(1,)),
            graded(3, 1, objectives=(2,)),
            graded(4, 0, objectives=(2,)),  # 50 %: in progress
            graded(5, 0, objectives=(3,)),
            graded(6, 0, objectives=(3,)),
        ]
    )

    assert objectives_to_retake(marked) == [2, 3]


GRADED_AT = datetime(2026, 12, 5, 18, 0, tzinfo=UTC)


def test_t8_a_question_short_of_points_is_contested_once_within_seven_days() -> None:
    missed = graded(1, 1, 3)
    week = GRADED_AT + timedelta(days=7)

    assert can_contest(missed, GRADED_AT, week, contested=False)
    assert not can_contest(
        missed, GRADED_AT, week + timedelta(seconds=1), contested=False
    )
    assert not can_contest(missed, GRADED_AT, GRADED_AT, contested=True)
    assert not can_contest(graded(2, 3, 3), GRADED_AT, GRADED_AT, contested=False)


def test_t8_a_contest_only_adds_points_within_the_rubric() -> None:
    assert contest_points(1, 3, added=1) == 2
    assert contest_points(1, 3, added=0) == 1  # maintained
    with pytest.raises(ValueError):
        contest_points(1, 3, added=-1)  # it never lowers the mark
    with pytest.raises(ValueError):
        contest_points(1, 3, added=3)  # beyond the rubric
