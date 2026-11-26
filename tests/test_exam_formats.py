"""The formats of the evaluations (T7), and how their questions are shared out between
the chapters they cover: a core chapter more than a secondary one."""

import pytest

from bosh_mow.exams.formats import FORMATS, Role, allocate


def test_t7_the_formats_of_the_evaluations() -> None:
    assert {
        kind: (shape.minutes, shape.questions, shape.practical_minutes, shape.case)
        for kind, shape in FORMATS.items()
    } == {
        "chapter": (20, 7, 5, False),  # 8 questions, the last one a solo problem
        "midterm": (45, 12, 15, True),
        "final": (120, 20, 48, True),  # its practical test: 40 % of the time
        "retake": (120, 20, 48, True),
        "retest": (15, 6, 0, False),
    }


def test_a_chapter_evaluation_asks_all_its_questions_on_its_chapter() -> None:
    assert allocate(7, [(4, "core")]) == {4: 7}


def test_t7_a_core_chapter_counts_double() -> None:
    core_and_secondary: list[tuple[int, Role]] = [
        (1, "core"),
        (2, "core"),
        (3, "secondary"),
    ]
    three_and_one: list[tuple[int, Role]] = [
        (1, "secondary"),
        (2, "secondary"),
        (3, "secondary"),
        (4, "core"),
    ]

    assert allocate(20, core_and_secondary) == {1: 8, 2: 8, 3: 4}
    # 12 shared out as 2.4 three times and 4.8: the largest remainders get the last two.
    assert allocate(12, three_and_one) == {1: 3, 2: 2, 3: 2, 4: 5}


def test_with_fewer_questions_than_chapters_the_core_ones_come_first() -> None:
    chapters: list[tuple[int, Role]] = [
        (1, "secondary"),
        (2, "core"),
        (3, "core"),
        (4, "secondary"),
    ]

    assert allocate(2, chapters) == {2: 1, 3: 1}  # the others are left out


def test_t7_a_core_chapter_never_gets_fewer_questions_than_a_secondary_one() -> None:
    mixes: list[list[Role]] = [
        ["core", "secondary"] * 3,
        ["secondary", "core", "secondary", "secondary"],
    ]
    for roles in mixes:
        for total in range(1, 25):
            shared = allocate(total, list(enumerate(roles)))
            core = [shared.get(k, 0) for k, role in enumerate(roles) if role == "core"]
            other = [shared.get(k, 0) for k, role in enumerate(roles) if role != "core"]

            assert sum(shared.values()) == total
            assert min(core) >= max(other)


def test_no_question_without_a_chapter() -> None:
    with pytest.raises(ValueError):
        allocate(6, [])
