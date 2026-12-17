"""The timetable of the evenings (R36): what an evening holds within its time (R11),
which notions go to which evening, counted back from the exam dates, and what an
evening already done or missed shows (R27)."""

from datetime import date, timedelta

from bosh_mow.study.timetable import (
    Course,
    Done,
    Evening,
    Evenings,
    Slot,
    Topic,
    by_urgency,
    chapter_topics,
    evening,
    past_evening,
    plan,
)

MONDAY = date(2027, 1, 4)
EVENINGS = Evenings(weekday=Evening(19 * 60, 90), weekend=Evening(10 * 60, 180))


def at(hour: str) -> int:
    hours, minutes = hour.split(":")
    return int(hours) * 60 + int(minutes)


def shape(slots: list[Slot]) -> list[tuple[str, str, int]]:
    return [(f"{s.start // 60}:{s.start % 60:02}", s.kind, s.minutes) for s in slots]


def notions(subject_id: int, count: int, chapter: int = 1) -> tuple[Topic, ...]:
    return tuple(
        Topic(subject_id, chapter, subject_id * 100 + k, k, f"Notion {k}")
        for k in range(1, count + 1)
    )


def topics_of(slots: list[Slot]) -> list[Topic | None]:
    return [slot.topic for slot in slots if slot.kind == "notion"]


# An evening (R11, R15)


def test_a_weekday_evening_is_the_daily_queue_then_two_notions_with_a_pause() -> None:
    assert shape(evening(at("19:00"), 90)) == [
        ("19:00", "queue", 15),
        ("19:15", "notion", 30),
        ("19:45", "pause", 5),
        ("19:50", "notion", 30),
    ]


def test_a_notion_comes_only_whole_within_the_time_of_the_day() -> None:
    weekend = evening(at("10:00"), 180)

    assert [slot.kind for slot in weekend].count("notion") == 4
    assert weekend[-1].start + weekend[-1].minutes <= at("10:00") + 180
    assert [slot.kind for slot in evening(at("19:00"), 60)] == ["queue", "notion"]


def test_an_evaluation_opens_its_evening_and_a_pause_follows_it() -> None:
    slots = evening(at("10:00"), 180, evaluations=[25])

    assert shape(slots)[:4] == [
        ("10:00", "evaluation", 25),
        ("10:25", "pause", 5),
        ("10:30", "queue", 15),
        ("10:45", "notion", 30),
    ]
    assert slots[0].evaluation == 0


def test_a_long_evaluation_leaves_the_daily_queue_but_no_notion() -> None:
    slots = evening(at("19:00"), 90, evaluations=[120])

    assert [slot.kind for slot in slots] == ["evaluation", "pause", "queue"]


# Which notions, counted back from the exams


def test_a_chapter_not_cut_yet_counts_a_notion_for_every_6_pages() -> None:
    topics = chapter_topics(subject_id=1, chapter_number=3, pages=14)

    assert len(topics) == 3
    assert all(t.notion_id is None and t.chapter_number == 3 for t in topics)
    assert len(chapter_topics(1, 4, pages=2)) == 1


def test_each_notion_goes_to_the_subject_furthest_behind_its_final() -> None:
    soon = Course(1, final=MONDAY + timedelta(days=9), topics=notions(1, 4))
    later = Course(2, final=MONDAY + timedelta(days=39), topics=notions(2, 6))

    days = plan(MONDAY, MONDAY + timedelta(days=2), EVENINGS, {}, [soon, later])

    # 4 notions in 9 days are more behind than 6 in 39: the closest final comes first,
    # its notions in the order of the course, until the other one is more behind.
    assert topics_of(days[MONDAY]) == list(soon.topics[:2])
    assert topics_of(days[MONDAY + timedelta(days=1)]) == [
        soon.topics[2],
        later.topics[0],
    ]
    assert topics_of(days[MONDAY + timedelta(days=2)]) == [
        soon.topics[3],
        later.topics[1],
    ]


def test_the_subjects_furthest_behind_come_first() -> None:
    soon = Course(1, final=MONDAY + timedelta(days=9), topics=notions(1, 4))
    later = Course(2, final=MONDAY + timedelta(days=39), topics=notions(2, 6))
    done = Course(3, final=MONDAY + timedelta(days=2), topics=())

    assert by_urgency(MONDAY, [later, done, soon]) == [soon, later]


def test_a_subject_whose_final_is_past_still_has_its_notions_planned() -> None:
    late = Course(1, final=MONDAY - timedelta(days=10), topics=notions(1, 3))
    ahead = Course(2, final=MONDAY + timedelta(days=60), topics=notions(2, 3))

    days = plan(MONDAY, MONDAY, EVENINGS, {}, [ahead, late])

    assert topics_of(days[MONDAY]) == list(late.topics[:2])


def test_an_evening_without_notions_left_keeps_its_daily_queue() -> None:
    course = Course(1, final=MONDAY + timedelta(days=30), topics=notions(1, 1))

    days = plan(MONDAY, MONDAY + timedelta(days=1), EVENINGS, {}, [course])

    assert [slot.kind for slot in days[MONDAY]] == ["queue", "notion"]
    assert [slot.kind for slot in days[MONDAY + timedelta(days=1)]] == ["queue"]


def test_the_weekend_has_its_own_hour_and_time() -> None:
    saturday = MONDAY + timedelta(days=5)
    course = Course(1, final=saturday + timedelta(days=30), topics=notions(1, 20))

    days = plan(saturday, saturday, EVENINGS, {saturday: [25]}, [course])

    assert days[saturday][0].start == at("10:00")
    assert [slot.kind for slot in days[saturday]].count("notion") == 4


# Today


def test_today_shows_what_is_done_and_plans_the_rest() -> None:
    course = Course(1, final=MONDAY + timedelta(days=30), topics=notions(1, 5)[1:])
    studied = notions(1, 1)[0]

    days = plan(
        MONDAY,
        MONDAY,
        EVENINGS,
        {},
        [course],
        Done(queue=True, notions=[studied]),
    )

    today = [s for s in days[MONDAY] if s.kind != "pause"]
    assert [(s.kind, s.state) for s in today] == [
        ("queue", "done"),
        ("notion", "done"),
        ("notion", "planned"),
    ]
    assert topics_of(days[MONDAY]) == [studied, course.topics[0]]


def test_an_evaluation_taken_today_is_done() -> None:
    days = plan(MONDAY, MONDAY, EVENINGS, {MONDAY: [20]}, [], Done(evaluations={0}))

    assert days[MONDAY][0].state == "done"


def test_the_first_day_back_after_an_absence_holds_the_minimum_session_only() -> None:
    course = Course(1, final=MONDAY + timedelta(days=30), topics=notions(1, 5))

    days = plan(
        MONDAY, MONDAY + timedelta(days=1), EVENINGS, {}, [course], Done(back=True)
    )

    assert [slot.kind for slot in days[MONDAY]] == ["queue"]
    assert topics_of(days[MONDAY + timedelta(days=1)]) == list(course.topics[:2])


# An evening gone


def test_an_evening_gone_shows_what_was_done_at_its_hour() -> None:
    done = [Slot(at("21:10"), 30, "notion", state="done")]
    queue = Slot(at("20:40"), 12, "queue", state="done")

    slots = past_evening(at("19:00"), [*done, queue], successful=True)

    assert shape(slots) == [("20:40", "queue", 12), ("21:10", "notion", 30)]


def test_an_evening_without_the_minimum_shows_its_daily_queue_missed() -> None:
    slots = past_evening(at("19:00"), [], successful=False)

    assert [(shape([s])[0], s.state) for s in slots] == [
        (("19:00", "queue", 15), "missed")
    ]


def test_the_daily_queue_missed_comes_after_what_took_its_hour() -> None:
    evaluation = Slot(at("19:00"), 90, "evaluation", state="done")

    slots = past_evening(at("19:00"), [evaluation], successful=False)

    assert [(shape([s])[0], s.state) for s in slots] == [
        (("19:00", "evaluation", 90), "done"),
        (("20:30", "queue", 15), "missed"),
    ]
