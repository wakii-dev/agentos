# prod-data-relay — review pass 1 fixes (kiro-cli, claude-opus-5.5)
> Same worktree, same spec, same HARD LIMITS as `docs/_handoff/prod-data-relay.md` (re-read them).
> State: your T-1..T-5 work plus orchestrator edits (export uses ONE REPEATABLE READ snapshot, no per-table
> retry — keep it; preflight.sh + mcp-gateway values comments now name relay_import.py — approved;
> test_ci_to_eks_mirror.py `_run` fakes `guard.resolve_cluster` — keep). PG tests: 16/16 green on dev EKS.

## Fix every item; each behaviour fix gets a test that is red when the fix is reverted (prove it)
1. **[P1]** `relay_import.py` verify mode + `_relay_bundle.push_verified`: `--verify --images` must FAIL (rc 1) when
   a tag is absent or at another digest — only SKIP (tag at the manifest digest) is a pass. Test it.
2. **[P2]** `relay_export.py`: `--objects` without `--db` KeyErrors on `zones["dsn"]`, and the discovery DSN is never
   zone-classified then. Classify + set the DSN whenever `--db or --objects`. Test `--objects` alone.
3. **[P2]** `relay_import.py`: a part named explicitly (`--db/--objects/--images`) but absent from the manifest
   must raise ConfigError (exit 2); with no part flags, default = the manifest's parts. Test.
4. **[P2]** `_mirror_copy.assert_local_target` ignores `hostaddr`: reuse `_mirror_guard.dsn_hosts` (host + hostaddr)
   — if that creates an import cycle, move `dsn_hosts` to the lower module and import it from the guard. Test
   `host=localhost hostaddr=10.1.2.3` is refused.
5. **[P2]** Mirror tools (`ci_to_eks_mirror.py`, `ci_to_eks_objects.py`): source DSN / endpoints must be
   classified **nonprod** (deny unknown, like the relay) — not merely "not prod". Run the context→cluster check
   on `--plan` too, not only `--apply`. Update the guard tests (red when reverted) and the module docstrings.
6. **[P2]** Ledger: keep the latest-version comparison, but `relay_export --plan` and `relay_import --plan` must print
   the ledger value they read (export: source; import: manifest vs target) so the rehearsal can confirm it. Record in
   spec §Design "Autonomous Decisions" that R-6 "list equal" is implemented as "latest version equal", and why.
7. **[P2]** Runbook §7/§12: `I="~/relay-venv/..."` does not expand `~` → use `$HOME`. Grep the runbook for any other
   `"~/` inside quotes.
8. **[P3]** Runbook: run `sha256sum -c --quiet SHA256SUMS` before building the venv; pass `--target-bucket` explicitly
   in §12 (or say why the name is equal); §12.1 state plainly that the export reads the dev EKS clone of CI
   (context eks-agentos-dev) and that prod must be deployed with the IMAGE_TAG whose ledger matches it.
9. **[P3]** `verify_db`: also fail when a target sequence's next value < the manifest's next. Test.
10. **[P3]** Join manifest paths (`t["file"]`, `it["file"]`, `im["layout"]`) through `_relay_bundle._safe_rel`. Test a
    `../x` file entry is refused.
11. **[P3]** `docs/techdebt/TECHDEBT.md` TD-2342 row: point to `mirror_config.DEFAULT_IMAGES` / `--image-list`
    instead of promote-images.sh (edit only that row's text).

## Extra FILES allowed for this pass
docs/techdebt/TECHDEBT.md (TD-2342 row only), docs/_handoff/prod-data-relay-review-1-done.md.

## EXIT GATE
ruff on scripts/data + touched tests; pure tests `services/tests/test_relay_*.py services/tests/test_ci_to_eks_mirror_guards.py`
(`--noconftest -p no:cacheprovider`); `test_deploy_prod_plan.py`; red-when-reverted proof for 1–5, 9, 10.
PG-needing tests: keep them passing in design; the orchestrator reruns them on EKS.

## HANDOFF
`docs/_handoff/prod-data-relay-review-1-done.md` (≤80 lines): item → file:line → test → red proof. Then stop.
