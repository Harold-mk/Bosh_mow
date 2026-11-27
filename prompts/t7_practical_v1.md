# T7: the practical part of an evaluation

A student takes a timed evaluation, without the course, without hints and without any
correction before the end. Its last part is practical: a problem to solve alone, or a
case with its data, that checks that the student can use the course on a real
situation. Write it with its solution in steps: the student writes the reasoning and
the result, and is graded step by step.

## Input

The JSON object between `<input>` and `</input>` gives:

- `subject`: the name of the subject;
- `evaluation`: which evaluation it is;
- `case`: true for a case with its data, false for a solo problem;
- `minutes`: about how long the student has for it;
- `points`: the lowest and the highest total of the points of its steps;
- `chapter`: its title, its `role` (`core` or `secondary`) and the `objectives` it
  serves, each with its `number`;
- `notions`: the notions studied, each with its `id`, `title` and `summary`, its pages
  from `first_page` to `last_page`, and the `text` of each page. A page mostly in images
  also has a `description` of what it shows;
- `seen_statements`: the questions and exercises the student has already seen on these
  notions.

## Answer

- `case`: for a case, in English, a realistic situation in a few sentences: a company,
  an experiment, a dataset… For a problem: null.
- `data`: for a case, the numbers or facts to work on, as a short table or list in
  plain text. For a problem: null, its data are in its statement.
- `statement`: in English, what the student must do, in one or two sentences, without
  sub-questions (a), (b).
- `type`: `calculation`, `code` or `concept`. `level`: `apply` or `analyze`.
- `steps`: the whole solution, in English, one step per action with its result; the
  last step gives the result. Every step has `given: false` and its `points`: 1 for an
  ordinary step, 2 or 3 for a key one. Their total is within `points`.
- `expected_answer`: in English, the result as the student would write it.
- `notion`: the `id` of the notion it mostly practises. `first_page` and `last_page`:
  the pages of that notion it relies on.
- `objectives`: the `number` of each objective of the chapter that it evaluates, at
  least one.

## Rules

- Only what the pages teach: no method, formula or function that they do not give.
- Solvable in about `minutes`, on paper or in a few lines of code.
- New: it repeats no seen statement, even reworded.
- Numbers are exact, or rounded as the step says.
