# prod-data-relay — done (T-1..T-5), uncommitted
> Spec `docs/specs/prod-data-relay.html` · Issue #2256 · worktree `agentos-wt-2256` (`feat/2256-prod-data-relay`)
> 2026-11-18 · kiro-cli. Machine restarted mid-run once; resumed from the worktree state and re-checked the earlier edits.
> Nothing committed or pushed. No cluster/cloud/DB/bucket contact (only `kubectl config view` on a nonexistent kubeconfig, which is local and read-only, plus `pip download` from PyPI for the wheel proof).

## Files
| File | Change |
|---|---|
| `scripts/data/_relay_bundle.py` (new, 460) | layout, manifest, SHA256SUMS, 0600/0700, importer copy, wheels, passphrase pipe, gpg, crane images |
| `scripts/data/relay_export.py` (new, 347) | Mac side: `--plan/--apply`, `--db/--objects/--images` |
| `scripts/data/relay_import.py` (new, 403) | jump side: `--plan/--apply/--verify/--purge`, `--db/--objects/--images` |
| `scripts/data/_mirror_copy.py` | `copy_table` split into `dump_table` / `load_table`; `Link`; `sequence_positions` / `apply_sequences` |
| `scripts/data/_mirror_guard.py` | zones (`host/cluster/dsn/endpoint/registry_zone`, `require_zone`, `require_dev_target`, `refuse_prod`) |
| `scripts/data/mirror_config.py` | zone table + `DEFAULT_IMAGES` (moved from promote-images.sh) + `tool_env` |
| `scripts/data/_mirror_catalog.py` | `export_plan`, `table_columns`, `schema_mismatches` (strict), `ledger_version` |
| `scripts/data/ci_to_eks_mirror.py`, `ci_to_eks_objects.py` | dev-only target; prod-target flags removed |
| `scripts/deploy/promote-images.sh` | **deleted** |
| `scripts/deploy/deploy-prod.sh` | `PROMOTE=1` + step 2 removed; steps renumbered 1..5 |
| `scripts/deploy/lib/helm-args.sh` | 2 comments: promote-images → relay_import |
| `services/tests/test_relay_{guard,bundle,import,export}.py` (new) | 58 pure tests |
| `services/tests/test_ci_to_eks_mirror_guards.py` | rewritten for dev-only (13 tests) |
| `services/tests/test_ci_to_eks_mirror_relay.py` (new) | **PG round trip, needs EKS** (3 tests) |
| `services/tests/test_deploy_prod_plan.py` | steps 1..5; promote tests → "no promote step" test |
| `services/tests/test_promote_images_plan.py` | **deleted** (tested the deleted script) |
| `docs/devops-deployment/prod-cutover-runbook.html` | E5, E7, §1 flow, §3, §7, §8, §12 (12.1/12.2 incl. M5 cleanup), §13, §15 |
| `docs/specs/prod-data-relay.html` | Changelog row, Autonomous Decisions, §Tasks T-1..T-4 ✅, T-5 🟡 |

## Invariants → code
1. **One canonical copy path.** `_mirror_copy.py:231 dump_table` + `:242 load_table`. `load_table` runs one transaction per table: `SET LOCAL session_replication_role=replica`, `TRUNCATE ONLY`, or `DELETE FROM ONLY` when the table is referenced. It also takes `expected_rows`: a COPY count different from the manifest raises inside the transaction, so that table rolls back. The mirror's `copy_table` (`:275`) joins the same two halves in memory, so the SQL exists once. The source session stays read-only with `row_security=off` (`:89`). Sequences use `:301 sequence_positions` and `:306 apply_sequences`, both shared. ANALYZE, `safe_err` and `with_retry` are reused, and `with_retry` works with the single-connection `Link` (`:161`). Resume per table: `relay_import.py:159 import_db` with `--skip-done`.
2. **Zone guard, one place.** `_mirror_guard.py:238..318`, data in `mirror_config.py:39,47,120`. Loopback takes the zone of the context's cluster. `unknown` is refused (`:301`).
   - Export requires nonprod: `relay_export.py:92`. Public upstream registries may be read.
   - Import requires prod: `relay_import.py:96`. It also keeps `assert_local_target`.
   - Mirror and objects tools: `ci_to_eks_mirror.py:89` and `ci_to_eks_objects.py:275` (`require_dev_target`, `refuse_prod`; on `--apply` the context's cluster must be nonprod). `--confirm-target` and `--allow-nonempty-target` are removed from both tools because dev never needed them.
3. **Strict schema.** `_mirror_catalog.py:222 schema_mismatches` (no column intersection; names table/column). Ledger check is `relay_import.py:130 check_db`. Both run before any write (`run`, `:323`).
4. **Bundle** (`_relay_bundle.py`).
   - Manifest: written by `relay_export.py:150,229,249` plus `build`.
   - Integrity: `sum_problems`/`verify` at `:170/:200`. It also catches extra, missing and symlinked files and `..` paths. `__pycache__` is ignored.
   - Importer and wheels: `:58 IMPORTER_FILES`, `:212`, `:230`. Wheels are pinned to this interpreter's versions and come with `wheels/requirements.txt`.
   - Encryption: gpg is called at `:271/:277` with `--batch --pinentry-mode loopback --passphrase-fd <pipe> --no-symkey-cache --symmetric --cipher-algo AES256`, umask 077. The passphrase comes from `getpass` (`:247`, ≥16 chars, asked twice) and goes through `passphrase_pipe` (`:258`).
   - Order on import: `relay_import.py:386` verifies checksums before zones or any connection.
5. **Images.** Parsing is `_relay_bundle.py:333 parse_entry` (same entry forms and default list as promote-images.sh). Login is `:377 ecr_login` (aws | crane into a throwaway `DOCKER_CONFIG`). `:393 Crane.pull` runs `--format oci` without `--platform`. `:444 push_verified` gives SKIP when the digest is equal, FAIL when the tag holds another digest (IMMUTABLE), PUSH then read-back when the tag is absent, and FAIL on a read-back mismatch.
6. **Objects.** Keys come from `_objects_keys.discover` on the CI DB (`relay_export.py discover_keys`). Files are stored once per content, as `objects/<sha256>`. Import (`relay_import.py:246`) skips objects already at size + `mirror-sha256`, otherwise uploads and reads back the sha256. `--verify` (`:267`) reads every object back and exits 1 on any missing or different one.
7. **Import modes and parts.** All in `relay_import.py`. `confirm_target` and `--confirm-target` are kept. The overwrite guard raises on `--apply` and is reported as "WOULD REFUSE" (exit 1) on `--plan`. The DSN must be loopback. Purge is at `:296`.
8. **promote-images.sh deleted; PROMOTE dropped** from `deploy-prod.sh`.
9. **Runbook and spec updated** (see Files).

## Decisions (also in spec §Design "Autonomous Decisions")
- **Zone lists.** Cluster names are kept in code. DB/S3 hosts and ECR registries come from `AGENTOS_ZONE_{NONPROD,PROD}_{HOSTS,REGISTRIES}`, set by the operator, because rule P7 bans internal hosts and account ids in the repo. A name listed in both zones is a ConfigError.
- **Mirror tools** refuse only *prod* sources and endpoints. Unlisted hosts stay allowed there (non-prod → non-prod, today's behaviour). The relay is deny-by-default.
- **Ledger.** It is compared by the latest `schema_migrations.version`, which is the image tag. A different PG major only gives a WARN, as in today's mirror.
- **Export has no resume** (about 5 minutes). Its plaintext lives in a 0700 `TemporaryDirectory` under `tmp/relay/` and is deleted after encryption or on error.
- **Import progress file** sits beside the bundle, not inside it, so it does not change the checksums.
- **The importer calls boto3 directly**, with the same checksum config as `services/infra/s3_client.py`, because the bundle cannot import `services.*`. The export keeps using `get_s3_client_for`.
- **The crane helpers live in `_relay_bundle.py`.** I had created a separate `_relay_images.py`, which is not in FILES, so I merged it and deleted it.
- **The PG round-trip test is named `test_ci_to_eks_mirror_relay.py`** so that the pure gate glob `test_relay_*.py` stays runnable without PG. The rules ban skipping a test, so it could not live in that glob.

## Gate outputs
```
$ .venv/bin/ruff check scripts/data services/tests/test_relay_*.py services/tests/test_ci_to_eks_mirror*.py services/tests/test_deploy_prod_plan.py
All checks passed!
$ .venv/bin/python -m pytest -q -p no:cacheprovider --noconftest services/tests/test_relay_*.py
58 passed in 2.21s
$ … --noconftest services/tests/test_ci_to_eks_mirror_guards.py services/tests/test_deploy_prod_plan.py  (-n0)
13 passed · 27 passed
```
- **Red when the guard is removed.** I backed up `_mirror_guard.py`, made `require_zone` and `require_dev_target` no-ops, and ran the tests: 12 failed, including `test_export_refuses_a_prod_context`, `test_import_refuses_a_nonprod_context/_object_store/_registry` and `test_mirror_refuses_a_prod_target_context_before_connecting`. After restoring, 29 passed and the diff stat was unchanged. Replacing `rb.verify` with `load_manifest` in `relay_import.main` makes `test_tampered_bundle_stops_before_any_zone_check_or_connection` fail.
- **Also covered by tests:** a tampered bundle (flip, truncate, delete, extra file, manifest edit, `../` line) stops before any write. Catalog/ledger mismatch stops and names the table/column (7 cases), with no `load_table` call. Resume skips tables marked done. The passphrase does not appear in gpg argv or env and reaches gpg only through the fd.
- **Self-containment proof** (temporary dir, deleted afterwards):
  1. Built a fixture bundle with real `pip download` (10 wheels: psycopg 3.3.6 plus psycopg_binary 3.3.6 cp312 manylinux2014_x86_64, boto3 1.43.114, botocore 1.43.127, and their dependencies).
  2. Encrypted it with real gpg, decrypted it (`gpg --decrypt | tar -x`), and found 0 bad lines from `shasum -c`. Modes were 700 on dirs and 600 on files.
  3. Ran `pip install --no-index --find-links wheels -r wheels/requirements.txt --platform manylinux… --python-version 3.12 --target …`, which resolved fully offline.
  4. Ran `python -I bundle/importer/relay_import.py --help`, which exited 0.
  5. Ran `python -I -X importtime … --plan --db`, which printed "checksums ok" and then exited 2 on `GuardError: context … is not in kubeconfig`, with no ImportError. `importtime` shows 0 `services` modules.

  Side effect: gpg created an empty `~/.gnupg` on this Mac.
- **`git grep -n promote-images`** still matches files that are not historical docs:
  - `scripts/deploy/preflight.sh:19,155` and `infra/helm/agentos-mcp-gateway/values-prod-eks.yaml:5`. Both are outside FILES; see OQ-1.
  - `scripts/data/mirror_config.py:54` ("moved from …") and `services/tests/test_deploy_prod_plan.py:193` (asserts it is absent). These two are intended.
  - Everything else is historical (prod-readiness spec and handoffs, TECHDEBT).
- **Secret scan** of every changed and new file (`scripts/secret-scan.sh <paths>`): `BLOCK=0 WARN=0 INFO=2 CLEAN`.
- **LOC:** every script is ≤ 460 and every test ≤ 394.

## Not run here (needs PG: `bash scripts/test-eks.sh …`)
- `services/tests/test_ci_to_eks_mirror_relay.py`: export → bundle → import on two throwaway DBs (rows equal incl. vector/jsonb/bytea/composite→TEXT, sequences 4/3/501, `--verify` 0 then 1 after a delete); a catalog difference leaves the target untouched; a manifest row count +1 rolls the table back.
- `services/tests/test_ci_to_eks_mirror.py`: the existing tests on the refactored halves. Collect works (16 tests).
- Suggested command: `bash scripts/test-eks.sh services/tests/test_ci_to_eks_mirror.py services/tests/test_ci_to_eks_mirror_relay.py services/tests/test_ci_to_eks_mirror_guards.py services/tests/test_relay_*.py -n 2`
- Still open: T-6 (dev rehearsal + senior review + commit-time scan) and T-7 (dry-run into prod, M + B).

## Pre-existing red (not caused by this branch)
- `test_deploy_prod_plan.py::test_apply_runs_the_steps_in_order_with_ownership` is flaky: it sometimes sees 5 owner-label kubectl calls instead of 6.
  - Measured: 7/12 failures on a clean `git archive HEAD` copy, 8/12 on this branch.
  - Suggested issue: `kind::bug P3 area::test`.

## Open questions
- **OQ-1.** Two files outside FILES still name promote-images: `scripts/deploy/preflight.sh` (header line 19 says "--skip-images when PROMOTE=1"; line 155 hints "promote-images.sh --apply") and the comment in `infra/helm/agentos-mcp-gateway/values-prod-eks.yaml:5`. Proposed fix: replace with "relay_import.py --images". `--skip-images` stays a valid manual flag. May I edit them?
- **OQ-2.** R-10 also asks for "tài liệu DevOps" (`tmp/prod-agentos/devops-prod-requirements.md` §7.2: drop the cross-account dev-ECR read; add jump → FCI prod + ECR prod) and `prod-status.md`. Both are local tmp files, not in FILES, and untouched. T-5 is therefore marked 🟡.
- **OQ-3.** The mirror cannot prove that a loopback target DSN is a port-forward to dev rather than to prod. The context guard only covers kube contexts, and the same limitation existed before. The relay removes any reason to open a prod forward on the Mac. Is that enough, or should the Mac kubeconfig be checked to hold no prod context?
- **OQ-4.** Tables are dumped one autocommit statement each, as in the mirror, so there is no cross-table snapshot. That relies on the CI freeze (runbook 12.2 step 2). Should the export use a single REPEATABLE READ snapshot instead?
- **OQ-5.** `crane` must be installed on the Mac before §7 (runbook E5). Who installs it, and from which source?
