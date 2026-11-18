# prod-data-relay — Execution Prompt (kiro-cli, claude-opus-5.5)
> Spec `docs/specs/prod-data-relay.html` (B approved 2026-11-18) · Issue #2256 · worktree
> `/Users/koi/Documents/workspaces/agentos-wt-2256` (branch `feat/2256-prod-data-relay`). Read the spec first, all of it.

## TASK
Implement T-1..T-5 of the spec: no process / IAM grant may join non-prod and prod. CI data, objects and
images travel as an encrypted bundle: `relay_export.py` on the operator Mac (reads CI read-only) →
`agentos-relay-<ts>.tar.gpg` → scp → `relay_import.py` on the prod jump (writes prod). Remove the old
prod paths (mirror tools targeting prod, `promote-images.sh` cross-account pull).

## CONTEXT (verified 2026-11-18 on origin/ci 87d312a3)
- Today `scripts/data/ci_to_eks_mirror.py` + `_mirror_copy.py` stream `COPY TO STDOUT` → `COPY FROM STDIN`
  between two live connections; `_mirror_guard.py` lets `--target-context` name prod (prod-readiness R-9).
  `ci_to_eks_objects.py` + `_objects_keys.py` stream objects CI MinIO → target. `scripts/deploy/promote-images.sh`
  runs `crane copy` dev ECR → prod ECR. Tests: `services/tests/test_ci_to_eks_mirror*.py` (PG via fixtures).
- Jump: Ubuntu, Python 3.12.3, aws CLI, gpg, tar, sha256sum, crane 0.22.1 in ~/.local/bin; NO psql/pg tools,
  NO psycopg, no guarantee of Internet. Mac: gpg (Homebrew), no crane yet.
- Data size ~1 GB total. Runtime deps pinned in `services/requirements.txt` (`psycopg[binary]>=3.2`, boto3).

## DESIGN INVARIANTS (from the spec — do not deviate; doubt ⇒ open question in the handoff)
1. ONE canonical path: reuse `_mirror_catalog` (catalog), split `_mirror_copy.copy_table` into
   export half (`COPY … TO STDOUT (FORMAT BINARY|TEXT)` → file) and import half (file → `COPY … FROM STDIN`),
   keeping today's per-table semantics: one transaction per table, `SET LOCAL session_replication_role=replica`,
   `TRUNCATE ONLY` vs `DELETE FROM ONLY` when referenced, source session read-only + `row_security=off`,
   sequences = max(source position from manifest, owner max+1), ANALYZE, resumable per table, `safe_err` masking.
   The CI→dev mirror keeps working on the shared halves (it may keep its streaming loop if both halves
   are shared helpers; no duplicated SQL).
2. Zone guard in ONE place (`_mirror_guard.py`), data in `mirror_config.py`: classify kube context (via its
   cluster), DSN host, S3 endpoint, ECR registry as `nonprod` / `prod` / `unknown`. Export: every endpoint must
   be nonprod. Import: every endpoint must be prod or loopback-through-a-prod-context port-forward; any nonprod
   marker ⇒ refuse. `unknown` ⇒ refuse (deny by default). Mirror/objects tools: target must be dev ⇒ remove the
   prod-target capability added by prod-readiness R-9 (`--allow-nonempty-target` stays only if dev still needs it).
3. Strict schema on import: target columns+types per table must equal the manifest; the target migration ledger
   must equal the manifest's; mismatch ⇒ stop BEFORE any write, naming table/column. No column intersection.
4. Bundle (`_relay_bundle.py`): `manifest.json` (per table: key, columns+types, rows, bytes, sha256, format;
   sequences; PG major; migration ledger; objects: key, size, sha256, bucket-relative; images: name, tag, source
   digest; export time; source git sha), `SHA256SUMS`, data files, the importer scripts it needs, and wheels
   (`pip download --only-binary=:all: --platform manylinux2014_x86_64 --python-version 3.12` for psycopg[binary]
   + boto3 and deps). Importer must run on the jump from the extracted bundle alone: stdlib + bundled wheels,
   no `services.*` import, no network except prod endpoints. tar → `gpg --symmetric --cipher-algo AES256`
   with the passphrase read by `getpass` and fed through `--passphrase-fd` (pipe), `--batch --pinentry-mode
   loopback`; never argv/env/log. Files mode 600, dirs 700. Import verifies every checksum before the first write.
5. Images: export `crane pull --format oci` per image WITHOUT `--platform` (keeps the index) into
   `images/<name>/`; import `crane push <layout> <PROD_ECR_PREFIX>/<name>:<tag>` then `crane digest` must equal
   the manifest digest, else fail. Tag already at that digest ⇒ skip. Default image list = today's
   promote-images.sh list (move it, don't fork it). ECR login: `aws ecr get-login-password | crane auth login
   --password-stdin` into a throwaway 0700 DOCKER_CONFIG (copy promote-images.sh's approach).
6. Objects: keys discovered by `_objects_keys` on the CI DB at export; import uploads to the prod bucket with
   boto3, reads back sha256, idempotent; `--verify` exits 1 on missing/different.
7. `relay_import.py` modes: `--plan` (checks only, no writes) / `--apply` / `--verify` / `--purge`; parts
   `--db --objects --images` (default all). Keep cluster guard confirmation (`--confirm-target`) and the
   overwrite guard semantics. Port-forward: operator opens it; DSN must be loopback (existing `assert_local_target`).
8. Delete `scripts/deploy/promote-images.sh`; `deploy-prod.sh` drops `PROMOTE=1`; fix every reference (grep).
9. Docs: runbook `docs/devops-deployment/prod-cutover-runbook.html` §7 + §12 + E5/E7/M5 rewritten for the relay
   (commands with real flags); spec §Tasks status + §Design "Autonomous Decisions" filled in.

## FILES (create/modify only these)
scripts/data/_relay_bundle.py (new) · scripts/data/relay_export.py (new) · scripts/data/relay_import.py (new) ·
scripts/data/_mirror_copy.py · scripts/data/_mirror_guard.py · scripts/data/mirror_config.py ·
scripts/data/_mirror_catalog.py (only if needed) · scripts/data/ci_to_eks_mirror.py · scripts/data/ci_to_eks_objects.py ·
scripts/deploy/promote-images.sh (delete) · scripts/deploy/deploy-prod.sh · scripts/deploy/lib/helm-args.sh (only PROMOTE refs) ·
services/tests/test_relay_*.py (new) · services/tests/test_ci_to_eks_mirror*.py · any test referencing promote-images ·
docs/devops-deployment/prod-cutover-runbook.html · docs/specs/prod-data-relay.html · docs/_handoff/prod-data-relay-done.md.
File budgets: scripts ≤500 LOC each, tests ≤800 (rules §6.2) — split modules rather than exceed.

## EXIT GATE (paste outputs in the handoff)
- `/Users/koi/Documents/workspaces/agentos/.venv/bin/ruff check scripts/data services/tests/test_relay_*.py`
- Pure tests: `.venv/bin/python -m pytest -q -p no:cacheprovider --noconftest services/tests/test_relay_*.py`
  covering: each zone-guard refusal (red when the guard is removed — prove for at least export-refuses-prod,
  import-refuses-nonprod, mirror-refuses-prod-target), checksum tamper ⇒ stop before first write, catalog/ledger
  mismatch ⇒ stop naming table/column, resume skips done tables, passphrase absent from gpg argv/env.
- Tests needing a real PG: write them with the existing PG fixtures (as test_ci_to_eks_mirror.py does) — round
  trip export→bundle→import on two DBs, rows + sequences equal. You cannot run them (no PG here); the
  orchestrator runs them on dev EKS. Mark them clearly in the handoff.
- Bundle self-containment proof: build a bundle from a fake/unit fixture, extract in a temp dir, create a clean
  venv from the bundled wheels only (`pip install --no-index --find-links`), run `relay_import.py --help` and
  `--plan` against nothing ⇒ fails on guard/connection, not on ImportError. (Wheels are linux x86_64: if the Mac
  cannot install them, prove the import graph instead with `python -X importtime` / a test asserting the
  importer modules import nothing from `services`.)
- `git grep -n promote-images` returns only historical docs (spec prod-readiness, handoffs).

## HARD LIMITS (violating any = stop and report)
- NO git commit/push/reset/checkout/stash/branch changes. Leave changes uncommitted.
- NO cluster or cloud writes: no kubectl apply/patch/delete/scale/set/rollout/exec, no helm, no aws, no docker,
  no crane push/copy, no ssh/scp to any host, no deploy scripts. No connection to any real database or bucket.
- Never read or print secret files or values: .env.ci/**, tmp/**/secrets/**, ~/.aws, ~/.kube contents, ~/.ssh,
  ~/.jump, *.secret.yaml, Kubernetes Secret data, DB passwords.
- Only edit files listed under FILES; anything else → question in the handoff.
- Follow CLAUDE.md + .kiro/steering/rules.md: no per-case if, no swallowed errors, no skipped/loosened tests.
- Python: /Users/koi/Documents/workspaces/agentos/.venv/bin/python.

## HANDOFF
Write `docs/_handoff/prod-data-relay-done.md` (≤150 lines): files changed · how each invariant is met (file:line) ·
decisions · gate outputs · tests not run here (PG) · open questions. Then stop.
