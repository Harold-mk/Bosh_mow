"""The translation into French (T9). Claude writes questions, exercises and evaluations
in English (R5); the local model translates them in the background, on its own queue,
and each text translated is kept, so that the French shows at once. Code, formulas and
the terms of the glossary stay as they are, and what is French already is never sent:
explanations, gradings, the assistant, the questions the student wrote."""

import json
import re
import sqlite3
from collections.abc import Iterable, Sequence
from typing import Any

from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.schemas import T9Answer
from bosh_mow.ai.tasks import Handler, wake_worker
from bosh_mow.settings import get_settings

TASK = "t9"
PROMPT = "t9_v1"

# Code: a block between ``` or a span between backticks. A formula: $$…$$, or $…$ in a
# line; a $ followed or preceded by a space, or followed by a digit, is a price, as
# components/Markdown.tsx reads them.
CODE = re.compile(r"```.*?```|`[^`\n]+`", re.S)
FORMULA = re.compile(r"\$\$.+?\$\$|\$(?![\s$])[^$\n]+?(?<!\s)\$(?!\d)", re.S)
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+", re.M)
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
WORD = re.compile(r"[^\W\d_]{3,}")  # a word to translate: three letters at least


def texts_of(statement: str, content: dict[str, Any]) -> list[str]:
    """The English texts of a question, an exercise or a part of an evaluation, in the
    order they show, each once; never its explanations, written in French."""
    texts = [
        content.get("topic"),  # of an exercise
        content.get("case"),  # of a practical case, with its data
        content.get("data"),
        statement,
        *(option["text"] for option in content.get("options") or []),
        *(step["text"] for step in content.get("steps") or []),
        content.get("expected_answer"),
        *(content.get("criteria") or []),
    ]
    return list(dict.fromkeys(text for text in texts if text and text.strip()))


def needs_translation(text: str, glossary: Sequence[str]) -> bool:
    """Whether a text has words to translate beside its code, its formulas, its
    numbers and the terms of the glossary."""
    rest = FORMULA.sub(" ", CODE.sub(" ", text))
    for term in glossary:
        rest = _term(term).sub(" ", rest)
    return WORD.search(rest) is not None


def check_translation(english: str, french: str, glossary: Sequence[str]) -> list[str]:
    """The rules of T9 that a translation breaks: code and formulas as they are, the
    same paragraphs and list items, the glossary terms in English."""
    if not french.strip():
        return ["Translate the text: it is empty."]
    problems: list[str] = []
    # French may put them elsewhere in the sentence, never change, add or drop one.
    for name, spans in (("code", _code), ("formulas", _formulas)):
        kept = spans(english)
        if sorted(spans(french)) != sorted(kept):
            problems.append(
                f"Keep the {name} exactly as in the English text: {', '.join(kept)}."
                if kept
                else f"Add no {name}: the English text has none, so write it as plain"
                " text, as the English does."
            )
    paragraphs = _paragraphs(english)
    if _paragraphs(french) != paragraphs:
        problems.append(
            f"Keep the {paragraphs} paragraphs of the English text, separated by a"
            " blank line."
        )
    items = _list_items(english)
    if _list_items(french) != items:
        problems.append(f"Keep the {items} list items of the English text.")
    words = CODE.sub(" ", english)
    for term in glossary:
        if _term(term).search(words) and not _term(term).search(french):
            problems.append(f"Keep the glossary term {term} in English.")
    return problems


def check_translations(
    english: Sequence[str], french: Sequence[str], glossary: Sequence[str]
) -> list[str]:
    """The problems of a whole answer of T9: one translation per text, in order."""
    if len(french) != len(english):
        return [
            f"Give {len(english)} texts, one per text to translate, in the same order."
        ]
    return [
        f"Text {number}: {problem}"
        for number, (one, other) in enumerate(
            zip(english, french, strict=True), start=1
        )
        for problem in check_translation(one, other, glossary)
    ]


def queue_missing(connection: sqlite3.Connection) -> None:
    """Queue the translation of each question, exercise and part of an evaluation not
    asked yet, the reviews due soonest first; nothing while translation is off. A
    translation that failed is not asked again: its question stays in English."""
    settings = get_settings(connection)
    if settings is not None and not settings.translate:
        return
    asked = {
        next(iter(json.loads(data).items()))
        for (data,) in connection.execute(
            "SELECT input FROM ai_task WHERE kind = ?", (TASK,)
        )
    }
    questions = connection.execute(
        "SELECT q.id FROM question q LEFT JOIN card c ON c.question_id = q.id"
        " WHERE q.reported_at IS NULL"
        " AND NOT EXISTS (SELECT 1 FROM user_question u WHERE u.question_id = q.id)"
        " ORDER BY c.due IS NULL, c.due, q.id"
    ).fetchall()
    parts = connection.execute(
        "SELECT id FROM evaluation_question ORDER BY id"
    ).fetchall()
    missing = [
        item
        for item in [
            *(("question", id_) for (id_,) in questions),
            *(("evaluation_question", id_) for (id_,) in parts),
        ]
        if item not in asked
    ]
    if not missing:
        return
    with connection:
        connection.executemany(
            "INSERT INTO ai_task (kind, input) VALUES (?, ?)",
            [(TASK, json.dumps({key: id_})) for key, id_ in missing],
        )
    wake_worker()


def stop_translations(connection: sqlite3.Connection) -> None:
    """Translation switched off: what waits is dropped, asked again once it is on."""
    with connection:
        connection.execute(
            "DELETE FROM ai_task WHERE kind = ? AND status = 'pending'", (TASK,)
        )


def translation_handler(gateway: Gateway) -> Handler:
    """The background task TASK, on the local model: the texts of a question, an
    exercise or a part of an evaluation that are not translated yet."""

    def run(connection: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
        found = _item(connection, data)
        if found is None:
            return {"translated": 0}  # deleted meanwhile
        texts, glossary = found
        kept = french_of(connection, texts)
        missing = [
            text
            for text in texts
            if text not in kept and needs_translation(text, glossary)
        ]
        if not missing:
            return {"translated": 0}
        answer = gateway.ask(
            PROMPT,
            {"glossary": glossary, "texts": missing},
            T9Answer,
            check=lambda answer: check_translations(missing, answer.texts, glossary),
        )
        with connection:
            connection.executemany(
                "INSERT OR REPLACE INTO translation (english, french) VALUES (?, ?)",
                zip(missing, answer.texts, strict=True),
            )
        return {"translated": len(missing)}

    return run


def french_of(connection: sqlite3.Connection, texts: Iterable[str]) -> dict[str, str]:
    """The French of the texts already translated, by their English."""
    return dict(
        connection.execute(
            "SELECT english, french FROM translation"
            " WHERE english IN (SELECT value FROM json_each(?))",
            (json.dumps(list(texts), ensure_ascii=False),),
        ).fetchall()
    )


def _item(
    connection: sqlite3.Connection, data: dict[str, Any]
) -> tuple[list[str], list[str]] | None:
    """The texts of the item of a task and the glossary terms they use."""
    if "question" in data:
        row = connection.execute(
            "SELECT q.statement, q.content, c.subject_id FROM question q"
            " JOIN notion n ON n.id = q.notion_id JOIN chapter c ON c.id = n.chapter_id"
            " WHERE q.id = ?",
            (data["question"],),
        ).fetchone()
    else:
        row = connection.execute(
            "SELECT e.statement, e.content, v.subject_id FROM evaluation_question e"
            " JOIN evaluation v ON v.id = e.evaluation_id WHERE e.id = ?",
            (data["evaluation_question"],),
        ).fetchone()
    if row is None:
        return None
    statement, content, subject_id = row
    texts = texts_of(statement, json.loads(content))
    terms = connection.execute(
        "SELECT term FROM glossary_term WHERE subject_id = ? ORDER BY rowid",
        (subject_id,),
    ).fetchall()
    glossary = [
        term for (term,) in terms if any(_term(term).search(text) for text in texts)
    ]
    return texts, glossary


def _term(term: str) -> re.Pattern[str]:
    """A term of the glossary as a whole word, whatever its case."""
    return re.compile(rf"(?<![\w-]){re.escape(term)}(?![\w-])", re.IGNORECASE)


def _code(text: str) -> list[str]:
    return CODE.findall(text)


def _formulas(text: str) -> list[str]:
    return FORMULA.findall(CODE.sub(" ", text))


def _paragraphs(text: str) -> int:
    return len(
        [
            block
            for block in PARAGRAPH_BREAK.split(CODE.sub("code", text))
            if block.strip()
        ]
    )


def _list_items(text: str) -> int:
    return len(LIST_ITEM.findall(CODE.sub("code", text)))
