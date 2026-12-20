# Plan 1: summarize a Superhuman Docs journal

## Context

You keep a daily journal in Superhuman Docs (formerly Coda). The chat agent should read it and, when asked, summarize the past day or the past week: what was done and what is still pending.

Decided:

- All entries are on one page, each under a date heading. The page is set in `.env`.
- "Past day" means the latest day with something written. "Past week" means the 7 days ending on that day.
- Entries are free text, with nothing marking what is done. The model has to work that out from the wording.
  - *Update after implementation:* the real export keeps `- [ ]` / `- [x]` checkboxes, so the prompt now tells the model how to read them. Date headings are mixed (`Dec 20`, `Dec 15 —`, `Wed - Dec 02, 2026`), so a date heading is a `##` heading that starts with a date, and a missing year is taken as the one nearest today.

Assumed:

- The summary appears in the chat when you ask for it. Nothing runs on a schedule.

## Approach

Code does the date work and the model does the summarizing:

1. Export the page as markdown through the [Superhuman Docs API](https://docs.superhuman.com/developers/apis/v1).
2. Split it at the date headings and keep only the entries for the day or week asked for.
3. The model sorts those entries into done and pending, following rules in the system prompt.

Selecting by date in code means the model never sees the rest of the journal, however long it gets.

## Step 1: check these with your real token

Try these with `curl` before writing any code:

1. **Date headings.** Export the page once and see how the dates come out. The splitting code has to match that format.
2. **Token scope.** Use the narrowest token the account settings offer, ideally read-only and limited to this doc. Confirm it can call `/resolveBrowserLink` and start an export, which is a `POST`. If `/resolveBrowserLink` is refused, store the doc and page IDs in `.env` instead.
3. **Download link.** Confirm it works without the token.

## Step 2: fetch the page

**`pyproject.toml`**: run `uv add httpx`. It is already installed indirectly, but should be declared once we import it.

**`src/local_agent/config.py`** and **`.env.example`**: add `SUPERHUMAN_API_TOKEN` and `SUPERHUMAN_PAGE_URL`.

**`src/local_agent/superhuman.py`** (new): the only module that knows this API, in the same way `llm.py` is for the model. `read_page(transport=None) -> str` makes these requests to `https://docs.superhuman.com/apis/v1`:

| Step | Request |
| --- | --- |
| Find the page | `GET /resolveBrowserLink?url=<page URL>`, then use `resource.href`. Stop if `resource.type` isn't `page`. |
| Start the export | `POST {href}/export` with `{"outputFormat": "markdown"}`, which returns an `id` |
| Poll | `GET {href}/export/{id}` every second, for up to 30 seconds, until there is a `downloadLink`. Treat 404 and 429 as "not ready yet". |
| Download | `GET {downloadLink}`, without the token, because the link may be on a different host |

Raise `SuperhumanError` with a short, readable message when a setting is missing, the token is rejected (401), the page can't be found or seen (403, 404), or the export fails or times out.

The API's simpler `/content` endpoint isn't used, because it drops tables and links.

## Step 3: pick the entries

**`src/local_agent/agents/chat/journal.py`** (new): `recent(markdown, period, today) -> str`, with no network access. These rules passed in a prototype on made-up journals:

- A line starts a new entry only if the whole line is a date. "Call the bank on December 12, 2026" doesn't.
- Entries can be in any order on the page. They are returned oldest first, so the model sees plans before outcomes.
- Skip empty entries and future dates, so a prepared heading for tomorrow isn't taken as the latest day.
- Return at most 20,000 characters, about a third of the model's context. Drop the oldest text first, and say so in the result.
- If no dated entries are found, raise an error rather than returning the whole page.

## Step 4: add the tool

**`src/local_agent/agents/chat/tools.py`**: add this, and list it in `TOOLS`.

```python
@tool
def read_journal(period: Literal["day", "week"]) -> str:
    """Read the user's daily journal: what they did, plans, and things still to do.

    "day" is the latest entry. "week" is the 7 days ending with the latest entry, and includes that entry.
    """
    return journal.recent(superhuman.read_page(), period, date.today())
```

The name says "journal" because that is how you will refer to it. No error handling is needed here: `ToolNode(handle_tool_errors=True)` already passes exceptions to the model.

## Step 5: tell the model how to summarize

**`src/local_agent/agents/chat/prompts.py`**: add this to `SYSTEM_PROMPT`.

```
When you summarize the journal, use only what the entries say and give two lists, Done and Pending.
Before you list something as pending, check every later entry. If a later entry says it was done, started, cancelled or decided against, it is not pending as originally written. For example, "need to pay rent" on Monday and "paid rent" on Wednesday means it is done, and only belongs under Done.
Plans such as "tomorrow I need to" are pending, not done.
```

This was tried with Qwen3-8B, the model in `scripts/serve.sh`, on two made-up journals:

| Setup | Result |
| --- | --- |
| No rules (1 answer) | Said a flight was booked when it was only planned |
| These rules, asking for the week | All 4 answers correct |
| These rules, asking for day and week together | All 4 answers listed 3 finished or cancelled tasks as pending |
| Extra rule: one shared pending list for day and week | Almost no finished tasks listed, but about 1 in 5 pending items were missed |
| These rules with the model's thinking mode on | Nearly all correct, even for both together, but 42 seconds per answer instead of 5 |

So ask for the day and the week in separate messages. The model chose the right tool and period in every question tried.

Small wording changes had large effects, so repeat the checks under Verify after any edit to this prompt. If accuracy on your real journal isn't good enough, try thinking mode next.

## Step 6: README

Add the two settings to Setup, and `superhuman.py` to the Layout table.

## Tests

`tests/test_superhuman.py`, offline using `httpx.MockTransport`:

- Returns the markdown after one "in progress" poll.
- The token is sent to the API but not to the download link.
- 401, 404, a failed export, a timeout and missing settings each give a clear `SuperhumanError`.

`tests/test_journal.py`: one test for each rule in step 3, using the heading format from the real export.

## Verify

1. `uv run pytest`
2. Start `scripts/serve.sh`, run `uv run local-agent`, and ask for the past day and the past week in separate messages. Compare each answer with the journal, looking for missed items and for finished tasks listed as pending.
3. Ask something unrelated and confirm the agent doesn't read the journal.
4. Put a wrong token in `.env` and confirm the agent explains the problem rather than inventing a summary.

## Known limits

- **Older tasks drop out.** Something you planned 10 days ago and never mentioned again won't appear as pending, because only the last 7 days are read.
- **Done and pending are the model's judgement.** Checkboxes help it, but code doesn't sort them, because plain-bullet notes still need reading.
- Each read stays in the chat history, so several long weeks in one session can fill the 16,384-token context. The CLI would then ask "Is the model server running?", which is misleading. Restarting the chat clears it.
- Recent edits can take a few seconds to show up in the API.
