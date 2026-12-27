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

## Find models already on your Mac

Models are several GB each, so check what's already downloaded before fetching another.

List the models llama.cpp has downloaded, which includes any that `scripts/serve.sh` fetched:

```bash
llama-server --cache-list
```

Each name in the list can be passed to the script, and it starts without downloading anything:

```bash
MODEL=<name from the list> scripts/serve.sh
```

These live in `~/.cache/huggingface/hub`. Older llama.cpp versions used `~/Library/Caches/llama.cpp`.

To find model files anywhere in your home folder, largest last:

```bash
find ~ -name '*.gguf' -not -path '*/.Trash/*' -exec du -shL {} + 2>/dev/null | sort -h
```

Files of a few MB are tokenizer test files, not models. The `-L` makes `du` report the real size, because the Hugging Face cache stores models as links.

`scripts/serve.sh` only takes Hugging Face names, so start a file found this way with `llama-server` directly:

```bash
llama-server -m <path-to-file.gguf> -c 16384 --port 8080 --jinja --reasoning off
```

A model needs about its file size in free memory, plus some room for the context.

Other apps keep their own lists:

| App | List models | Folder |
| --- | --- | --- |
| Ollama | `ollama list` | `~/.ollama/models`. The files have no `.gguf` extension, so the `find` above misses them. |
| LM Studio | `lms ls` | `~/.lmstudio/models`, or `~/.cache/lm-studio/models` in older versions. MLX models there won't run in llama.cpp. |


## Delete later
Download model with better wifi
```
python -m mlx_vlm.generate \
  --model mlx-community/Qwen3.8-27B-4bit \
  --prompt "Hello" \
  --max-tokens 64

```

## Telegram

The agent can post to one Telegram channel as a bot. Set it up once:

1. Message `@BotFather` on Telegram, send `/newbot`, and put the token in `.env` as `TELEGRAM_BOT_TOKEN`.
2. Create a channel and add the bot as an administrator with permission to post messages.
3. Set `TELEGRAM_CHANNEL` to `@name` for a public channel. For a private one, post something in it, open `https://api.telegram.org/bot<token>/getUpdates`, and use `channel_post.chat.id` (it starts with `-100`).

Posts go out without asking. Set `TELEGRAM_REQUIRE_APPROVAL=true` to see each post in the CLI and answer `y` before it's sent.

## Journal

The agent can summarize the past day or week of a journal kept on one Superhuman Docs page. Set it up once:

1. Create an API token in your Superhuman Docs account settings, read-only and limited to the journal doc if offered, and put it in `.env` as `SUPERHUMAN_API_TOKEN`.
2. Copy the journal page's link from the browser into `.env` as `SUPERHUMAN_PAGE_URL`.

Each day starts at a `##` heading that begins with a date, like `## Wed - Dec 02, 2026`, and runs until the next `#` or `##` heading. Write tasks as checkboxes and tick them when done. Ask for the day and the week in separate messages: the model is less accurate when asked for both at once.

To see what the agent would get, without starting the model:

```bash
uv run python -c "from datetime import date; from local_agent import superhuman; from local_agent.agents.chat import journal; print(journal.recent(superhuman.read_page(), 'week', date.today()))"
```

## Resumes

A second agent makes a one-page PDF resume, in [Jake's format](https://github.com/jakegut/resume), for each of the newest jobs in the jobs database. Set it up once:

1. Install the LaTeX compiler: `brew install tectonic`. Its first run downloads some packages.
2. Set `JOBS_DB_PATH` in `.env` to the full path of `jobs.db`.
3. Copy `resume.example.yaml` to `resume.yaml` and fill it in. Git ignores your copy. A page holds about 25 bullets, so write more than that.

With the model server running:

```bash
uv run local-agent-resumes                 # the newest 5 jobs
uv run local-agent-resumes --limit 1
uv run local-agent-resumes --id <job ID>   # the same job again after a change; can be repeated
```

"Newest" counts only Mid or Senior Level, Individual Contributor jobs. To change that, edit the filters in `jobs.py`.

Each job gets a folder in `resumes/` with `resume.pdf`, `resume.tex` and `review.md`. The model ranks your bullets and rewords the top 8. Code throws out a rewording that adds or drops a number, adds a tool or a leadership claim, or borrows the posting's words, and uses your own wording instead. **Read `review.md` before you send a resume:** it shows each rewording next to what you wrote, and the checks can't catch every exaggeration.

The PDF's full path is saved in the job's `resume_points` column, replacing what was there. That's the only thing the agent writes to the database. `evaluate.py` in the resume-generator project uses the same column for its matched bullets, so scoring a job after making its resume replaces the path. To put it back, run the job again with `--id`.

If a rejected word is true of that bullet, add it to the bullet's `tech` list in `resume.yaml` and run the job again with `--id`.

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
| `src/local_agent/superhuman.py` | Superhuman Docs API calls |
| `src/local_agent/jobs.py` | Reads the jobs database for the resume agent, and saves each resume's path in it |
| `src/local_agent/latex.py` | Runs tectonic to make PDFs |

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
