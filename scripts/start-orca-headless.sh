#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ORCA_DIR="${ORCA_DIR:-$ROOT_DIR/.orca/orca-server-1.4.324-linux-x64}"
ORCA_BIN="$ORCA_DIR/bin/orca-ide"
DATA_DIR="${ORCA_USER_DATA_PATH:-$ROOT_DIR/.orca/data}"
BIND="${ORCA_BIND:-127.0.0.1}"
PORT="${ORCA_PORT:-6768}"

if [[ ! -x "$ORCA_BIN" ]]; then
  echo "Orca headless binary not found at $ORCA_BIN" >&2
  exit 1
fi

mkdir -p "$DATA_DIR"
chmod 700 "$DATA_DIR"

export ORCA_SERVE_RUNTIME=orcad
export ORCA_USER_DATA_PATH="$DATA_DIR"

exec "$ORCA_BIN" serve --bind "$BIND" --port "$PORT" "$@"
