# cowork-release-pipeline — stage 2, T-6 done (DevOps docs, macOS ci via Jenkins)

## Files (docs only; no script, Jenkinsfile, spec or ADR touched)
- `docs/devops-deployment/cowork-release-pipeline.md`: new part A (job `cowork-release-ci`: triggers, stages 1-5, parameters, agents and labels, credentials/Vault by name, env vars, feed prefixes, bridge, rollback, retire-old-key conditions, error-code table, open questions). Windows content kept as part B; the ci row of the channel table no longer says `updater_not_configured`.
- `docs/devops-deployment/cowork-updates-runbook.md`: section 2 states macOS ci is released only through Jenkins, no manual macOS command; macOS runner row now the Jenkins agent; the `updater_not_configured` line fixed (ci already has a pubkey, verified in `apps/cowork/release-channels/ci.json`); section 3 "do not rotate casually" now points to bridge.
- `docs/devops-deployment/cowork-release-d2-d3-guide.md`: section 2 rewritten to the real Jenkinsfile (macOS on `MacStudio-iOS-Agent`, Linux for the rest); new section 3 key rotation via bridge; stale `updater_not_configured` lines fixed.

## Open and unverified (written as open in the docs, not guessed)
- OQ-15 Linux label (Jenkinsfile uses `linux`), Docker, Vault/S3 reach. OQ-16 notary credential packaging. OQ-17/18 which agent process/user is `MacStudio-iOS-Agent`, shared lock name. OQ-11/12 new feed route and Vault path (proposed names). OQ-13 evidence to retire the old key (not measurable today).
- Mac facts (2026-11-20, read-only, from the task brief, not re-checked by me): Developer ID cert for 44KB27KZ38 installed; Rust/Node/minisign missing; CLT/notarytool/stapler present.
- Vault key names inside `s3-release` follow the Jenkinsfile; D confirms (D-6).
- Error-code table taken from stage-1 handoffs T-2/T-3 and the Jenkinsfile; not run against a real Jenkins.

## Exit gate (run)
- `git grep -n 'hiện báo .updater_not_configured.' -- docs/devops-deployment`: empty (rc=1).
- `git grep -n -e '--channel ci' -- docs/devops-deployment/cowork-updates-runbook.md | grep -v -e '--windows-artifact' -e '--dry-run'`: empty.
- `git grep`/grep `COWORK_RELEASE_MODE=bridge` in docs/devops-deployment: hits in all 3 docs.
- `bash scripts/secret-scan.sh <3 docs>`: BLOCK=0 WARN=0, CLEAN.
