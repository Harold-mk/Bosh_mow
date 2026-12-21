"""Tests of the assistant of the reader (T10, R30-R35): it explains a passage at once,
then checks with one question that the explanation got through; the local model
answers when Claude cannot (D6)."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fake_ai import FakeEngine
from fastapi.testclient import TestClient
from test_api_study import wait_for
from test_gradings import grader, local
from test_migrations import use_migrations
from test_user_questions import NOW, variance

from bosh_mow.ai.gateway import EngineUnavailable, Gateway
from bosh_mow.ai.schemas import T10Answer
from bosh_mow.api import create_app
from bosh_mow.content.user_questions import (
    Passage,
    Reviewed,
    add_to_reviews,
    get_user_question,
)
from bosh_mow.db import migrate
from bosh_mow.db.connection import connect
from bosh_mow.db.migrate import apply_migrations
from bosh_mow.paths import DataFolder
from bosh_mow.study.assistant import (
    Explainer,
    add_to_queue,
    answer_verification,
    ask_assistant,
    check_reply,
    end_unanswered,
    explain_with_fallback,
    get_conversation,
    grade_verification,
    open_conversation,
    open_on_document,
    run_exchange,
)

PASSAGE = "On divise la somme des carrés par n − 1."
CHECK = "Pourquoi les écarts à la moyenne de l'échantillon sont-ils trop petits ?"
WHY = "Pourquoi ne divise-t-on pas simplement par n ?"


def reply(**changes: object) -> dict[str, Any]:
    """An answer of T10 that breaks no rule."""
    return {
        "explanation": "La moyenne vient des mêmes données : diviser par $n - 1$"
        " compense des écarts un peu trop petits.",
        "pages": [3],
        "out_of_book": None,
        "verification": {
            "statement": CHECK,
            "expected_answer": "La moyenne est calculée sur les mêmes données.",
            "criteria": [
                "dit que la moyenne vient de l'échantillon",
                "dit que les écarts en sont réduits",
            ],
        },
    } | changes


def assistant(
    tmp_path: Path,
    claude: list[dict[str, Any] | Exception],
    local_model: list[dict[str, Any] | Exception] | None = None,
) -> tuple[Explainer, FakeEngine, FakeEngine]:
    """The assistant with a fake Claude and a fake local model giving these answers."""
    engines = FakeEngine(claude), FakeEngine(local_model or [], name="local")
    claude_gateway, local_gateway = (Gateway(one, tmp_path / "log") for one in engines)
    return explain_with_fallback(claude_gateway, local_gateway), *engines


def sent(engine: FakeEngine) -> dict[str, Any]:
    """What the assistant was last given."""
    return json.loads(engine.prompts[-1].rsplit("<input>", 1)[1].split("</input>")[0])


def explained(db: sqlite3.Connection, tmp_path: Path) -> tuple[int, int, int]:
    """An explanation done on a passage of page 3: (notion id, conversation id,
    exchange id)."""
    resource_id, _, notion_id = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    exchange_id = ask_assistant(db, conversation_id, "explain")
    run_exchange(db, exchange_id, assistant(tmp_path, [reply()])[0])
    return notion_id, conversation_id, exchange_id


# A conversation on a passage


def test_r35_a_conversation_is_tied_to_the_notion_of_its_passage(
    db: sqlite3.Connection,
) -> None:
    resource_id, _, notion_id = variance(db)

    on_notion = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    elsewhere = open_conversation(db, Passage(resource_id, 9, "Les quartiles."))

    tied = get_conversation(db, on_notion)
    assert tied is not None
    assert (tied.page, tied.passage, tied.notion_id, tied.notion_title) == (
        3,
        PASSAGE,
        notion_id,
        "Variance",
    )
    loose = get_conversation(db, elsewhere)
    assert loose is not None and loose.notion_id is None  # chapter 2 has no notion
    with pytest.raises(ValueError, match="passage"):
        open_conversation(db, Passage(resource_id, 3, " "))
    with pytest.raises(ValueError, match="page"):
        open_conversation(db, Passage(resource_id, 13, PASSAGE))
    with pytest.raises(LookupError):
        open_conversation(db, Passage(99, 3, PASSAGE))


def test_t10_a_request_is_an_action_or_a_question_of_the_student(
    db: sqlite3.Connection,
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))

    with pytest.raises(ValueError, match="question"):
        ask_assistant(db, conversation_id, "free", " ")
    with pytest.raises(ValueError, match="explication"):
        ask_assistant(db, conversation_id, "develop")  # nothing to develop yet
    with pytest.raises(ValueError, match="action"):
        ask_assistant(db, conversation_id, "guess")
    with pytest.raises(LookupError):
        ask_assistant(db, 99, "explain")


# A conversation on the document read, with no passage (R33)


def test_r33_a_conversation_may_open_on_the_document_read(
    db: sqlite3.Connection,
) -> None:
    resource_id, _, _ = variance(db)

    conversation_id = open_on_document(db, resource_id, 4)

    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    assert (conversation.page, conversation.passage, conversation.notion_id) == (
        4,
        None,
        None,
    )
    assert conversation.exchanges == []
    with pytest.raises(ValueError, match="page"):
        open_on_document(db, resource_id, 13)
    with pytest.raises(LookupError):
        open_on_document(db, 99, 1)


def test_r35_on_the_document_each_request_is_tied_to_the_page_read(
    db: sqlite3.Connection,
) -> None:
    resource_id, _, notion_id = variance(db)
    conversation_id = open_on_document(db, resource_id, 4)

    on_notion = ask_assistant(db, conversation_id, "free", WHY, page=4)
    elsewhere = ask_assistant(db, conversation_id, "free", "Et les quartiles ?", page=9)

    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    assert [(one.id, one.page, one.notion_id) for one in conversation.exchanges] == [
        (on_notion, 4, notion_id),
        (elsewhere, 9, None),  # chapter 2 has no notion
    ]
    with pytest.raises(ValueError, match="page"):
        ask_assistant(db, conversation_id, "free", WHY)  # the page read is not said
    with pytest.raises(ValueError, match="page"):
        ask_assistant(db, conversation_id, "free", WHY, page=13)
    with pytest.raises(ValueError, match="passage"):
        ask_assistant(db, conversation_id, "explain", page=4)  # nothing selected


def test_t10_on_the_document_the_quick_actions_follow_a_first_answer(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_on_document(db, resource_id, 4)
    with pytest.raises(ValueError, match="question"):
        ask_assistant(db, conversation_id, "example", page=4)

    first = ask_assistant(db, conversation_id, "free", WHY, page=4)
    run_exchange(db, first, assistant(tmp_path, [reply(pages=[4])])[0])

    assert ask_assistant(db, conversation_id, "example", page=5) > first


def test_t10_on_the_document_claude_answers_from_the_page_read_and_its_chapter(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_on_document(db, resource_id, 4)
    exchange_id = ask_assistant(db, conversation_id, "free", WHY, page=4)
    explain, claude, _ = assistant(tmp_path, [reply(pages=[4]), reply(pages=[8])])

    run_exchange(db, exchange_id, explain)

    data = sent(claude)
    assert (data["passage"], data["page"]) == (None, {"page": 4, "text": "Page 4"})
    assert (data["notion"]["title"], data["chapter"], data["pages"]) == (
        "Variance",
        "Dispersion",
        12,
    )
    assert data["notions"] == [{"title": "Variance", "first_page": 1, "last_page": 6}]
    assert data["objectives"] == ["Être capable de mesurer la dispersion"]
    assert data["request"] == {"action": "free", "question": WHY}

    later = ask_assistant(db, conversation_id, "free", "Et les quartiles ?", page=8)
    run_exchange(db, later, explain)

    data = sent(claude)
    assert (data["page"]["page"], data["notion"], data["chapter"], data["notions"]) == (
        8,
        None,
        "Quartiles",
        [],
    )
    assert [one["request"]["question"] for one in data["history"]] == [WHY]


def test_migration_026_keeps_the_conversations_and_dates_their_exchanges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = sorted(migrate.MIGRATIONS_DIR.glob("*.sql"))
    (added,) = [path for path in real if path.name.startswith("026_")]
    before = {path.name: path.read_text(encoding="utf-8") for path in real}
    del before[added.name]
    use_migrations(tmp_path, monkeypatch, before)
    with closing(connect(tmp_path / "old.db")) as old:
        apply_migrations(old)
        resource_id, _, notion_id = variance(old)
        with old:
            old.execute(
                "INSERT INTO conversation (id, resource_id, page, passage, notion_id)"
                " VALUES (1, ?, 3, ?, ?)",
                (resource_id, PASSAGE, notion_id),
            )
            old.execute(
                "INSERT INTO exchange (id, conversation_id, action)"
                " VALUES (5, 1, 'why')"
            )
        (tmp_path / "migrations" / added.name).write_text(
            added.read_text(encoding="utf-8"), encoding="utf-8"
        )

        apply_migrations(old)

        conversation = get_conversation(old, 1)
        assert conversation is not None
        assert (conversation.passage, conversation.notion_id) == (PASSAGE, notion_id)
        (kept,) = conversation.exchanges
        assert (kept.id, kept.page, kept.notion_id) == (5, 3, notion_id)


# Claude explains


def test_t10_claude_explains_from_the_passage_its_page_and_its_notion(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, notion_id = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    exchange_id = ask_assistant(db, conversation_id, "why")
    explain, claude, _ = assistant(tmp_path, [reply()])

    run_exchange(db, exchange_id, explain)

    data = sent(claude)
    assert data["passage"] == {"page": 3, "text": PASSAGE}
    assert data["page"] == {"page": 3, "text": "Page 3"}
    assert (data["notion"]["title"], data["chapter"], data["pages"]) == (
        "Variance",
        "Dispersion",
        12,
    )
    assert data["notions"] == [{"title": "Variance", "first_page": 1, "last_page": 6}]
    assert data["objectives"] == ["Être capable de mesurer la dispersion"]
    assert data["request"] == {"action": "why", "question": None}
    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    (shown,) = conversation.exchanges
    assert (shown.status, shown.local, shown.pages, shown.out_of_book) == (
        "done",
        False,
        [3],
        None,
    )
    assert shown.verification is not None and shown.verification.statement == CHECK
    assert (shown.page, shown.notion_id) == (3, notion_id)  # those of the passage


def test_t10_the_last_six_exchanges_come_with_a_request(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    for number in range(1, 8):
        exchange_id = ask_assistant(db, conversation_id, "free", f"Question {number}")
        answer = reply(explanation=f"Réponse {number}")
        run_exchange(db, exchange_id, assistant(tmp_path, [answer])[0])
    exchange_id = ask_assistant(db, conversation_id, "develop")
    explain, claude, _ = assistant(tmp_path, [reply()])

    run_exchange(db, exchange_id, explain)

    history = sent(claude)["history"]
    assert [one["request"]["question"] for one in history] == [
        f"Question {number}" for number in range(2, 8)
    ]
    assert history[-1]["explanation"] == "Réponse 7"


def test_t10_a_right_reply_breaks_no_rule() -> None:
    assert check_reply(T10Answer.model_validate(reply()), 12, longer=False) == []
    beyond = reply(pages=[], out_of_book="La correction de Bessel n'est pas nommée.")
    assert check_reply(T10Answer.model_validate(beyond), 12, longer=False) == []
    long = reply(explanation="mot " * 400)
    assert check_reply(T10Answer.model_validate(long), 12, longer=True) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"pages": []}, "page"),  # R33: a page, or what goes beyond the book
        ({"pages": [13]}, "13"),
        ({"explanation": " "}, "explanation"),
        ({"explanation": "mot " * 400}, "words"),
        ({"verification": {**reply()["verification"], "statement": ""}}, "question"),
        (
            {"verification": {**reply()["verification"], "expected_answer": ""}},
            "expected",
        ),
        ({"verification": {**reply()["verification"], "criteria": ["a"]}}, "criteria"),
    ],
)
def test_t10_checks_its_pages_its_length_and_its_verification(
    changes: dict[str, Any], problem: str
) -> None:
    answer = T10Answer.model_validate(reply(**changes))

    problems = check_reply(answer, 12, longer=False)

    assert problems and problem in " ".join(problems)


@pytest.mark.parametrize(
    "failure",
    [
        [EngineUnavailable("Claude n'est pas disponible : limite du forfait.")],
        [reply(pages=[]), reply(pages=[])],  # invalid twice
    ],
)
def test_d6_the_local_model_explains_when_claude_cannot(
    db: sqlite3.Connection, tmp_path: Path, failure: list[dict[str, Any] | Exception]
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    exchange_id = ask_assistant(db, conversation_id, "example")

    run_exchange(db, exchange_id, assistant(tmp_path, failure, [reply()])[0])

    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    (shown,) = conversation.exchanges
    assert (shown.status, shown.local) == ("done", True)  # said in the panel


def test_t10_without_any_model_the_exchange_fails_and_says_why(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    exchange_id = ask_assistant(db, conversation_id, "explain")
    away = EngineUnavailable("Claude n'est pas disponible : limite du forfait.")
    explain, _, _ = assistant(tmp_path, [away], [EngineUnavailable("Ollama absent.")])

    run_exchange(db, exchange_id, explain)

    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    (shown,) = conversation.exchanges
    assert shown.status == "failed"
    assert shown.detail is not None and "limite du forfait" in shown.detail


def test_t10_an_exchange_cut_by_the_end_of_the_app_fails(
    db: sqlite3.Connection,
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    ask_assistant(db, conversation_id, "explain")

    end_unanswered(db)  # at the start of the app

    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    (shown,) = conversation.exchanges
    assert shown.status == "failed" and shown.detail is not None


# The question of verification


def test_r32_the_answer_to_the_verification_is_graded_like_an_open_answer(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, conversation_id, exchange_id = explained(db, tmp_path)

    answer_verification(db, exchange_id, "Elle colle aux données.")
    grade_verification(db, exchange_id, grader(True, False))

    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    (shown,) = conversation.exchanges
    assert shown.answer_text == "Elle colle aux données."
    assert shown.grading is not None
    assert (shown.grading.status, shown.grading.correct) == ("done", False)
    assert [one.met for one in shown.grading.criteria] == [True, False]
    with pytest.raises(ValueError, match="réponse"):
        answer_verification(db, exchange_id, " ")


def test_d6_the_local_model_grades_the_verification_provisionally(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, conversation_id, exchange_id = explained(db, tmp_path)

    answer_verification(db, exchange_id, "Elle colle aux données.")
    grade_verification(db, exchange_id, local(True, True))

    conversation = get_conversation(db, conversation_id)
    assert conversation is not None
    grading = conversation.exchanges[0].grading
    assert grading is not None and (grading.correct, grading.provisional) == (
        True,
        True,
    )


def test_t10_only_an_explanation_done_has_a_verification_to_answer(
    db: sqlite3.Connection,
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 3, PASSAGE))
    exchange_id = ask_assistant(db, conversation_id, "explain")

    with pytest.raises(ValueError, match="pas encore"):
        answer_verification(db, exchange_id, "Elle colle aux données.")


# Ajouter à ma file


def test_r35_the_verification_added_to_the_queue_is_reviewed_like_t4(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    notion_id, _, exchange_id = explained(db, tmp_path)

    user_question_id = add_to_queue(db, exchange_id)

    question = get_user_question(db, user_question_id)
    assert question is not None
    assert (question.status, question.statement, question.page, question.passage) == (
        "ready",
        CHECK,
        3,
        PASSAGE,
    )
    proposal = question.proposal
    assert proposal is not None
    assert (proposal.notion_id, proposal.first_page, proposal.last_page) == (
        notion_id,
        3,
        3,
    )
    assert proposal.criteria == reply()["verification"]["criteria"]
    assert not proposal.out_of_course
    asked = db.execute("SELECT COUNT(*) FROM ai_task WHERE kind = 't4'").fetchone()
    assert asked == (0,)  # taken as it is, not completed again
    with pytest.raises(ValueError, match="déjà"):
        add_to_queue(db, exchange_id)

    reviewed = Reviewed(
        question.statement,
        proposal.notion_id,
        proposal.type,
        proposal.level,
        proposal.difficulty,
        proposal.first_page,
        proposal.last_page,
        proposal.expected_answer,
        proposal.criteria,
        proposal.frequent_errors,
    )
    add_to_reviews(db, user_question_id, reviewed, NOW)
    added = get_user_question(db, user_question_id)
    assert added is not None and added.status == "added"


def test_r35_a_passage_in_no_notion_cannot_be_added_to_the_queue(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, _ = variance(db)
    conversation_id = open_conversation(db, Passage(resource_id, 9, "Les quartiles."))
    exchange_id = ask_assistant(db, conversation_id, "explain")
    run_exchange(db, exchange_id, assistant(tmp_path, [reply(pages=[9])])[0])

    with pytest.raises(ValueError, match="notion"):
        add_to_queue(db, exchange_id)


def test_r35_a_question_on_the_document_is_added_on_the_page_read(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, notion_id = variance(db)
    conversation_id = open_on_document(db, resource_id, 4)
    on_notion = ask_assistant(db, conversation_id, "free", WHY, page=4)
    run_exchange(db, on_notion, assistant(tmp_path, [reply(pages=[4])])[0])

    question = get_user_question(db, add_to_queue(db, on_notion))

    assert question is not None
    assert (question.status, question.page, question.passage) == ("ready", 4, None)
    proposal = question.proposal
    assert proposal is not None
    assert (proposal.notion_id, proposal.first_page, proposal.last_page) == (
        notion_id,
        4,
        4,
    )
    elsewhere = ask_assistant(db, conversation_id, "free", "Et les quartiles ?", page=9)
    run_exchange(db, elsewhere, assistant(tmp_path, [reply(pages=[9])])[0])
    with pytest.raises(ValueError, match="notion"):
        add_to_queue(db, elsewhere)


# Through the API


def test_the_api_explains_at_once_grades_the_verification_and_adds_it(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, _ = variance(db)
    explain, _, _ = assistant(tmp_path, [reply()])
    client = TestClient(
        create_app(DataFolder(tmp_path), grader(True, True), explain=explain)
    )

    opened = client.post(
        f"/api/resources/{resource_id}/conversations",
        json={"page": 3, "passage": PASSAGE},
    )
    conversation = f"/api/conversations/{opened.json()['id']}"
    asked = client.post(f"{conversation}/exchanges", json={"action": "explain"})
    exchange = f"/api/exchanges/{asked.json()['id']}"
    wait_for(
        lambda: client.get(conversation).json()["exchanges"][0]["status"] != "pending"
    )
    answered = client.post(f"{exchange}/verification", json={"answer_text": "Oui."})
    wait_for(
        lambda: (
            client.get(conversation).json()["exchanges"][0]["grading"]["status"]
            == "done"
        )
    )
    added = client.post(f"{exchange}/add")

    assert (opened.status_code, asked.status_code, answered.status_code) == (
        201,
        202,
        202,
    )
    (shown,) = client.get(conversation).json()["exchanges"]
    assert (shown["status"], shown["grading"]["correct"]) == ("done", True)
    assert shown["user_question_id"] == added.json()["id"]
    assert (added.status_code, added.json()["status"]) == (201, "ready")
    assert client.get("/api/conversations/99").status_code == 404
    unavailable = TestClient(create_app(DataFolder(tmp_path)))
    refused = unavailable.post(f"{conversation}/exchanges", json={"action": "why"})
    assert refused.status_code == 503


def test_the_api_opens_the_assistant_on_the_document_read(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    resource_id, _, notion_id = variance(db)
    explain, claude, _ = assistant(tmp_path, [reply(pages=[4])])
    client = TestClient(create_app(DataFolder(tmp_path), explain=explain))

    opened = client.post(
        f"/api/resources/{resource_id}/conversations", json={"page": 4}
    )
    conversation = f"/api/conversations/{opened.json()['id']}"
    asked = client.post(
        f"{conversation}/exchanges",
        json={"action": "free", "question": WHY, "page": 4},
    )
    wait_for(
        lambda: client.get(conversation).json()["exchanges"][0]["status"] != "pending"
    )

    assert (opened.status_code, opened.json()["passage"], asked.status_code) == (
        201,
        None,
        202,
    )
    (shown,) = client.get(conversation).json()["exchanges"]
    assert (shown["status"], shown["page"], shown["notion_id"]) == (
        "done",
        4,
        notion_id,
    )
    assert sent(claude)["page"] == {"page": 4, "text": "Page 4"}
    unsaid = client.post(
        f"{conversation}/exchanges", json={"action": "free", "question": WHY}
    )
    assert unsaid.status_code == 400  # the page read is not said
