"""Picks the past day or week out of the journal page. No network access."""

import re
from datetime import date, timedelta
from typing import Literal

# About a third of the model's context.
MAX_CHARS = 20_000

MONTH_NAMES = "january february march april may june july august september october november december".split()
MONTHS = {name: number for number, full in enumerate(MONTH_NAMES, 1) for name in (full, full[:3])} | {"sept": 9}

# A line starting with this ends the current day. "###" and deeper stay inside it, and so does an empty "## ".
HEADING = re.compile(r"#{1,2}\s+\S")

# "## Dec 20", "## Dec 15 —", "## Wed - Dec 02, 2026", "## December 2nd". Anything after the date is ignored.
DATE_HEADING = re.compile(
    r"##\s+[\[*_]*"  # tolerates bold, or a stray "["
    r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?[\s,\-–—]+)?"  # "Wed - ", "Wednesday, "
    r"(?P<month>[a-z]+)\.?\s+"
    r"(?P<day>\d{1,2})(?:st|nd|rd|th)?\b"  # not the "20" in "Dec 2026"
    r"(?:,?\s+(?P<year>\d{4})\b)?",
    re.IGNORECASE,
)

# A line with nothing written on it but a bullet, a checkbox or a subheading, like "- [ ]" or "### Work".
NO_TEXT = re.compile(r"\s*(?:[-*+]|\d+\.)?\s*(?:\[[ xX]\])?\s*|\s*#+\s.*")


def heading_date(line: str, today: date) -> date | None:
    """The date a "##" heading starts with, or None if it isn't a day's heading."""
    match = DATE_HEADING.match(line)
    month = MONTHS.get(match["month"].lower()) if match else None
    if not month:
        return None
    day = int(match["day"])
    years = [int(match["year"])] if match["year"] else [today.year - 1, today.year, today.year + 1]
    candidates = []
    for year in years:
        try:
            candidates.append(date(year, month, day))
        except ValueError:  # Feb 30, or Feb 29 outside a leap year
            pass
    # Without a year, the one nearest today: "Dec 20" read in January is last December's.
    return min(candidates, key=lambda d: abs(d - today), default=None)


def days(markdown: str, today: date) -> dict[date, list[str]]:
    """Each day's lines by date. Days with the same date are merged."""
    found: dict[date, list[str]] = {}
    current = None
    for line in markdown.splitlines():
        if HEADING.match(line):
            day = heading_date(line, today)
            # Any other heading ends the day, so what's under it isn't read as part of the day.
            current = found.setdefault(day, []) if day else None
        elif current is not None:
            current.append(line)
    return found


def recent(markdown: str, period: Literal["day", "week"], today: date) -> str:
    """The latest day with something written, or the 7 days ending on it, oldest first."""
    written = {
        day: lines
        for day, lines in days(markdown, today).items()
        if day <= today and not all(NO_TEXT.fullmatch(line) for line in lines)
    }
    if not written:
        raise ValueError("Found no days with anything written. Each day needs a heading like '## Wed - Dec 02, 2026'.")

    latest = max(written)
    first = latest - timedelta(days=6) if period == "week" else latest
    entries = [
        f"## {day:%A, %B} {day.day}, {day.year}\n\n" + re.sub(r"\n{3,}", "\n\n", "\n".join(written[day]).strip())
        for day in sorted(written)
        if day >= first
    ]
    text = "\n\n".join(entries)
    if len(text) <= MAX_CHARS:
        return text

    note = "(The journal was too long to read in full. The oldest text was left out, so this starts partway through.)\n\n"
    kept = text[len(text) - (MAX_CHARS - len(note)) :]
    return note + kept[kept.find("\n") + 1 :]
