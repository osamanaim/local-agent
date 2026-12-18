# Local AI Agent

## Intent [TBD]

## Setup

Assumes `git`, [uv](https://docs.astral.sh/uv/) and [llama.cpp](https://github.com/ggml-org/llama.cpp) are already installed. If not, see [Reference: build an agent from scratch](#reference-build-an-agent-from-scratch) for the install steps.

```bash
git clone <repo-url> local-agent
cd local-agent
uv sync
```

Optionally, copy `.env.example` to `.env` to change where the agent looks for the model server.

## Run

Start the model server in one terminal. The first run downloads the model (about 5 GB) if it isn't cached.

```bash
scripts/serve.sh
```

To use another model or context size:

```bash
MODEL=<huggingface-repo>:<quant> CTX=8192 scripts/serve.sh
```

Chat in a second terminal:

```bash
uv run local-agent
```

## Telegram

The agent can post to one Telegram channel as a bot. Set it up once:

1. Message `@BotFather` on Telegram, send `/newbot`, and put the token in `.env` as `TELEGRAM_BOT_TOKEN`.
2. Create a channel and add the bot as an administrator with permission to post messages.
3. Set `TELEGRAM_CHANNEL` to `@name` for a public channel. For a private one, post something in it, open `https://api.telegram.org/bot<token>/getUpdates`, and use `channel_post.chat.id` (it starts with `-100`).

Posts go out without asking. Set `TELEGRAM_REQUIRE_APPROVAL=true` to see each post in the CLI and answer `y` before it's sent.

## Test

The tests use a fake model, so no server is needed.

```bash
uv run pytest
```

## Layout

| Path | What goes there |
| --- | --- |
| `src/local_agent/agents/<name>/` | One folder per agent: graph, prompts, private tools |
| `src/local_agent/service.py` | The entry point every frontend calls |
| `src/local_agent/interfaces/` | Frontends (CLI now; TUI and HTTP API later) |
| `src/local_agent/llm.py` | Model backend setup |
| `src/local_agent/telegram.py` | Telegram Bot API calls |

To give an agent a tool, add a function to its `tools.py` and list it in `TOOLS`.

## Misc

Starting llama server 
llama-server -hf Qwen/Qwen3-8B-GGUF:Q4_K_M -c 16384 --port 8080 --jinja --reasoning off

## Reference: build an agent from scratch

How to set up an AI agent like this one on a brand new PC. These steps are for macOS. On other systems, replace the Homebrew commands with your package manager's equivalent.

Install Homebrew (skip if `brew` already works) and git

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew install git
```

Install uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Install llama.cpp, which provides `llama-server` for running the model locally

```bash
brew install llama.cpp
```

Create the project

```bash
uv init --package --python 3.13 local-agent
cd local-agent
```

Add the runtime packages

```bash
uv add langgraph python-dotenv langchain-openai
```

| Package | Why |
| --- | --- |
| `langgraph` | Builds the agent as a graph of steps |
| `langchain-openai` | Client for the OpenAI-compatible API that `llama-server` exposes |
| `python-dotenv` | Loads settings from `.env` |

Add the dev packages

```bash
uv add --dev pytest
```

From here, add your agent code under `src/local_agent/` (see [Layout](#layout)), then follow [Run](#run).
