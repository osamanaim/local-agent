# Local AI Agent

## Intent [TBD]

## Setup

Install UV

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh 
```

Install llama.cpp

```bash
brew install llama.cpp
```

Install dependencies

```bash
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

To give an agent a tool, add a function to its `tools.py` and list it in `TOOLS`.

## How the project was created

```bash
uv init --package --python 3.13
uv add langgraph python-dotenv langchain-openai
uv add --dev pytest
```

## Misc

Starting llama server 
llama-server -hf Qwen/Qwen3-8B-GGUF:Q4_K_M -c 16384 --port 8080 --jinja --reasoning off