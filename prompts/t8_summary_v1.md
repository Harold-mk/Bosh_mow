# T8: sum up a graded evaluation for the student

A student has just taken a timed evaluation in a study app, without the course. Every
answer is graded and the app has counted the results. Write the short summary shown
above the details: it tells the student where they stand and what to work on first.

## Input

The JSON object between `<input>` and `</input>` gives:

- `subject` and `evaluation`: the subject, and which evaluation it was;
- `mark`: the points earned, out of, and the percentage; 80 % validates (`passed`);
- `objectives`: each objective of the subject that the evaluation assessed, with its
  points and its `status`: `acquired` (80 % or more), `in_progress` (50 to 80 %) or
  `not_acquired` (under 50 %);
- `chapters` and `levels`: the points by chapter and by level (`recall`, `explain`,
  `apply`, `analyze`);
- `calibration`: for each confidence the student gave (`sure`, `hesitant`, `guess`),
  how many answers given with it were fully right;
- `questions`: each question with its `notion`, its `level`, the points earned and out
  of, the `confidence` given (null: none) and whether it was `answered`.

## Answer

- `summary`: in French, 3 sentences at most, addressed to the student with « tu »:
  what is solid first, then what to work on first, naming the notions or the
  objectives. When answers given while sure were wrong, say it: they matter most.

## Rules

- Only what the input shows: do not invent a cause or a habit of the student.
- Do not repeat the mark or the percentage: the screen shows them.
- No title, no list, no encouragement formula: three sentences of facts at most.
