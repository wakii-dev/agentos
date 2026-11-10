# ADR-0101 — dc may commit and push on `feat/<n>-dc-*` branches; a human merges

**Status:** Accepted
**Date:** 2026-11-10
**Decider:** KhoiPD@fpt.com (B — spec `dc-pilot` approved 2026-11-10)
**Affected pillars / streams:** Pillar 05 (DevOps / tooling) — `.dc.toml`, `scripts/dc/`
**Related plan(s):** `docs/specs/dc-pilot.html` (R-2, R-3, R-7) · GitLab #1954

---

## Context

Rules P8.1 say: commit only after the user has tested and confirmed; push only when asked; never
bypass the repo hooks. The Digital Coder kit (dc v4) works the other way round: for one GitLab
issue it plans, writes code in a sandbox, runs the project's check command, has an independent
reviewer read the diff, then commits, pushes a branch and opens a merge request without a human
in between. It also runs every git command with `core.hooksPath=/dev/null`, because a hook inside
the worktree is code the agent can edit and git would run it outside the sandbox.

Without an explicit exception the pilot in spec `dc-pilot` cannot run. Merging into `ci` deploys
to the dev EKS cluster (P8.1, job `deploy-eks`), so the merge itself must stay with a human.

## Decision

- dc MAY commit and push without per-commit confirmation, **only** on branches it creates itself,
  named `feat/<issue>-dc-<run>`, and MAY open a merge request from such a branch into `ci`.
- dc MUST NOT merge, and MUST NOT push to `ci`, `main` or any branch it did not create.
  The merge is by **squash**, with a conventional-commit title that names the issue.
- **Who merges (amended 2026-11-10, B, after the pilot — see "Amendment" below):** the session that
  operates dc MAY merge a merge request through the forge when ALL of these hold; otherwise a human does:
  1. the kit's independent reviewer reports no P0/P1, and no P2 that is a regression caused by the
     merge request itself (a behaviour that was correct or loud before and is wrong or silent after);
  2. a merge request that changes Python has no test that is red on its branch and not on its
     merge-base, measured on the cluster (`scripts/test-eks.sh`, lists compared, not counts);
  3. no conflict, secret scan clean, the check command green;
  4. squash, conventional-commit title with the issue number.
  The session reports every merge it made, with that evidence, after the fact.
- Because dc skips the repo hooks, the project check command (`scripts/dc/check.sh`) MUST run the
  unmodified `.githooks/pre-commit` over the branch diff (`merge-base(origin/ci)..HEAD`) and MUST
  fail when the diff touches the gate area (`.githooks/`, `scripts/ci/`, `scripts/dc/`,
  `scripts/gitlab/`, `infra/`, `.kiro/`, `CLAUDE.md`, the scan/guardrail scripts and their baselines).
- What the check command is and is not: it runs code from the worktree it judges (the hook's helpers,
  eslint, vitest, the tests themselves), so it cannot be a complete defence against a diff written to
  defeat it. It MUST close every path that a merge request would NOT show (untracked `node_modules`,
  `.venv`, bytecode, files the scratch index would skip) and MUST refuse a diff that edits the gate or
  the tool configuration. Everything else a diff can do is visible in the merge request; the independent
  reviewer of the kit and the person who merges are the control for that, which is why dc never merges.
- The issue MUST be claimed with `scripts/gitlab/claim.sh` before a dc run starts.
- Commits are authored with the operator's own git identity and carry no AI attribution line.
- Every other rule of P8.1 is unchanged for people and for other agents.
- The exception lasts for the pilot of spec `dc-pilot`. Extending it (more issues, several lanes,
  another backend) needs B's decision recorded in the pilot report.

## Amendment — 2026-11-10

The first version said "a human merges". In the pilot (spec `dc-pilot`, report
`docs/_handoff/dc-pilot-report.html`) B merged five merge requests by hand, four of them only after
the operating session had finished the cluster tests and said so; all five were merged as plain merge
commits, so the `dc: …` commits reached `ci` — the squash the ADR asked for did not happen. B decided
(2026-11-10): the operating session merges when the conditions above hold. !395 is the example of a
merge request that would NOT have qualified: its reviewer found a P2 that turned a loud refusal into
a silent skip.

## Consequences

### Positive
- The pilot can measure the kit on real issues without a person confirming every commit.
- The repo's own gate still decides: one set of rules, run on the branch diff.

### Negative
- Commits on a dc branch are named `dc: <task>` and are not conventional; only the squash commit
  on `ci` is. History of the dc branch is not kept on `ci`.
- The `commit-msg` hook does not run on dc commits. The branch name carries the issue number, and
  the claim is made by the operator before the run.

### Neutral
- pytest cannot run in the dc sandbox (PG-only harness on EKS); it runs after the MR is opened
  (spec `dc-pilot` R-6).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | `publish = false`: dc stops at a local branch, a person reviews and pushes | Measures less of the kit (no MR description, no publish gate) and puts a manual step on every run |
| A2 | Let dc run the repo hooks directly | The kit disables hooks on purpose: a hook in the worktree is agent-editable code run outside the sandbox |
| A3 | Let dc merge when its gates are green | A merge into `ci` deploys to dev EKS; MRs have no pipeline here (CI is opt-in). Since the amendment the operating session — not the kit — merges, and only after the cluster tests the kit cannot run |

## Implementation Tasks

### Infra / tooling
- `.dc.toml` — `publish = true`, `watch_ci = false`, `target = "ci"`
- `scripts/dc/check.sh` — run `.githooks/pre-commit` on the branch diff; gate-area check
- `.kiro/steering/rules.md` P8.1 — one line pointing to this ADR

### Tests
- test for `scripts/dc/check.sh` (spec `dc-pilot` R-2, R-3, R-4)
