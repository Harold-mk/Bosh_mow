"""Tests of T7: the questions and the practical part of an evaluation, written by Claude
(a fake one here) on notions studied, checked against the contract, then saved."""

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fake_ai import FakeEngine
from test_preparation import OTHER_STATEMENTS, mcq, questions
from test_sessions import make_subject

from bosh_mow.ai.gateway import Gateway
from bosh_mow.ai.schemas import T2Answer, T7Answer, T7Practical
from bosh_mow.content.preparation import to_questions
from bosh_mow.content.repository import NewNotion, mark_studied, save_notions
from bosh_mow.exams.composition import (
    Scope,
    check_evaluation_questions,
    check_practical,
    compose_practical,
    compose_questions,
)
from bosh_mow.exams.repository import (
    NewEvaluationQuestion,
    create_evaluation,
    get_evaluation_questions,
    save_evaluation_questions,
)
from bosh_mow.subjects.repository import chapter_ids

SEEN = "What does a box plot show between its two whiskers?"
SCOPE = Scope({7: (7, 9), 8: (10, 12)}, {1: 101, 2: 102}, [SEEN])
STATEMENTS = [
    "Explain in your own words what the quartiles of a series tell about its spread.",
    "Which value is the first quartile of 2, 4, 6, 8, 10, 12, 14 and 16?",
    "Compute the interquartile range of 5, 7, 9, 11, 13, 15, 17 and 19.",
    "A box plot has a much longer upper whisker: what does this say about the data?",
    "Which share of the values lies between the first and the third quartile?",
    "Where does an outlier appear on a box plot drawn with the 1.5 IQR rule?",
    "Two box plots share their median but not their boxes: how do the series differ?",
]


def question(
    statement: str,
    notion: int,
    pages: tuple[int, int],
    objectives: tuple[int, ...],
    level: str = "apply",
    **changes: object,
) -> dict[str, Any]:
    """A question of T7: an MCQ, unless changed."""
    raw = {
        **mcq(statement, pages=pages),
        "level": level,
        "notion": notion,
        "objectives": list(objectives),
        **changes,
    }
    del raw["role"]  # never asked
    return raw


def seven(
    notions: tuple[int, int] = (7, 8), objectives: tuple[int, ...] = (1, 2)
) -> list[dict[str, Any]]:
    """The 7 questions of a chapter evaluation on two notions, pages 7 to 9 and 10 to
    12: the explanation of the chapter, then 6 questions of 1 point."""
    a, b = notions
    one, two = (objectives * 2)[:2]
    explain = question(
        STATEMENTS[0],
        a,
        (7, 8),
        (one,),
        "explain",
        format="open",
        options=None,
        expected_answer="They cut the sorted series in four; the box holds its middle.",
        criteria=[
            "says what Q1, Q2 and Q3 cut",
            "says that the box holds the middle half",
            "links the width of the box to the spread",
        ],
        frequent_errors=["confuses the quartiles with the quarters of the range"],
    )
    value = {
        "format": "value",
        "options": None,
        "value": 8,
        "tolerance": 0.01,
        "explanation": "Q3 − Q1 = 16 − 8.",
    }
    return [
        explain,
        question(STATEMENTS[1], a, (7, 8), (one,)),
        question(STATEMENTS[2], a, (8, 9), (two,), **value),
        question(STATEMENTS[3], b, (10, 11), (two,), "analyze"),
        question(STATEMENTS[4], a, (7, 7), (one, two), "recall"),
        question(STATEMENTS[5], b, (10, 12), (two,)),
        question(STATEMENTS[6], b, (11, 12), (one,), "analyze"),
    ]


def problems(
    asked: list[dict[str, Any]], count: int = 7, explain: bool = True
) -> list[str]:
    answer = T7Answer.model_validate({"questions": asked})
    return check_evaluation_questions(answer, SCOPE, count, explain)


def changed(number: int, **changes: object) -> list[dict[str, Any]]:
    """The seven questions, the one at `number` (from 1) changed."""
    asked = seven()
    asked[number - 1] = {**asked[number - 1], **changes}
    return asked


def practical(**changes: object) -> dict[str, Any]:
    """The practical part of a final exam: a case worth 12 points."""
    steps = [
        ("Sort the sales: 9, 11, 12, 13, 14, 15, 30", 1),
        ("Q1 = 11, median = 13, Q3 = 15", 3),
        ("IQR = 4: the fences are at 5 and 21", 3),
        ("30 is above 21: an outlier", 2),
        ("The spread is narrow, but for one outlier", 3),
    ]
    return {
        "case": "A shop records its daily sales over a week.",
        "data": "Sales: 12, 15, 9, 30, 14, 11, 13",
        "statement": "Describe the spread of the sales with the quartiles.",
        "type": "calculation",
        "level": "analyze",
        "steps": [
            {"text": text, "points": points, "given": False} for text, points in steps
        ],
        "expected_answer": "Q1 = 11, Q3 = 15, IQR = 4: 30 is an outlier.",
        "notion": 8,
        "first_page": 10,
        "last_page": 12,
        "objectives": [1],
        **changes,
    }


def practical_problems(
    raw: dict[str, Any], case: bool = True, points: tuple[int, int] = (12, 20)
) -> list[str]:
    return check_practical(T7Practical.model_validate(raw), SCOPE, case, points)


# The rules of T7: the questions of a part


def test_t7_questions_that_keep_the_rules_pass() -> None:
    assert problems(seven()) == []


def test_t7_as_many_questions_as_asked() -> None:
    assert problems(seven()[:6]) == ["Write 7 questions, not 6."]


def test_t5_t6_the_format_of_t2_holds() -> None:
    two_right = [
        {"text": "8", "correct": True, "explanation": "Oui."},
        {"text": "6", "correct": True, "explanation": "Oui."},
        {"text": "4", "correct": False, "explanation": "Non."},
    ]

    assert problems(changed(2, options=two_right)) == [
        "Question 2: an MCQ has a single correct option, not 2."
    ]


def test_r4_a_question_is_on_a_notion_given_within_its_pages() -> None:
    assert problems(changed(2, notion=9)) == [
        "Question 2: notion 9 is not among the notions given."
    ]
    assert problems(changed(2, first_page=10, last_page=10)) == [
        "Question 2: pages 10 to 10 are not in its notion, pages 7 to 9."
    ]


def test_r23_a_question_evaluates_objectives_of_its_chapter() -> None:
    expected = [
        "Question 2: give the numbers of the objectives it evaluates, among [1, 2]."
    ]

    assert problems(changed(2, objectives=[])) == expected
    assert problems(changed(2, objectives=[3])) == expected


def test_r19_r21_a_question_is_never_seen_before() -> None:
    assert problems(changed(2, statement=SEEN.replace(" a ", " the "))) == [
        f"Question 2 is too close to an existing question: « {SEEN} »."
    ]
    assert problems(changed(6, statement=STATEMENTS[1])) == [
        "Question 6 is too close to question 2."
    ]


def test_r21_apply_and_analyze_weigh_half_of_the_points_at_least() -> None:
    asked = seven()
    for number in (2, 3, 6):
        asked[number - 1]["level"] = "recall"

    assert problems(asked) == [
        "The apply and analyze questions weigh 2 of the 9 points: they need half of"
        " them at least."
    ]


def test_r23_each_objective_has_two_questions_when_the_count_allows() -> None:
    asked = seven()
    for raw in asked:
        raw["objectives"] = [1]

    assert problems(asked) == [
        "Objective 2 is evaluated by 0 questions, not 2 at least."
    ]
    # A single question cannot evaluate both objectives: nothing is asked of it.
    assert problems(asked[1:2], count=1, explain=False) == []


def test_t7_the_questions_spread_over_the_notions() -> None:
    asked = seven()
    for raw in asked:
        raw["notion"], raw["first_page"], raw["last_page"] = 7, 7, 9

    assert problems(asked) == ["Spread the questions over 2 notions at least, not 1."]


def test_s5_a_chapter_evaluation_asks_to_explain_its_central_notion() -> None:
    asked = changed(1, level="analyze")

    assert problems(asked) == [
        "One open question, at the explain level, asks to explain the central notion"
        " of the chapter."
    ]
    assert problems(asked, explain=False) == []  # not the other evaluations


# The rules of T7: the practical part


def test_t7_a_case_and_a_problem_that_keep_the_rules_pass() -> None:
    problem = practical(
        case=None,
        data=None,
        statement="The sales of a week are 9, 11, 12, 13, 14, 15 and 30: find the IQR.",
        steps=[
            {"text": "Q1 = 11 and Q3 = 15", "points": 2, "given": False},
            {"text": "IQR = 15 − 11 = 4", "points": 1, "given": False},
        ],
    )

    assert practical_problems(practical()) == []
    assert practical_problems(problem, case=False, points=(3, 6)) == []


def test_r21_a_case_gives_its_situation_and_its_data() -> None:
    assert practical_problems(practical(data=None)) == [
        "The practical part is a case: its situation in case, its numbers or facts in"
        " data."
    ]


def test_t7_a_practical_part_is_solved_alone_within_its_points() -> None:
    raw = practical()
    raw["steps"][0] = {**raw["steps"][0], "given": True}

    assert practical_problems(raw) == [
        "The practical part gives no step: the student solves it alone."
    ]
    assert practical_problems(practical(), points=(3, 6)) == [
        "The practical part: its steps total 12 points, not between 3 and 6."
    ]


def test_r4_the_practical_part_is_on_a_notion_given() -> None:
    assert practical_problems(practical(notion=9)) == [
        "The practical part: notion 9 is not among the notions given."
    ]


# The composition, on the notions studied


def chapter_studied(db: sqlite3.Connection) -> tuple[int, list[int]]:
    """Chapter 2 of the demo subject, "Quartiles", with its two notions studied:
    pages 7 to 9 with their 7 questions, pages 10 to 12: (chapter, notions)."""
    make_subject(db)
    _, second = chapter_ids(db, 1)
    written = to_questions(T2Answer.model_validate(questions(OTHER_STATEMENTS)))
    notions = save_notions(
        db,
        second,
        [
            NewNotion("Quartiles", "Q1, Q2, Q3.", 1, 7, 9, written),
            NewNotion("Box plots", "Box and whiskers.", 1, 10, 12),
        ],
    )
    for notion_id in notions:
        mark_studied(db, notion_id)
    return second, notions


def sent(engine: FakeEngine) -> dict[str, Any]:
    """What Claude was given."""
    (prompt,) = engine.prompts
    return json.loads(prompt.rsplit("<input>", 1)[1].split("</input>")[0])


def new(
    notion_id: int, statement: str, practical: bool = False
) -> NewEvaluationQuestion:
    return NewEvaluationQuestion(
        notion_id,
        "concept",
        "apply",
        "open" if practical else "mcq",
        2,
        statement,
        7,
        9,
        1,
        [1],
        {},
        practical=practical,
    )


def test_t7_the_questions_are_asked_on_the_notions_and_what_was_seen(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    chapter_id, notions = chapter_studied(db)
    earlier = create_evaluation(db, 1, "retest", date(2026, 12, 1), 15)
    save_evaluation_questions(db, earlier, [new(notions[1], "Box plot of a median?")])
    evaluation_id = create_evaluation(
        db, 1, "chapter", date(2026, 12, 5), 20, chapter_id=chapter_id
    )
    answer = {"questions": seven((notions[0], notions[1]), (1,))}
    engine = FakeEngine([answer])

    composed = compose_questions(
        db, Gateway(engine, tmp_path / "log"), evaluation_id, notions, 7
    )

    given = sent(engine)
    assert (given["count"], given["explain_question"]) == (7, True)
    assert (
        given["evaluation"]
        == "the evaluation of a chapter, which validates it from 80 %"
    )
    assert (given["chapter"]["title"], given["chapter"]["role"]) == (
        "Quartiles",
        "core",
    )
    assert given["chapter"]["objectives"] == [
        {"number": 1, "text": "Être capable de mesurer la dispersion"}
    ]
    assert [notion["id"] for notion in given["notions"]] == notions
    assert [page["page"] for page in given["notions"][1]["pages"]] == [10, 11, 12]
    assert OTHER_STATEMENTS[0] in given["seen_statements"]  # asked on its notion
    assert "Box plot of a median?" in given["seen_statements"]  # in an evaluation
    (objective_id,) = db.execute("SELECT id FROM objective").fetchone()
    assert [(q.points, q.objectives) for q in composed[:2]] == [
        (3, [objective_id]),  # an open question: a point per criterion
        (1, [objective_id]),
    ]


def test_t7_the_practical_part_is_asked_with_its_time_and_its_points(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, notions = chapter_studied(db)
    evaluation_id = create_evaluation(db, 1, "final", date(2027, 1, 8), 120)
    engine = FakeEngine([practical(notion=notions[1])])

    part = compose_practical(
        db, Gateway(engine, tmp_path / "log"), evaluation_id, notions
    )

    given = sent(engine)
    assert (given["case"], given["minutes"], given["points"]) == (True, 48, [12, 20])
    assert (part.practical, part.format, part.points) == (True, "open", 12)
    assert part.content["data"] == "Sales: 12, 15, 9, 30, 14, 11, 13"
    assert [step["points"] for step in part.content["steps"]] == [1, 3, 3, 2, 3]


def test_a_part_of_an_evaluation_is_on_notions_of_one_chapter(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _, notions = chapter_studied(db)
    evaluation_id = create_evaluation(db, 1, "final", date(2027, 1, 8), 120)
    gateway = Gateway(FakeEngine([]), tmp_path / "log")

    with pytest.raises(ValueError):
        compose_questions(db, gateway, evaluation_id, [1, notions[0]], 2)


def test_the_questions_of_an_evaluation_come_in_their_order(
    db: sqlite3.Connection,
) -> None:
    chapter_id, (quartiles, box_plots) = chapter_studied(db)
    evaluation_id = create_evaluation(
        db, 1, "chapter", date(2026, 12, 5), 20, chapter_id=chapter_id
    )
    save_evaluation_questions(
        db, evaluation_id, [new(box_plots, "B"), new(quartiles, "P", practical=True)]
    )
    save_evaluation_questions(db, evaluation_id, [new(quartiles, "Q")])

    asked = get_evaluation_questions(db, evaluation_id)

    assert [question.statement for question in asked] == ["Q", "B", "P"]
    assert asked[2].practical and asked[0].objectives == [1]


def test_a_chapter_evaluation_has_its_chapter(db: sqlite3.Connection) -> None:
    make_subject(db)

    with pytest.raises(sqlite3.IntegrityError):
        create_evaluation(db, 1, "chapter", date(2026, 12, 5), 20)
