"""Tools the chat agent can call. To add one, write it here and list it in TOOLS."""

from datetime import datetime

from langchain_core.tools import tool


@tool
def current_time() -> str:
    """Get the current local date and time."""
    return datetime.now().astimezone().strftime("%A, %d %B %Y, %H:%M %Z")


TOOLS = [current_time]
