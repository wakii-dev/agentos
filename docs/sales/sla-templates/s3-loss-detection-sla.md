# SLA Template — S3 Loss Detection

| Metric | Target | Measurement | Penalty |
|--------|--------|-------------|---------|
| Uptime | 99.5% | Monthly | 5% credit per 0.1% below |
| Detection latency | < 24 hours | P95 | 2% credit if exceeded |
| False positive rate | < 20% | Monthly | Model tuning within 2 weeks |
| Coverage | ≥ 90% transaction types | Quarterly audit | Gap remediation within 30 days |
| Alert resolution time | < 48 hours | P90 | Escalation support |
| Support response | < 4 hours (business) | P90 | Escalation path defined |
| Scheduled maintenance | ≤ 4 hours/month | Pre-notified 48h | Not counted against uptime |
