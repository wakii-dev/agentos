# Domain packs

Built-in packs ship **inside the image** at
`services/runtime/domain_packs/builtin/*.json` (so they're always present and
applied on boot). See `docs/specs/domain-pack-onboarding.html`.

This directory is the **optional external mount** for ops-added packs in a
deployed cluster: mount a ConfigMap of `*.json` here and point the app at it via
`AGENTOPS_DOMAIN_PACKS_DIR` (config). Packs found here are applied in addition to
the built-ins (same slug → built-in wins; both are idempotent/seed-only anyway).

To add a pack: drop `<slug>.json`, then run
`python -m scripts.onboard_domain_pack <slug>` (applies DB half + prints the
code-half checklist: VALID_ROLES, Keycloak realm roles/groups, domain_detected enum).

## Onboarding a pack onto a LIVE cluster (one command)

After the code half is merged + the image deployed, run:

```bash
scripts/bootstrap_domain_pack.sh <slug> --local   # kind cluster
scripts/bootstrap_domain_pack.sh <slug>           # prod/staging: KC_URL,
                                                  # KC_ADMIN_USER, KC_ADMIN_PASSWORD,
                                                  # KC_REALM env (CI secrets)
```

It (1) upserts the pack's Keycloak realm roles + 1:1 groups (additive — never
touches clients/users/secrets), (2) GATES on the deployed API image shipping the
pack + its VALID_ROLES code half, (3) runs `onboard_domain_pack` inside the API
pod, and (4) verifies BOTH halves fail-closed (`scripts/verify_domain_pack.py`).
Idempotent — re-running is a no-op + verify. `--verify-only` audits without
writing; `--kc-only`/`--db-only` split the halves. The worked example is the
`ecommerce` pack (`docs/specs/ecommerce-domain-pack.html`).
