#!/usr/bin/env bash
# Start the local model server. Override with MODEL=<repo>:<quant> or CTX=<tokens>.
set -euo pipefail

exec llama-server \
  -hf "${MODEL:-Qwen/Qwen3-8B-GGUF:Q4_K_M}" \
  -c "${CTX:-16384}" \
  --port 8080 \
  --jinja \
  --reasoning off
