#!/usr/bin/env bash
# scripts/ci/cowork-env.sh — SOURCED (never executed) by every script the Jenkins job cowork-release-ci
# runs: it puts the job's tools on PATH. Spec cowork-release-pipeline, B decision 2026-11-20.
#
# ONE directory owns every tool of the job, ${COWORK_TOOLS_DIR:-$HOME/cowork-tools}:
#   cargo/ rustup/   Rust (CARGO_HOME / RUSTUP_HOME)        node/bin   Node + npm
#   bin/             aws (symlink into aws-cli/) and minisign   (installed once: cowork-tools.sh --install)
# The agent is shared with the mobile team and Jenkins does not read ~/.zshrc, so the job does this itself;
# nothing else on the Mac (Homebrew, rbenv, fvm) is touched. Missing sub-directories are skipped here:
# cowork-tools.sh is what fails loud, naming the tool and the install command.
# bash 3.2 / macOS safe. No secret is read or printed here.

COWORK_TOOLS_DIR="${COWORK_TOOLS_DIR:-$HOME/cowork-tools}"
export COWORK_TOOLS_DIR
if [ -d "$COWORK_TOOLS_DIR" ]; then
  [ ! -d "$COWORK_TOOLS_DIR/bin" ] || PATH="$COWORK_TOOLS_DIR/bin:$PATH"
  [ ! -d "$COWORK_TOOLS_DIR/rustup" ] || export RUSTUP_HOME="$COWORK_TOOLS_DIR/rustup"
  if [ -d "$COWORK_TOOLS_DIR/cargo" ]; then
    export CARGO_HOME="$COWORK_TOOLS_DIR/cargo"
    PATH="$COWORK_TOOLS_DIR/cargo/bin:$PATH"
  fi
  [ ! -d "$COWORK_TOOLS_DIR/node/bin" ] || PATH="$COWORK_TOOLS_DIR/node/bin:$PATH"
  export PATH
fi
