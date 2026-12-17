"""Tests of the questions written by the student (T4): from a passage of the reader or
from the Chapitre page, completed by Claude in the background, reviewed by the student
before they enter the reviews, and kept as drafts while Claude is away."""

import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fake_ai import FakeEngine
from fastapi.testclient import TestClient
from test_sessions import make_subject

from bosh_mow.ai.gateway import EngineUnavailable, Gateway
from bosh_mow.ai.schemas import T4Answer
from bosh_mow.ai.tasks import get_task, run_next_task
from bosh_mow.api import create_app
from bosh_mow.content.repository import get_question, mark_studied
from bosh_mow.content.user_questions import (
    TASK,
    Passage,
    Reviewed,
    add_to_reviews,
    chapter_questions,
    check_completion,
    completion_handler,
    from_chapter,
    from_passage,
    get_user_question,
    remove_user_question,
)
from bosh_mow.paths import DataFolder
from bosh_mow.study.repository import get_card
from bosh_mow.study.sessions import next_question, start_queue
from bosh_mow.subjects.repository import chapter_ids

NOW = datetime(2026, 12, 17, 18, 0, tzinfo=UTC)
WHY = "Pourquoi divise-t-on par n − 1 dans la variance d'un échantillon ?"


def completion(notion_id: int, **changes: object) -> dict[str, Any]:
    """An answer of T4 on the notion of variance (pages 1 to 6)."""
    return {
        "notion": notion_id,
        "type": "concept",
        "level": "explain",
        "difficulty": 2,
        "first_page": 2,
        "last_page": 3,
        "expected_answer": "La moyenne estimée, seuls n − 1 écarts restent libres.",
        "criteria": [
            "parle des degrés de liberté",
            "dit que diviser par n sous-estime la variance",
        ],
        "frequent_errors": ["dit que c'est une convention"],
        "reformulation": None,
        "out_of_course": False,
        **changes,
    }


def reviewed(notion_id: int, /, **changes: object) -> Reviewed:
    """The question as the student adds it, after reading what Claude wrote."""
    fields: dict[str, Any] = {
        "statement": WHY,
        "notion_id": notion_id,
        "type": "concept",
        "level": "explain",
        "difficulty": 2,
        "first_page": 2,
        "last_page": 3,
        "expected_answer": "Seuls n − 1 écarts sont libres.",
        "criteria": ["parle des degrés de liberté"],
        "frequent_errors": [],
    }
    return Reviewed(**{**fields, **changes})


def variance(db: sqlite3.Connection) -> tuple[int, int, int]:
    """The subject of variance: (id of its PDF, id of chapter 1, id of its notion)."""
    notion_id, _ = make_subject(db)
    (resource_id, subject_id) = db.execute(
        "SELECT id, subject_id FROM resource"
    ).fetchone()
    return resource_id, chapter_ids(db, subject_id)[0], notion_id


def complete(
    db: sqlite3.Connection,
    tmp_path: Path,
    *answers: dict[str, Any] | Exception,
    now: datetime = NOW,
) -> FakeEngine:
    """Run the next task of T4 with a fake Claude giving these answers."""
    engine = FakeEngine([*answers])
    handlers = {TASK: completion_handler(Gateway(engine, tmp_path / "log"))}
    assert run_next_task(db, handlers, now)
    return engine


# Writing a question


def test_t4_a_question_from_a_passage_waits_for_claude(db: sqlite3.Connection) -> None:
    resource_id, chapter_id, _ = variance(db)

    asked = from_passage(db, Passage(resource_id, 3, "On divise par n − 1."), WHY)

    question = get_user_question(db, asked)
    assert question is not None
    assert (
        question.chapter_id,
        question.chapter_number,
        question.statement,
        question.page,
    ) == (chapter_id, 1, WHY, 3)
    assert (question.status, question.proposal, question.question_id) == (
        "waiting",
        None,
        None,
    )


def test_t4_a_question_needs_its_words_and_a_notion(db: sqlite3.Connection) -> None:
    resource_id, chapter_id, _ = variance(db)
    _, second = chapter_ids(db, 1)

    with pytest.raises(ValueError, match="Écris ta question"):
        from_chapter(db, chapter_id, "   ")
    with pytest.raises(ValueError, match="notions"):
        from_chapter(db, second, WHY)  # not cut into notions yet
    with pytest.raises(ValueError, match="aucune notion"):
        from_passage(db, Passage(resource_id, 9, "Les quartiles."), WHY)


def test_t4_claude_reads_the_passage_the_notion_and_its_objectives(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, notion_id = variance(db)
    from_passage(db, Passage(resource_id, 3, "On divise par n − 1."), WHY)

    engine = complete(db, tmp_path, completion(notion_id))

    (prompt,) = engine.prompts
    assert WHY in prompt
    assert "On divise par n − 1." in prompt
    assert "Être capable de mesurer la dispersion" in prompt
    assert "Page 3" in prompt  # the pages of its notion


def test_t4_from_the_chapter_page_claude_chooses_among_its_notions(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, chapter_id, notion_id = variance(db)
    asked = from_chapter(db, chapter_id, WHY)

    engine = complete(db, tmp_path, completion(notion_id))

    assert f'"id": {notion_id}' in engine.prompts[0]
    question = get_user_question(db, asked)
    assert question is not None
    assert question.page is None and question.passage is None
    assert question.proposal is not None
    assert question.proposal.notion_id == notion_id
    assert question.proposal.notion_title == "Variance"


# The answer of Claude


def test_t4_claude_proposes_a_completion_that_waits_for_the_review(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, notion_id = variance(db)
    asked = from_passage(db, Passage(resource_id, 3, "On divise par n − 1."), WHY)
    questions_before = db.execute("SELECT COUNT(*) FROM question").fetchone()

    complete(db, tmp_path, completion(notion_id, reformulation="Why n − 1?"))

    question = get_user_question(db, asked)
    assert question is not None
    assert question.status == "ready"
    assert question.proposal is not None
    assert question.proposal.criteria == completion(notion_id)["criteria"]
    assert question.proposal.reformulation == "Why n − 1?"
    assert not question.proposal.out_of_course
    # Not in the reviews before the student reads it.
    assert db.execute("SELECT COUNT(*) FROM question").fetchone() == questions_before


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"notion": 99}, "notion"),
        ({"first_page": 5, "last_page": 8}, "pages"),
        ({"first_page": 4, "last_page": 5}, "page 3"),  # the passage is on page 3
        ({"expected_answer": " "}, "expected answer"),
        ({"criteria": ["parle des degrés de liberté"]}, "2 to 4 criteria"),
        ({"difficulty": 5}, "difficulty"),
    ],
)
def test_t4_checks_the_notion_the_pages_and_the_criteria(
    changes: dict[str, Any], problem: str
) -> None:
    answer = T4Answer.model_validate(completion(1, **changes))

    problems = check_completion(answer, {1: (1, 6)}, page=3)

    assert any(problem in line for line in problems), problems


def test_t4_a_right_completion_breaks_no_rule() -> None:
    answer = T4Answer.model_validate(completion(1))

    assert check_completion(answer, {1: (1, 6)}, page=3) == []
    assert check_completion(answer, {1: (1, 6)}, page=None) == []


def test_t4_while_claude_is_away_the_question_stays_a_draft(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, chapter_id, notion_id = variance(db)
    asked = from_chapter(db, chapter_id, WHY)

    complete(db, tmp_path, EngineUnavailable("Claude n'est pas disponible."))

    question = get_user_question(db, asked)
    assert question is not None
    assert question.status == "waiting"
    assert question.detail == "Claude n'est pas disponible."
    # The student may complete it alone: it does not wait for Claude any more.
    add_to_reviews(db, asked, reviewed(notion_id), NOW)
    complete(db, tmp_path, now=NOW + timedelta(hours=1))  # Claude back: not asked
    added = get_user_question(db, asked)
    assert added is not None and added.status == "added"


def test_t4_a_completion_that_stays_invalid_fails_and_says_why(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, chapter_id, notion_id = variance(db)
    asked = from_chapter(db, chapter_id, WHY)
    wrong = completion(notion_id, criteria=[])

    complete(db, tmp_path, wrong, wrong)

    question = get_user_question(db, asked)
    assert question is not None
    assert question.status == "failed"
    assert question.detail is not None and "criteria" in question.detail


# The review


def test_t4_the_question_added_enters_the_notion_in_its_own_words(
    db: sqlite3.Connection,
) -> None:
    resource_id, _, notion_id = variance(db)
    asked = from_passage(db, Passage(resource_id, 3, "On divise par n − 1."), WHY)

    question_id = add_to_reviews(db, asked, reviewed(notion_id), NOW)

    question = get_question(db, question_id)
    assert question is not None
    assert (question.notion_id, question.role, question.format) == (
        notion_id,
        "review",
        "open",
    )
    assert question.statement == WHY  # in French, as written
    assert question.content == {
        "expected_answer": "Seuls n − 1 écarts sont libres.",
        "criteria": ["parle des degrés de liberté"],
        "frequent_errors": [],
    }
    assert get_card(db, question_id) is None  # asked when its notion is studied
    added = get_user_question(db, asked)
    assert added is not None
    assert (added.status, added.question_id) == ("added", question_id)


def test_t4_on_a_notion_studied_the_question_is_due_at_once(
    db: sqlite3.Connection,
) -> None:
    _, chapter_id, notion_id = variance(db)
    mark_studied(db, notion_id)
    asked = from_chapter(db, chapter_id, WHY)

    question_id = add_to_reviews(
        db, asked, reviewed(notion_id, statement="Why n − 1?"), NOW
    )

    card = get_card(db, question_id)
    assert card is not None and card.due <= NOW
    question = get_question(db, question_id)
    assert question is not None and question.statement == "Why n − 1?"  # reworded


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"statement": " "}, "Écris ta question"),
        ({"expected_answer": ""}, "réponse attendue"),
        ({"criteria": []}, "critère"),
        ({"criteria": ["a", "b", "c", "d", "e"]}, "critère"),
        ({"first_page": 7, "last_page": 8}, "pages"),
        ({"first_page": 4, "last_page": 5}, "page 3"),
        ({"notion_id": 99}, "notion"),
    ],
)
def test_t4_a_question_is_added_only_complete(
    db: sqlite3.Connection, changes: dict[str, Any], problem: str
) -> None:
    resource_id, _, notion_id = variance(db)
    asked = from_passage(db, Passage(resource_id, 3, "On divise par n − 1."), WHY)

    with pytest.raises(ValueError, match=problem):
        add_to_reviews(db, asked, reviewed(notion_id, **changes), NOW)


def test_t4_the_question_added_is_shown_as_the_students_own(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, chapter_id, notion_id = variance(db)
    mark_studied(db, notion_id)
    asked = from_chapter(db, chapter_id, WHY)
    yesterday = NOW - timedelta(days=1)
    question_id = add_to_reviews(db, asked, reviewed(notion_id), yesterday)
    client = TestClient(create_app(DataFolder(tmp_path)))

    shown = next_question(db, start_queue(db, NOW.date(), NOW), NOW)
    (notion,) = client.get("/api/subjects/1/chapters/1").json()["notions"]

    assert shown is not None and (shown.id, shown.written) == (question_id, True)
    listed = {q["id"]: (q["written"], q["due"]) for q in notion["questions"]}
    assert listed.pop(question_id) == (True, True)  # in French; due in the queue
    assert set(listed.values()) == {(False, False)}  # Claude's, not studied yet


def test_t4_a_draft_is_removed_but_not_a_question_added(
    db: sqlite3.Connection,
) -> None:
    _, chapter_id, notion_id = variance(db)
    draft = from_chapter(db, chapter_id, WHY)
    added = from_chapter(db, chapter_id, "Que mesure l'écart-type ?")
    add_to_reviews(db, added, reviewed(notion_id), NOW)

    remove_user_question(db, draft)

    assert get_user_question(db, draft) is None
    assert [question.id for question in chapter_questions(db, chapter_id)] == [added]
    with pytest.raises(ValueError, match="déjà"):
        remove_user_question(db, added)
    with pytest.raises(ValueError, match="déjà"):
        add_to_reviews(db, added, reviewed(notion_id), NOW)


# The API


def test_the_api_creates_follows_and_adds_a_question(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, notion_id = variance(db)
    client = TestClient(create_app(DataFolder(tmp_path)))

    from_reader = client.post(
        f"/api/resources/{resource_id}/user-questions",
        json={"statement": WHY, "page": 3, "passage": "On divise par n − 1."},
    )
    from_page = client.post(
        "/api/subjects/1/chapters/1/user-questions", json={"statement": "Et n ?"}
    )
    asked = from_reader.json()["id"]
    shown = client.get(f"/api/user-questions/{asked}")
    listed = client.get("/api/subjects/1/chapters/1/user-questions")
    (task_id,) = db.execute(
        "SELECT id FROM ai_task WHERE json_extract(input, '$.user_question_id') = ?",
        (asked,),
    ).fetchone()
    task = get_task(db, task_id)
    retried = client.post(f"/api/user-questions/{asked}/retry")
    body = asdict(reviewed(notion_id))
    added = client.post(f"/api/user-questions/{asked}/add", json=body)
    removed = client.delete(f"/api/user-questions/{from_page.json()['id']}")

    assert from_reader.status_code == from_page.status_code == 201
    assert task is not None and task.kind == TASK
    assert shown.json()["status"] == "waiting"
    assert [one["statement"] for one in listed.json()] == ["Et n ?", WHY]
    assert retried.status_code == 204
    assert added.status_code == 200
    assert client.get(f"/api/user-questions/{asked}").json()["status"] == "added"
    assert removed.status_code == 204
    assert client.get("/api/user-questions/99").status_code == 404
    refused = client.post(
        "/api/subjects/1/chapters/2/user-questions", json={"statement": WHY}
    )
    assert refused.status_code == 400
