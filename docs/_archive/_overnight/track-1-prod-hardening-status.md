# Track 1 — Production Hardening

**Owner:** track-1-prod-hardening agent  
**Started:** 2026-05-17T22:54:50+07:00  
**Last update:** 2026-05-17T23:10:00+07:00  

## Progress

- [x] 1. CORS strict policy — `b67381d`
- [x] 2. JWT iss/aud strict validation — `8db87c8`
- [x] 3. HPA + PDB — `baada99`
- [x] 4. NetworkPolicy — `acea595`
- [x] 5. Worker HTTP probe — `d7367ac`
- [x] Tests — `3d54fb1`
- [x] Docs/audit/plan update — `fa7757b`

## Blockers

None.

## Assumptions

- HPA/PDB numeric thresholds (CPU 70%, mem 80%, min 2, max 5, PDB minAvailable 1) are marked "TBD: SRE confirm via load test" in values.yaml comments.
- Worker health probe port 9101 is not exposed via Service (internal only for kubelet probes).
- NetworkPolicy uses `kubernetes.io/metadata.name` label selector for namespace matching (standard in K8s 1.22+).

## Open questions for PM

- HPA thresholds need SRE load-test validation before production rollout.
- CORS allowed origins in production: currently set to `https://agentops.test` — confirm actual production domain.

## Status: DONE

## Sprint progress: was 60% → now 100%.
