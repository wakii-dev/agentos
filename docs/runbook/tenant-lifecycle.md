# Tenant Lifecycle Runbook

## Overview

GDPR-compliant tenant onboarding and offboarding procedures for the AgentOps multi-tenant platform.

## Onboarding

### Prerequisites
- Signed contract with SLA terms
- Tenant ID agreed (lowercase, alphanumeric + hyphens, max 32 chars)
- Domain classification (retail, pharmacy, finance, external)

### Procedure

```bash
python scripts/tenant_onboard.py \
  --tenant-id <id> \
  --display-name "<Name>" \
  --domain <domain> \
  --rate-limit 200 \
  --dedicated-namespace  # optional: creates K8s namespace
```

The script performs:
1. Insert tenant config rows into `tenant_config` table
2. Create KMS key with alias `alias/agentops-{tenant_id}`
3. Create MinIO bucket `agentops-{tenant_id}-artifacts`
4. Create vector store namespace `{tenant_id}`
5. (Optional) Apply `infra/k8s/tenant-namespace-template.yaml`
6. Seed Keycloak realm with tenant-scoped roles
7. Log audit event `tenant.onboarded`

### Verification
```bash
# Check config exists
psql $AGENTOPS_DB_URL -c "SELECT * FROM tenant_config WHERE tenant_id='<id>'"

# Check MinIO bucket
mc ls minio/agentops-<id>-artifacts

# Check KMS key
aws kms describe-key --key-id alias/agentops-<id>
```

## Offboarding

### GDPR Compliance

Per GDPR Article 17 (Right to Erasure) and Article 20 (Data Portability):
1. **Export** all tenant data before deletion
2. **Erase** all PII and operational data
3. **Retain** only anonymized audit logs (legal basis: legitimate interest for 7 years)

### Procedure

```bash
python scripts/tenant_offboard.py \
  --tenant-id <id> \
  --export-path /tmp/tenant-export-<id>/  # data portability
  --confirm-erase  # required flag to proceed with deletion
```

The script performs:
1. **Export phase** (Data Portability):
   - Export all runs, steps, approvals, artifacts metadata to JSON
   - Export all MinIO artifacts to export path
   - Export tenant_config (non-secret values)
   - Export audit events (anonymized)
   - Generate manifest with checksums

2. **Erase phase** (Right to Erasure):
   - Delete all rows from `runs` where workspace matches tenant
   - Delete all `run_steps`, `approvals`, `artifacts` (cascade)
   - Delete `tenant_config` rows
   - Delete `tenant_cost_ledger` rows
   - Delete MinIO bucket and all objects
   - Delete vector store namespace
   - Schedule KMS key deletion (30-day window)
   - (Optional) Delete K8s namespace

3. **Audit phase**:
   - Log `tenant.offboarded` event (retained in anonymized audit)
   - Generate compliance certificate

### Verification
```bash
# Confirm no data remains
psql $AGENTOPS_DB_URL -c "SELECT COUNT(*) FROM tenant_config WHERE tenant_id='<id>'"
# Expected: 0

# Confirm export integrity
sha256sum -c /tmp/tenant-export-<id>/manifest.sha256
```

## Data Retention

| Data Type | Retention | Legal Basis |
|-----------|-----------|-------------|
| Operational data (runs, artifacts) | Until offboarding | Contract |
| Audit events (anonymized) | 7 years | Legitimate interest |
| Cost ledger (anonymized) | 5 years | Tax compliance |
| KMS key material | 30 days post-schedule | AWS minimum |
| Backups containing tenant data | 90 days max | Disaster recovery |

## Emergency: Tenant Data Breach

1. Isolate tenant: disable all API keys, revoke sessions
2. Assess scope: which data was accessed
3. Notify tenant within 72 hours (GDPR Article 33)
4. Notify DPA if high risk to individuals (GDPR Article 34)
5. Document in incident register
