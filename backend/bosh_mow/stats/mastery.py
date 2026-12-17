"""The mastery of the notions (R29) and the retention, from the answers alone (R28).

A question is proven once it is right at least once 7 days or more after its previous
answer: it was remembered, not just recalled minutes after reading. A notion is mastered
when all its review questions are proven.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from bosh_mow.study.repository import Confidence

PROOF_DAYS = 7  # R29, proposed: to adjust with use


@dataclass(frozen=True)
class Answered:
    """An answer of the history, as the statistics read it."""

    question_id: int
    day: date  # the local calendar day it was given
    correct: bool
    confidence: Confidence | None  # None: an exercise, answered without it


@dataclass(frozen=True)
class Rate:
    right: int
    given: int

    @property
    def percent(self) -> int:
        """Rounded down, so that 80 % shown is 80 % reached."""
        return self.right * 100 // self.given if self.given else 0


def proven(answers: Iterable[Answered]) -> set[int]:
    """The questions right at least once 7 days or more after their previous answer."""
    found: set[int] = set()
    for answer, previous in _with_previous(answers):
        if answer.correct and previous is not None and _apart(previous, answer):
            found.add(answer.question_id)
    return found


def mastered_notions(
    questions: Mapping[int, Sequence[int]], proven_questions: set[int]
) -> set[int]:
    """The notions whose review questions (by notion) are all proven (R29); a notion
    without any review question is not mastered."""
    return {
        notion_id
        for notion_id, of_notion in questions.items()
        if of_notion and all(question in proven_questions for question in of_notion)
    }


def retention(answers: Iterable[Answered]) -> Rate:
    """The answers right out of those given 7 days or more after the previous answer of
    their question: what the memory kept."""
    tested = [
        answer
        for answer, previous in _with_previous(answers)
        if previous is not None and _apart(previous, answer)
    ]
    return Rate(sum(answer.correct for answer in tested), len(tested))


def _with_previous(
    answers: Iterable[Answered],
) -> list[tuple[Answered, Answered | None]]:
    """Each answer, in the order of the days, with the previous one of its question."""
    last: dict[int, Answered] = {}
    paired = []
    for answer in sorted(answers, key=lambda answer: answer.day):
        paired.append((answer, last.get(answer.question_id)))
        last[answer.question_id] = answer
    return paired


def _apart(previous: Answered, answer: Answered) -> bool:
    return (answer.day - previous.day).days >= PROOF_DAYS
