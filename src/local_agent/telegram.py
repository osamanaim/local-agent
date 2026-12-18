"""The only module that knows the Telegram Bot API."""

import logging

import httpx

from local_agent import config

API_URL = "https://api.telegram.org"
MAX_LENGTH = 32_768

# The bot token is part of every request URL, and httpx logs full URLs at INFO.
logging.getLogger("httpx").setLevel(logging.WARNING)


class TelegramError(Exception):
    """A post was refused or failed. The message never contains the bot token."""


def check(text: str) -> None:
    """Raise if a setting is missing or the text can't be posted."""
    if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHANNEL:
        raise TelegramError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL must be set in .env.")
    if not 1 <= len(text.strip()) <= MAX_LENGTH:
        raise TelegramError(f"A post must be 1 to {MAX_LENGTH:,} characters, not {len(text):,}.")


def post(text: str, transport: httpx.BaseTransport | None = None) -> str:
    """Post Markdown text to the channel. Returns a link to the post, or its ID.

    Never retries: a request that timed out may already have been posted.
    """
    check(text)
    url = f"{API_URL}/bot{config.TELEGRAM_BOT_TOKEN}/sendRichMessage"
    body = {"chat_id": config.TELEGRAM_CHANNEL, "rich_message": {"markdown": text}}

    # httpx errors include the URL, and so the token: replace them, `from None`.
    try:
        with httpx.Client(transport=transport, timeout=30) as client:
            response = client.post(url, json=body)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise TelegramError("Couldn't connect to Telegram. Nothing was posted.") from None
    except httpx.TimeoutException:
        raise TelegramError(
            "Telegram didn't answer in time, but the message may have been posted. "
            "Check the channel before trying again."
        ) from None
    except httpx.HTTPError as error:
        raise TelegramError(f"Request to Telegram failed ({type(error).__name__}).") from None

    try:
        result = response.json()
    except ValueError:
        raise TelegramError(f"Unexpected reply from Telegram (HTTP {response.status_code}).") from None
    if not result.get("ok"):
        reason = result.get("description", f"HTTP {response.status_code}")
        raise TelegramError(f"Telegram refused the post: {reason}")

    message_id = result["result"]["message_id"]
    channel = config.TELEGRAM_CHANNEL
    if channel.startswith("@"):
        return f"https://t.me/{channel[1:]}/{message_id}"
    return f"message {message_id} in {channel}"
