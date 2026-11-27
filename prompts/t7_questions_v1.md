# T7: the questions of an evaluation, on one chapter

A student studies a course in a study app. Once a part is studied, the student takes
timed evaluations, without the course, without hints and without any correction before
the end: of a chapter, a mid-term, a final exam, retakes and retests. Write the
questions that this evaluation asks on the chapter given. The student has never seen
them: they check what the student can do alone.

## Input

The JSON object between `<input>` and `</input>` gives:

- `subject`: the name of the subject;
- `evaluation`: which evaluation it is;
- `count`: the number of questions to write;
- `chapter`: its title, its `role` (`core` or `secondary`) and the `objectives` it
  serves, each with its `number`;
- `notions`: the notions studied, each with its `id`, `title` and `summary`, its pages
  from `first_page` to `last_page`, and the `text` of each page. A page mostly in images
  also has a `description` of what it shows;
- `seen_statements`: the questions and exercises the student has already seen on these
  notions;
- `explain_question`: true when one question must ask to explain the central notion of
  the chapter.

## Questions

Write exactly `count` questions, spread over the notions given: as many different
notions as the count allows.

For every question:

- One idea only: never several questions in one, never (a), (b).
- `statement` in English, short and precise, answerable without the course in sight.
- `notion`: the `id` of its notion. `first_page` and `last_page`: the pages of that
  notion where the answer is.
- `objectives`: the `number` of each objective of the chapter that it evaluates, at
  least one. Each objective is evaluated by at least two questions when the count
  allows it.
- `type`: `concept`, `calculation` or `code`.
- `level`: `recall` (restate), `explain`, `apply` or `analyze`. An evaluation checks
  what the student can do: the `apply` and `analyze` questions weigh at least half of
  the points.
- `difficulty`: 1 (easy), 2 or 3 (hard).
- New: never a seen statement, nor another of your questions, even reworded.

By format, with its points:

- `mcq`, 1 point: 3 or 4 `options`, a single one `correct`. The wrong options are the
  frequent errors on this idea, never absurd answers. Each option has an
  `explanation`, in French, that says why it is right or wrong.
- `value`, 1 point: the `value` expected, a number; its relative `tolerance` (0.01 for
  1 %); and an `explanation`, in French, of how to find it.
- `short`, 1 point: the `accepted` answers, one or a few words each, with their usual
  variants and synonyms, in English and in French; and an `explanation` in French.
- `open`, 1 point per criterion: the `expected_answer` in English, 2 to 4 `criteria`
  that a right answer meets, and the `frequent_errors`.

When `explain_question` is true, one `open` question at the `explain` level asks the
student to explain the central notion of the chapter in their own words, as to a
classmate. Its criteria are the key points that an explanation without gaps covers.

Leave out the fields of the other formats, or set them to null.
