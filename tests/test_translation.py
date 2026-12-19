"""Tests of the translation into French (T9): the texts of a question that are
translated, the checks on what the local model answers, its own queue, and the
translations kept."""

import json
import sqlite3
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fake_ai import FakeEngine
from fastapi.testclient import TestClient
from test_exercise_preparation import answer as t3_answer
from test_sessions import make_due, make_subject

from bosh_mow.ai.gateway import EngineUnavailable, Gateway
from bosh_mow.ai.schemas import T3Answer
from bosh_mow.ai.tasks import add_task, get_task, run_next_task
from bosh_mow.api import create_app
from bosh_mow.content.preparation import to_exercises
from bosh_mow.content.repository import (
    NewQuestion,
    add_question,
    get_exercises,
    get_questions,
    report_question,
    save_exercises,
)
from bosh_mow.content.translation import (
    TASK,
    check_translation,
    check_translations,
    french_of,
    needs_translation,
    queue_missing,
    stop_translations,
    texts_of,
    translation_handler,
)
from bosh_mow.exams.repository import (
    NewEvaluationQuestion,
    create_evaluation,
    save_evaluation_questions,
)
from bosh_mow.paths import DataFolder
from bosh_mow.settings import Settings, get_settings, save_settings

NOW = datetime(2026, 12, 18, 18, 0, tzinfo=UTC)
GLOSSARY = ["p-value", "DataFrame"]
OPTIONS = [
    "Because one degree of freedom is lost",
    "It is a convention",
    "To get the standard deviation",
]


def french(*texts: str) -> dict[str, Any]:
    """An answer of T9."""
    return {"texts": list(texts)}


def settings(translate: bool = True) -> Settings:
    return Settings(90, 180, "je rentre", "je lance la file", translate=translate)


def queued(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """The inputs of the translations waiting, in the order they will be done."""
    rows = db.execute(
        "SELECT input FROM ai_task WHERE kind = ? AND status = 'pending' ORDER BY id",
        (TASK,),
    ).fetchall()
    return [json.loads(data) for (data,) in rows]


def translator(*answers: dict[str, Any] | Exception) -> FakeEngine:
    return FakeEngine([*answers])


def sent(engine: FakeEngine, call: int = 0) -> dict[str, Any]:
    """What the local model was given to translate."""
    return json.loads(engine.prompts[call].rsplit("<input>", 1)[1].split("</input>")[0])


# What is translated


def test_t9_an_mcq_is_translated_with_its_options_not_their_explanations() -> None:
    content = {
        "options": [
            {
                "text": "Always zero",
                "correct": True,
                "explanation": "Ils se compensent.",
            },
            {"text": "Always positive", "correct": False, "explanation": "Non."},
        ]
    }
    assert texts_of("What is the sum of the deviations?", content) == [
        "What is the sum of the deviations?",
        "Always zero",
        "Always positive",
    ]


def test_t9_an_open_question_is_translated_with_its_expected_answer_and_criteria() -> (
    None
):
    content = {
        "expected_answer": "One extreme value moves the mean a lot.",
        "criteria": ["mentions extreme values", "explains the mean"],
        "frequent_errors": ["says the median is always better"],
    }
    assert texts_of("Why is the median robust?", content) == [
        "Why is the median robust?",
        "One extreme value moves the mean a lot.",
        "mentions extreme values",
        "explains the mean",
    ]


def test_t9_an_exercise_is_translated_with_its_topic_and_its_steps() -> None:
    content = {
        "topic": "Computing a sample variance",
        "steps": [
            {"text": "Compute the mean: 4", "points": 1, "given": True},
            {"text": "Divide by n − 1: 4", "points": 2, "given": False},
        ],
        "value": 4,
        "tolerance": 0.01,
    }
    assert texts_of("Find the variance of 2, 4 and 6.", content) == [
        "Computing a sample variance",
        "Find the variance of 2, 4 and 6.",
        "Compute the mean: 4",
        "Divide by n − 1: 4",
    ]


def test_t9_a_practical_case_is_translated_with_its_data_once_each() -> None:
    content = {
        "case": "A shop sells books.",
        "data": "| Day | Sales |\n| --- | --- |\n| 1 | 12 |",
        "steps": [{"text": "Compute the mean", "points": 2, "given": False}],
        "expected_answer": "Compute the mean",
    }
    assert texts_of("Study the sales.", content) == [
        "A shop sells books.",
        "| Day | Sales |\n| --- | --- |\n| 1 | 12 |",
        "Study the sales.",
        "Compute the mean",
    ]
    assert texts_of("Solve it.", {"case": None, "data": None, "steps": []}) == [
        "Solve it."
    ]


def test_t9_numbers_code_formulas_and_glossary_terms_alone_are_not_translated() -> None:
    for kept in [
        "4.57",
        "5 kg",
        "`np.var(x, ddof=1)`",
        "$s^2$",
        "p-value",
        "DataFrame",
    ]:
        assert not needs_translation(kept, GLOSSARY), kept
    for text in ["Always zero", "The p-value is small", "Call `df.mean()` first"]:
        assert needs_translation(text, GLOSSARY), text


# The checks of what the local model answers


def test_t9_a_faithful_translation_passes() -> None:
    english = (
        "Compute $\\bar{x}$ with `np.mean(x)`, then the p-value.\n\n"
        "- the mean\n- the variance"
    )
    translated = (
        "Calcule $\\bar{x}$ avec `np.mean(x)`, puis la p-value (probabilité"
        " critique).\n\n"
        "- la moyenne\n- la variance"
    )
    assert check_translation(english, translated, GLOSSARY) == []


def test_t9_code_stays_exactly_as_it_is() -> None:
    english = "Run `df.dropna()` then:\n\n```python\nprint(len(df))\n```"
    assert check_translation(
        english, "Lance `df.supprimer()` puis :\n\n```python\nprint(len(df))\n```", []
    ) == [
        "Keep the code exactly as in the English text: `df.dropna()`,"
        " ```python\nprint(len(df))\n```."
    ]


def test_t9_formulas_stay_exactly_as_they_are() -> None:
    assert check_translation("The variance is $s^2$.", "La variance est $s²$.", []) == [
        "Keep the formulas exactly as in the English text: $s^2$."
    ]


def test_t9_formulas_may_move_in_the_sentence_but_none_is_added() -> None:
    english = "Why does $s^2$ divide by $n - 1$?"
    assert (
        check_translation(english, "Pourquoi divise-t-on $s^2$ par $n - 1$ ?", []) == []
    )
    assert (
        check_translation(
            "Why divide by $n - 1$ in $s^2$?",
            "Pourquoi diviser $s^2$ par $n - 1$ ?",
            [],
        )
        == []
    )
    assert check_translation(
        "Only n − 1 are free.", "Seuls $n − 1$ sont libres.", []
    ) == [
        "Add no formulas: the English text has none, so write it as plain text, as the"
        " English does."
    ]


def test_t9_a_price_is_not_a_formula() -> None:
    assert (
        check_translation("A book costs $5 and $10.", "Un livre coûte 5 $ et 10 $.", [])
        == []
    )


def test_t9_paragraphs_and_list_items_are_kept() -> None:
    english = "First.\n\nSecond.\n\n- one\n- two"
    assert check_translation(english, "Premier. Deuxième.\n\n- un\n- deux", []) == [
        "Keep the 3 paragraphs of the English text, separated by a blank line."
    ]
    assert check_translation(
        english, "Premier.\n\nDeuxième.\n\n- un, deux\n- trois\n- quatre", []
    ) == ["Keep the 2 list items of the English text."]


def test_t9_glossary_terms_stay_in_english() -> None:
    assert check_translation(
        "Load the DataFrame.", "Charge le tableau de données.", GLOSSARY
    ) == ["Keep the glossary term DataFrame in English."]
    assert check_translation("Load the table.", "Charge le tableau.", GLOSSARY) == []


def test_t9_an_empty_translation_is_refused() -> None:
    assert check_translation("Always zero", "  ", []) == [
        "Translate the text: it is empty."
    ]


def test_t9_one_translation_per_text_in_the_same_order() -> None:
    assert check_translations(["One", "Two"], ["Un"], []) == [
        "Give 2 texts, one per text to translate, in the same order."
    ]
    assert check_translations(["Run `f()`", "Two"], ["Lance `g()`", "Deux"], []) == [
        "Text 1: Keep the code exactly as in the English text: `f()`."
    ]


# The queue of the local model


def test_t9_each_question_exercise_and_evaluation_question_is_queued_once(
    db: sqlite3.Connection,
) -> None:
    save_settings(db, settings())
    notion_id, reviews = make_subject(db)
    save_exercises(db, notion_id, to_exercises(T3Answer.model_validate(t3_answer())))
    questions = [q.id for q in get_questions(db, notion_id)]
    exercises = [e.id for e in get_exercises(db, notion_id)]
    report_question(db, questions[1])
    # A question the student wrote is in French already (T4).
    written = add_question(
        db,
        notion_id,
        NewQuestion(
            "review", "concept", "explain", "open", 2, "Pourquoi n − 1 ?", 1, 2, {}
        ),
    )
    db.execute(
        "INSERT INTO user_question (chapter_id, statement, question_id)"
        " VALUES (1, ?, ?)",
        ("Pourquoi n − 1 ?", written),
    )
    db.commit()
    make_due(db, [reviews[1]], minutes_ago=60)
    make_due(db, [reviews[0]], minutes_ago=120)
    evaluation_id = create_evaluation(db, 1, "retest", date(2026, 12, 20), 15)
    save_evaluation_questions(
        db,
        evaluation_id,
        [
            NewEvaluationQuestion(
                notion_id, "concept", "apply", "mcq", 2, "Spread?", 1, 2, 1, [1], {}
            )
        ],
    )

    queue_missing(db)
    queue_missing(db)  # nothing twice

    first = [reviews[0], reviews[1]]  # the reviews due soonest first
    others = [
        q for q in [*questions, *exercises] if q not in first and q != questions[1]
    ]
    assert queued(db) == [
        *({"question": q} for q in [*first, *others]),
        {"evaluation_question": 1},
    ]


def test_t9_nothing_is_queued_while_translation_is_off(db: sqlite3.Connection) -> None:
    save_settings(db, settings(translate=False))
    make_subject(db)

    queue_missing(db)

    assert queued(db) == []


def test_t9_switching_translation_off_drops_what_waits(db: sqlite3.Connection) -> None:
    save_settings(db, settings())
    make_subject(db)
    queue_missing(db)
    other = add_task(db, "t2", {"notion_id": 1})

    stop_translations(db)

    assert queued(db) == []
    task = get_task(db, other)
    assert task is not None and task.status == "pending"


def test_t9_the_switch_of_the_settings_drops_then_queues_the_translations(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    save_settings(db, settings())
    make_subject(db)
    queue_missing(db)
    waiting = queued(db)
    client = TestClient(create_app(DataFolder(tmp_path)))
    off = {**asdict(settings()), "translate": False}

    client.put("/api/settings", json=off).raise_for_status()
    assert queued(db) == []
    client.put("/api/settings", json=off).raise_for_status()
    assert queued(db) == []
    client.put("/api/settings", json=asdict(settings())).raise_for_status()
    assert queued(db) == waiting


def test_t9_translation_is_on_by_default(db: sqlite3.Connection) -> None:
    save_settings(db, Settings(90, 180, "je rentre", "je lance la file"))
    found = get_settings(db)
    assert found is not None and found.translate


# The translations kept


def test_t9_a_question_is_translated_and_its_translations_are_kept(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    notion_id, _ = make_subject(db)
    db.executemany(
        "INSERT INTO glossary_term (subject_id, term) VALUES (1, ?)",
        [("p-value",), ("degree of freedom",)],
    )
    db.commit()
    first, second = (q for q in get_questions(db, notion_id)[:2])
    engine = translator(
        french(
            "Pourquoi divise-t-on par n − 1 dans la variance d'un échantillon ?",
            "Parce qu'un degree of freedom (degré de liberté) est perdu",
            "C'est une convention",
            "Pour obtenir l'écart-type",
        ),
        french("Que dit un grand écart-type d'un jeu de données ?"),
    )
    run = translation_handler(Gateway(engine, tmp_path / "log"))

    assert run(db, {"question": first.id}) == {"translated": 4}
    # Its options are already translated: only its statement is sent.
    assert run(db, {"question": second.id}) == {"translated": 1}

    # Only the glossary terms of its texts are sent.
    assert sent(engine) == {
        "glossary": ["degree of freedom"],
        "texts": [first.statement, *OPTIONS],
    }
    assert sent(engine, 1)["texts"] == [second.statement]
    assert french_of(db, [second.statement, *OPTIONS, "Not translated"]) == {
        second.statement: "Que dit un grand écart-type d'un jeu de données ?",
        OPTIONS[0]: "Parce qu'un degree of freedom (degré de liberté) est perdu",
        OPTIONS[1]: "C'est une convention",
        OPTIONS[2]: "Pour obtenir l'écart-type",
    }


def test_t9_a_question_with_nothing_left_to_translate_asks_nothing(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    notion_id, _ = make_subject(db)
    question = get_questions(db, notion_id)[0]
    engine = translator()
    run = translation_handler(Gateway(engine, tmp_path / "log"))
    db.executemany(
        "INSERT INTO translation (english, french) VALUES (?, ?)",
        [(text, f"fr {text}") for text in [question.statement, *OPTIONS]],
    )
    db.commit()

    assert run(db, {"question": question.id}) == {"translated": 0}
    assert run(db, {"question": 999}) == {"translated": 0}  # deleted meanwhile
    assert engine.prompts == []


def test_t9_an_invalid_translation_twice_fails_and_the_question_stays_in_english(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    notion_id, _ = make_subject(db)
    question = get_questions(db, notion_id)[0]
    engine = translator(french("Un"), french("Un"))
    task_id = add_task(db, TASK, {"question": question.id})

    run_next_task(
        db, {TASK: translation_handler(Gateway(engine, tmp_path / "log"))}, NOW
    )

    task = get_task(db, task_id)
    assert task is not None and task.status == "failed"
    assert "Give 4 texts" in (task.error or "")
    assert french_of(db, [question.statement]) == {}


def test_t9_the_local_model_away_puts_off_every_translation(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    notion_id, _ = make_subject(db)
    first, second = (q.id for q in get_questions(db, notion_id)[:2])
    tasks = [add_task(db, TASK, {"question": q}) for q in (first, second)]
    engine = translator(EngineUnavailable("Ollama ne répond pas."))
    handlers = {TASK: translation_handler(Gateway(engine, tmp_path / "log"))}

    assert run_next_task(db, handlers, NOW)
    assert not run_next_task(db, handlers, NOW)  # the second waits as well

    assert len(engine.prompts) == 1
    for task_id in tasks:
        task = get_task(db, task_id)
        assert task is not None
        assert (task.status, task.error) == ("pending", "Ollama ne répond pas.")


def test_t9_a_screen_gets_the_french_of_the_texts_it_shows_unless_it_is_off(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    db.execute(
        "INSERT INTO translation (english, french) VALUES (?, ?)",
        ("Always zero", "Toujours zéro"),
    )
    db.commit()
    save_settings(db, settings())
    client = TestClient(create_app(DataFolder(tmp_path)))
    shown = {"texts": ["Always zero", "Not translated yet"]}

    assert client.post("/api/french", json=shown).json() == {
        "Always zero": "Toujours zéro"
    }
    save_settings(db, settings(translate=False))
    assert client.post("/api/french", json=shown).json() == {}
