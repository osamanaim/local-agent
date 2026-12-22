from datetime import date

import pytest
from langchain_core.messages import AIMessage, ToolCall

from local_agent import superhuman
from local_agent.agents.chat import journal
from local_agent.service import stream_reply
from local_agent.superhuman import SuperhumanError
from test_chat import fake_graph, messages

TODAY = date(2026, 12, 20)  # a Sunday

# Made up, in the shape of a real export: newest first, mixed heading formats.
JOURNAL = """\
# Priorities

- [ ] Renew passport

## Board
| Title | Category |
| --- | --- |
| Gym membership | Personal |

## Dec 21

- [ ] Set up for tomorrow

## Dec 20

- [ ]



## Dec 17

### Work

-

### Personal

- Ordered a lamp



## Dec 15 —

- Planning meeting
  - Agreed on the roadmap

## Dec 12

- [ ] Buy
  - [x] Batteries

Gift ideas

- Scarf

## Dec 11

- Booked flights

## Dec 10

- Outside the week

## Wed - Dec 02, 2026

- [x] Dentist
- [ ] Call the bank on December 12, 2026
"""


def headings(text):
    return [line for line in text.splitlines() if line.startswith("## ")]


def test_day_is_the_latest_day_with_something_written():
    # Dec 21 is in the future and Dec 20 has only an empty checkbox.
    day = journal.recent(JOURNAL, "day", TODAY)

    assert headings(day) == ["## Thursday, December 17, 2026"]
    assert "Ordered a lamp" in day
    assert "### Work" in day


def test_week_is_the_seven_days_ending_on_that_day_oldest_first():
    week = journal.recent(JOURNAL, "week", TODAY)

    assert headings(week) == [
        "## Friday, December 11, 2026",
        "## Saturday, December 12, 2026",
        "## Tuesday, December 15, 2026",
        "## Thursday, December 17, 2026",
    ]
    for skipped in ["Renew passport", "Gym membership", "Outside the week", "Dentist", "Set up for tomorrow"]:
        assert skipped not in week
    assert "\n\n\n" not in week


def test_undated_text_under_a_day_counts_as_that_day():
    # The format guide tells the user to give such notes their own "##" heading.
    assert "Gift ideas" in journal.recent(JOURNAL, "week", TODAY)


def test_a_heading_without_a_date_ends_the_day():
    text = journal.recent("## Dec 17\n- Kept\n## Board\n- Not a day", "day", TODAY)
    assert "Kept" in text
    assert "Not a day" not in text


def test_an_empty_heading_doesnt_end_the_day():
    text = journal.recent("## Dec 17\n- Before\n## \n- After", "day", TODAY)
    assert "Before" in text and "After" in text


def test_days_with_the_same_date_are_merged():
    text = journal.recent("## Dec 17\n- First\n## Thu - Dec 17, 2026\n- Second", "day", TODAY)
    assert headings(text) == ["## Thursday, December 17, 2026"]
    assert "First" in text and "Second" in text


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("## Dec 20", date(2026, 12, 20)),
        ("## Dec 15 —", date(2026, 12, 15)),
        ("## Dec 15 — Offsite", date(2026, 12, 15)),
        ("## Wed - Dec 02, 2026", date(2026, 12, 2)),
        ("## Wednesday, Dec 2, 2026", date(2026, 12, 2)),
        ("## December 2nd", date(2026, 12, 2)),
        ("## sept 3 2026", date(2026, 9, 3)),
        ("## Dec 20, 2025", date(2025, 12, 20)),
        ("## **Dec 20**", date(2026, 12, 20)),
        ("## [Monday - Nov 09, 2026", date(2026, 11, 9)),
    ],
)
def test_reads_date_headings(line, expected):
    assert journal.heading_date(line, TODAY) == expected


@pytest.mark.parametrize(
    "line",
    [
        "## Board",
        "## Friday",
        "## Dec 2026 goals",
        "## December planning",
        "## 12/03",
        "## Feb 30",
        "### Dec 3",
        "# Dec 3",
        "- Call the bank on December 12, 2026",
    ],
)
def test_ignores_lines_that_arent_a_days_heading(line):
    assert journal.heading_date(line, TODAY) is None


@pytest.mark.parametrize(
    ("line", "today", "expected"),
    [
        ("## Dec 20", date(2027, 1, 3), date(2026, 12, 20)),
        ("## Jan 2", date(2026, 12, 20), date(2027, 1, 2)),
        ("## Feb 29", date(2028, 3, 1), date(2028, 2, 29)),
    ],
)
def test_a_missing_year_is_the_one_nearest_today(line, today, expected):
    assert journal.heading_date(line, today) == expected


def test_drops_the_oldest_text_when_too_long(monkeypatch):
    monkeypatch.setattr(journal, "MAX_CHARS", 300)
    long_journal = "\n".join(f"## Dec {day}, 2026\n- {'note ' * 20}day {day}" for day in range(11, 18))

    week = journal.recent(long_journal, "week", TODAY)

    assert len(week) <= 300
    assert week.startswith("(The journal was too long")
    assert week.endswith("day 17")
    assert "day 11" not in week


@pytest.mark.parametrize("text", ["# Notes\n\n- Nothing dated", "## Dec 17\n\n- [ ]\n\n### Work\n\n-"])
def test_a_journal_with_no_written_days_is_an_error(text):
    with pytest.raises(ValueError, match="no days with anything written"):
        journal.recent(text, "day", TODAY)


def read_journal_call(period):
    return AIMessage("", tool_calls=[ToolCall(name="read_journal", args={"period": period}, id="1")])


def test_agent_reads_the_journal(monkeypatch):
    # With a year in the heading, so the result doesn't depend on today's date.
    monkeypatch.setattr(superhuman, "read_page", lambda: "## Thu - Dec 17, 2026\n\n- Ordered a lamp\n")
    graph = fake_graph(read_journal_call("day"), AIMessage("You ordered a lamp."))

    assert "".join(stream_reply(graph, "what did I do?", "t1")) == "You ordered a lamp."
    result = messages(graph, "t1")[2]
    assert result.status == "success"
    assert "Ordered a lamp" in result.text


def test_agent_is_told_when_the_journal_cant_be_read(monkeypatch):
    def fail():
        raise SuperhumanError("Superhuman Docs rejected the token.")

    monkeypatch.setattr(superhuman, "read_page", fail)
    graph = fake_graph(read_journal_call("week"), AIMessage("Your token was rejected."))

    list(stream_reply(graph, "summarize my week", "t1"))
    result = messages(graph, "t1")[2]
    assert result.status == "error"
    assert "rejected the token" in result.text
