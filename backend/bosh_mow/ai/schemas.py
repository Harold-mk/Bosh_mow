"""Output schemas of the AI tasks (docs/contrats-ia.md), with their keys in English.

A schema fixes the shape of an answer. The rules that a shape cannot express (counts,
references, page coverage) are checked by the module that asks the task.
"""

from typing import Literal

from pydantic import BaseModel


class T1Source(BaseModel):
    """A range of pages of one imported file, given by the file's id."""

    file: int
    first_page: int
    last_page: int


class T1Chapter(BaseModel):
    title: str
    role: Literal["core", "secondary"]
    sources: list[T1Source]
    objectives: list[int]  # numbers of the objectives it teaches, from 1


class T1Answer(BaseModel):
    """T1, pass 1: the objectives, chapters and glossary proposed for a new subject."""

    objectives: list[str]  # « Être capable de… »
    chapters: list[T1Chapter]  # in the order of study
    glossary: list[str]  # technical terms that are never translated (T9)


class T2Option(BaseModel):
    """An option of an MCQ; its explanation, in French, is shown after the answer."""

    text: str
    correct: bool
    explanation: str


class T2Question(BaseModel):
    """A question on a single idea (R5). The fields after `last_page` depend on the
    format: options for an MCQ; value, tolerance and explanation for a value;
    accepted answers and explanation for a short answer; expected answer, criteria and
    frequent errors for an open answer."""

    role: Literal["pretest", "review"]
    type: Literal["concept", "calculation", "code"]
    level: Literal["recall", "explain", "apply", "analyze"]  # R5
    format: Literal["mcq", "value", "short", "open"]
    difficulty: int  # 1 to 3
    statement: str  # in English (R5)
    first_page: int
    last_page: int
    options: list[T2Option] | None = None
    value: float | None = None
    tolerance: float | None = None  # relative: 0.01 for 1 %
    accepted: list[str] | None = None
    explanation: str | None = None  # in French
    expected_answer: str | None = None
    criteria: list[str] | None = None
    frequent_errors: list[str] | None = None


class T2Answer(BaseModel):
    """T2: the 7 questions of one notion."""

    questions: list[T2Question]


class T3Step(BaseModel):
    """A step of the solution of an exercise, with its line of the rubric."""

    text: str  # in English: one action and its result
    points: int  # its line of the rubric
    given: bool  # shown to the student: a worked example, the start of a completion


class T3Exercise(BaseModel):
    """An exercise of a notion (R14): an example worked step by step, a problem to
    complete, or a problem to solve alone. Its result is a value or a written answer,
    a reasoning or code."""

    kind: Literal["worked", "completion", "solo"]
    type: Literal["concept", "calculation", "code"]
    statement: str  # in English: one problem with all its data
    steps: list[T3Step]  # the whole solution, the result last
    answer_format: Literal["value", "open"]
    value: float | None = None  # a value: the result
    tolerance: float | None = None  # a value: relative, 0.01 for 1 %
    expected_answer: str | None = None  # a written result: as the student writes it
    first_page: int
    last_page: int


class T3Answer(BaseModel):
    """T3: the exercises of one notion, or none for a purely theoretical one."""

    topic: str  # what the exercises practise, in English
    none_reason: str | None  # why the notion has no exercise; null when it has some
    exercises: list[T3Exercise]


class T4Answer(BaseModel):
    """T4: what a question written by the student needs to be graded by Claude (T6),
    in the language of the question. The question stays as written: a reformulation is
    only proposed, the student chooses."""

    notion: int  # the id of its notion, among those given
    type: Literal["concept", "calculation", "code"]
    level: Literal["recall", "explain", "apply", "analyze"]  # R5
    difficulty: int  # 1 to 3
    first_page: int
    last_page: int
    expected_answer: str
    criteria: list[str]  # 2 to 4, what a right answer says
    frequent_errors: list[str]
    reformulation: str | None  # when the question is ambiguous or too wide
    out_of_course: bool  # "hors_cours": the answer is not in the document


class T9Answer(BaseModel):
    """T9: the French translation of each text, in the order of the texts given."""

    texts: list[str]


class T10Verification(BaseModel):
    """The question that checks an explanation got through (R32), graded like an open
    answer (T6)."""

    statement: str  # in French
    expected_answer: str
    criteria: list[str]  # 2 to 4, what a right answer says


class T10Answer(BaseModel):
    """T10: the assistant's explanation of a passage, in French, then exactly one
    question of verification on it (R31, R32)."""

    explanation: str  # Markdown, formulas in LaTeX, code in blocks (R30)
    pages: list[int]  # the pages of the document it relies on (R33)
    out_of_book: str | None  # "hors_livre": what goes beyond the document (R33)
    verification: T10Verification


class T7Question(T2Question):
    """A question of an evaluation (T7): the format of T2, on one of the notions given,
    with the objectives it evaluates. Never a pretest: its role is not asked."""

    role: Literal["pretest", "review"] = "review"
    notion: int  # the id of its notion, among those given
    objectives: list[int]  # the numbers of the objectives it evaluates, as given


class T7Answer(BaseModel):
    """T7: the questions of an evaluation on the notions of one chapter."""

    questions: list[T7Question]


class T7Practical(BaseModel):
    """T7: the practical part of an evaluation (R21), a solo problem or a case with its
    data, solved in steps: the student writes the reasoning and the result."""

    case: str | None  # in English: the situation of a case; null for a problem
    data: str | None  # the data of a case, a short table or list; null for a problem
    statement: str  # in English: what the student does; a problem has all its data
    type: Literal["concept", "calculation", "code"]
    level: Literal["apply", "analyze"]
    steps: list[T3Step]  # the whole solution, the result last; none given
    expected_answer: str  # in English: the result as the student would write it
    notion: int  # the id of the notion it mostly practises, among those given
    first_page: int
    last_page: int
    objectives: list[int]  # the numbers of the objectives it evaluates, as given


class T1Pass2Notion(BaseModel):
    """A notion: one idea studied in 10 minutes at most, on pages of one file (R13)."""

    title: str  # in French
    summary: str  # one line, in French
    file: int
    first_page: int
    last_page: int


class T1Pass2Answer(BaseModel):
    """T1 pass 2: the notions of a chapter."""

    notions: list[T1Pass2Notion]
    boundary_alert: str | None  # if the bounds of the chapter seem misplaced


class CombinedT2Notion(T1Pass2Notion):
    questions: list[T2Question]


class CombinedT2Answer(BaseModel):
    """The first version of lot 2: notions and their questions in a single call per
    chapter, too long for big chapters. Its proposals are still read."""

    notions: list[CombinedT2Notion]
    boundary_alert: str | None


class T6Criterion(BaseModel):
    """Whether an answer meets one criterion of its question, and why."""

    met: bool
    comment: str  # in French, one sentence for the student


class T6Answer(BaseModel):
    """T6: an open answer graded against the criteria of its question. The app
    concludes from the criteria met; Claude never gives the verdict itself."""

    criteria: list[T6Criterion]  # one per criterion, in their order
    comment: str  # in French: what is solid, then what to add or correct first


class T8Summary(BaseModel):
    """T8: Claude's summary of a graded evaluation, for the student; the app has
    already counted the mark and the results."""

    summary: str  # in French, 3 sentences at most: what is solid, what to work first


class T8Point(BaseModel):
    """A point of a question re-examined after a contest, and why."""

    met: bool
    response: str  # in French, one or two sentences for the student


class T8Contest(BaseModel):
    """T8: a contest judged point by point; the app counts the points added."""

    points: list[T8Point]  # one per point re-examined, in their order
    response: str  # in French: the answer to the student's argument


class T11Answer(BaseModel):
    """T11: the description of a page whose content is mostly in images."""

    page: int
    description: str
    elements: list[str]  # the visible parts: axes, curves, legends, labels…
    to_check: str | None  # what is unreadable or ambiguous, never in the description
