"""What an evaluation is worth: the mark, by chapter, by level and by objective, the
calibration of the confidence (R23); what follows it (R19, R23); the contests (T8).
Claude grades, the app counts: an addition never depends on a language model.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from bosh_mow.content.repository import Level
from bosh_mow.exams.dates import chapter_retake_day, retake_day, retest_days
from bosh_mow.exams.formats import Key
from bosh_mow.study.repository import Confidence

type Status = Literal["acquired", "in_progress", "not_acquired"]

CONTEST_WITHIN = timedelta(days=7)  # T8: after the grading
CONFIDENCES: tuple[Confidence, ...] = ("sure", "hesitant", "guess")


@dataclass(frozen=True)
class Score:
    points: int
    out_of: int

    @property
    def percent(self) -> int:
        """Rounded down, so that 80 % shown is 80 % reached."""
        return self.points * 100 // self.out_of if self.out_of else 0

    @property
    def passed(self) -> bool:
        """A chapter is validated from 80 % (R19)."""
        return self.points * 5 >= self.out_of * 4

    @property
    def status(self) -> Status:
        """An objective is acquired from 80 %, in progress from 50 % (R23)."""
        if self.passed:
            return "acquired"
        return "in_progress" if self.points * 2 >= self.out_of else "not_acquired"


@dataclass(frozen=True)
class Graded:
    """A question of an evaluation, once graded."""

    question_id: int
    notion_id: int
    chapter_id: int
    level: Level
    objectives: tuple[int, ...]  # the objectives it evaluates
    points: int  # earned, contests included
    out_of: int  # its rubric
    confidence: Confidence | None  # None: not given
    practical: bool = False  # its problem or practical test

    @property
    def right(self) -> bool:
        return self.points == self.out_of

    @property
    def priority(self) -> bool:
        """A mistake made while sure, shown first (R10)."""
        return self.confidence == "sure" and not self.right


@dataclass(frozen=True)
class Results:
    total: Score
    chapters: dict[int, Score]
    levels: dict[Level, Score]
    objectives: dict[int, Score]  # a question counts for each of its objectives
    # For each confidence given, the answers fully right out of those given with it.
    calibration: dict[Confidence, Score]


def results(questions: Sequence[Graded]) -> Results:
    """The mark of an evaluation, and its parts (R23)."""
    chapters: dict[int, list[Graded]] = defaultdict(list)
    levels: dict[Level, list[Graded]] = defaultdict(list)
    objectives: dict[int, list[Graded]] = defaultdict(list)
    for question in questions:
        chapters[question.chapter_id].append(question)
        levels[question.level].append(question)
        for objective in question.objectives:
            objectives[objective].append(question)
    calibration: dict[Confidence, Score] = {}
    for confidence in CONFIDENCES:
        given = [q for q in questions if q.confidence == confidence]
        if given:
            calibration[confidence] = Score(sum(q.right for q in given), len(given))
    return Results(
        _score(questions),
        {chapter: _score(part) for chapter, part in chapters.items()},
        {level: _score(part) for level, part in levels.items()},
        {objective: _score(part) for objective, part in objectives.items()},
        calibration,
    )


def to_review(questions: Sequence[Graded]) -> list[int]:
    """The questions missed, in full or in part, that enter the queue: all but the
    practical test, too long for it (R23)."""
    return [q.question_id for q in questions if not q.right and not q.practical]


def missed_notions(questions: Sequence[Graded]) -> set[int]:
    """The notions that the new evaluation of a chapter under 80 % asks (R19)."""
    return {q.notion_id for q in questions if not q.right}


def objectives_to_retake(marked: Results) -> list[int]:
    """The objectives that the retake of the final exam targets: those not acquired yet,
    under 80 % (R20, R23). None: no retake."""
    return [
        objective
        for objective, score in marked.objectives.items()
        if score.status != "acquired"
    ]


def retake_of(key: Key, passed: bool, objectives_weak: bool) -> Key | None:
    """The retake that follows an evaluation graded: the next attempt of a chapter under
    80 % (R19); the retake of a final exam with an objective not acquired yet, even at
    80 % or more, as it is centred on those objectives (R20)."""
    kind, chapter_id, attempt = key
    if kind == "chapter" and not passed:
        return ("chapter", chapter_id, attempt + 1)
    if kind == "final" and objectives_weak:
        return ("retake", None, 1)
    return None


def retaken(key: Key) -> Key | None:
    """The evaluation that a retake retakes: the attempt before for a chapter, the
    final exam for its retake."""
    kind, chapter_id, attempt = key
    if kind == "chapter" and attempt > 1:
        return ("chapter", chapter_id, attempt - 1)
    if kind == "retake":
        return ("final", None, 1)
    return None


def follow_up_days(
    key: Key, marked: Results, handed_in: date, graded: date
) -> tuple[date | None, date | None]:
    """The day of the retake that follows an evaluation graded, three days after the
    grading for a chapter (R19), four after a final exam (R20); for a final exam, the
    day of its first retest (R24)."""
    follower = retake_of(key, marked.total.passed, bool(objectives_to_retake(marked)))
    retake = None
    if follower is not None:
        retake = (
            chapter_retake_day(graded)
            if follower[0] == "chapter"
            else retake_day(handed_in)
        )
    retest = retest_days(handed_in)[0] if key[0] == "final" else None
    return retake, retest


def can_contest(
    question: Graded, graded_at: datetime, now: datetime, contested: bool
) -> bool:
    """Whether a question can be contested: short of points, once, within 7 days of the
    grading (R22, T8)."""
    return not question.right and not contested and now - graded_at <= CONTEST_WITHIN


def contest_points(points: int, out_of: int, added: int) -> int:
    """The points of a question after its contest: never fewer (T8), never more than its
    rubric."""
    if added < 0:
        raise ValueError("A contest never takes points away.")
    if points + added > out_of:
        raise ValueError(f"The question is worth {out_of} points at most.")
    return points + added


def _score(questions: Sequence[Graded]) -> Score:
    return Score(sum(q.points for q in questions), sum(q.out_of for q in questions))
