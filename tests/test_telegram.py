import json

import httpx
import pytest

from local_agent import config, telegram
from local_agent.telegram import TelegramError

TOKEN = "123456:secret-token"


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setattr(config, "TELEGRAM_CHANNEL", "@mychannel")


def transport(handler):
    return httpx.MockTransport(handler)


def reply(status, body):
    return lambda request: httpx.Response(status, json=body)


def test_sends_markdown_to_the_channel():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 42}})

    link = telegram.post("# Hi\n**bold**", transport(handler))

    assert link == "https://t.me/mychannel/42"
    assert requests[0].url.path == f"/bot{TOKEN}/sendRichMessage"
    assert json.loads(requests[0].content) == {
        "chat_id": "@mychannel",
        "rich_message": {"markdown": "# Hi\n**bold**"},
    }


def test_private_channel_returns_the_message_id(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_CHANNEL", "-1001234")
    ok = reply(200, {"ok": True, "result": {"message_id": 7}})
    assert telegram.post("hi", transport(ok)) == "message 7 in -1001234"


def raises(error_type):
    # Real httpx errors carry the URL, and with it the token.
    def handler(request):
        raise error_type(f"failed: {request.url}", request=request)

    return handler


@pytest.mark.parametrize(
    "handler",
    [
        reply(400, {"ok": False, "description": "Bad Request: chat not found"}),
        reply(429, {"ok": False, "description": "Too Many Requests: retry after 5"}),
        raises(httpx.ReadTimeout),
        raises(httpx.ConnectError),
    ],
)
def test_token_never_appears_in_errors(handler):
    with pytest.raises(TelegramError) as caught:
        telegram.post("hi", transport(handler))
    assert TOKEN not in str(caught.value)
    # Nor in a chained httpx error, which a traceback would print.
    error = caught.value
    assert error.__cause__ is None and (error.__context__ is None or error.__suppress_context__)


def test_refusal_gives_telegrams_reason():
    bad = reply(400, {"ok": False, "description": "Bad Request: chat not found"})
    with pytest.raises(TelegramError, match="chat not found"):
        telegram.post("hi", transport(bad))


def test_timeout_says_it_may_have_posted():
    with pytest.raises(TelegramError, match="may have been posted"):
        telegram.post("hi", transport(raises(httpx.ReadTimeout)))


@pytest.mark.parametrize("text", ["", "   ", "x" * (telegram.MAX_LENGTH + 1)])
def test_rejects_empty_or_overlong_text(text):
    with pytest.raises(TelegramError):
        telegram.check(text)


@pytest.mark.parametrize("setting", ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHANNEL"])
def test_rejects_missing_settings(monkeypatch, setting):
    monkeypatch.setattr(config, setting, "")
    with pytest.raises(TelegramError, match="must be set"):
        telegram.check("hi")
