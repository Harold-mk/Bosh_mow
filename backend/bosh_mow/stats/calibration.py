"""The calibration of the confidence (R6): how often each confidence is right, and the
sentence that reads it, written by rules, without AI."""

from collections.abc import Iterable, Mapping

from bosh_mow.stats.mastery import Answered, Rate
from bosh_mow.study.repository import Confidence

CONFIDENCES: tuple[Confidence, ...] = ("sure", "hesitant", "guess")
SURE_FROM = 10  # answers given while sure: under, too early to judge
GUESS_FROM = 5  # answers given at random: under, they are not judged
RELIABLE = 80  # %: sure and right this often, the confidence is reliable
OPTIMISTIC = 60  # %: under, it is too high
CHANCE = 40  # %: guesses right more often than this know more than they think


def calibration(answers: Iterable[Answered]) -> dict[Confidence, Rate]:
    """The answers right out of those given with each confidence, for those given."""
    given = list(answers)
    lines: dict[Confidence, Rate] = {}
    for confidence in CONFIDENCES:
        with_it = [answer for answer in given if answer.confidence == confidence]
        if with_it:
            lines[confidence] = Rate(sum(a.correct for a in with_it), len(with_it))
    return lines


def calibration_sentence(lines: Mapping[Confidence, Rate]) -> str:
    """What the calibration says: whether being sure can be trusted, then whether the
    guesses are rightly doubts."""
    sure = lines.get("sure")
    if sure is None or sure.given < SURE_FROM:
        return _unbroken(
            "Pas encore assez de réponses pour juger ta confiance :"
            f" il en faut {SURE_FROM} données en étant sûr."
        )
    if sure.percent >= RELIABLE:
        sentence = (
            f"Sûr, tu as raison {sure.percent} fois sur 100 : ta confiance est fiable."
        )
    elif sure.percent >= OPTIMISTIC:
        sentence = (
            f"Sûr, tu as raison {sure.percent} fois sur 100 :"
            " ta confiance est un peu optimiste."
        )
    else:
        sentence = (
            f"Sûr, tu n'as raison que {sure.percent} fois sur 100 :"
            " vérifie avant de te dire sûr."
        )
    guess = lines.get("guess")
    if guess is not None and guess.given >= GUESS_FROM:
        if guess.percent <= CHANCE:
            sentence += f" Au hasard, {guess.percent} % : tes doutes aussi sont justes."
        else:
            sentence += (
                f" Au hasard, {guess.percent} % : tu en sais plus que tu ne le crois."
            )
    return _unbroken(sentence)


def _unbroken(sentence: str) -> str:
    """In French, the space before % and : never breaks the line."""
    return sentence.replace(" %", "\u00a0%").replace(" :", "\u00a0:")
