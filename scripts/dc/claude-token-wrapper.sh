#!/usr/bin/env bash
# `claude` of the dc image (infra/docker/dc.Dockerfile puts it first in PATH; spec dc-on-eks T-2).
# The kit starts the agent CLI with every credential-looking variable removed from the environment, and a
# token in the CLI's environment is inherited by the commands the agent runs (measured: sandbox_probe.py;
# CLAUDE_CODE_SUBPROCESS_ENV_SCRUB removes it but then the agent's Bash can write outside the worktree).
# So the token is never an environment variable: the entrypoint writes it as the CLI's own credential
# file under ~/.kiro, which neither sandbox can read, and this wrapper only points the CLI at it.
set -u
CONFIG="$HOME/.kiro/claude"
[ -r "$CONFIG/.credentials.json" ] || { echo "claude wrapper: credential file not readable here" >&2; exit 2; }
CLAUDE_CONFIG_DIR="$CONFIG" exec /usr/local/bin/claude "$@"
