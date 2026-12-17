"""The formats of the evaluations (T7), and how their questions are shared out between
the chapters they cover. The app fixes them, never Claude."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

type Kind = Literal["chapter", "midterm", "final", "retake", "retest"]
type Role = Literal["core", "secondary"]
type Key = tuple[Kind, int | None, int]  # one evaluation: kind, chapter, attempt


@dataclass(frozen=True)
class Format:
    minutes: int  # the whole evaluation, timed
    questions: int  # its questions, its problem or practical test aside
    practical_minutes: int  # about, for its problem or practical test; 0 without
    case: bool  # a practical test: a case and its data (R21), more than a problem


FORMATS: dict[Kind, Format] = {
    # 8 questions on the chapter, the last one a solo problem.
    "chapter": Format(20, 7, 5, False),
    "midterm": Format(45, 12, 15, True),  # on the chapters studied
    "final": Format(120, 20, 48, True),  # on all of them; its practical test: 40 %
    # The format of the final, on the objectives that it found not acquired.
    "retake": Format(120, 20, 48, True),
    "retest": Format(15, 6, 0, False),  # mixed questions (R24)
}

WEIGHTS: dict[Role, int] = {"core": 2, "secondary": 1}  # a core chapter counts double

# The lowest and the highest total of the points of the steps of its practical part.
PRACTICAL_POINTS: dict[Kind, tuple[int, int]] = {
    "chapter": (3, 6),  # its solo problem
    "midterm": (6, 10),
    "final": (12, 20),
    "retake": (12, 20),
}


def allocate(total: int, chapters: Sequence[tuple[int, Role]]) -> dict[int, int]:
    """How many questions each chapter gets, in their order: a core chapter counts
    double, and the questions left by the rounding go to the largest remainders, the
    first chapter first. A chapter left without a question is left out."""
    if not chapters:
        raise ValueError("An evaluation covers at least one chapter.")
    whole = sum(WEIGHTS[role] for _, role in chapters)
    counts = {chapter: total * WEIGHTS[role] // whole for chapter, role in chapters}
    by_remainder = sorted(
        range(len(chapters)),
        key=lambda k: (-(total * WEIGHTS[chapters[k][1]] % whole), k),
    )
    for k in by_remainder[: total - sum(counts.values())]:
        counts[chapters[k][0]] += 1
    return {chapter: count for chapter, count in counts.items() if count > 0}
