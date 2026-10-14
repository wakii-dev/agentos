# Rolling Out Defect-Class Guards Across All Projects — Team Guide

> **Goal.** Turn the per-repo, opt-in lint guards into **enforcement that applies to every
> project and every contributor automatically**, with **one shared source of truth** the
> team maintains centrally.
>
> **Audience.** DevOps / eng-leads doing the org-level rollout.
> **Companion docs:** `docs/architecture/recurring-defect-classes.html` (the registry of
> rules), `scripts/lint-guardrails.sh` (the current local guard).

---

## 0. TL;DR

| | Mechanism | Enforces? | Shared? |
|---|---|---|---|
| ❌ Today | local `.githooks/pre-commit` | No — opt-in (`core.hooksPath`), bypassable (`--no-verify`) | No — copy per repo, drifts |
| ✅ Target | **CI job** + **shared CI template** + **pre-commit framework** | **Yes** — CI is server-side, can't bypass | **Yes** — one central repo, projects `include:` it |

**The one rule to remember:** *local hooks are fast feedback, **CI is the gate**.* Anything
that must not merge has to be checked in CI, because CI runs on the server and `--no-verify`
cannot skip it.

---

## 1. The 3-layer model

```
┌─ Layer 3 · Local pre-commit (pre-commit.com framework) ── fast feedback, dev opt-in ──┐
│   .pre-commit-config.yaml  →  references the central hooks repo  →  pre-commit install │
├─ Layer 2 · Central shared definition (ONE repo) ──────────── one source of truth ─────┤
│   frt-public-projects/ci-templates : lint-guardrails.sh + defect-guards.yml + registry │
├─ Layer 1 · CI gate (GitLab pipeline, REQUIRED) ─────────────── the enforcement ────────┤
│   every project `include:`s defect-guards.yml → runs on every MR → pipeline must pass   │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Layer 1 (CI)** is the real enforcement — unbypassable, automatic, no dev setup.
  *(Target state. In `frt-aix-bo` today no pipeline is auto-created for an MR or push —
  CI only runs on an explicit `RUN_CI=true` opt-in, and merge is not blocked on a
  pipeline; see `docs/devops-deployment/cicd-pipeline.md` §1.1. Layer 1 becomes a real
  gate only once auto pipelines + the merge setting are enabled.)*
- **Layer 2 (central repo)** is how you avoid copy-paste drift — update once, all projects get it.
- **Layer 3 (pre-commit)** is convenience — catch it before the push, but never the only gate.

---

## 2. Step-by-step (GitLab — git2.fptshop.com.vn)

### Step A — Create the central standards repo
Create `frt-public-projects/ci-templates` (or reuse an existing shared-CI repo):

```
ci-templates/
├── defect-guards.yml              # the reusable GitLab CI job (Layer 1)
├── lint/
│   └── lint-guardrails.sh         # the GENERIC guard script (language-agnostic patterns)
├── registry/
│   └── recurring-defect-classes.md  # the shared rule registry (the protocol)
├── pre-commit/
│   └── .pre-commit-hooks.yaml      # hook definitions for the pre-commit framework (Layer 3)
└── base/
    └── CLAUDE.base.md             # shared AI-agent + review rules projects extend
```

Tag it (`v1`, `v2`, …) so projects pin a version and you can roll updates deliberately.

### Step B — Write the reusable CI template `defect-guards.yml`
Self-contained job that fetches the central guard script and runs it on the MR diff:

```yaml
# ci-templates/defect-guards.yml  — included by every project
.defect-guards-base:
  stage: lint
  image: python:3.12-slim
  variables:
    STD_REF: "v1"                         # pin the standards version
    # Projects override PROJECT_READER_ALLOWLIST / PROJECT_CONNECT_ALLOWLIST etc.
  before_script:
    - apt-get update -qq && apt-get install -y -qq git curl >/dev/null
    - git clone --depth 1 --branch "$STD_REF"
        "https://gitlab-ci-token:${CI_JOB_TOKEN}@git2.fptshop.com.vn/frt-public-projects/ci-templates.git"
        /tmp/std
  script:
    # Diff-scoped on MRs (only NEW violations), whole-repo on the protected branch.
    - |
      if [ -n "$CI_MERGE_REQUEST_DIFF_BASE_SHA" ]; then
        bash /tmp/std/lint/lint-guardrails.sh --diff "$CI_MERGE_REQUEST_DIFF_BASE_SHA"
      else
        bash /tmp/std/lint/lint-guardrails.sh        # whole-repo
      fi

defect-guards:
  extends: .defect-guards-base
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
    - if: '$CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH'
  allow_failure: true          # ← PHASE 1: warn-only. Flip to false to enforce (PHASE 2+).
```

> The guard script must accept `--diff <base-sha>` (compute changed files via
> `git diff --name-only <base>...HEAD`) so MRs only fail on **newly-introduced** violations
> — never on pre-existing debt. Add that mode to `lint-guardrails.sh` when you centralize it.

### Step C — Each project includes it (one-liner)
In each repo's `.gitlab-ci.yml`:

```yaml
include:
  - project: 'frt-public-projects/ci-templates'
    file: '/defect-guards.yml'
    ref: 'v1'

# Optional project-specific config (the canonical modules THIS project routes through):
variables:
  PROJECT_READER_MODULE: "services/runtime/csv_io.py"
  PROJECT_DB_BOOT_HELPER: "store_with_retry"
```

That's the whole integration. No per-repo copy of the script.

### Step D — Make the pipeline REQUIRED (this is what turns it into enforcement)
GitLab → project **Settings → Merge requests → "Pipelines must succeed"** ✅ (and
"All threads resolved"). Now an MR can't merge while `defect-guards` is red. Set it on the
group level (**Group → Settings → Merge requests**) to apply to every project at once.

### Step E — Local layer (optional fast feedback): the `pre-commit` framework
Replace the bespoke `.githooks/pre-commit` with the standard tool so it's versioned + shared.
Each repo gets a `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://git2.fptshop.com.vn/frt-public-projects/ci-templates
    rev: v1
    hooks:
      - id: defect-guards            # defined in ci-templates/pre-commit/.pre-commit-hooks.yaml
```

Devs run `pre-commit install` once. CI also runs `pre-commit run --all-files` as a belt-and-
suspenders. Same rules, same versions, no copy drift.

### Step F — Bootstrap for new projects
Add a one-command setup so a new repo is born compliant:

```bash
# scripts/bootstrap.sh  (in a project template / cookiecutter)
curl -fsSL .../ci-templates/raw/v1/bootstrap.sh | bash   # writes .gitlab-ci.yml include,
                                                          # .pre-commit-config.yaml, CLAUDE.md
pre-commit install
```

Or keep a GitLab **project template** so "New project → from template" already has it.

---

## 3. What goes central vs. what stays per-project

| Central (`ci-templates`, shared) | Per-project (local config) |
|---|---|
| The **patterns**: no-mock-seam, one-reader-per-format, no-unbounded-resource, boot-via-retry, verify-before-assert | The **canonical module names** this project routes through (`csv_io.py`, `store_boot.py`, the pool gateway) |
| The **registry protocol** (grep-the-class → real-path test → extend a guard) | The project's **contract tests** (picker==run, BE↔FE) — they live with the code they pin |
| The **base CLAUDE.md / review checklist** | Project-specific allowlists + `# guardrail-ignore` reasons |

Rule of thumb: **a pattern that's true for any Python/TS project → central. A concrete
module/path name → local.**

---

## 4. Rollout strategy — don't break everyone on day 1

Use a 3-phase ratchet (set per the `allow_failure` flag + the `--diff` mode):

1. **Phase 1 — Observe (`allow_failure: true`, whole-repo).** The job runs and PRINTS every
   existing violation but never blocks. Use the output to inventory the debt across projects.
2. **Phase 2 — Block new (`allow_failure: false`, `--diff`).** Only **newly-introduced**
   violations fail an MR. Existing debt is untouched. *This is the steady state for most rules.*
3. **Phase 3 — Block all (whole-repo, after a sweep).** Once a class's existing instances are
   migrated, flip that specific check to whole-repo BLOCK so it can never reappear anywhere.

Communicate each flip in advance; pin the `ref:` so a project upgrades on its own schedule.

---

## 5. Keeping the rules alive (the human protocol)

The guards catch the **known** classes. New classes are caught by discipline, then locked:

**When you fix any defect, BEFORE you call it done:**
1. Trace it to the **architectural root** (not the symptom site).
2. **`grep` the whole repo** for the same class — fix every instance, not just the one that bit you.
3. Prove it with a test that pushes **real data through the real path** — *never co-author both
   sides of the seam* (e.g. a "picker==run" test must call the **real** run reader, not the
   one the picker uses).
4. **Add or extend a guard** in `ci-templates` + a row in the registry. A class may happen
   once; after that it must be enforced.

Put items 1–4 in the **MR/review checklist** (§5 review) so every reviewer asks them.

---

## 6. Rollout checklist (copy into an epic)

- [ ] Create `frt-public-projects/ci-templates`, tag `v1`.
- [ ] Move the GENERIC part of `lint-guardrails.sh` there; add a `--diff <base>` mode.
- [ ] Write `defect-guards.yml` (Phase 1: `allow_failure: true`).
- [ ] Move the generic part of `recurring-defect-classes.html` to `ci-templates/registry/`.
- [ ] This repo: add the `include:` one-liner → confirm the job runs green/observed in CI.
- [ ] Pilot on 2–3 more repos (Phase 1 observe) → inventory the debt.
- [ ] Group → Settings → Merge requests → **Pipelines must succeed** ✅.
- [ ] Flip `allow_failure: false` + `--diff` (Phase 2 — block new).
- [ ] Sweep a class's existing debt → flip that check to whole-repo BLOCK (Phase 3).
- [ ] Add `.pre-commit-config.yaml` + the shared hooks repo (Layer 3).
- [ ] Share `base/CLAUDE.base.md` + the review checklist; add a bootstrap for new projects.

---

## 7. Why this works where the local hook didn't

- **Unbypassable** — CI runs server-side; `--no-verify` only skips the *local* hook.
- **Zero per-dev setup** — no `core.hooksPath`, no "did you install the hook?".
- **One source of truth** — fix a guard once in `ci-templates`, every project inherits it on
  its next pipeline (or when it bumps `ref:`).
- **Gradual, not a flag day** — the Phase 1→3 ratchet + `--diff` means you enforce *new* code
  immediately while paying down old debt deliberately.
- **The protocol scales the unknowns** — the registry + review checklist turn "we keep
  repeating bugs" into "each bug is caught once, then locked forever."
