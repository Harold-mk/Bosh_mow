"""Sessions as the interface drives them: the daily queue question by question, the
study of a new notion (R13), and the state of the day for the home screen; and, out of
any session, the questions at the end of a notion in free reading (R37).

Questions are sent without their correction, their options in a random order. Each
answer is graded here, without AI (T5), saved with its confidence (R6), and sets the
next date of its question (FSRS); a pretest only primes the reading and has no date.
"""

import math
import random
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta

from fsrs import Card

from bosh_mow.content.preparation import preparation_state, request_preparation
from bosh_mow.content.repository import (
    Question,
    get_exercises,
    get_notions,
    get_question,
    get_questions,
    mark_studied,
)
from bosh_mow.grading.closed import (
    french_number,
    grade_mcq,
    grade_short,
    grade_value,
    mcq_options,
)
from bosh_mow.study.days import after_absence, missed_yesterday, successful_days
from bosh_mow.study.exercises import offers_worked_example
from bosh_mow.study.queue import daily_queue
from bosh_mow.study.repository import (
    Confidence,
    NewAnswer,
    courses_left,
    day_sessions,
    due_questions,
    end_session,
    get_card,
    minutes_studied,
    record_answer,
    save_card,
    start_session,
    undecided_thoughts,
)
from bosh_mow.study.scheduling import review
from bosh_mow.study.timetable import by_urgency

_shuffle = random.Random()

END_QUESTIONS = 3  # at the end of a notion in free reading: about a minute (R37)


@dataclass(frozen=True)
class OptionToAsk:
    number: int  # its number in the question, from 1: the answer sends it back
    text: str


@dataclass(frozen=True)
class WorkedExample:
    """An example worked step by step, to read before a solo problem (R14)."""

    statement: str
    steps: list[str]


@dataclass(frozen=True)
class ExerciseView:
    """What an exercise shows before its answer (T3)."""

    kind: str  # worked, completion or solo
    topic: str  # what the exercises of its notion practise
    given: list[str]  # all the steps of a worked example, the first of a completion
    to_do: int  # the steps left to the student
    worked_example: WorkedExample | None  # in a review, while it is offered (R14)


@dataclass(frozen=True)
class QuestionToAsk:
    """A question as it is asked: without its correction, options in a random order."""

    id: int
    role: str
    format: str  # mcq, value, short or open
    statement: str  # in English (R5), or in the student's words (T4)
    options: list[OptionToAsk]  # an MCQ only
    tolerance: float | None  # a value only: relative, 0.01 for 1 %
    subject: str
    resource_id: int  # where its answer is (R4)
    first_page: int
    last_page: int
    exercise: ExerciseView | None = None  # an exercise (T3), asked without confidence
    written: bool = False  # by the student (T4)


@dataclass(frozen=True)
class Correction:
    correct: bool
    priority: bool  # a mistake made while sure: shown first (R10)
    correct_option: int | None = None  # an MCQ: the right option, from 1
    explanations: list[str] = field(default_factory=list)  # an MCQ: of each option
    expected: str | None = None  # a value or a short answer: what was expected
    explanation: str | None = None  # a value or a short answer: how to find it
    answer_id: int | None = None  # the answer saved, which a claim refers to
    solution: list[str] = field(default_factory=list)  # an exercise: all its steps


@dataclass(frozen=True)
class Today:
    due: int  # the questions of today's queue: never a backlog (R12, R27)
    due_minutes: int  # about how long it takes: an exercise counts 3 minutes
    successful_days: int  # R26
    minimum_done: bool
    missed_yesterday: bool  # warn before a second missed day in a row (R26)
    after_absence: bool  # today, the minimum session alone (R27)
    minutes: int  # studied today, in the sessions that have ended


@dataclass(frozen=True)
class NotionToStudy:
    id: int
    title: str
    summary: str
    subject: str
    chapter: str
    resource_id: int
    first_page: int
    last_page: int


@dataclass(frozen=True)
class NotionEnd:
    """The end of a notion already studied, in free reading (R37): some of its
    questions, to test oneself if one wants."""

    notion_id: int
    title: str
    last_page: int  # of its file: the questions come after this page
    questions: int  # how many it asks: 2 or 3


@dataclass(frozen=True)
class NotionSession:
    session_id: int
    notion: NotionToStudy
    warmup: QuestionToAsk | None  # a question already succeeded, first (R15)
    pretests: list[QuestionToAsk]  # before the reading
    tests: list[QuestionToAsk]  # after the reading, the review questions (R13)
    # Then: its worked example, its problem to complete and a solo problem (R14).
    exercises: list[QuestionToAsk]


def today(connection: sqlite3.Connection, day: date, now: datetime) -> Today:
    """Where the day stands: the questions to review and how long they take, the
    successful days."""
    sessions = day_sessions(connection)
    done = successful_days(sessions)
    first = min((session.day for session in sessions), default=None)
    due = due_questions(connection, now)
    seconds = {question.question_id: question.seconds for question in due}
    queue = daily_queue(due, now)
    return Today(
        len(queue),
        math.ceil(sum(seconds[question_id] for question_id in queue) / 60),
        len(done),
        day in done,
        missed_yesterday(done, first, day),
        after_absence(done, first, day),
        minutes_studied(connection, day),
    )


def start_queue(connection: sqlite3.Connection, day: date, now: datetime) -> int:
    """Start the daily queue, noting how many questions it has (R26)."""
    planned = len(daily_queue(due_questions(connection, now), now))
    return start_session(connection, "queue", day, planned=planned)


def next_question(
    connection: sqlite3.Connection, session_id: int, now: datetime
) -> QuestionToAsk | None:
    """The next question of the daily queue, None once it is empty. A question just
    failed comes back when it is due again, within the session (R7); the subject
    changes from one question to the next when another one waits (R9)."""
    due = due_questions(connection, now)
    queue = daily_queue(due, now)
    if not queue:
        return None
    subject_of = {question.question_id: question.subject_id for question in due}
    last = connection.execute(
        "SELECT c.subject_id FROM answer a JOIN question q ON q.id = a.question_id"
        " JOIN notion n ON n.id = q.notion_id JOIN chapter c ON c.id = n.chapter_id"
        " WHERE a.session_id = ? ORDER BY a.id DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    chosen = queue[0]
    if last is not None:
        chosen = next((q for q in queue if subject_of[q] != last[0]), queue[0])
    question = get_question(connection, chosen)
    assert question is not None  # it comes from the queue
    return _to_ask(connection, question, in_review=True)


def answer(
    connection: sqlite3.Connection,
    session_id: int | None,
    question_id: int,
    chosen_option: int | None,
    confidence: Confidence | None,
    seconds: int,
    now: datetime,
    answer_text: str | None = None,
) -> Correction:
    """Grade an answer without AI (T5), save it, and set the next date of a review
    question. An MCQ is answered with `chosen_option`, a value or a short answer with
    `answer_text`; nothing given is "Je ne sais pas", which needs no confidence."""
    question = get_question(connection, question_id)
    if question is None:
        raise ValueError(f"Question {question_id} does not exist.")
    mcq = question.format == "mcq"
    text = (answer_text or "").strip() or None
    given = chosen_option if mcq else text
    if given is not None and confidence is None and question.exercise is None:
        raise ValueError("Indique ta confiance avant de valider ta réponse.")
    if given is None:
        confidence = None  # "Je ne sais pas"
    correction = _grade(question, chosen_option, text)
    correction = replace(
        correction,
        priority=not correction.correct and confidence == "sure",
        solution=[step["text"] for step in question.content.get("steps", [])],
    )
    answer_id = record_answer(
        connection,
        NewAnswer(
            question_id,
            session_id,
            correction.correct,
            confidence,
            seconds,
            chosen_option=chosen_option if mcq else None,
            answer_text=None if mcq else text,
        ),
    )
    if question.dated:
        card = review(
            get_card(connection, question_id),
            question_id,
            correction.correct,
            confidence,
            now,
        )
        save_card(connection, card)
    return replace(correction, answer_id=answer_id)


def _grade(
    question: Question, chosen_option: int | None, text: str | None
) -> Correction:
    """The correction of an answer by the code (T5), before its priority is known."""
    content = question.content
    if question.format == "mcq":
        options = mcq_options(content)
        return Correction(
            grade_mcq(options, chosen_option),
            priority=False,
            correct_option=next(
                number for number, option in enumerate(options, 1) if option.correct
            ),
            explanations=[option.explanation for option in options],
        )
    if question.format == "value":
        right = text is not None and grade_value(
            content["value"], content["tolerance"], text, content.get("accepted", [])
        )
        return Correction(
            right,
            priority=False,
            expected=french_number(content["value"]),
            explanation=content.get("explanation"),
        )
    if question.format == "short":
        right = text is not None and grade_short(content["accepted"], text)
        return Correction(
            right,
            priority=False,
            expected=content["accepted"][0],
            explanation=content.get("explanation"),
        )
    if text is not None:
        raise ValueError(f"Question {question.id} is an open answer: Claude grades it.")
    # "Je ne sais pas" goes without Claude: the model answer, to read at once.
    return Correction(False, priority=False, expected=content["expected_answer"])


def finish(
    connection: sqlite3.Connection,
    session_id: int,
    completed: bool,
    day: date,
    now: datetime | None = None,
) -> bool:
    """End a session; return whether the day is now successful (R26). A session ends
    once its thoughts are planned or dropped (R17); a notion studied to the end is
    marked as studied (R13), and its solo problems not done come back the next day."""
    if undecided_thoughts(connection, session_id):
        raise ValueError(
            "Il reste des pensées à trier : planifie-les ou abandonne-les."
        )
    row = connection.execute(
        "SELECT kind, notion_id FROM study_session WHERE id = ?", (session_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"Session {session_id} does not exist.")
    kind, notion_id = row
    end_session(connection, session_id, completed)
    if kind == "notion" and completed and notion_id is not None:
        mark_studied(connection, notion_id)
        _date_solo_problems(connection, notion_id, now or datetime.now(UTC))
    return day in successful_days(day_sessions(connection))


def next_notion(connection: sqlite3.Connection, day: date) -> NotionToStudy | None:
    """The next notion to study, as the planning gives it (R36): in the subject
    furthest behind its final exam, the first one not studied yet whose questions are
    written; in the next subject while none is ready."""
    for course in by_urgency(day, courses_left(connection)):
        row = connection.execute(
            f"{_SELECT_NOTION} WHERE c.subject_id = ? AND n.studied_at IS NULL"
            " AND EXISTS (SELECT 1 FROM question q WHERE q.notion_id = n.id)"
            " ORDER BY c.number, n.number LIMIT 1",
            (course.subject_id,),
        ).fetchone()
        if row:
            return NotionToStudy(*row)
    return None


def find_notion(connection: sqlite3.Connection, notion_id: int) -> NotionToStudy | None:
    """A notion as it is studied; None if it does not exist."""
    row = connection.execute(
        f"{_SELECT_NOTION} WHERE n.id = ?", (notion_id,)
    ).fetchone()
    return NotionToStudy(*row) if row else None


def start_notion(
    connection: sqlite3.Connection, notion_id: int, day: date
) -> NotionSession:
    """Start the study of a notion (R13): a question already succeeded to warm up
    (R15), its pretests, its test, then its exercises (R14). Starting a chapter also
    asks for the preparation of the next one."""
    notion = find_notion(connection, notion_id)
    if notion is None:
        raise ValueError(f"Notion {notion_id} does not exist.")
    questions = [
        question
        for question in get_questions(connection, notion_id)
        if not question.reported
    ]
    if not questions:
        raise ValueError("Les questions de cette notion ne sont pas encore prêtes.")
    session_id = start_session(connection, "notion", day, notion_id=notion_id)
    _prepare_next_chapter(connection, notion_id)
    return NotionSession(
        session_id,
        notion,
        _warmup(connection, notion_id),
        [_to_ask(connection, q) for q in questions if q.role == "pretest"],
        [_to_ask(connection, q) for q in questions if q.role == "review"],
        [_to_ask(connection, e) for e in _exercise_step(connection, notion_id)],
    )


def notion_ends(
    connection: sqlite3.Connection, resource_id: int, day: date
) -> list[NotionEnd]:
    """The ends of the notions studied in a file, in the order of its pages (R37); a
    notion with fewer than 2 questions left to ask has none."""
    rows = connection.execute(
        "SELECT n.id, n.title, n.last_page FROM notion n"
        " JOIN chapter c ON c.id = n.chapter_id"
        " WHERE n.resource_id = ? AND n.studied_at IS NOT NULL"
        " ORDER BY n.last_page, c.number, n.number",
        (resource_id,),
    ).fetchall()
    ends = [
        NotionEnd(
            notion_id, title, last_page, len(_end_ids(connection, notion_id, day))
        )
        for notion_id, title, last_page in rows
    ]
    return [end for end in ends if end.questions >= 2]


def end_questions(
    connection: sqlite3.Connection, notion_id: int, day: date
) -> list[QuestionToAsk]:
    """The questions at the end of a notion (R37). Their answers are graded at once,
    without AI (T5), and set their next date like a review; an open answer is left to
    the daily queue, since Claude grades it."""
    if find_notion(connection, notion_id) is None:
        raise LookupError(f"Notion {notion_id} does not exist.")
    asked = [get_question(connection, k) for k in _end_ids(connection, notion_id, day)]
    return [_to_ask(connection, question) for question in asked if question]


def _end_ids(connection: sqlite3.Connection, notion_id: int, day: date) -> list[int]:
    """The closed review questions of a notion not answered on that day, the closest
    to being forgotten first, one never answered before them: 3 at most."""
    rows = connection.execute(
        "SELECT q.id FROM question q LEFT JOIN card c ON c.question_id = q.id"
        " WHERE q.notion_id = ? AND q.role = 'review' AND q.exercise IS NULL"
        " AND q.format IN ('mcq', 'value', 'short') AND q.reported_at IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM answer a WHERE a.question_id = q.id"
        " AND date(a.answered_at, 'localtime') = ?)"
        " ORDER BY c.due IS NOT NULL, c.due, q.position LIMIT ?",
        (notion_id, day.isoformat(), END_QUESTIONS),
    ).fetchall()
    return [question_id for (question_id,) in rows]


_SELECT_NOTION = (
    "SELECT n.id, n.title, n.summary, s.name, c.title, n.resource_id, n.first_page,"
    " n.last_page FROM notion n JOIN chapter c ON c.id = n.chapter_id"
    " JOIN subject s ON s.id = c.subject_id"
)


def _to_ask(
    connection: sqlite3.Connection, question: Question, in_review: bool = False
) -> QuestionToAsk:
    """A question as it is asked; an exercise with what it shows, and in a review a
    solo problem with the worked example of its notion while it is offered (R14)."""
    (subject,) = connection.execute(
        "SELECT s.name FROM notion n JOIN chapter c ON c.id = n.chapter_id"
        " JOIN subject s ON s.id = c.subject_id WHERE n.id = ?",
        (question.notion_id,),
    ).fetchone()
    (resource_id,) = connection.execute(
        "SELECT resource_id FROM notion WHERE id = ?", (question.notion_id,)
    ).fetchone()
    options = (
        [
            OptionToAsk(number, option.text)
            for number, option in enumerate(mcq_options(question.content), start=1)
        ]
        if question.format == "mcq"
        else []
    )
    return QuestionToAsk(
        question.id,
        question.role,
        question.format,
        question.statement,
        _shuffle.sample(options, len(options)),
        question.content.get("tolerance") if question.format == "value" else None,
        subject,
        resource_id,
        question.first_page,
        question.last_page,
        _exercise_view(connection, question, in_review),
        question.written,
    )


def _exercise_view(
    connection: sqlite3.Connection, question: Question, in_review: bool
) -> ExerciseView | None:
    if question.exercise is None:
        return None
    steps = question.content["steps"]
    given = [step["text"] for step in steps if step["given"]]
    worked = (
        _worked_example(connection, question.notion_id)
        if in_review and question.exercise == "solo"
        else None
    )
    return ExerciseView(
        question.exercise,
        question.content.get("topic", ""),
        given,
        len(steps) - len(given),
        worked,
    )


def _worked_example(
    connection: sqlite3.Connection, notion_id: int
) -> WorkedExample | None:
    """The worked example of a notion, while it is offered with its solo problems:
    until the last two of them are solved (R14)."""
    solo_results = [
        bool(correct)
        for (correct,) in connection.execute(
            "SELECT a.correct FROM answer a JOIN question q ON q.id = a.question_id"
            " WHERE q.notion_id = ? AND q.exercise = 'solo'"
            " ORDER BY a.answered_at, a.id",
            (notion_id,),
        )
    ]
    if not offers_worked_example(solo_results):
        return None
    worked = next(
        (
            e
            for e in get_exercises(connection, notion_id)
            if e.exercise == "worked" and not e.reported
        ),
        None,
    )
    if worked is None:
        return None
    return WorkedExample(
        worked.statement, [step["text"] for step in worked.content["steps"]]
    )


def _exercise_step(connection: sqlite3.Connection, notion_id: int) -> list[Question]:
    """The exercises of the step of a notion (R14): its worked example, its problem to
    complete, then its first solo problem; the other solo problems come back in the
    reviews. Those reported are left out."""
    exercises = [e for e in get_exercises(connection, notion_id) if not e.reported]
    return [
        exercise
        for kind in ("worked", "completion", "solo")
        for exercise in [next((e for e in exercises if e.exercise == kind), None)]
        if exercise is not None
    ]


def _date_solo_problems(
    connection: sqlite3.Connection, notion_id: int, now: datetime
) -> None:
    """At the end of a notion, its solo problems not done yet come back the next day:
    those beyond its exercise step, or not reached in time (R14)."""
    for exercise in get_exercises(connection, notion_id):
        if exercise.exercise != "solo" or exercise.reported:
            continue
        if get_card(connection, exercise.id) is not None:
            continue  # answered in the exercise step
        graded = connection.execute(
            "SELECT 1 FROM grading WHERE question_id = ? AND seconds IS NOT NULL"
            " AND status != 'failed'",
            (exercise.id,),
        ).fetchone()
        if graded is None:  # not answered while Claude grades it
            save_card(
                connection, Card(card_id=exercise.id, due=now + timedelta(days=1))
            )


def _warmup(connection: sqlite3.Connection, notion_id: int) -> QuestionToAsk | None:
    """A question already succeeded, of another notion, to start with (R15): the one
    closest to being forgotten. None before a first success."""
    row = connection.execute(
        "SELECT q.id FROM question q JOIN card c ON c.question_id = q.id"
        " JOIN notion n ON n.id = q.notion_id JOIN chapter ch ON ch.id = n.chapter_id"
        " JOIN subject s ON s.id = ch.subject_id"
        " WHERE s.status = 'active' AND q.notion_id != ? AND q.role = 'review'"
        " AND q.format = 'mcq' AND q.reported_at IS NULL"
        " AND (SELECT a.correct FROM answer a WHERE a.question_id = q.id"
        " ORDER BY a.id DESC LIMIT 1) = 1"
        " ORDER BY c.due LIMIT 1",
        (notion_id,),
    ).fetchone()
    if row is None:
        return None
    question = get_question(connection, row[0])
    assert question is not None  # it was just found
    return _to_ask(connection, question)


def _prepare_next_chapter(connection: sqlite3.Connection, notion_id: int) -> None:
    """Ask for the next chapter once this one is started, if nobody did yet."""
    row = connection.execute(
        "SELECT following.id FROM notion n JOIN chapter c ON c.id = n.chapter_id"
        " JOIN chapter following ON following.subject_id = c.subject_id"
        " AND following.number = c.number + 1 WHERE n.id = ?",
        (notion_id,),
    ).fetchone()
    if row is None:
        return
    (following,) = row
    if (
        not get_notions(connection, following)
        and preparation_state(connection, following) is None
    ):
        request_preparation(connection, following)
