# SLA Template — S1 Financial Reconciliation

| Metric | Target | Measurement | Penalty |
|--------|--------|-------------|---------|
| Uptime | 99.5% | Monthly | 5% credit per 0.1% below |
| Processing latency (100K txn) | < 30 min | P95 | 2% credit if exceeded 3+ times/month |
| Match accuracy | ≥ 98% | vs. manual baseline | Remediation within 5 business days |
| Exception resolution | < 4 hours | P90 | Escalation to dedicated support |
| Data freshness | ≤ 1 business day | Portal fetch | Best-effort (external dependency) |
| Support response | < 4 hours (business) | P90 | Escalation path defined |
| Scheduled maintenance | ≤ 4 hours/month | Pre-notified 48h | Not counted against uptime |
