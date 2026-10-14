# infra/certs — corporate CA trust material (TD-0054)

> **Do NOT commit the proxy CA here in normal operation.** The CA rotates ~every 6 months
> (a Tú, 2026-08-17), so it is delivered as a **Kubernetes ConfigMap `agentops-proxy-ca`**
> (or Vault→ESO) and mounted at runtime — rotation = update the ConfigMap + rolling restart,
> **no image rebuild, no git change**. See `docs/runbook/browser-tls-corporate-ca.md §4A` +
> `docs/runbook/recording-ca-trust-playbook.md`.

This directory exists only for the **§4B fallback** (bake into image) — used ONLY if a
ConfigMap mount is impossible. If you must use it, drop `fpt-proxy-ca.crt` here and verify:
- **Public certificate only** (`-----BEGIN CERTIFICATE-----`). NEVER a private key —
  `grep -c "PRIVATE KEY" fpt-proxy-ca.crt` must print `0`.
- Extract + verify: runbook `§3`. Accept the rebuild-on-rotation downside first.

