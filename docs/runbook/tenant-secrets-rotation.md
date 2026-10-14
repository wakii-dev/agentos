# Tenant Secrets Rotation Runbook

## Overview

Each tenant has an isolated KMS key namespace for encrypting secrets stored in `tenant_config` (where `secret = true`). This runbook covers rotation procedures.

## Architecture

```
┌─────────────┐     ┌──────────────────┐     ┌─────────────────┐
│ tenant_config│────▶│ KMS Key per      │────▶│ Encrypted value │
│ (secret=true)│     │ tenant namespace  │     │ in DB column    │
└─────────────┘     └──────────────────┘     └─────────────────┘
```

### Key Namespace Pattern

- Key alias: `alias/agentops-{tenant_id}`
- Key policy: only the AgentOps API service account can Encrypt/Decrypt
- Rotation: AWS KMS automatic annual rotation enabled; manual rotation on-demand

## Procedures

### 1. Scheduled Rotation (Automatic)

KMS automatic key rotation is enabled for all tenant keys. AWS rotates the backing key material annually. No action required — old ciphertexts remain decryptable.

### 2. Manual Rotation (On-Demand)

Trigger: security incident, employee offboarding, compliance audit.

```bash
# 1. Create new key version
aws kms create-key --description "agentops-{TENANT_ID} rotated $(date +%Y%m%d)"

# 2. Update alias to point to new key
aws kms update-alias \
  --alias-name alias/agentops-{TENANT_ID} \
  --target-key-id <new-key-id>

# 3. Re-encrypt all secrets for this tenant
python scripts/tenant_rotate_secrets.py --tenant-id {TENANT_ID}

# 4. Verify
python scripts/tenant_rotate_secrets.py --tenant-id {TENANT_ID} --verify-only
```

### 3. Tenant Offboarding (Key Deletion)

Per GDPR Article 17, schedule key deletion after data export:

```bash
# Schedule deletion (30-day waiting period)
aws kms schedule-key-deletion \
  --key-id <key-id> \
  --pending-window-in-days 30

# Remove alias
aws kms delete-alias --alias-name alias/agentops-{TENANT_ID}
```

## Access Control

| Role | KMS Permission |
|------|---------------|
| AgentOps API SA | `kms:Encrypt`, `kms:Decrypt`, `kms:GenerateDataKey` |
| Platform Admin | `kms:CreateKey`, `kms:ScheduleKeyDeletion`, `kms:UpdateAlias` |
| Tenant Admin | None (secrets managed via API only) |

## Monitoring

- CloudWatch alarm: `KMSKeyPendingDeletion` → PagerDuty
- Grafana panel: decrypt error rate per tenant (indicates key issue)
- Audit: all KMS calls logged to CloudTrail

## Emergency: Compromised Key

1. **Immediately** disable the key: `aws kms disable-key --key-id <id>`
2. Create replacement key + update alias
3. Re-encrypt all tenant secrets
4. Investigate: audit CloudTrail for unauthorized Decrypt calls
5. Notify tenant per SLA (within 4 hours for P1)
