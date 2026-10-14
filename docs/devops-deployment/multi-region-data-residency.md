# Multi-Region Data Residency Compliance

> **Audience:** Compliance Officers, Solutions Architects, Legal
> **Last updated:** 2026-05-23
> **Related:** ADR-0039, EU AI Act compliance (ws-3.1)

## Overview

AgentOps enforces data residency at the tenant level. Each tenant is bound to a region; data never leaves that region unless explicitly authorized.

## Regulatory Framework per Region

### Vietnam (VN)

| Regulation | Requirement | AgentOps Implementation |
|------------|-------------|------------------------|
| Cybersecurity Law (24/2018/QH14) | Data of VN users stored in Vietnam | Tenant region_code='vn'; Postgres primary in HCM |
| NHNN Circular 09 | Banking data in VN; no cross-border without approval | Dedicated namespace; no replication to non-VN regions for banking tenants |
| Decree 13/2023 | Personal data protection | Redaction policies per tenant; audit trail |

### EU (Frankfurt)

| Regulation | Requirement | AgentOps Implementation |
|------------|-------------|------------------------|
| GDPR Art. 44–49 | No transfer outside EU without adequacy decision or SCCs | region_code='eu'; no replication to non-EU regions |
| EU AI Act | High-risk AI system documentation | System cards + technical documentation per ws-3.1 |
| NIS2 | Incident reporting within 24h | Serious incident workflow integrated |
| Right to Erasure (Art. 17) | Delete personal data on request | AGENTOPS_GDPR_AUTO_PURGE=true; 90-day retention |

### Japan (JP)

| Regulation | Requirement | AgentOps Implementation |
|------------|-------------|------------------------|
| APPI | Consent for cross-border transfer | Tenant consent flag; no replication without opt-in |
| PDPA (Singapore, via edge) | Purpose limitation | Data classification per field |

### US

| Regulation | Requirement | AgentOps Implementation |
|------------|-------------|------------------------|
| CCPA | Consumer data rights (access, delete, opt-out) | Tenant data export + deletion API |
| HIPAA | PHI protection (with BAA) | Encryption at rest + in transit; audit logging |
| SOC2 | Security controls | Annual audit; controls mapped |

## Tenant-Region Binding

```sql
-- Each tenant has a region_code in tenant_config
SELECT tenant_id, region_code FROM tenant_config WHERE key = 'region_code';

-- Migration between regions requires:
-- 1. Legal review (data transfer impact assessment)
-- 2. Customer written consent
-- 3. Data migration during maintenance window
-- 4. Verification: no residual data in source region
-- 5. Audit log entry
```

## Data Flow Controls

1. **Ingress**: Geo-routing directs requests to correct region (CDN layer)
2. **Processing**: All computation happens in tenant's bound region
3. **Storage**: Postgres + MinIO + Redis all region-local
4. **Egress**: No cross-region data transfer without explicit tenant opt-in
5. **Replication**: Only within-region (primary → read replicas); cross-region replication is opt-in per tenant

## Audit & Compliance Verification

- Monthly: automated scan for cross-region data leakage
- Quarterly: compliance report per region (generated from audit logs)
- Annual: external audit (SOC2 for US; GDPR audit for EU)
- On-demand: data subject access request (DSAR) fulfillment < 30 days

## Incident: Data Residency Violation

If data is found outside its designated region:

1. **Contain**: Immediately delete data from wrong region
2. **Assess**: Determine scope (which tenants, which data)
3. **Notify**: Inform affected tenants within 72h (GDPR requirement)
4. **Report**: File with relevant authority if required (DPA for EU)
5. **Remediate**: Root cause analysis + preventive controls
6. **Document**: Update compliance report

## Cost Implications

`[DEFERRED-DATA]` — Real cost numbers pending cloud account provisioning.

| Region | Estimated Monthly (base) | Notes |
|--------|--------------------------|-------|
| VN | Baseline | FPT Cloud managed |
| JP | ~1.3x VN | GCP asia-northeast1 |
| EU | ~1.4x VN | GCP europe-west3 |
| US | ~1.2x VN | GCP us-east4 |
