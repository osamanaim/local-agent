import os

from dotenv import load_dotenv

load_dotenv()

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://127.0.0.1:8080/v1")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
# @name for a public channel, or the -100... id for a private one
TELEGRAM_CHANNEL = os.getenv("TELEGRAM_CHANNEL", "")
# Off when unset, blank or "false". Any other value turns it on, so a typo asks
# before posting rather than posting without asking.
TELEGRAM_REQUIRE_APPROVAL = os.getenv("TELEGRAM_REQUIRE_APPROVAL", "").strip().lower() not in ("", "false")
