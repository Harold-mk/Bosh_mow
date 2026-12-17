"""The grading of a copy (T8), in the background once it is handed in: Claude grades,
the app counts. A closed question is graded by the code (T5); an open answer and the
practical part by Claude, criterion by criterion or step by step, as in T6. Then
Claude sums the copy up in 3 sentences at most. Claude alone grades: a mark is given
once, so no local model gives a provisional one.

Once graded, the questions missed, the practical part aside, enter the reviews of their
notion the next day (R23).
"""

import json
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Self

from fsrs import Card

from bosh_mow.ai.gateway import Gateway, InvalidAnswer
from bosh_mow.ai.schemas import T8Summary
from bosh_mow.ai.tasks import Handler
from bosh_mow.content.repository import Format, Level, NewQuestion, add_review_question
from bosh_mow.exams.composition import describe
from bosh_mow.exams.formats import Kind
from bosh_mow.exams.repository import (
    EvaluationQuestion,
    asked_order,
    get_evaluation_questions,
)
from bosh_mow.exams.scoring import (
    Graded,
    Results,
    Score,
    Status,
    can_contest,
    follow_up_days,
    results,
    to_review,
)
from bosh_mow.grading.closed import (
    french_number,
    grade_mcq,
    grade_short,
    grade_value,
    mcq_options,
)
from bosh_mow.grading.exercises import earned_points
from bosh_mow.grading.open_answers import CriterionResult, OpenQuestion, grade_open
from bosh_mow.study.repository import Confidence, save_card

GRADE_TASK = "t8"  # grade a copy handed in
SUMMARY_PROMPT = "t8_summary_v1"
MAX_SENTENCES = 3
SENTENCE_END = re.compile(r"[.!?](?=\s|$)")  # not "…": often within one
REVIEWED_AFTER = timedelta(days=1)  # a question missed comes back the next day


@dataclass(frozen=True)
class ScoreView:
    points: int
    out_of: int
    percent: int  # rounded down: 80 % shown is 80 % reached

    @classmethod
    def of(cls, score: Score) -> Self:
        return cls(score.points, score.out_of, score.percent)


@dataclass(frozen=True)
class ObjectiveResult:
    text: str
    score: ScoreView
    status: Status  # acquired from 80 %, in progress from 50 % (R23)


@dataclass(frozen=True)
class ChapterResult:
    number: int
    title: str
    score: ScoreView


@dataclass(frozen=True)
class LevelResult:
    level: Level
    score: ScoreView


@dataclass(frozen=True)
class CalibrationResult:
    """The answers given with a confidence, and those of them fully right (R23)."""

    confidence: Confidence
    right: int
    given: int


@dataclass(frozen=True)
class OptionView:
    number: int  # as the answer gives it
    text: str
    correct: bool
    explanation: str  # in French


@dataclass(frozen=True)
class ContestPoint:
    point: str  # a criterion, a step of the solution, or the answer itself
    worth: int
    met: bool  # after the contest
    response: str  # Claude's, in French


@dataclass(frozen=True)
class ContestView:
    """The contest of a question (T8)."""

    status: str  # pending, accepted, maintained or failed
    argument: str
    added: int  # the points added
    response: str | None  # Claude's answer to the argument, once judged
    points: list[ContestPoint]  # each point re-examined
    detail: str | None  # why it failed: it can then be contested again


@dataclass(frozen=True)
class QuestionResult:
    """A question of the copy, corrected."""

    id: int
    number: int  # its place in the evaluation, from 1
    format: Format
    statement: str
    practical: bool
    case: str | None
    data: str | None
    points: int
    out_of: int
    confidence: Confidence | None  # given with an answer
    priority: bool  # a mistake made while sure (R10)
    chosen_option: int | None
    answer: str | None  # the text given; both None: not answered
    options: list[OptionView]  # an MCQ, in the order they were shown
    expected: str | None  # a value, a short or an open answer: what was expected
    explanation: str | None
    criteria: list[CriterionResult]  # an open answer: criteria; the practical: steps
    comment: str | None  # Claude's, on an open answer
    solution: list[str]  # the practical part: every step of its solution
    resource_id: int  # where its answer is (R4)
    first_page: int
    last_page: int
    can_contest: bool  # without all its points, once, within 7 days (R22, T8)
    contest: ContestView | None


@dataclass(frozen=True)
class Report:
    """A graded evaluation (R23)."""

    id: int
    kind: Kind
    attempt: int
    total: ScoreView
    passed: bool  # 80 % (R19)
    summary: str | None  # Claude's, 3 sentences at most
    objectives: list[ObjectiveResult]
    chapters: list[ChapterResult]
    levels: list[LevelResult]
    calibration: list[CalibrationResult]
    questions: list[QuestionResult]  # the mistakes made while sure first
    retake_day: date | None  # the retake that follows it (R19, R20)
    retest_day: date | None  # a final exam: its first retest (R24)


def grade_copy(
    connection: sqlite3.Connection, gateway: Gateway, evaluation_id: int, now: datetime
) -> None:
    """Grade a copy handed in, question by question, each grading saved at once so
    that a grading cut short resumes; then sum it up, and send the questions missed to
    the reviews of their notion (R23).

    Raises EngineUnavailable if Claude cannot answer now; InvalidAnswer if a grading
    breaks the rules of T6 twice in a row.
    """
    graded_before = connection.execute(
        "SELECT graded_at FROM evaluation WHERE id = ? AND handed_in_at IS NOT NULL",
        (evaluation_id,),
    ).fetchone()
    if graded_before is None:
        raise ValueError(f"Evaluation {evaluation_id} is not handed in.")
    if graded_before[0]:
        return
    given = _given(connection, evaluation_id)
    for question in get_evaluation_questions(connection, evaluation_id):
        chosen, text, _, points = given.get(question.id, (None, None, None, None))
        if points is not None:
            continue  # graded before a cut
        earned, grading = _grade(gateway, question, chosen, text)
        with connection:
            connection.execute(
                "INSERT INTO evaluation_answer (question_id, points, grading)"
                " VALUES (?, ?, ?) ON CONFLICT (question_id) DO UPDATE"
                " SET points = excluded.points, grading = excluded.grading",
                (
                    question.id,
                    earned,
                    json.dumps(grading, ensure_ascii=False) if grading else None,
                ),
            )
    summary = _summary(connection, gateway, evaluation_id)
    _to_reviews(connection, evaluation_id, now)
    with connection:
        connection.execute(
            "UPDATE evaluation SET graded_at = ?, summary = ? WHERE id = ?",
            (_iso(now), summary, evaluation_id),
        )


def grading_handler(gateway: Gateway) -> Handler:
    """The background task GRADE_TASK: a copy handed in, graded (T8)."""

    def run(connection: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
        grade_copy(connection, gateway, data["evaluation_id"], datetime.now(UTC))
        return {}

    return run


def check_summary(answer: T8Summary) -> list[str]:
    """What breaks the rules of T8 in a summary, for Claude; [] if nothing."""
    text = answer.summary.strip()
    if not text:
        return ["Write the summary."]
    sentences = len(SENTENCE_END.findall(text)) or 1
    if sentences > MAX_SENTENCES:
        return [f"Write {MAX_SENTENCES} sentences at most, not {sentences}."]
    return []


def graded_questions(
    connection: sqlite3.Connection, evaluation_id: int
) -> list[Graded]:
    """The questions of a graded copy, as the results count them, with the points
    added by contests; a question left without an answer has no confidence."""
    rows = connection.execute(
        "SELECT q.id, q.notion_id, n.chapter_id, q.level, q.objectives,"
        " COALESCE(a.points, 0) + COALESCE(a.points_added, 0), q.points,"
        " CASE WHEN a.answered_at IS NOT NULL THEN a.confidence END, q.practical"
        " FROM evaluation_question q JOIN notion n ON n.id = q.notion_id"
        " LEFT JOIN evaluation_answer a ON a.question_id = q.id"
        " WHERE q.evaluation_id = ?",
        (evaluation_id,),
    ).fetchall()
    return [
        Graded(
            question_id,
            notion_id,
            chapter_id,
            level,
            tuple(json.loads(objectives)),
            points,
            out_of,
            confidence,
            bool(practical),
        )
        for (
            question_id,
            notion_id,
            chapter_id,
            level,
            objectives,
            points,
            out_of,
            confidence,
            practical,
        ) in rows
    ]


def get_report(
    connection: sqlite3.Connection, evaluation_id: int, now: datetime
) -> Report:
    """A graded evaluation, as its result screen shows it (R23): the mistakes made
    while sure first (R10), then the questions in their order."""
    row = connection.execute(
        "SELECT kind, chapter_id, attempt, summary, graded_at,"
        " date(handed_in_at, 'localtime'), date(graded_at, 'localtime')"
        " FROM evaluation WHERE id = ? AND graded_at IS NOT NULL",
        (evaluation_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Evaluation {evaluation_id} is not graded.")
    kind, chapter_id, attempt, summary, graded_at, handed_in_day, graded_day = row
    graded = graded_questions(connection, evaluation_id)
    marked = results(graded)
    by_id = {question.question_id: question for question in graded}
    asked = get_evaluation_questions(connection, evaluation_id)
    given = _given(connection, evaluation_id)
    questions = [
        _corrected(
            connection,
            number,
            question,
            by_id[question.id],
            given,
            datetime.fromisoformat(graded_at),
            now,
        )
        for number, question in enumerate(asked, start=1)
    ]
    return Report(
        evaluation_id,
        kind,
        attempt,
        ScoreView.of(marked.total),
        marked.total.passed,
        summary,
        _objectives(connection, marked),
        _chapters(connection, marked),
        [
            LevelResult(level, ScoreView.of(score))
            for level, score in marked.levels.items()
        ],
        [
            CalibrationResult(confidence, score.points, score.out_of)
            for confidence, score in marked.calibration.items()
        ],
        sorted(questions, key=lambda question: not question.priority),
        *follow_up_days(
            (kind, chapter_id, attempt),
            marked,
            date.fromisoformat(handed_in_day),
            date.fromisoformat(graded_day),
        ),
    )


def _grade(
    gateway: Gateway,
    question: EvaluationQuestion,
    chosen: int | None,
    text: str | None,
) -> tuple[int, dict[str, Any] | None]:
    """The points of an answer, out of the rubric of its question (R22), and Claude's
    grading of an open answer."""
    content = question.content
    if chosen is None and text is None:
        return 0, None  # not answered
    if question.format == "mcq":
        right = grade_mcq(mcq_options(content), chosen)
    elif question.format == "value":
        right = text is not None and grade_value(
            content["value"], content["tolerance"], text
        )
    elif question.format == "short":
        right = text is not None and grade_short(content["accepted"], text)
    else:
        assert text is not None
        to_grade = OpenQuestion.of(full_statement(question), content)
        graded = grade_open(gateway, to_grade, text)
        met = [result.met for result in graded.criteria]
        # An open question: a point per criterion; the practical part: its steps.
        points = to_grade.points or [1] * len(met)
        grading = {
            "criteria": [asdict(result) for result in graded.criteria],
            "comment": graded.comment,
        }
        return earned_points(points, met), grading
    return (question.points if right else 0), None


def full_statement(question: EvaluationQuestion) -> str:
    """A question as Claude grades it: the practical test of an exam with its case and
    its data (R21)."""
    content = question.content
    parts = [content.get("case"), content.get("data"), question.statement]
    return "\n\n".join(part for part in parts if part)


def _summary(
    connection: sqlite3.Connection, gateway: Gateway, evaluation_id: int
) -> str | None:
    """Claude's summary of a copy graded (T8); None if it stays invalid: the mark does
    not wait for it."""
    kind, attempt, subject = connection.execute(
        "SELECT e.kind, e.attempt, s.name FROM evaluation e"
        " JOIN subject s ON s.id = e.subject_id WHERE e.id = ?",
        (evaluation_id,),
    ).fetchone()
    graded = graded_questions(connection, evaluation_id)
    marked = results(graded)
    by_id = {question.question_id: question for question in graded}
    given = _given(connection, evaluation_id)
    notions = dict(
        connection.execute(
            "SELECT n.id, n.title FROM notion n JOIN evaluation_question q"
            " ON q.notion_id = n.id WHERE q.evaluation_id = ?",
            (evaluation_id,),
        ).fetchall()
    )
    data = {
        "subject": subject,
        "evaluation": describe(kind, attempt),
        "mark": {**asdict(ScoreView.of(marked.total)), "passed": marked.total.passed},
        "objectives": [
            {"text": result.text, **asdict(result.score), "status": result.status}
            for result in _objectives(connection, marked)
        ],
        "chapters": [
            {"title": result.title, **asdict(result.score)}
            for result in _chapters(connection, marked)
        ],
        "levels": [
            {"level": level, "points": score.points, "out_of": score.out_of}
            for level, score in marked.levels.items()
        ],
        "calibration": [
            {"confidence": confidence, "right": score.points, "given": score.out_of}
            for confidence, score in marked.calibration.items()
        ],
        "questions": [
            {
                "statement": question.statement,
                "notion": notions[question.notion_id],
                "level": question.level,
                "points": by_id[question.id].points,
                "out_of": question.points,
                "confidence": by_id[question.id].confidence,
                "answered": given.get(question.id, (None, None))[:2] != (None, None),
            }
            for question in get_evaluation_questions(connection, evaluation_id)
        ],
    }
    try:
        answer = gateway.ask(SUMMARY_PROMPT, data, T8Summary, check=check_summary)
    except InvalidAnswer:
        return None
    return answer.summary.strip()


def _to_reviews(
    connection: sqlite3.Connection, evaluation_id: int, now: datetime
) -> None:
    """The questions missed, in full or in part, become review questions of their
    notion, due the next day: all but the practical part, too long for the queue
    (R23)."""
    missed = set(to_review(graded_questions(connection, evaluation_id)))
    for question in get_evaluation_questions(connection, evaluation_id):
        if question.id not in missed:
            continue
        review = NewQuestion(
            "review",
            question.type,
            question.level,
            question.format,
            question.difficulty,
            question.statement,
            question.first_page,
            question.last_page,
            question.content,
        )
        question_id = add_review_question(connection, question.notion_id, review)
        if question_id is not None:
            save_card(connection, Card(card_id=question_id, due=now + REVIEWED_AFTER))


def _corrected(
    connection: sqlite3.Connection,
    number: int,
    question: EvaluationQuestion,
    graded: Graded,
    given: dict[int, tuple[int | None, str | None, str | None, int | None]],
    graded_at: datetime,
    now: datetime,
) -> QuestionResult:
    content = question.content
    chosen, text, _, _ = given.get(question.id, (None, None, None, None))
    contest = contest_of(connection, question.id)
    contested = contest is not None and contest.status != "failed"
    answered = chosen is not None or text is not None
    (grading_json,) = connection.execute(
        "SELECT grading FROM evaluation_answer WHERE question_id = ?", (question.id,)
    ).fetchone() or (None,)
    grading = json.loads(grading_json) if grading_json else {}
    options = []
    if question.format == "mcq":
        all_options = mcq_options(content)
        options = [
            OptionView(
                k,
                all_options[k - 1].text,
                all_options[k - 1].correct,
                all_options[k - 1].explanation,
            )
            for k in asked_order(question.id, len(all_options))
        ]
    expected = {
        "value": lambda: french_number(content["value"]),
        "short": lambda: content["accepted"][0],
        "open": lambda: content["expected_answer"],
    }.get(question.format, lambda: None)()
    (resource_id,) = connection.execute(
        "SELECT resource_id FROM notion WHERE id = ?", (question.notion_id,)
    ).fetchone()
    return QuestionResult(
        question.id,
        number,
        question.format,
        question.statement,
        question.practical,
        content.get("case"),
        content.get("data"),
        graded.points,
        graded.out_of,
        graded.confidence,
        graded.priority,
        chosen,
        text,
        options,
        expected,
        content.get("explanation"),
        [CriterionResult(**result) for result in grading.get("criteria", [])],
        grading.get("comment"),
        [step["text"] for step in content.get("steps", [])],
        resource_id,
        question.first_page,
        question.last_page,
        answered and can_contest(graded, graded_at, now, contested),
        contest,
    )


def contest_of(connection: sqlite3.Connection, question_id: int) -> ContestView | None:
    """The contest of a question of a copy; None if it was never contested."""
    row = connection.execute(
        "SELECT contest_status, argument, points_added, contest"
        " FROM evaluation_answer WHERE question_id = ? AND contest_status IS NOT NULL",
        (question_id,),
    ).fetchone()
    if row is None:
        return None
    status, argument, added, judged = row
    judged = json.loads(judged) if judged else {}
    return ContestView(
        status,
        argument,
        added,
        judged.get("response"),
        [ContestPoint(**point) for point in judged.get("points", [])],
        judged.get("detail"),
    )


def _objectives(
    connection: sqlite3.Connection, marked: Results
) -> list[ObjectiveResult]:
    """The results by objective, in the order of the subject."""
    found = []
    for objective_id, text in connection.execute(
        "SELECT id, text FROM objective ORDER BY subject_id, position"
    ):
        if objective_id in marked.objectives:
            score = marked.objectives[objective_id]
            found.append(ObjectiveResult(text, ScoreView.of(score), score.status))
    return found


def _chapters(connection: sqlite3.Connection, marked: Results) -> list[ChapterResult]:
    """The results by chapter, in the order of the course."""
    found = []
    for chapter_id, number, title in connection.execute(
        "SELECT id, number, title FROM chapter ORDER BY subject_id, number"
    ):
        if chapter_id in marked.chapters:
            found.append(
                ChapterResult(number, title, ScoreView.of(marked.chapters[chapter_id]))
            )
    return found


def _given(
    connection: sqlite3.Connection, evaluation_id: int
) -> dict[int, tuple[int | None, str | None, str | None, int | None]]:
    """The copy: for each question with a row, (option chosen, text, confidence,
    points once graded); no answer is (None, None, …)."""
    rows = connection.execute(
        "SELECT a.question_id, a.chosen_option, a.answer_text, a.confidence, a.points"
        " FROM evaluation_answer a JOIN evaluation_question q ON q.id = a.question_id"
        " WHERE q.evaluation_id = ?",
        (evaluation_id,),
    )
    return {
        question_id: (chosen, text, confidence, points)
        for question_id, chosen, text, confidence, points in rows
    }


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
