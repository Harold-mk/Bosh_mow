"""The assistant of the reader (T10, R30-R35): it explains a selected passage at once,
then checks with a single question that the explanation got through.

A conversation opens on a passage, tied to the notion whose pages hold it, or on the
document read, with no passage (R33): each of its requests is then tied to the page
read when it is asked, and to the notion of that page (R35). Each request is answered
at once, in its own thread, like an open answer (T6): by Claude, or by the local model
when Claude cannot (D6), which the panel says. The student may answer the question of
verification, graded like an open answer, and add it to the queue: it is then reviewed
like a question written by the student (T4).
Nothing of it counts for the reviews or the statistics until a question is added.
"""

import json
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from bosh_mow.ai.gateway import EngineTimeout, EngineUnavailable, Gateway, InvalidAnswer
from bosh_mow.ai.schemas import T10Answer
from bosh_mow.content.preparation import chapter_objectives, page_texts
from bosh_mow.content.user_questions import Passage, from_exchange, notions_at
from bosh_mow.db.connection import connect
from bosh_mow.grading.open_answers import CriterionResult, OpenQuestion
from bosh_mow.study.gradings import Grader

PROMPT = "t10_v2"
ACTIONS = ("explain", "why", "example", "step_by_step", "code", "develop", "free")
HISTORY = 6  # the last exchanges sent with a request (T10)
WORDS = 300  # about 200 asked (T10); longer, the reply is refused
LONGER_WORDS = 700  # "Développe": about 500 asked
CRITERIA = (2, 4)  # of the question of verification
# Asked on the document, before any answer: these act on the last one (T10).
ON_LAST_ANSWER = ("why", "example", "step_by_step", "code", "develop")
CUT = "L'app a été fermée avant la réponse de l'assistant : redemande-la."
CUT_GRADING = "L'app a été fermée avant la correction : réponds de nouveau."


@dataclass(frozen=True)
class Verification:
    """The question that checks an explanation got through (R32)."""

    statement: str  # in French
    expected_answer: str
    criteria: list[str]


@dataclass(frozen=True)
class VerificationGrading:
    """The grading of the answer to a question of verification, like an open answer."""

    status: str  # pending, done or failed
    criteria: list[CriterionResult]  # once done
    comment: str | None
    correct: bool | None
    provisional: bool  # by the local model (D6)
    detail: str | None  # why it failed


@dataclass(frozen=True)
class Exchange:
    id: int
    action: str  # one of ACTIONS
    question: str | None  # the student's own words, for the action free
    page: int  # read when it was asked: that of the passage, on a passage
    notion_id: int | None  # the notion whose pages hold that page (R35)
    status: str  # pending, done or failed
    explanation: str | None  # once done: Markdown, formulas in LaTeX (R30)
    pages: list[int]  # the pages it relies on (R33)
    out_of_book: str | None  # what goes beyond the document (R33)
    verification: Verification | None  # once done
    local: bool  # answered by the local model (D6)
    detail: str | None  # why it failed
    answer_text: str | None  # the student's answer to the verification
    grading: VerificationGrading | None  # once answered
    user_question_id: int | None  # once added to the queue (R35)


@dataclass(frozen=True)
class Conversation:
    id: int
    resource_id: int
    page: int  # of the passage, or where the conversation began
    passage: str | None  # None: on the document read (R33)
    notion_id: int | None  # the notion whose pages hold the passage (R35)
    notion_title: str | None
    exchanges: list[Exchange]  # the oldest first


@dataclass(frozen=True)
class Request:
    """What the assistant is asked (T10), and what its reply is checked against."""

    data: dict[str, Any]
    pages: int  # of the document
    longer: bool  # "Développe"


@dataclass(frozen=True)
class Explained:
    reply: T10Answer
    local: bool  # by the local model (D6)


type Explainer = Callable[[Request], Explained]


def open_conversation(connection: sqlite3.Connection, passage: Passage) -> int:
    """Open the assistant on a passage selected in the reader (R30), tied to the notion
    whose pages hold it (R35). Return its id."""
    if not passage.text.strip():
        raise ValueError("Sélectionne le passage à expliquer.")
    _check_page(connection, passage.resource_id, passage.page)
    notions = notions_at(connection, passage.resource_id, passage.page)
    with connection:
        conversation_id = connection.execute(
            "INSERT INTO conversation (resource_id, page, passage, notion_id)"
            " VALUES (?, ?, ?, ?)",
            (
                passage.resource_id,
                passage.page,
                passage.text.strip(),
                notions[0].id if notions else None,
            ),
        ).lastrowid
    assert conversation_id is not None
    return conversation_id


def open_on_document(
    connection: sqlite3.Connection, resource_id: int, page: int
) -> int:
    """Open the assistant on the document read, with no passage (R33), at the page
    shown. Return its id."""
    _check_page(connection, resource_id, page)
    with connection:
        conversation_id = connection.execute(
            "INSERT INTO conversation (resource_id, page) VALUES (?, ?)",
            (resource_id, page),
        ).lastrowid
    assert conversation_id is not None
    return conversation_id


def get_conversation(
    connection: sqlite3.Connection, conversation_id: int
) -> Conversation | None:
    """A conversation with the assistant and its exchanges; None if it does not
    exist."""
    row = connection.execute(
        "SELECT c.id, c.resource_id, c.page, c.passage, c.notion_id, n.title"
        " FROM conversation c LEFT JOIN notion n ON n.id = c.notion_id WHERE c.id = ?",
        (conversation_id,),
    ).fetchone()
    if row is None:
        return None
    rows = connection.execute(
        "SELECT e.id, e.action, e.question, e.page, e.notion_id, e.status, e.reply,"
        " e.local, e.detail, e.answer_text, e.grading, e.grading_detail,"
        " (SELECT u.id FROM user_question u WHERE u.exchange_id = e.id)"
        " FROM exchange e WHERE e.conversation_id = ? ORDER BY e.id",
        (conversation_id,),
    ).fetchall()
    return Conversation(*row, [_exchange(one) for one in rows])


def ask_assistant(
    connection: sqlite3.Connection,
    conversation_id: int,
    action: str,
    question: str | None = None,
    page: int | None = None,
) -> int:
    """Note a request to the assistant: a quick action, or the student's own question
    on the passage (R30). On the document, `page` is the page read: the request is
    tied to it and to its notion (R35). Return the id of its exchange, to answer at
    once."""
    conversation = get_conversation(connection, conversation_id)
    if conversation is None:
        raise LookupError(f"Conversation {conversation_id} does not exist.")
    if action not in ACTIONS:
        raise ValueError(f"L'action {action} n'existe pas.")
    if action == "free":
        if question is None or not question.strip():
            raise ValueError("Écris ta question sur ce passage.")
        question = question.strip()
    else:
        question = None
    answered = connection.execute(
        "SELECT 1 FROM exchange WHERE conversation_id = ? AND status = 'done'",
        (conversation_id,),
    ).fetchone()
    if conversation.passage is not None:
        if action == "develop" and answered is None:
            raise ValueError(
                "Demande d'abord une explication : il n'y a rien à développer."
            )
        page, notion_id = conversation.page, conversation.notion_id
    else:
        if action == "explain":
            raise ValueError("Sélectionne d'abord le passage à expliquer.")
        if action in ON_LAST_ANSWER and answered is None:
            raise ValueError(
                "Pose d'abord ta question : l'assistant n'a encore rien expliqué."
            )
        if page is None:
            raise ValueError("Indique la page que tu lis.")
        _check_page(connection, conversation.resource_id, page)
        notions = notions_at(connection, conversation.resource_id, page)
        notion_id = notions[0].id if notions else None
    with connection:
        exchange_id = connection.execute(
            "INSERT INTO exchange (conversation_id, action, question, page, notion_id)"
            " VALUES (?, ?, ?, ?, ?)",
            (conversation_id, action, question, page, notion_id),
        ).lastrowid
    assert exchange_id is not None
    return exchange_id


def answer_in_background(database: Path, exchange_id: int, explain: Explainer) -> None:
    """Answer a request at once, in its own thread, with its own connection."""
    _in_background(
        database,
        f"assistant-{exchange_id}",
        lambda connection: run_exchange(connection, exchange_id, explain),
    )


def run_exchange(
    connection: sqlite3.Connection, exchange_id: int, explain: Explainer
) -> None:
    """Answer a request and save the reply; a request that cannot be answered fails,
    and says why."""
    pending = connection.execute(
        "SELECT 1 FROM exchange WHERE id = ? AND status = 'pending'", (exchange_id,)
    ).fetchone()
    if pending is None:
        return  # answered meanwhile, or cut by the end of the app
    try:
        explained = explain(_request(connection, exchange_id))
    except Exception as error:  # no model, an invalid reply twice, or a bug: say why
        _finish(connection, exchange_id, "status = 'failed', detail = ?", (str(error),))
        return
    _finish(
        connection,
        exchange_id,
        "status = 'done', reply = ?, local = ?",
        (explained.reply.model_dump_json(), explained.local),
    )


def explain(gateway: Gateway, request: Request) -> T10Answer:
    """Ask a model to explain the passage (T10), checking its reply."""
    return gateway.ask(
        PROMPT,
        request.data,
        T10Answer,
        check=lambda reply: check_reply(reply, request.pages, longer=request.longer),
    )


def explain_with_fallback(claude: Gateway, local: Gateway) -> Explainer:
    """Explain with Claude; when Claude cannot (offline, plan limit, too long, invalid
    twice), with the local model, which the panel says (D6). When neither can, Claude's
    failure stands."""

    def run(request: Request) -> Explained:
        try:
            return Explained(explain(claude, request), local=False)
        except (EngineUnavailable, EngineTimeout, InvalidAnswer) as failure:
            try:
                return Explained(explain(local, request), local=True)
            except (EngineUnavailable, EngineTimeout, InvalidAnswer):
                raise failure from None

    return run


def check_reply(reply: T10Answer, pages: int, *, longer: bool) -> list[str]:
    """What breaks the rules of T10, in sentences for the model; [] if nothing. `pages`
    is the number of pages of the document; `longer`, the request "Développe"."""
    problems: list[str] = []
    words = len(reply.explanation.split())
    most = LONGER_WORDS if longer else WORDS
    if words == 0:
        problems.append("The explanation cannot be empty.")
    elif words > most:
        problems.append(f"The explanation has {words} words: keep it under {most}.")
    outside = [page for page in reply.pages if not 1 <= page <= pages]
    if outside:
        problems.append(
            f"The pages {outside} are not in the document, which has {pages} pages."
        )
    if not reply.pages and not (reply.out_of_book or "").strip():
        problems.append(
            "Cite at least one page of the document, or say in out_of_book what goes"
            " beyond it."
        )
    check = reply.verification
    if not check.statement.strip():
        problems.append("The verification needs its question.")
    if not check.expected_answer.strip():
        problems.append("The verification needs its expected answer.")
    least, most = CRITERIA
    criteria = [criterion for criterion in check.criteria if criterion.strip()]
    if len(criteria) != len(check.criteria) or not least <= len(criteria) <= most:
        problems.append(
            f"Give the verification {least} to {most} criteria, none of them empty,"
            f" not {len(check.criteria)}."
        )
    return problems


def answer_verification(
    connection: sqlite3.Connection, exchange_id: int, text: str
) -> None:
    """Note the student's answer to the question of verification (R32), to be graded
    at once; a new answer replaces the last one."""
    row = connection.execute(
        "SELECT status FROM exchange WHERE id = ?", (exchange_id,)
    ).fetchone()
    if row is None:
        raise LookupError(f"Exchange {exchange_id} does not exist.")
    if row[0] != "done":
        raise ValueError(
            "L'assistant n'a pas encore répondu : sa question de vérification n'est"
            " pas encore là."
        )
    if not text.strip():
        raise ValueError("Écris ta réponse à la question de vérification.")
    _finish(
        connection,
        exchange_id,
        "answer_text = ?, grading = NULL, grading_detail = NULL",
        (text.strip(),),
    )


def grade_verification_in_background(
    database: Path, exchange_id: int, grade: Grader
) -> None:
    """Grade the answer to a verification at once, in its own thread."""
    _in_background(
        database,
        f"verification-{exchange_id}",
        lambda connection: grade_verification(connection, exchange_id, grade),
    )


def grade_verification(
    connection: sqlite3.Connection, exchange_id: int, grade: Grader
) -> None:
    """Grade the answer to a question of verification like an open answer (T6), by
    Claude or by the local model (D6); a grading that cannot be done fails, and says
    why."""
    row = connection.execute(
        "SELECT reply, answer_text FROM exchange WHERE id = ? AND answer_text IS NOT"
        " NULL AND grading IS NULL AND grading_detail IS NULL",
        (exchange_id,),
    ).fetchone()
    if row is None:
        return  # graded meanwhile
    reply, text = row
    check = T10Answer.model_validate_json(reply).verification
    question = OpenQuestion(check.statement, check.expected_answer, check.criteria, [])
    try:
        graded = grade(question, text)
        changes, value = "grading = ?", json.dumps(asdict(graded), ensure_ascii=False)
    except Exception as error:  # no model, an invalid answer twice, or a bug
        changes, value = "grading_detail = ?", str(error)
    with connection:  # only if the student has not answered again meanwhile
        connection.execute(
            f"UPDATE exchange SET {changes} WHERE id = ? AND answer_text = ?",
            (value, exchange_id, text),
        )


def add_to_queue(connection: sqlite3.Connection, exchange_id: int) -> int:
    """Add the question of verification of an exchange to the queue (« Ajouter à ma
    file »), taken as it is: a question written by the student on the notion and the
    page of the passage (R35), to review before it enters the reviews (T4). Return its
    id."""
    row = connection.execute(
        "SELECT e.status, e.reply, c.resource_id, e.page, c.passage, e.notion_id,"
        " (SELECT u.id FROM user_question u WHERE u.exchange_id = e.id)"
        " FROM exchange e JOIN conversation c ON c.id = e.conversation_id"
        " WHERE e.id = ?",
        (exchange_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"Exchange {exchange_id} does not exist.")
    status, reply, resource_id, page, passage, notion_id, added = row
    if added is not None:
        raise ValueError("Cette question est déjà dans « Créées par toi ».")
    if status != "done":
        raise ValueError("L'assistant n'a pas encore répondu.")
    if notion_id is None:
        where = "Cette page" if passage is None else "Ce passage"
        raise ValueError(
            f"{where} n'appartient à aucune notion : sa question ne peut pas entrer"
            " dans ta file."
        )
    (chapter_id,) = connection.execute(
        "SELECT chapter_id FROM notion WHERE id = ?", (notion_id,)
    ).fetchone()
    statement = T10Answer.model_validate_json(reply).verification.statement
    return from_exchange(
        connection, chapter_id, statement, resource_id, page, passage, exchange_id
    )


def end_unanswered(connection: sqlite3.Connection) -> None:
    """At the start of the app: the requests and the gradings cut by its end fail,
    and say so; the student asks again."""
    with connection:
        connection.execute(
            "UPDATE exchange SET status = 'failed', detail = ?"
            " WHERE status = 'pending'",
            (CUT,),
        )
        connection.execute(
            "UPDATE exchange SET grading_detail = ? WHERE answer_text IS NOT NULL"
            " AND grading IS NULL AND grading_detail IS NULL",
            (CUT_GRADING,),
        )


def _request(connection: sqlite3.Connection, exchange_id: int) -> Request:
    """What the assistant needs (T10): the passage, or none on the document; the page
    read and its notion; the notions and the objectives of its chapter (R33); the
    request, and the last exchanges of the conversation."""
    conversation_id, action, question, page, notion_id = connection.execute(
        "SELECT conversation_id, action, question, page, notion_id FROM exchange"
        " WHERE id = ?",
        (exchange_id,),
    ).fetchone()
    resource_id, passage = connection.execute(
        "SELECT resource_id, passage FROM conversation WHERE id = ?",
        (conversation_id,),
    ).fetchone()
    (subject,) = connection.execute(
        "SELECT s.name FROM resource r JOIN subject s ON s.id = r.subject_id"
        " WHERE r.id = ?",
        (resource_id,),
    ).fetchone()
    notion = connection.execute(
        "SELECT title, summary, first_page, last_page, chapter_id FROM notion"
        " WHERE id = ?",
        (notion_id,),
    ).fetchone()
    chapter = _chapter_at(connection, resource_id, page, notion[4] if notion else None)
    pages = _page_count(connection, resource_id)
    data = {
        "subject": subject,
        "chapter": chapter[1] if chapter else None,
        "notion": (
            {
                "title": notion[0],
                "summary": notion[1],
                "first_page": notion[2],
                "last_page": notion[3],
            }
            if notion
            else None
        ),
        "notions": _chapter_notions(connection, chapter[0], resource_id)
        if chapter
        else [],
        "objectives": chapter_objectives(connection, chapter[0]) if chapter else [],
        "passage": {"page": page, "text": passage} if passage else None,
        "page": page_texts(connection, resource_id, page, page)[0],
        "pages": pages,
        "request": {"action": action, "question": question},
        "history": _history(connection, conversation_id, exchange_id),
    }
    return Request(data, pages, longer=action == "develop")


def _chapter_at(
    connection: sqlite3.Connection, resource_id: int, page: int, chapter_id: int | None
) -> tuple[int, str] | None:
    """The chapter studied at a page of a file, as (id, title): that of the notion of
    the page if any, else the one whose pages of the file hold it; None if none."""
    if chapter_id is not None:
        return connection.execute(
            "SELECT id, title FROM chapter WHERE id = ?", (chapter_id,)
        ).fetchone()
    return connection.execute(
        "SELECT c.id, c.title FROM chapter_source s JOIN chapter c ON c.id ="
        " s.chapter_id WHERE s.resource_id = ? AND s.first_page <= ?"
        " AND ? <= s.last_page ORDER BY c.number LIMIT 1",
        (resource_id, page, page),
    ).fetchone()


def _chapter_notions(
    connection: sqlite3.Connection, chapter_id: int, resource_id: int
) -> list[dict[str, Any]]:
    """The notions of a chapter in a file, with their pages, in the order of the
    course: what the assistant may point to (R33)."""
    return [
        {"title": title, "first_page": first, "last_page": last}
        for title, first, last in connection.execute(
            "SELECT title, first_page, last_page FROM notion"
            " WHERE chapter_id = ? AND resource_id = ? ORDER BY number",
            (chapter_id, resource_id),
        )
    ]


def _history(
    connection: sqlite3.Connection, conversation_id: int, before: int
) -> list[dict[str, Any]]:
    """The last exchanges answered in a conversation before an exchange, the oldest
    first."""
    rows = connection.execute(
        "SELECT action, question, reply FROM exchange WHERE conversation_id = ?"
        " AND status = 'done' AND id < ? ORDER BY id DESC LIMIT ?",
        (conversation_id, before, HISTORY),
    ).fetchall()
    return [
        {
            "request": {"action": action, "question": question},
            "explanation": T10Answer.model_validate_json(reply).explanation,
        }
        for action, question, reply in reversed(rows)
    ]


def _exchange(row: tuple[Any, ...]) -> Exchange:
    (
        exchange_id,
        action,
        question,
        page,
        notion_id,
        status,
        reply_json,
        local,
        detail,
        answer_text,
        grading,
        grading_detail,
        user_question_id,
    ) = row
    reply = T10Answer.model_validate_json(reply_json) if reply_json else None
    return Exchange(
        exchange_id,
        action,
        question,
        page,
        notion_id,
        status,
        reply.explanation if reply else None,
        reply.pages if reply else [],
        reply.out_of_book if reply else None,
        Verification(**reply.verification.model_dump()) if reply else None,
        bool(local),
        detail,
        answer_text,
        _grading(answer_text, grading, grading_detail),
        user_question_id,
    )


def _grading(
    answer_text: str | None, grading: str | None, detail: str | None
) -> VerificationGrading | None:
    if answer_text is None:
        return None
    if grading is None:
        status = "failed" if detail else "pending"
        return VerificationGrading(status, [], None, None, False, detail)
    graded = json.loads(grading)
    return VerificationGrading(
        "done",
        [CriterionResult(**one) for one in graded["criteria"]],
        graded["comment"],
        graded["correct"],
        graded["provisional"],
        None,
    )


def _check_page(connection: sqlite3.Connection, resource_id: int, page: int) -> None:
    if not 1 <= page <= _page_count(connection, resource_id):
        raise ValueError(f"La page {page} n'existe pas dans ce fichier.")


def _page_count(connection: sqlite3.Connection, resource_id: int) -> int:
    row = connection.execute(
        "SELECT (SELECT COUNT(*) FROM page p WHERE p.resource_id = r.id)"
        " FROM resource r WHERE r.id = ?",
        (resource_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"File {resource_id} does not exist.")
    return row[0]


def _finish(
    connection: sqlite3.Connection,
    exchange_id: int,
    changes: str,
    values: tuple[Any, ...],
) -> None:
    with connection:
        connection.execute(
            f"UPDATE exchange SET {changes} WHERE id = ?", (*values, exchange_id)
        )


def _in_background(
    database: Path, name: str, work: Callable[[sqlite3.Connection], None]
) -> None:
    def run() -> None:
        with closing(connect(database)) as connection:
            work(connection)

    threading.Thread(target=run, name=name, daemon=True).start()
