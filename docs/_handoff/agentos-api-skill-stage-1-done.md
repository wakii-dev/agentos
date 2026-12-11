# agentos-api-skill — Stage 1 done (T-1, T-2, T-3; T-4 read-only part)

> Spec `docs/specs/agentos-api-skill.html` · GitLab #3049 · worktree `tmp/wt-3049`, branch `feat/3049-agentos-api-skill` · 2026-12-10 · nothing committed, nothing pushed, no `--write` call sent to any environment.

## Files changed

| File | What |
|---|---|
| `.gitignore` | `.claude/` → `.claude/*` + `!.claude/skills/` |
| `.claude/skills/agentos-api/SKILL.md` | frontmatter `name` + `description`; usage, setup, safety rules, "cannot do" |
| `.claude/skills/agentos-api/recipes.md` | the four recipes of R-9, body shapes read from `services/api/` |
| `.claude/skills/agentos-api/routes.json` | allowlist, 24 routes `{method, path, write, note}` |
| `.claude/skills/agentos-api/env.example` | profile template (placeholders only) |
| `.claude/skills/agentos-api/scripts/agentos_api.py` | the CLI, standard library only, 445 lines |
| `.claude/skills/agentos-api/tests/test_agentos_api.py` | 33 tests, local `http.server`, no infrastructure |
| `docs/specs/agentos-api-skill.html` | Changelog, allowlist table (verify moved to write), Autonomous Decisions AD-1..AD-9, Technology verification, §Tasks |

Outside the repo: `~/.config/agentos-api/ci.env` (0600, dir 0700) and `ci.token.json` (0600) now exist on the dev machine. The profile was built by a one-off script from the CI test-account file; no value was printed. The scratch script is deleted.

## Command lines

```bash
A="python3 .claude/skills/agentos-api/scripts/agentos_api.py"
$A --whoami                 # GET /auth/me → {name, roles} only
$A --routes                 # the allowlist
$A [--profile p] <METHOD> <path> [--query k=v ...] [--data file.json | --data -] [--write] [--max-bytes N]
```

Profile `~/.config/agentos-api/<profile>.env` (`--profile`, else `AGENTOS_PROFILE`, else `ci`): `AGENTOS_URL`, `AGENTOS_TIER`, `AGENTOS_USERNAME`, `AGENTOS_PASSWORD`. Token cache `<profile>.token.json` beside it.
Gate order: profile file mode → URL has no `agentops` → path in `routes.json` → non-GET needs `--write` → `POST /runs` needs tier `ci`. Exit 0 / 1 API error / 2 refused or bad usage / 3 sign-in failed.

## Routes kept / dropped

- Kept: all 24 routes of the spec table. No write route takes a secret in its body (`credential_headers` are header NAMES; `mcp_endpoints` refuses credential-shaped cells), so none was dropped.
- Changed group: `POST /admin/mcp/endpoints/{server_key}/{environment}/verify` is a **write** (needs `--write`). `mcp_endpoints.verify_endpoint` runs `UPDATE … SET status='verified', verified_at, verified_by` and the route writes an audit event. The spec assumed it did not change data.
- Not in the list (by spec): `PUT /workflows/{wf_id}`, clone, restore, delete, run cancel / rerun, artifact download, every `/mcp/credentials` route. Tests assert these do not match.

## Contracts read from code (and seen live on CI)

- `POST /auth/login` `{username, password}` → `{access_token, refresh_token, expires_in, user}`; `POST /auth/refresh` `{refresh_token}` → same keys. Token lifetime on CI: 300 s.
- Error body (problem+json): `code`, `title`, `detail`, `resolution` (an object `{detail}`), `location`, `trace_id`. Some older routes answer `{"detail": {...}}` only (e.g. a bad `status` filter on `GET /runs`); the script then prints the body as is.
- `GET /admin/pack-tables` without `tenant_id` answers 422 for a platform admin: the recipe says to pass it.
- `GET /runs` rows carry full inputs and outputs: two rows were 485 KB on CI. The recipe says to filter and keep `page_size` small.

## Exit gate (real output tails)

```text
$ /home/hungnt49/agentos/.venv/bin/python -m pytest .claude/skills/agentos-api/tests -q     (from the worktree root)
33 passed in 4.36s
```
The plain command works: the root `conftest.py` needs no Postgres, and the repo `addopts` (`-n auto`, importlib mode) are fine for these tests. No extra flag is needed.

```text
$ /home/hungnt49/agentos/.venv/bin/ruff check .claude/skills/agentos-api
All checks passed!

$ bash scripts/secret-scan.sh <the 9 new/changed files>
BLOCK=0  WARN=0  INFO=1      (INFO = the fake JWT in the test file, whitelisted test path)
CLEAN

$ bash scripts/lint-guardrails.sh --staged        (against a throwaway copy of the index; the real index is untouched)
ALL CLEAN                                         (size, config scatter, CORS, SQLite, path, except, readers, legacy names)

$ git check-ignore -v .claude/settings.json .claude/hooks/x
.gitignore:17:.claude/*	.claude/settings.json
.gitignore:17:.claude/*	.claude/hooks/x
$ git check-ignore -q .claude/skills/agentos-api/SKILL.md ; echo $?
1                                                 (not ignored)

$ git status --short
 M .gitignore
?? .claude/
?? docs/_handoff/agentos-api-skill-stage-1-done.md
?? docs/_handoff/agentos-api-skill.md
?? docs/specs/agentos-api-skill.html
```
The line that reads `AGENTOS_PROFILE` carries `# guardrail-ignore` with a reason. Whole-repo mode of `lint-guardrails.sh` scans `services/` and `scripts/` only, so it does not look at the skill; staged mode does and passes.

## Verified on CI (`https://ci-agentos.frt.vn`, real sign-in, read-only)

| Call | Result |
|---|---|
| `--whoami` | exit 0, name + roles |
| token reuse; renewal after forcing the cache to expire; `/api/auth/refresh` called directly | all OK |
| `GET /workflows`, `/workflows/{id}`, `/versions`, `/versions/{semver}`, `/versions/diff?from&to` | 200 |
| `GET /admin/pack-tables?tenant_id`, `/admin/pack-tables/{name}?tenant_id` | 200 |
| `GET /admin/mcp/servers?tenant_id`, `/admin/mcp/endpoints`, `/tools` | 200 |
| `GET /runs` (filters `workflow_id`, `status`, `mine`), `/runs/{id}`, `/runs/{id}/artifacts` | 200 |
| `GET /runs/<unknown>` | exit 1, 404 `RUN_NOT_FOUND` printed with detail + resolution |
| `GET /admin/users`, `PUT /workflows/x --write`, `POST /admin/mcp/refresh` (no `--write`) | exit 2, nothing sent |

## Technology verification

- Claude Code project skills (docs read 2026-12-10, `code.claude.com/docs/en/skills.md`, `…/worktrees.md`): loaded from `.claude/skills/` of the start directory and parents up to the repository root; only `description` is recommended, `name` defaults to the directory name; in a linked worktree the search stops at the worktree root, a worktree with its own `.claude/skills` loads that copy, and from v2.1.277 a worktree without one loads the main checkout's project skills. Local version: 2.1.341.
- Python 3.12 standard library only; no dependency added.

## Not done / not verified

- No `--write` call was sent to CI (by instruction). The write recipes (table version, re-publish, connection add/edit/refresh/labels/endpoint/verify, run start) are written from code only and still need the trial with the user (T-4).
- The skill was not seen in a fresh Claude Code session's skill list (R-1 acceptance); only the documentation was checked. Note: until this branch is merged, the main checkout has no `.claude/skills/agentos-api`, so the skill shows only in a session started in this worktree.
- Wrong-password exit 3 is covered by the tests, not tried on CI (to avoid a failed-login audit row and the login throttle).
- A production profile was not tried (no password account there known to this stage).
- T-5 (pointer in `CLAUDE.md` + rules P7, note on #3048), T-6 (review, commit) are untouched.
- No GitLab issue was updated in this stage.

## For the owner

1. `verify` now needs `--write` (differs from the spec's assumption; AD-1).
2. `--whoami` prints the display `name`, not `username` (AD-4).
3. The masking rule is by key suffix, so `token_strategy` stays readable (AD-3).
