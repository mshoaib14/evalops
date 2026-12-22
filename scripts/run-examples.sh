#!/usr/bin/env bash
# Runs both examples from the repository root and rewrites their results.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD"
export EVALOPS_ALLOWED_PYTHON_TARGETS='["examples.rag_regression.app:*","examples.mcp_agent.agents:*"]'

(cd examples/rag_regression
  uv run evalops run suite_v1.yaml -o results/v1.json --report results/v1.md
  uv run evalops run suite_v2.yaml -o results/v2.json --report results/v2.md)

(cd examples/mcp_agent
  uv run evalops run suite_careful.yaml -o results/careful.json --report results/careful.md
  # The shortcut agent is expected to fail its gate (exit 1).
  uv run evalops run suite_shortcut.yaml -o results/shortcut.json --report results/shortcut.md || test $? -eq 1)
