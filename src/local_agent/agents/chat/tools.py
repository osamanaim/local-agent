"""Tools the chat agent can call. To add one, write it here and list it in TOOLS."""

from datetime import date, datetime
from typing import Literal
import json
import sqlite3
from contextlib import closing
from datetime import datetime

from langchain_core.tools import tool
from langgraph.types import interrupt

from local_agent import config, superhuman, telegram
from local_agent.agents.chat import journal


@tool
def current_time() -> str:
    """Get the current local date and time."""
    return datetime.now().astimezone().strftime("%A, %d %B %Y, %H:%M %Z")


@tool
def post_to_telegram(text: str) -> str:
    """Post a message to the user's Telegram channel, where subscribers see it immediately.

    Use only when the user asks to post or send something to Telegram. Markdown is allowed.
    """
    telegram.check(text)
    if config.TELEGRAM_REQUIRE_APPROVAL:
        # The tool restarts from the top after approval, so nothing above may have side effects.
        if not interrupt({"channel": config.TELEGRAM_CHANNEL, "text": text}):
            return "The user declined. Nothing was posted. Don't try again unless they ask."
    return f"Posted: {telegram.post(text)}"


@tool
def read_journal(period: Literal["day", "week"]) -> str:
    """Read the user's daily journal: what they did, plans, and things still to do.

    "day" is the latest entry. "week" is the 7 days ending with the latest entry, and includes that entry.
    """
    return journal.recent(superhuman.read_page(), period, date.today())


TOOLS = [current_time, post_to_telegram, read_journal]
def list_jobs() -> str:
    """List jobs from the user's local jobs database (the first 5 rows)."""
    # Read-only, so nothing the model does can change the database.
    with closing(sqlite3.connect(f"file:{config.JOBS_DB_PATH}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM jobs LIMIT 5").fetchall()
    return json.dumps([dict(row) for row in rows], default=str)


TOOLS = [current_time, post_to_telegram, list_jobs]
