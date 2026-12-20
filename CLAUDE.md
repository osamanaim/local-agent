# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A chat agent built with LangGraph that runs against a local model. `llama-server` (llama.cpp) serves Qwen3-8B through an OpenAI-compatible API, and the agent talks to it with `langchain-openai`. Python 3.13, managed with uv. There is no linter or formatter configured.

## Commands

```bash
uv sync                                   # install deps
scripts/serve.sh                          # start llama-server on :8080 (MODEL=<repo>:<quant> CTX=<n> to override)
uv run local-agent                        # CLI chat (needs the server running)
uv run pytest                             # all tests; they use a fake model, so no server is needed
uv run pytest tests/test_chat.py::test_runs_tool_and_streams_only_the_answer   # one test
```

`serve.sh` passes `--jinja`, which llama-server needs for tool calling, and `--reasoning off`.

## Architecture

The layers depend in one direction: **interfaces → `service.stream_reply` → agent graph → boundary modules**.

- **`interfaces/`** holds the frontends. Only the CLI exists so far; a TUI and an HTTP API are planned. A frontend builds the graph with a checkpointer, picks a `thread_id`, and calls `stream_reply`. Agents never import from `interfaces/`.
- **`service.stream_reply(graph, text, thread_id, approve=deny)`** is the single entry point for every frontend. It streams only the model's text (tool messages are filtered out) and caps each turn at `MAX_STEPS`. If anything raises mid-turn, it rolls the thread's history back to where the turn started, so a half-finished turn isn't resent with the next message.
- **`agents/<name>/`** has one subpackage per agent, each exporting `build_graph(model, checkpointer=None)`, with `graph.py`, `prompts.py` and `tools.py`. To add a tool, write it in `tools.py` and add it to `TOOLS`. The system prompt is prepended on every model call and is never stored in the checkpointed history. `ToolNode(handle_tool_errors=True)` means a tool reports a problem by raising, and the model sees the error instead of the turn ending.
- **Boundary modules** are each the only place that knows one external system: `llm.py` for the model backend (frontends catch `llm.ModelError`, not `openai` errors), `telegram.py` for the Telegram Bot API, and `superhuman.py` for the Superhuman Docs API. New integrations follow the same pattern. Modules that make HTTP calls take an optional `transport` argument so tests can pass in `httpx.MockTransport`.
- **`config.py`** loads `.env` when imported. Read settings as `config.X` at call time, not `from local_agent.config import X`, because tests monkeypatch attributes on the `config` module.

### Tool approval (human-in-the-loop)

A tool that needs approval calls LangGraph's `interrupt(payload)`. `stream_reply` then calls `approve(payload)` for each pending interrupt and resumes the graph with the answers. `approve` defaults to `deny`, so a frontend that doesn't handle approvals can never trigger the side effect. Two rules follow from how LangGraph resumes:

1. **On resume, the tool runs again from the top.** Code before `interrupt()` must have no side effects. Validate there (e.g. `telegram.check`), then do the side effect after the interrupt.
2. **Each tool call runs in its own step.** `route_tool_calls` sends each call separately with `Send`. If calls share a step, resuming one reruns all of them, and an approved post can go out twice. Keep this routing; don't switch back to `tools_condition`.

### Telegram specifics

The bot token is part of the request URL. To keep it out of errors and logs, `telegram.py` sets the `httpx` logger to WARNING and re-raises every httpx error as `TelegramError(...) from None`. `post` never retries, because a request that timed out may already have been posted. `tests/test_telegram.py` checks that the token never leaks into an error.

### Journal tool

`read_journal` chains `superhuman.read_page()` (export the page as Markdown) into `agents/chat/journal.recent()`, which has no network access. Code picks the dates and the model only summarizes, so the model never sees more of the journal than the asked-for day or week. A day starts at a `##` heading that *begins* with a date and ends at the next `#` or `##` heading. Headings without a year get the year nearest today, and empty or future days are skipped. The checkbox rules in `prompts.py` were added after the plan's model trials, so recheck answers with the real model after changing them. The user-facing format rules live in a Claude Docs "Daily journal format guide": keep it in step with `journal.py`.

## Tests

`tests/test_chat.py` defines `FakeModel` and `fake_graph(*replies)`. Replies are `AIMessage`s returned in order, and an `Exception` in the list is raised at that point to simulate a model failure. Other test files import these helpers with `from test_chat import ...`. To fake Telegram or the journal, monkeypatch `telegram.post` or `superhuman.read_page`, or pass a `transport`. `superhuman` tests set `POLL_SECONDS` to 0.

## Plans

Design plans are in `docs/plans/`, numbered (`<n>-<slug>.md`). Plans 1 (journal summaries) and 2 (Telegram) are implemented.
