-- CASAN WS 1.6 — business_outcomes table for outcome-based KPI tracking.
-- Idempotent: uses IF NOT EXISTS.

CREATE TABLE IF NOT EXISTS business_outcomes (
    id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL DEFAULT 'default',
    domain_pack TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value NUMERIC NOT NULL,
    unit TEXT NOT NULL DEFAULT '',
    period_start TIMESTAMPTZ NOT NULL,
    period_end TIMESTAMPTZ NOT NULL,
    captured_at TIMESTAMPTZ DEFAULT NOW(),
    captured_by_worker_id TEXT,
    source_run_id TEXT,
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_business_outcomes_tenant ON business_outcomes(tenant_id);
CREATE INDEX IF NOT EXISTS idx_business_outcomes_domain ON business_outcomes(domain_pack);
CREATE INDEX IF NOT EXISTS idx_business_outcomes_metric ON business_outcomes(metric_name);
CREATE INDEX IF NOT EXISTS idx_business_outcomes_period ON business_outcomes(period_start, period_end);
