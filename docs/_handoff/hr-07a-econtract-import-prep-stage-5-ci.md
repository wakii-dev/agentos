# hr-07a-econtract-import-prep — Stage 5 (CI) status, 2026-11-12

> Spec `docs/specs/hr-07a-econtract-import-prep.html` · MR !436 (code), !440 (RAI 1.1.0 signed), ADR-0105 · aegis !165.

## Where the CI Portal runs
`https://ci-agentos.frt.vn` is the **dev EKS** env since 2026-11-11 (`scripts/lib/dev-eks.sh`, GitLab #1996). It is deployed by the GitLab job `deploy-eks` on every push to `ci` (`scripts/ci/deploy-eks.sh`). The Jenkins job `oneclickv4-build-ci` / Rancher cluster `agentos-ci` no longer serves the Portal (no bff/ui pods, Temporal down there); builds sent there do not reach users.

## State seen through the Portal API (GET only, tenant long_chau)
- Pipeline 56789 (`757faff8`) deployed `dev-757faff82e16` to EKS (success).
- Library on long_chau: `mcp_lc_inside_hr_get_employee_profiles_by_codes@1.0.0` published; `uploaded_table_intake@1.2.0` and `comment_staleness@1.4.1` installed (06:19:59) but **not published** (no gate signature; current stays 1.1.0 / 1.3.0) ⇒ `hr-h5-labor-contract-review` waits for its library ⇒ `wf_hr_07a.long_chau` not installed; the old `wf_hr_07.long_chau` is still published.
- Probable cause: the pack-sync pass that installed `library-table` was stopped by the next rollout (06:20), and the new pod's pass found the advisory lock still held. A new deploy runs a fresh pass.

## Open
- Generic debt: a pack-sync pass cut by a rollout is not retried until the next deploy.
- Before running on CI: aegis !165 merged + delivered; 6 stored synthetic files saved on the workflow (owner/admin).
