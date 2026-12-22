"""The only module that knows the Superhuman Docs API."""

import logging
import time

import httpx

from local_agent import config

API_URL = "https://docs.superhuman.com/apis/v1"
# An export is checked every POLL_SECONDS, up to POLL_ATTEMPTS times.
POLL_SECONDS = 1
POLL_ATTEMPTS = 30

# The download link works without the token, and httpx logs full URLs at INFO.
logging.getLogger("httpx").setLevel(logging.WARNING)

REFUSALS = {
    401: "Superhuman Docs rejected the token. Check SUPERHUMAN_API_TOKEN in .env.",
    403: "The token isn't allowed to read that page. Check its permissions in Superhuman Docs.",
    404: "Couldn't find the page. Check SUPERHUMAN_PAGE_URL in .env.",
}


class SuperhumanError(Exception):
    """The page couldn't be read. The message never contains the token or the download link."""


def read_page(transport: httpx.BaseTransport | None = None) -> str:
    """Export the journal page and return it as Markdown."""
    if not config.SUPERHUMAN_API_TOKEN or not config.SUPERHUMAN_PAGE_URL:
        raise SuperhumanError("SUPERHUMAN_API_TOKEN and SUPERHUMAN_PAGE_URL must be set in .env.")

    token = {"Authorization": f"Bearer {config.SUPERHUMAN_API_TOKEN}"}
    with httpx.Client(transport=transport, headers=token, timeout=30) as api:
        link = send(api, "GET", f"{API_URL}/resolveBrowserLink", params={"url": config.SUPERHUMAN_PAGE_URL})
        page = parse(link)["resource"]
        if page["type"] != "page":
            raise SuperhumanError(f"SUPERHUMAN_PAGE_URL links to a {page['type']}, not a page.")
        export = send(api, "POST", f"{page['href']}/export", json={"outputFormat": "markdown"})
        download_link = wait_for_export(api, f"{page['href']}/export/{parse(export)['id']}")

    # A separate client, so the token isn't sent: the link may be on another host.
    with httpx.Client(transport=transport, timeout=30, follow_redirects=True) as client:
        download = send(client, "GET", download_link)
    if not download.is_success:
        raise SuperhumanError(f"Couldn't download the exported page (HTTP {download.status_code}).")
    return download.text


def wait_for_export(api: httpx.Client, url: str) -> str:
    """Check an export until it's ready, and return its download link."""
    for _ in range(POLL_ATTEMPTS):
        time.sleep(POLL_SECONDS)
        response = send(api, "GET", url)
        # A new export can be missing for a moment, and checking often can hit the rate limit.
        if response.status_code in (404, 429):
            continue
        status = parse(response)
        if status.get("status") == "failed":
            raise SuperhumanError(f"Superhuman Docs couldn't export the page: {status.get('error') or 'no reason given'}")
        if status.get("downloadLink"):
            return status["downloadLink"]
    raise SuperhumanError(f"The export wasn't ready after {POLL_SECONDS * POLL_ATTEMPTS} seconds. Try again.")


def send(client: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
    # httpx errors include the URL, which may be the download link: replace them, `from None`.
    try:
        return client.request(method, url, **kwargs)
    except httpx.HTTPError as error:
        raise SuperhumanError(f"Couldn't reach Superhuman Docs ({type(error).__name__}).") from None


def parse(response: httpx.Response) -> dict:
    """The reply's JSON, or a readable error if the request was refused."""
    if response.status_code in REFUSALS:
        raise SuperhumanError(REFUSALS[response.status_code])
    if not response.is_success:
        raise SuperhumanError(f"Superhuman Docs refused the request (HTTP {response.status_code}).")
    try:
        return response.json()
    except ValueError:
        raise SuperhumanError(f"Unexpected reply from Superhuman Docs (HTTP {response.status_code}).") from None
