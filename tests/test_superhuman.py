import json

import httpx
import pytest

from local_agent import config, superhuman
from local_agent.superhuman import SuperhumanError

TOKEN = "secret-token"
PAGE_URL = "https://docs.superhuman.com/d/Journal_dAbc/Days_suXyz"
PAGE = "https://docs.superhuman.com/apis/v1/docs/Abc/pages/Xyz"
DOWNLOAD = "https://exports.example.com/journal.md?signature=abc123"
MARKDOWN = "## December 1, 2026\n\nPaid rent.\n"

IN_PROGRESS = {"id": "e1", "status": "inProgress"}
READY = {"id": "e1", "status": "complete", "downloadLink": DOWNLOAD}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(config, "SUPERHUMAN_API_TOKEN", TOKEN)
    monkeypatch.setattr(config, "SUPERHUMAN_PAGE_URL", PAGE_URL)
    monkeypatch.setattr(superhuman, "POLL_SECONDS", 0)


def fake_api(*polls, page_type="page", download=None):
    """Answers like the API. Each export check gets the next of polls, a dict or a Response."""
    requests = []
    polls = iter(polls or [READY])

    def handler(request):
        requests.append(request)
        if request.url.path.endswith("/resolveBrowserLink"):
            return httpx.Response(200, json={"resource": {"type": page_type, "href": PAGE}})
        if request.method == "POST":
            return httpx.Response(202, json=IN_PROGRESS)
        if request.url.host == "exports.example.com":
            return download(request) if download else httpx.Response(200, text=MARKDOWN)
        reply = next(polls)
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)

    return httpx.MockTransport(handler), requests


def test_returns_the_markdown_once_the_export_is_ready():
    transport, requests = fake_api(IN_PROGRESS, READY)

    assert superhuman.read_page(transport) == MARKDOWN

    resolve, start, *checks, download = requests
    assert resolve.url.params["url"] == PAGE_URL
    assert start.url == f"{PAGE}/export"
    assert json.loads(start.content) == {"outputFormat": "markdown"}
    assert [check.url for check in checks] == [f"{PAGE}/export/e1"] * 2
    assert download.url == DOWNLOAD


def test_token_is_sent_to_the_api_but_not_the_download_link():
    transport, requests = fake_api()

    superhuman.read_page(transport)

    *api_calls, download = requests
    assert all(r.headers["Authorization"] == f"Bearer {TOKEN}" for r in api_calls)
    assert "Authorization" not in download.headers


def test_keeps_checking_while_the_export_is_missing_or_rate_limited():
    transport, _ = fake_api(httpx.Response(404), httpx.Response(429), READY)
    assert superhuman.read_page(transport) == MARKDOWN


def everything(status):
    return httpx.MockTransport(lambda request: httpx.Response(status, json={}))


@pytest.mark.parametrize(
    ("status", "message"),
    [(401, "rejected the token"), (403, "isn't allowed"), (404, "Couldn't find the page"), (500, "HTTP 500")],
)
def test_refusals_explain_the_problem(status, message):
    with pytest.raises(SuperhumanError, match=message):
        superhuman.read_page(everything(status))


def test_link_to_something_other_than_a_page_is_refused():
    transport, _ = fake_api(page_type="table")
    with pytest.raises(SuperhumanError, match="links to a table, not a page"):
        superhuman.read_page(transport)


def test_failed_export_gives_the_reason():
    transport, _ = fake_api({"id": "e1", "status": "failed", "error": "Page too large"})
    with pytest.raises(SuperhumanError, match="Page too large"):
        superhuman.read_page(transport)


def test_gives_up_when_the_export_takes_too_long(monkeypatch):
    monkeypatch.setattr(superhuman, "POLL_ATTEMPTS", 3)
    transport, requests = fake_api(IN_PROGRESS, IN_PROGRESS, IN_PROGRESS)

    with pytest.raises(SuperhumanError, match="wasn't ready"):
        superhuman.read_page(transport)
    assert len(requests) == 5  # resolve, start, and three checks


def test_failed_download_is_reported():
    transport, _ = fake_api(download=lambda request: httpx.Response(403))
    with pytest.raises(SuperhumanError, match="Couldn't download"):
        superhuman.read_page(transport)


def raises(error_type):
    # Real httpx errors carry the URL, and with it the download link.
    def handler(request):
        raise error_type(f"failed: {request.url}", request=request)

    return handler


@pytest.mark.parametrize("error_type", [httpx.ConnectError, httpx.ReadTimeout])
def test_download_link_never_appears_in_errors(error_type):
    transport, _ = fake_api(download=raises(error_type))

    with pytest.raises(SuperhumanError, match="Couldn't reach") as caught:
        superhuman.read_page(transport)

    assert "signature" not in str(caught.value)
    # Nor in a chained httpx error, which a traceback would print.
    error = caught.value
    assert error.__cause__ is None and (error.__context__ is None or error.__suppress_context__)


@pytest.mark.parametrize("setting", ["SUPERHUMAN_API_TOKEN", "SUPERHUMAN_PAGE_URL"])
def test_rejects_missing_settings(monkeypatch, setting):
    monkeypatch.setattr(config, setting, "")
    with pytest.raises(SuperhumanError, match="must be set"):
        superhuman.read_page(everything(200))
