"""Questions written by the student (T4), from a passage of the reader or from the
Chapitre page.

Claude completes each one in the background with what its grading needs (T6): a model
answer, criteria and frequent errors, and a clearer wording when the question is
ambiguous. The question stays as written; the student reviews the completion, and only
then does the question enter the reviews: a wrong expected answer would make every
grading wrong. While Claude is away, the question waits as a draft, which the student
may also complete alone. The question of verification of the assistant (T10) comes the
same way, taken as it is, to review before it enters the reviews (R35).
"""

import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fsrs import Card

from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.schemas import T4Answer, T10Answer
from bosh_mow.ai.tasks import Handler, add_task, latest_task_with, retry_now
from bosh_mow.content.preparation import chapter_objectives, page_texts
from bosh_mow.content.repository import (
    Level,
    NewQuestion,
    Notion,
    QuestionType,
    add_question,
    get_notions,
)
from bosh_mow.study.repository import save_card

TASK = "t4"  # complete a question written by the student
PROMPT = "t4_v1"
CRITERIA = (2, 4)  # how many criteria Claude writes (T4)
OWN_CRITERIA = (1, 4)  # how many the student may write alone


@dataclass(frozen=True)
class Passage:
    """A passage selected in the reader: its file, its page and its text."""

    resource_id: int
    page: int
    text: str


@dataclass(frozen=True)
class Proposal:
    """What Claude proposes for a question written by the student (T4)."""

    notion_id: int
    notion_title: str
    type: QuestionType
    level: Level
    difficulty: int
    first_page: int
    last_page: int
    expected_answer: str
    criteria: list[str]
    frequent_errors: list[str]
    reformulation: str | None  # a clearer question; the student chooses
    out_of_course: bool  # the answer is not in the document


@dataclass(frozen=True)
class UserQuestion:
    id: int
    chapter_id: int
    chapter_number: int  # in its subject, from 1
    statement: str  # as written, in its language
    resource_id: int | None  # the file of its passage
    page: int | None  # the page of its passage; None from the Chapitre page
    passage: str | None
    status: str  # waiting (for Claude), ready (to review), failed or added
    detail: str | None  # why it waits, or why it failed
    proposal: Proposal | None  # once Claude has completed it
    question_id: int | None  # once added to the reviews


@dataclass(frozen=True)
class Reviewed:
    """A question as the student adds it to the reviews: in their words or in those
    Claude proposed, with Claude's completion read again, or written alone."""

    statement: str
    notion_id: int
    type: QuestionType
    level: Level
    difficulty: int
    first_page: int
    last_page: int
    expected_answer: str
    criteria: list[str]
    frequent_errors: list[str]


def from_passage(
    connection: sqlite3.Connection, passage: Passage, statement: str
) -> int:
    """Write a question on a passage of the reader; Claude completes it in the
    background, on the notion whose pages hold the passage (R35). Return its id."""
    notions = notions_at(connection, passage.resource_id, passage.page)
    _check_statement(statement)
    if not notions:
        raise ValueError(
            "Ce passage n'appartient à aucune notion : crée ta question depuis la page"
            " de son chapitre une fois ses notions découpées."
        )
    return _add(connection, notions[0].chapter_id, statement, passage)


def from_chapter(
    connection: sqlite3.Connection, chapter_id: int, statement: str
) -> int:
    """Write a question from the Chapitre page; Claude completes it in the background
    and finds the notion of the chapter it is about. Return its id."""
    _check_statement(statement)
    if not get_notions(connection, chapter_id):
        raise ValueError(
            "Les notions de ce chapitre ne sont pas encore découpées : tu pourras y"
            " créer une question une fois le chapitre préparé."
        )
    return _add(connection, chapter_id, statement, None)


def from_exchange(
    connection: sqlite3.Connection,
    chapter_id: int,
    statement: str,
    resource_id: int,
    page: int,
    passage: str | None,
    exchange_id: int,
) -> int:
    """Take the question of verification of an exchange with the assistant (T10) as
    a question written by the student: ready to review, with the expected answer and
    the criteria of the assistant, without asking Claude again. It keeps the page read
    when it was asked, and the passage if any (None: on the document). Return its
    id."""
    _check_statement(statement)
    with connection:
        user_question_id = connection.execute(
            "INSERT INTO user_question (chapter_id, statement, resource_id, page,"
            " passage, exchange_id) VALUES (?, ?, ?, ?, ?, ?)",
            (
                chapter_id,
                statement.strip(),
                resource_id,
                page,
                passage.strip() if passage else None,
                exchange_id,
            ),
        ).lastrowid
    assert user_question_id is not None
    return user_question_id


def get_user_question(
    connection: sqlite3.Connection, user_question_id: int
) -> UserQuestion | None:
    """A question written by the student and where it stands; None if it does not
    exist."""
    row = connection.execute(
        f"{_SELECT} WHERE u.id = ?", (user_question_id,)
    ).fetchone()
    return _user_question(connection, row) if row else None


def chapter_questions(
    connection: sqlite3.Connection, chapter_id: int
) -> list[UserQuestion]:
    """The questions written by the student on a chapter, the last one first."""
    rows = connection.execute(
        f"{_SELECT} WHERE u.chapter_id = ? ORDER BY u.id DESC", (chapter_id,)
    ).fetchall()
    return [_user_question(connection, row) for row in rows]


def complete_question(
    connection: sqlite3.Connection, gateway: Gateway, user_question_id: int
) -> T4Answer:
    """Ask Claude what a question written by the student needs to be graded (T4), on
    the pages of the notions it may be about.

    Raises EngineUnavailable if Claude cannot answer now; InvalidAnswer if the answer
    breaks the rules of T4 twice in a row.
    """
    question = get_user_question(connection, user_question_id)
    if question is None:
        raise ValueError(f"Question {user_question_id} does not exist.")
    notions = _candidates(connection, question)
    if not notions:
        raise ValueError("Les notions de ce chapitre n'existent plus.")
    chapter, subject = connection.execute(
        "SELECT c.title, s.name FROM chapter c JOIN subject s ON s.id = c.subject_id"
        " WHERE c.id = ?",
        (question.chapter_id,),
    ).fetchone()
    passage = (
        {"page": question.page, "text": question.passage}
        if question.page is not None
        else None
    )
    data = {
        "subject": subject,
        "chapter": {
            "title": chapter,
            "objectives": chapter_objectives(connection, question.chapter_id),
        },
        "question": question.statement,
        "passage": passage,
        "notions": [
            {
                "id": notion.id,
                "title": notion.title,
                "summary": notion.summary,
                "first_page": notion.first_page,
                "last_page": notion.last_page,
                "pages": page_texts(
                    connection, notion.resource_id, notion.first_page, notion.last_page
                ),
            }
            for notion in notions
        ],
    }
    ranges = {notion.id: (notion.first_page, notion.last_page) for notion in notions}
    return gateway.ask(
        PROMPT,
        data,
        T4Answer,
        check=lambda answer: check_completion(answer, ranges, question.page),
    )


def check_completion(
    answer: T4Answer, notions: Mapping[int, tuple[int, int]], page: int | None
) -> list[str]:
    """What breaks the rules of T4, in sentences for Claude; [] if nothing. `notions`
    gives the pages of each notion offered; `page` is the page of the passage."""
    problems: list[str] = []
    if answer.notion not in notions:
        problems.append(
            f"The notion {answer.notion} is not among those given: {sorted(notions)}."
        )
    else:
        first, last = notions[answer.notion]
        if not first <= answer.first_page <= answer.last_page <= last:
            problems.append(
                f"The pages {answer.first_page} to {answer.last_page} are not within"
                f" the pages {first} to {last} of the notion."
            )
    if page is not None and not answer.first_page <= page <= answer.last_page:
        problems.append(f"The pages must include page {page}, where the passage is.")
    if not answer.expected_answer.strip():
        problems.append("The expected answer cannot be empty.")
    least, most = CRITERIA
    criteria = [criterion for criterion in answer.criteria if criterion.strip()]
    if len(criteria) != len(answer.criteria) or not least <= len(criteria) <= most:
        problems.append(
            f"Give {least} to {most} criteria, none of them empty, not"
            f" {len(answer.criteria)}."
        )
    if not 1 <= answer.difficulty <= 3:
        problems.append(f"The difficulty is 1, 2 or 3, not {answer.difficulty}.")
    return problems


def completion_handler(gateway: Gateway) -> Handler:
    """The background task TASK: Claude's completion of a question written by the
    student, kept as the result of the task until the student reviews it."""

    def run(connection: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
        question = get_user_question(connection, data["user_question_id"])
        if question is None or question.question_id is not None:
            return {}  # removed, or completed by the student meanwhile
        return complete_question(connection, gateway, question.id).model_dump()

    return run


def add_to_reviews(
    connection: sqlite3.Connection,
    user_question_id: int,
    reviewed: Reviewed,
    now: datetime,
) -> int:
    """Add a question written by the student to the reviews, once reviewed: an open
    answer graded by Claude (T6), on its notion. On a notion already studied it is due
    at once; otherwise it is asked with the test of its notion (R13). Return the id of
    the question."""
    question = get_user_question(connection, user_question_id)
    if question is None:
        raise LookupError(f"Question {user_question_id} does not exist.")
    if question.question_id is not None:
        raise ValueError("Cette question est déjà dans tes révisions.")
    _check_statement(reviewed.statement)
    notion = next(
        (
            one
            for one in _candidates(connection, question)
            if one.id == reviewed.notion_id
        ),
        None,
    )
    if notion is None:
        raise ValueError("Choisis l'une des notions de ce chapitre.")
    if (
        not notion.first_page
        <= reviewed.first_page
        <= reviewed.last_page
        <= notion.last_page
    ):
        raise ValueError(
            f"Les pages {reviewed.first_page} à {reviewed.last_page} ne sont pas"
            f" celles de la notion, de {notion.first_page} à {notion.last_page}."
        )
    if question.page is not None and not (
        reviewed.first_page <= question.page <= reviewed.last_page
    ):
        raise ValueError(
            f"Les pages doivent comprendre la page {question.page} du passage."
        )
    if not reviewed.expected_answer.strip():
        raise ValueError(
            "Écris la réponse attendue : elle sert à corriger tes réponses."
        )
    criteria = [
        criterion.strip() for criterion in reviewed.criteria if criterion.strip()
    ]
    least, most = OWN_CRITERIA
    if not least <= len(criteria) <= most:
        raise ValueError(
            f"Donne de {least} à {most} critères : ce qu'une bonne réponse doit dire."
        )
    if not 1 <= reviewed.difficulty <= 3:
        raise ValueError("La difficulté va de 1 à 3.")
    question_id = add_question(
        connection,
        notion.id,
        NewQuestion(
            "review",
            reviewed.type,
            reviewed.level,
            "open",
            reviewed.difficulty,
            reviewed.statement.strip(),
            reviewed.first_page,
            reviewed.last_page,
            {
                "expected_answer": reviewed.expected_answer.strip(),
                "criteria": criteria,
                "frequent_errors": [
                    error.strip() for error in reviewed.frequent_errors if error.strip()
                ],
            },
        ),
    )
    if notion.studied:
        save_card(connection, Card(card_id=question_id, due=now))
    with connection:
        connection.execute(
            "UPDATE user_question SET question_id = ? WHERE id = ?",
            (question_id, user_question_id),
        )
    return question_id


def retry_completion(connection: sqlite3.Connection, user_question_id: int) -> None:
    """Ask Claude again: at once if the question waits for it, anew if it failed."""
    question = get_user_question(connection, user_question_id)
    if question is None:
        raise LookupError(f"Question {user_question_id} does not exist.")
    if question.question_id is not None:
        raise ValueError("Cette question est déjà dans tes révisions.")
    task = latest_task_with(connection, TASK, "user_question_id", user_question_id)
    if task is not None and task.status == "pending":
        retry_now(connection, task.id)
    elif task is None or task.status == "failed":
        _ask(connection, question.chapter_id, user_question_id)


def remove_user_question(connection: sqlite3.Connection, user_question_id: int) -> None:
    """Drop a question written by the student, until it is added to the reviews."""
    question = get_user_question(connection, user_question_id)
    if question is None:
        raise LookupError(f"Question {user_question_id} does not exist.")
    if question.question_id is not None:
        raise ValueError(
            "Cette question est déjà dans tes révisions : signale-la pour l'en retirer."
        )
    with connection:
        connection.execute(
            "DELETE FROM user_question WHERE id = ?", (user_question_id,)
        )


_SELECT = (
    "SELECT u.id, u.chapter_id, c.number, u.statement, u.resource_id, u.page,"
    " u.passage, u.question_id, u.exchange_id FROM user_question u"
    " JOIN chapter c ON c.id = u.chapter_id"
)


def _user_question(
    connection: sqlite3.Connection, row: tuple[Any, ...]
) -> UserQuestion:
    question_id: int | None = row[7]
    exchange_id: int | None = row[8]
    task = latest_task_with(connection, TASK, "user_question_id", row[0])
    proposal = None
    if question_id is not None:
        status = "added"
    elif exchange_id is not None:  # from the assistant (T10): never asked to Claude
        status = "ready"
        proposal = _assistant_proposal(connection, exchange_id, row[5])
    elif task is None or task.status in ("pending", "running"):
        status = "waiting"
    elif task.status == "done":
        status = "ready"
        proposal = _proposal(connection, task.result or {})
    else:
        status = "failed"
    detail = (
        task.error if task is not None and status in ("waiting", "failed") else None
    )
    return UserQuestion(*row[:7], status, detail, proposal, question_id)


def _proposal(
    connection: sqlite3.Connection, result: dict[str, Any]
) -> Proposal | None:
    """Claude's completion as the student reviews it, with the title of its notion."""
    if "notion" not in result:
        return None
    answer = T4Answer.model_validate(result)
    row = connection.execute(
        "SELECT title FROM notion WHERE id = ?", (answer.notion,)
    ).fetchone()
    if row is None:
        return None  # the notions were cut again
    return Proposal(
        answer.notion,
        row[0],
        answer.type,
        answer.level,
        answer.difficulty,
        answer.first_page,
        answer.last_page,
        answer.expected_answer,
        answer.criteria,
        answer.frequent_errors,
        answer.reformulation,
        answer.out_of_course,
    )


def _assistant_proposal(
    connection: sqlite3.Connection, exchange_id: int, page: int
) -> Proposal | None:
    """The question of verification of the assistant as the student reviews it: on
    the notion of the page read when it was asked, at that page (R35)."""
    row = connection.execute(
        "SELECT e.reply, n.id, n.title FROM exchange e"
        " JOIN notion n ON n.id = e.notion_id WHERE e.id = ?",
        (exchange_id,),
    ).fetchone()
    if row is None:
        return None  # the notions were cut again
    reply = T10Answer.model_validate_json(row[0])
    check = reply.verification
    return Proposal(
        row[1],
        row[2],
        "concept",
        "explain",
        2,
        page,
        page,
        check.expected_answer,
        check.criteria,
        [],
        None,
        reply.out_of_book is not None,
    )


def _check_statement(statement: str) -> None:
    if not statement.strip():
        raise ValueError("Écris ta question avant de l'ajouter.")


def _add(
    connection: sqlite3.Connection,
    chapter_id: int,
    statement: str,
    passage: Passage | None,
) -> int:
    with connection:
        user_question_id = connection.execute(
            "INSERT INTO user_question (chapter_id, statement, resource_id, page,"
            " passage) VALUES (?, ?, ?, ?, ?)",
            (
                chapter_id,
                statement.strip(),
                passage.resource_id if passage else None,
                passage.page if passage else None,
                passage.text.strip() if passage else None,
            ),
        ).lastrowid
    assert user_question_id is not None
    _ask(connection, chapter_id, user_question_id)
    return user_question_id


def _ask(
    connection: sqlite3.Connection, chapter_id: int, user_question_id: int
) -> None:
    (subject_id,) = connection.execute(
        "SELECT subject_id FROM chapter WHERE id = ?", (chapter_id,)
    ).fetchone()
    add_task(connection, TASK, {"user_question_id": user_question_id}, subject_id)


def _candidates(connection: sqlite3.Connection, question: UserQuestion) -> list[Notion]:
    """The notions a question may be about: those whose pages hold its passage, or
    those of its chapter."""
    if question.resource_id is not None and question.page is not None:
        return notions_at(connection, question.resource_id, question.page)
    return get_notions(connection, question.chapter_id)


def notions_at(
    connection: sqlite3.Connection, resource_id: int, page: int
) -> list[Notion]:
    """The notions whose pages hold a page of a file, in the order of the course."""
    chapters = connection.execute(
        "SELECT DISTINCT n.chapter_id, c.number FROM notion n"
        " JOIN chapter c ON c.id = n.chapter_id"
        " WHERE n.resource_id = ? AND n.first_page <= ? AND ? <= n.last_page"
        " ORDER BY c.number",
        (resource_id, page, page),
    ).fetchall()
    return [
        notion
        for chapter_id, _ in chapters
        for notion in get_notions(connection, chapter_id)
        if notion.resource_id == resource_id
        and notion.first_page <= page <= notion.last_page
    ]
