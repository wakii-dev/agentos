# prod-data-relay-transform — Execution Prompt (Kiro, Opus 5.5)

> Spec: `docs/specs/prod-data-relay.html` (R-12..R-18, B approved the direction 2026-11-18) · Issue #2276
> Orchestrator/PMO: the Claude session of KhoiPD. You are the executor. Report status in
> `/Users/koi/Documents/workspaces/agentos/tmp/prod-agentos/kiro-relay-status.md` (append, newest at the bottom).

## TASK
Finish the one-time CI → prod data transform in the relay tool, get it reviewed and merged, then
migrate the CI data into prod (`han1a-prod-agentos`) and verify it. One migration only; afterwards
CI and prod data are independent.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-relay-tf`, branch `feat/relay-transform` (from `ci`).
Uncommitted work from three earlier rounds is in the tree (see "State"). Do not touch the main checkout
`/Users/koi/Documents/workspaces/agentos` except `tmp/prod-agentos/` for status files.

## OWNER DECISIONS (binding)
- Convert everything environment-specific ONCE at import; no runtime alias or compatibility layer in
  the app. History rows (run outputs, audit) are not rewritten except object-store bucket refs.
- Bucket refs `agentos-ci` → `agentos-prod` (`--target-bucket agentos-prod`).
- MCP hub host: `--map-host ci-aegis.frt.local=aegis-gw.frt.local --source-only-host ci-aegis.frt.local`.
- Expired vault sessions: delete only those nothing references; keep referenced ones.
- In-flight runs → cancelled with their pending waits. Schedules disabled + Temporal id cleared.
  Published workflows declaring armable pack triggers → `tested` (owners republish).
- Edge/device tables are not carried (users pair Cowork again).
- Source/target image tags differ by nature (CI `ci-<jenkins#>`, prod `dev-<sha12>`); the catalog
  comparison is the gate, the `schema_migrations` ledger is only a NOTE.
- Do NOT freeze CI. Export is a point-in-time snapshot; what happens on CI afterwards stays on CI.

## STATE (measured 2026-11-18, read-only)
- Source CI PG `<CI PG host on the VPN>:5432` db `agentos`, ~985 MB, 185 tables; reachable from the Mac (VPN).
  CI S3: endpoint `https://s3-sgn10.fptcloud.com`, bucket `agentos-ci`.
- Target prod PG `cnpg-rw.agentos-infra.svc:5432` db `agentos`, reachable only from the jump
  (`ssh prod-jump`, kube context `agentos-prod`, AWS profile `agentos-prod`). Prod is deployed
  (wave 1, 6 releases) and holds only boot-time seed rows in 33 tables, no user data.
  Catalogs equal except one target-only nullable column `approvals.surfaced_at`.
- Prod api/worker env: `AGENTOS_PACK_SYNC_MODE` and `AGENTOS_SEED_DEMO_PACKS` are NOT set (good: keep it so).
- Real-data counts on CI: 0 non-terminal runs, 4 enabled schedules, 6 published workflows with
  armable triggers, 540/638 sessions expired, 70 `mcp_servers` rows on `http://ci-aegis.frt.local`.
- Code: rounds 1–3 done (new `scripts/data/_relay_transform.py`, tests `services/tests/test_relay_transform.py`,
  `test_relay_transform_pg.py`, edits in `relay_import.py`, `_mirror_catalog.py`, `_relay_refs.py`,
  `_relay_bundle.py`, spec, runbook §12). Last full PG run: 200 passed. Round 4 (review fixes below) was
  started and STOPPED mid-way: inspect `git diff` first and finish or redo it.

## STAGE 1 — finish the review fixes (independent senior review 2026-11-18, verdict CHANGES NEEDED)
1. P1 `--verify` must prove the transform ran from the TARGET STATE: re-run every update rule's WHERE as
   a count that must be 0 (non-terminal runs + pending waits of them, enabled schedules / non-NULL
   Temporal ids, published workflows with armable triggers, active trigger_cursor of held workflows,
   mcp_servers still on a mapped host, enabled mcp_servers on a source-only host, expired unreferenced
   sessions). The "commit ok, progress not saved" case must end correct; state how `sessions` is compared.
2. P1 runbook §12 hard precondition before scaling the app back up: prod api/worker have
   `AGENTOS_PACK_SYNC_MODE` off/unset and `AGENTOS_SEED_DEMO_PACKS` unset (exact kubectl read), kept until
   owners republish; plus a test documenting that a pack install would otherwise re-publish.
3. P2 after T3: print counts of pending approvals / human_tasks left (terminal runs or no run). No change.
4. P2 T1 also keeps sessions whose key appears in workflow/skill JSON (`services/runtime/session_requirements.py:27,140-165`); fix the spec sentence that claimed four columns are every reference.
5. P2 T2 leftover check: any enabled row still containing a mapped/source-only host ⇒ phase fails.
6. P2 the "ran earlier with other host options" refusal before `import_db` writes anything.
7. P2 print `refs scan: skipped (<reason>)` when V1 is skipped.
8. P3 print the default expression on each `ADDITIVE` line.
9. Missing tests: verify fails when transform did not run; commit-ok/progress-lost; T2 upper-case, port,
   IPv6, no-scheme; T1 session referenced only from definition_json; V1 on `json` with `\/`.
Budgets: non-test file ≤ 500 LOC (`relay_import.py` is at ~496 — move code out), tests ≤ 800.
Exit gate (commands): `ruff check scripts/data services/tests/test_relay_*.py`; pure tests
`/Users/koi/Documents/workspaces/agentos/.venv/bin/python -m pytest services/tests/test_relay_transform.py services/tests/test_relay_import.py services/tests/test_relay_bundle.py -q -o addopts='' --noconftest -p no:cacheprovider`;
PG tests `DEV_EKS_TEST_IMAGE_REPO=frt/agentos/agentos-worker bash scripts/test-eks.sh services/tests/test_relay_import.py services/tests/test_relay_transform.py services/tests/test_relay_transform_pg.py services/tests/test_relay_bundle.py services/tests/test_ci_to_eks_mirror_relay.py -n 2 -ra -q` — all green.

## STAGE 2 — independent review, commit, MR, merge
- Spawn an independent reviewer (fresh context, highest model) on the diff + spec; loop to 0 P0–P2.
- Secret scan: `bash scripts/secret-scan.sh --staged` and `gitleaks git --log-opts="origin/ci..HEAD" --no-banner --redact` — CLEAN.
- Commit with `git -C <worktree>` (author is the local git identity KhoiPD; NO AI attribution trailer),
  push, `glab mr create` into `ci` (`Closes #2276`), merge it yourself when clean (B pre-approved).

## STAGE 3 — real migration CI → prod (B: "migrate data đi")
Follow runbook §12 of the merged `ci`. Mac exports, the jump imports; no process ever holds a
connection to both sides (spec R-1). Order:
1. Mac: `relay_export.py --plan` then `--apply --db --objects` from a fresh worktree of `origin/ci`.
   Source DSN: `AGENTOS_DB_URL` of the CI api pod, loaded into an env var without printing
   (`export RELAY_SRC_DSN="$(KUBECONFIG=<repo>/.env.ci/kubeconfig kubectl --context kubeconfig-context -n agentos exec deploy/agentos-api -c python -- printenv AGENTOS_DB_URL)"`);
   S3 keys the same way (`AGENTOS_S3_ACCESS_KEY` / `_SECRET_KEY` of that pod). Zones:
   `AGENTOS_ZONE_NONPROD_HOSTS` must list the CI PG host and the CI S3 host. Passphrase: random,
   0600 file in the Claude scratchpad or `$TMPDIR`, fed through stdin — never printed.
2. `scp` the `.tar.gpg` to `prod-jump:relay/`; decrypt + `sha256sum -c` on the jump. The jump has no
   `python3-venv`/`pip`: unzip the bundle's wheels into `~/relay-site` and run the importer with
   `PYTHONPATH=$HOME/relay-site python3 …` (issue #2272).
3. Jump: scale `agentos-api`, `agentos-worker`, `agentos-worker-browser` in ns `agentos` to 0
   (record replica counts first). Target DSN: prod superuser from Secrets Manager
   `/agentos/prod/agentos-infra/postgres` field `superuser_password` (read into an env var with
   `jq -r`, never echoed), through `kubectl --context agentos-prod -n agentos-infra port-forward svc/cnpg-rw 5432:5432`.
4. `relay_import.py --plan …` (all options) → read every line → `--apply --allow-nonempty-target`
   (target holds seed rows only — confirm that first) with `--target-bucket agentos-prod`,
   `--map-host ci-aegis.frt.local=aegis-gw.frt.local --source-only-host ci-aegis.frt.local` → `--verify`.
5. Check the pack-sync/seed precondition, scale the app back to the recorded replicas, run
   `scripts/deploy/smoke-prod.sh` (probe step fails on the jump because `oshin.frt.vn` does not resolve
   there — rerun the probes from the Mac), check the demoted workflow ids are still `tested` after boot.
6. `--purge` the bundle on the jump and delete it on the Mac; remove the passphrase file.

## HARD RULES
- Never print, mask or "shape" a secret, DSN, key, token or credential file line (`.env.ci/*`,
  Secrets Manager values). Values only in env vars passed to subprocesses. Sub-agents never read them.
- No path joining non-prod and prod: data moves only Mac → scp → jump.
- Never write to CI (read-only DSN use; `SET default_transaction_read_only = on` where you query).
- No `--no-verify`; never commit to / push `ci` or `main`; branch `feat/*` only.
- STOP and write the reason in the status file (do not improvise) when: a refusal line appears in
  `--plan`/`--apply` you cannot explain from the spec; `--verify` reports any MISMATCH; a secret would
  have to be printed to continue; the same fix fails twice (rules §13.3).
- Do not change anything in prod outside ns `agentos` / the DB import and the scale-down/up above.

## REPORT (append to the status file after each stage)
Stage, what changed (files/MR), exact test counts, per-rule transform counts from `--apply`,
`--verify` result, smoke result, anything not verified, open questions for B.
