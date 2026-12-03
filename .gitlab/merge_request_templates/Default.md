<!--
  Default Merge Request template (Roadmap Reset · W2.2 — Stream D)
  Conventions: docs/conventions/README.md
  Plan:        docs/plans/roadmap-reset-master-plan.html
-->

## Summary
<!-- 1–2 sentences. What changes, and why now? -->

## Linked plan / SDD / ADR
<!--
  Provide at least one link:
    - Plan:   docs/plans/<file>.html
    - SDD:    docs/design/<file>.html
    - ADR:    docs/roadmap/decisions/<file>.md  (required if deviating from conventions)
-->
-

## Convention deviations
<!--
  If this MR deviates from any rule in docs/conventions/*.md, link the
  ADR that justifies the deviation. Otherwise write "None".
-->
None

## Testing done
<!-- Checklist of what was run locally + CI evidence. -->
- [ ] `npm run check:fe` (services/ui)
- [ ] `pytest services/tests -k "not integration"` (relevant subset)
- [ ] Manual smoke test for the affected flow

## Opt-in CI assurance (`RUN_CI=true`)
<!--
  Do not claim a missing/skipped pipeline as green. Runtime bootstrap JSON remains
  an artifact/out-of-band record and is not committed under docs/evidence/.
-->
- [ ] `range.resolved` records the exact pipeline source, source-specific base variable, object format, full immutable base SHA and full head SHA; head equals this MR head.
- [ ] `status=passed`, `execution.exit_code=0`, and `assurance-bootstrap` artifact recomputation passed with `python3 -S scripts/ci/assurance_bootstrap.py verify --evidence ci-bootstrap-evidence.json`; record the verifier-reported evidence SHA-256.
- [ ] All 10 ordered `immutable_inputs` entries have the expected path, regular Git mode, SHA-256 and full Git blob OID at that same head.
- [ ] `range.diff.changed_paths`, `selection.selected_path_classes`, `docs_fallback_applied`, selected `required_jobs`, and selected non-job `required_evidence` were reviewed; unknown changed paths = 0 and rename/delete paths use delete+add semantics.
- [ ] `ci_realization` records bootstrap-first execution, the exact shared `.assurance-required` policy, selected-job count/list, and all 10 manifest jobs validated.
- [ ] Every one of the 10 assurance-superset jobs is present, non-skipped, non-empty, not `allow_failure`, and passed at the same head; the selected `required_jobs` are the minimum required subset, not permission to ignore another failed job.
- [ ] Every selected non-job evidence item is attached. For `gitlab-ci-lint`, read-only lint passed against the exact YAML/head: `glab ci lint .gitlab-ci.yml --include-jobs` (or attach the exact GitLab CI-lint API result).
- [ ] `RUN_CI=true` was explicitly authorized with a live runner; no missing/automatic MR or push pipeline was represented as green (the automatic pipeline of an MR into `ci` holds only `be-tests-mr`, not the assurance superset; an MR into `main` has none).

## Risks
<!-- What could break? Rollback plan? -->

---

### Conformance gate

- [ ] **I followed all conventions OR created an ADR in `docs/roadmap/decisions/` for the deviation** (linked above).
- [ ] No secrets / PII in the diff (pre-commit sensitive-data scan).

> **CI gates — required evidence when a pipeline is opted in:** `conformance-gate`
> (SoT / convention / RBAC-drift AST guards), `fe-checks` (lint · tokens · proto ·
> pwa), `be-checks` (ruff · auth · pagination), `proto-drift-check`,
> `security-test` — plus the rest of the 10-job assurance superset above.
> Informational only (and only when the opted-in pipeline's source matches its own
> rules): `e2e-smoke`, `e2e-visual-regression`.
> The full pipeline is **not** created automatically by an MR or a push (an MR automatically
> gets only the job `be-tests-mr` when it targets `ci`, #2671 R-3 (an MR into `main` gets no pipeline); a push to `ci` only the post-merge jobs), and GitLab is
> **not** configured to block merge on a pipeline
> (`only_allow_merge_if_pipeline_succeeds` is off) — so these gates are real
> evidence only when they actually ran at this MR head under `RUN_CI=true`.
> See `docs/devops-deployment/cicd-pipeline.md` §1.1 for the authoritative contract
> and `docs/conventions/README.md` §1/§3 for the canonical sources + deviation process.

### Repository CI status (final checklist)

- [ ] App repository: no full pipeline was auto-created (an MR into `ci` only gets `be-tests-mr`: record its verdict and
      `be-tests-mr-selection.json`); either an explicit `RUN_CI=true`
      pipeline ran at this exact head (evidence above), or this MR records **no**
      pipeline at all — never a missing/skipped/absent job represented as green.
- [ ] GitOps repositories (`ho-agentops-api`, `-worker`, `-browser-worker`, `-ui`):
      recorded as `pipeline_not_configured` (Auto DevOps OFF, empty `ci_config_path`,
      no CI definition path in the tree, zero pipeline history). No pipeline, job or
      pipeline ID may be requested, claimed or fabricated for them.
