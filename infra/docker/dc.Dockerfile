# syntax=docker/dockerfile:1
# NO LONGER USED (#2568): the kit builds the Job image itself (`python3 -m cluster.image build`, kit#434);
# this file only served scripts/dc/run-eks.sh (T-1..T-3). Kept for the record; not maintained.
# dc.Dockerfile — the image of a Digital Coder (dc) run INSIDE the dev EKS cluster (spec dc-on-eks T-1,
# GitLab #1983; rule G13). One Job = one issue: scripts/dc/run-eks.sh launches it, the pod clones the repo
# and the kit, runs `python3 -m dc.run --from-issue N` and hands report.json back.
#
# FROM the pytest image of the same commit (infra/docker/test.Dockerfile, passed as TEST_IMAGE): the python
# dependencies of the suite are already there, nothing is repeated here. Added: Node (ui-v2 / bff checks),
# bubblewrap + socat (the two sandboxes — the kit's check sandbox and Claude Code's own), glab, ruff,
# Claude Code CLI, and the node_modules of ui-v2 / bff / scripts/contracts installed from the lock files of
# this commit under /opt/dc/deps (the entrypoint links them into the fresh clone).
# No secret is in the image: tokens arrive at run time from a k8s Secret, through an init container.
# Not here yet: the Rust toolchain of scripts/contracts/gen.sh (issues that change contracts/ still run on
# the operator's machine).
ARG BASE_REGISTRY=harbor.frt.vn/frt
ARG TEST_IMAGE
FROM ${BASE_REGISTRY}/node:22-bookworm-slim AS node

FROM ${TEST_IMAGE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends bubblewrap socat ripgrep glab curl unzip \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && node --version && npm --version

ARG RUFF_VERSION=0.15.13
# pinned: token handling and the sandbox behaviour below were measured on this version (run-eks.sh --probe
# after every bump)
ARG CLAUDE_CODE_VERSION=2.1.322
RUN pip install "ruff==${RUFF_VERSION}" \
    && npm install -g --no-audit --no-fund "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
    && claude --version

# node_modules of this commit's lock files; the entrypoint refuses a clone whose lock files differ.
# Agent/editor config that a package ships (seen: thread-stream/.claude/settings.local.json) is removed: both
# sandboxes mount such names read-only wherever they appear under the worktree, and through the linked
# node_modules that turns the link into a real directory nobody can delete (measured, dc-on-eks T-3).
COPY services/ui-v2/package.json services/ui-v2/package-lock.json /opt/dc/deps/services/ui-v2/
COPY services/bff/package.json services/bff/package-lock.json /opt/dc/deps/services/bff/
COPY scripts/contracts/package.json scripts/contracts/package-lock.json scripts/contracts/requirements.txt \
     /opt/dc/deps/scripts/contracts/
# scripts/contracts/.venv as scripts/contracts/install.sh makes it: step G of the hook (codegen drift) runs from it,
# and scripts/dc/check.sh links it for every diff once the clone has the contracts node_modules.
RUN for d in services/ui-v2 services/bff scripts/contracts; do \
      (cd "/opt/dc/deps/$d" && npm ci --no-audit --no-fund --loglevel=error) || exit 1; \
    done \
    && python3 -m venv /opt/dc/deps/scripts/contracts/.venv \
    && /opt/dc/deps/scripts/contracts/.venv/bin/python -m pip install --quiet --no-cache-dir \
         -r /opt/dc/deps/scripts/contracts/requirements.txt \
    && /opt/dc/deps/scripts/contracts/.venv/bin/datamodel-codegen --version \
    && find /opt/dc/deps -depth \( -iname .claude -o -iname .mcp.json -o -iname .kiro -o -iname .git -o -iname .idea -o -iname .vscode \) \
         -exec rm -rf {} + \
    && chmod -R a+rX /opt/dc \
    && chown -R root:root /work/src/agentos && chmod -R a+rX /work/src/agentos
# /opt/dc and the source tree (this entrypoint, the probe) are root-owned: the agent CLI runs as uid 10001
# outside the Bash sandbox and nothing has to write there.

# Claude Code's sandbox settings cover the commands the agent runs, not the CLI's own file tools: those are
# kept out of the credential directory and of the places only dc writes by managed permission rules. Measured
# (sandbox_probe.py): without them the Write tool creates files outside the worktree. The main clone
# (~/.dc-fleet) is denied as a whole — the agent works in a worktree under ~/.dc-run, and dc's own git reads the
# clone's .git/config outside every sandbox. The entrypoint also takes write permission off $HOME itself.
RUN mkdir -p /etc/claude-code && printf '%s\n' \
    '{"permissions": {"deny": [' \
    '"Read(//home/tester/.kiro/**)", "Read(~/.kiro/**)", "Edit(//home/tester/.kiro/**)", "Edit(~/.kiro/**)",' \
    '"Read(//proc/**)", "Edit(//opt/dc/**)", "Edit(//home/tester/kit/**)", "Edit(//work/out/**)",' \
    '"Edit(//work/src/**)", "Edit(//home/tester/.gitconfig)", "Edit(~/.gitconfig)", "Edit(//home/tester/.local/**)",' \
    '"Edit(//home/tester/.dc-fleet/**)", "Edit(**/.git)", "Edit(**/.git/**)", "Edit(**/.mcp.json)",' \
    '"Edit(**/.claude/**)", "Edit(**/.kiro/**)"' \
    ']}}' > /etc/claude-code/managed-settings.json \
    && python3 -c "import json; json.load(open('/etc/claude-code/managed-settings.json'))"

# first in PATH: gives the token to the real CLI only (see the script)
RUN install -D -m 0755 /work/src/agentos/scripts/dc/claude-token-wrapper.sh /opt/dc/bin/claude
ENV HOME=/home/tester PATH=/opt/dc/bin:/home/tester/.local/bin:$PATH
USER 10001:10001
# kiro-cli for the kit's kiro backend (kit docs/ci-eks.md §4): the line the kit measured, installed for the
# Job's user. Only the version is pinned: the installer script and the checksum it compares both come from
# the vendor's site over TLS, so this trusts that origin (a pinned archive digest or a mirror is the follow-up
# before agents run on it). No login in the image: the API key arrives at run time as a file under ~/.kiro
# (scripts/lib/dc-eks.sh).
ARG KIRO_CLI_VERSION=2.30.0
RUN curl -fsSL https://cli.kiro.dev/install | bash -s -- --version "${KIRO_CLI_VERSION}" --force --no-modify-path \
    && kiro-cli --version && mkdir -p /home/tester/.local/share/kiro-cli
# the binaries run outside every sandbox, so the uid of the agent CLI may not replace them: root owns
# ~/.local and ~/.local/bin; only kiro-cli's own data directory stays with the Job's user
USER root
RUN chown -R root:root /home/tester/.local && chmod -R a+rX,go-w /home/tester/.local \
    && [ -z "$(find /home/tester/.local/share/kiro-cli -type f -perm /111)" ] \
    && chown -R 10001:10001 /home/tester/.local/share/kiro-cli
USER 10001:10001
ENTRYPOINT ["/usr/bin/tini", "--", "bash", "/work/src/agentos/scripts/dc/incluster-entrypoint.sh"]
