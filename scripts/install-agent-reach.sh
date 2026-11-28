#!/usr/bin/env bash
# Manual, one-time: gives Claude Code read-only internet reach (Reddit, YouTube transcripts, web pages, GitHub, RSS)
# through Agent Reach (MIT, https://github.com/Panniantong/Agent-Reach). Run it yourself or ask Claude to run it.
# Installs ONLY from the project's GitHub release: the PyPI package named "agent-reach" is a different project.
set -eu
export PATH="$HOME/.local/bin:$PATH"
if command -v agent-reach >/dev/null 2>&1; then
  agent-reach version
  exit 0
fi
command -v uv >/dev/null 2>&1 || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv tool install "https://github.com/Panniantong/Agent-Reach/releases/latest/download/agent-reach.zip"
agent-reach setup
