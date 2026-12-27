# Plan 2: post to a Telegram channel

## Context

The chat agent should be able to post messages to a Telegram channel as a bot. Posts are visible to subscribers immediately, and a small local model may call the tool when it shouldn't.

Decided:

- The agent posts without asking by default. Setting `TELEGRAM_REQUIRE_APPROVAL=true` in `.env` makes it ask for approval in the CLI before each post.

Assumed:

- One channel, set in `.env`. The model can't choose where a message goes.

## Approach

The tool calls LangGraph's `interrupt()`, which pauses the graph. `stream_reply` passes the request to the frontend, then resumes with the answer.

**The graph has to change first.** Today, all tool calls from one model reply run in a single step, and resuming reruns that whole step. In a prototype on the installed LangGraph 1.3.3, the model asked for posts A and B, only A was approved, and **A was sent twice**. Giving each tool call its own step fixes it.

The graph and service code below was tried in a scratch copy of this repo. The 4 existing tests pass, as do 6 new approval cases.

## Changes

### 1. `src/local_agent/agents/chat/graph.py`

Replace `tools_condition` with one step per tool call:

```python
def route_tool_calls(state: MessagesState):
    # One step per call. Calls sharing a step all rerun when one is resumed
    # after an approval, which can send an approved post twice.
    calls = state["messages"][-1].tool_calls
    return [Send("tools", [call]) for call in calls] or END

builder.add_conditional_edges("respond", route_tool_calls, ["tools", END])
```

### 2. `src/local_agent/service.py`

Add an `approve` argument. It defaults to "no", so a frontend that doesn't handle approvals can't post by accident.

```python
def deny(request: dict) -> bool:
    return False


def stream_reply(graph, text, thread_id, approve: Callable[[dict], bool] = deny):
    ...
        step = {"messages": [HumanMessage(text)]}
        while step:
            for chunk, _metadata in graph.stream(step, config, stream_mode="messages"):
                if isinstance(chunk, AIMessage) and chunk.text:
                    yield chunk.text
            # Tools waiting for approval pause the graph; answer them and carry on.
            waiting = graph.get_state(config).interrupts
            step = Command(resume={w.id: approve(w.value) for w in waiting}) if waiting else None
```

The existing `try`/`except` rollback stays around this loop.

### 3. `src/local_agent/interfaces/cli.py`

Add `approve_post(request)` and pass it to `stream_reply`. It prints the channel and the full message, then asks `Post this? [y/N]`. Only `y` posts. Ctrl-C and Ctrl-D quit without posting.

### 4. `src/local_agent/config.py` and `.env.example`

```
TELEGRAM_BOT_TOKEN=
# @name for a public channel, or the -100... id for a private one
TELEGRAM_CHANNEL=
# Set to true to approve each post in the CLI before it's sent. Off by default.
TELEGRAM_REQUIRE_APPROVAL=
```

Approval is off when the setting is unset, blank or `false`. Any other value turns it on, so a typo asks before posting rather than posting without asking.

### 5. `src/local_agent/telegram.py` (new)

The only module that knows the Bot API. Run `uv add httpx` if plan 1 hasn't already.

- `check(text)` raises if a setting is missing or the text isn't 1 to 32,768 characters.
- `post(text, transport=None) -> str` calls [`sendRichMessage`](https://core.telegram.org/bots/api#sendrichmessage) with `{"chat_id": ..., "rich_message": {"markdown": text}}`. It returns a link to the post for a public channel, or the message ID for a private one.

`sendRichMessage` accepts ordinary Markdown, which is what the model writes. The older `sendMessage` is limited to 4,096 characters and needs its own escaping rules.

Two rules for errors:

- **Never let an `httpx` error escape.** The bot token is part of the URL, and `httpx` puts the URL in its error text. In a test, the token ended up in the chat history. Raise `TelegramError` with Telegram's `description` instead, using `raise ... from None`. Also set the `httpx` logger to `WARNING`, because it logs full URLs at `INFO`.
- **Never retry automatically.** If the request times out after sending, the message may already be posted. Say that, and ask the user to check the channel.

### 6. `src/local_agent/agents/chat/tools.py`

Add the tool to `TOOLS`:

```python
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
```

### 7. `README.md`

Add the bot setup below, the three settings, and `telegram.py` in the Layout table.

## Bot setup (you do this once)

1. Message `@BotFather` on Telegram, send `/newbot`, and put the token in `.env`.
2. Create a private test channel. Add the bot as an administrator with permission to post messages.
3. For a private channel's ID, post something in it, then open `https://api.telegram.org/bot<token>/getUpdates` and copy `channel_post.chat.id`.

## Tests

`tests/test_approval.py`:

- With two posts requested, approving neither, A, B or both sends exactly those, once each.
- Nothing is sent when no `approve` is given, or when the user quits at the prompt.
- A model failure after a post rolls back the turn, and the next message works.
- With approval off (the default), the tool posts without asking.

`tests/test_telegram.py`, offline using `httpx.MockTransport`:

- The channel and Markdown are sent correctly.
- The token never appears in an error, for a 400, a 429, a timeout and a connection failure.
- A timeout says the message may have been posted.
- Empty text, overlong text and missing settings are rejected before the approval prompt.
- Only blank or `false` turns approval off.

## Verify

Use the test channel until all of these pass:

1. `uv run pytest`
2. Set `TELEGRAM_REQUIRE_APPROVAL=true`. Ask the agent to post a message with a heading, bold text and a list. Approve it, and check how it looks on your phone and desktop.
3. Ask again and answer `n`. Confirm nothing appears and the agent says so.
4. Chat normally and confirm the agent doesn't try to post.
5. Set `TELEGRAM_CHANNEL` to a wrong name. Confirm the error is clear and doesn't show the token.

Then switch `.env` to the real channel.

## Known limits

- If the model server fails right after a post, the turn is rolled back and the agent forgets it posted. Check the channel before asking again.
- Approval is off by default, so the agent posts whatever the model writes as soon as it calls the tool. Nothing limits how many posts one turn can make, other than the 25-step cap. Add a limit before running unattended.
- Plan 1 gives the agent your personal journal, so a post could include private details. Turn approval on while both tools are enabled, and read each post before you type `y`.
