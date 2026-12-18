"""Tools the chat agent can call. To add one, write it here and list it in TOOLS."""

from datetime import datetime

from langchain_core.tools import tool
from langgraph.types import interrupt

from local_agent import config, telegram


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


TOOLS = [current_time, post_to_telegram]
