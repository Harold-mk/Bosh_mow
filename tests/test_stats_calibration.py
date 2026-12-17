"""Tests of the calibration of the confidence (R6) and of the sentence that reads it,
written by rules, without AI."""

from datetime import date

from bosh_mow.stats.calibration import calibration, calibration_sentence
from bosh_mow.stats.mastery import Answered, Rate
from bosh_mow.study.repository import Confidence

DAY = date(2026, 12, 17)


def answers(confidence: Confidence | None, right: int, wrong: int) -> list[Answered]:
    return [Answered(1, DAY, True, confidence) for _ in range(right)] + [
        Answered(1, DAY, False, confidence) for _ in range(wrong)
    ]


def test_the_calibration_is_the_rate_of_right_answers_for_each_confidence() -> None:
    given = answers("sure", 3, 1) + answers("guess", 1, 2) + answers(None, 5, 0)

    assert calibration(given) == {"sure": Rate(3, 4), "guess": Rate(1, 3)}


def test_a_reliable_confidence_and_doubts_that_are_right() -> None:
    lines = {"sure": Rate(86, 100), "hesitant": Rate(63, 100), "guess": Rate(31, 100)}

    assert calibration_sentence(lines) == (
        "Sûr, tu as raison 86 fois sur 100\u00a0: ta confiance est fiable."
        " Au hasard, 31\u00a0%\u00a0: tes doutes aussi sont justes."
    )


def test_a_confidence_a_little_optimistic() -> None:
    assert calibration_sentence({"sure": Rate(7, 10)}) == (
        "Sûr, tu as raison 70 fois sur 100\u00a0: ta confiance est un peu optimiste."
    )


def test_a_confidence_too_high() -> None:
    assert calibration_sentence({"sure": Rate(5, 10)}) == (
        "Sûr, tu n'as raison que 50 fois sur 100\u00a0: vérifie avant de te dire sûr."
    )


def test_guesses_more_often_right_than_chance() -> None:
    lines = {"sure": Rate(9, 10), "guess": Rate(3, 5)}

    assert calibration_sentence(lines) == (
        "Sûr, tu as raison 90 fois sur 100\u00a0: ta confiance est fiable."
        " Au hasard, 60\u00a0%\u00a0: tu en sais plus que tu ne le crois."
    )


def test_too_few_guesses_are_not_judged() -> None:
    lines = {"sure": Rate(9, 10), "guess": Rate(0, 4)}

    assert calibration_sentence(lines) == (
        "Sûr, tu as raison 90 fois sur 100\u00a0: ta confiance est fiable."
    )


def test_under_10_answers_given_while_sure_it_is_too_early_to_judge() -> None:
    assert calibration_sentence({"sure": Rate(9, 9), "guess": Rate(1, 8)}) == (
        "Pas encore assez de réponses pour juger ta confiance\u00a0:"
        " il en faut 10 données en étant sûr."
    )
