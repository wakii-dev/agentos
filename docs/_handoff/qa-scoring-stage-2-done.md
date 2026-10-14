# QA Scoring — Stage 2 (Pipeline & team) DONE

> Feature: generic Conversation/Document QA scoring · Plan: `docs/plans/conversation-qa-scoring.html`
> SDD: `docs/design/conversation-qa-scoring.html` (Stage-2 sections appended)
> Scope delivered: **D5** (config-driven fetch + sampling) + **D6** (report/sink → `qa_scores` + aggregates + CSV) + **D7** (generic `ScoringPipeline` + capability descriptor).
> Reuses Stage-1 (untouched): `rubric.py`, `aggregate.py`, `evaluate.py` (`evaluate_rubric`/`score_conversation`), provider-agnostic `llm_service` + `config_infra.get_llm_tier_config`.

## Files changed / created

**Backend (scoring — D5/D6/D7)**
- `services/runtime/scoring/fetch.py` — NEW. `InputConfig` / `ConversationRecord` / `SamplingConfig` + xlsx & pg readers + deterministic sampling. (264 LOC)
- `services/runtime/scoring/report.py` — NEW. `ScoreRow` / `OutputConfig` / `GroupAggregate` + `build_score_row` + `aggregate_scores` + `rows_to_csv` (pure). (186 LOC)
- `services/runtime/scoring/sink.py` — NEW. `ScoreSink` / `PgScoreSink` (idempotent upsert) / `MemoryScoreSink` + `make_sink`. (142 LOC)
- `services/runtime/scoring/pipeline.py` — NEW. `ModelConfig` / `PipelineConfig` / `PipelineResult` / `ScoringPipeline` + capability descriptor. (213 LOC)
- `services/runtime/scoring/__init__.py` — export the D5/D6/D7 API.

**Migration**
- `services/runtime/migrations/qa_scores.py` — NEW. Idempotent `qa_scores` DDL.
- `services/runtime/migrations/__init__.py` — `_apply_qa_scores_postgres` wired into `_apply_all` (after fx results). Runs at pod boot + gated `migrate`.

**Tests**
- `services/tests/test_scoring_pipeline.py` — NEW. 14 tests (fetch+sampling determinism, report row/aggregate/CSV, memory-sink idempotency, pipeline E2E with mocked evaluate, provider-swap).

**Gitignored E2E harness (Stage-3 may fold into D8, then delete)**
- `tmp/qa_pipeline_e2e.py` — runs the pipeline over real cases via ollama qwen → PG `qa_scores`.

## qa_scores schema (Postgres)

```
qa_scores(
  id              BIGSERIAL PRIMARY KEY,
  run_id          TEXT NOT NULL DEFAULT '',
  conversation_id TEXT NOT NULL,
  rubric_id       TEXT NOT NULL,
  intent          TEXT NOT NULL DEFAULT '',
  total           NUMERIC NOT NULL DEFAULT 0,
  max_total       NUMERIC NOT NULL DEFAULT 0,
  per_step        JSONB NOT NULL DEFAULT '{}'::jsonb,   -- {step_id:{score,max,applicable,evidence}}
  critical_pct    NUMERIC NOT NULL DEFAULT 0,
  owner           TEXT NOT NULL DEFAULT '',
  group_key       TEXT NOT NULL DEFAULT '',
  model           TEXT NOT NULL DEFAULT '',
  created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
-- UNIQUE(run_id, conversation_id)  → the sink's ON CONFLICT idempotency key
-- indexes: owner, group_key, run_id
```
Idempotent (all `IF NOT EXISTS`); safe to re-run. `PgScoreSink.write` upserts on `(run_id, conversation_id)`.

## ScoringPipeline API + config shape

```python
from services.runtime.scoring import (
    InputConfig, OutputConfig, ModelConfig, PipelineConfig, ScoringPipeline, pharma_chat_v1,
)

cfg = PipelineConfig(
    input=InputConfig.from_dict({
        "source": "xlsx",                       # xlsx | pg (wired) ; s3 | api (NotImplemented stub)
        "conn":   {"path": "…/case thực tế.xlsx"},   # pg: {"dsn":…, "params":[…]}
        "query":  "",                            # pg only: the caller's own SELECT
        "fields": {"id":"session_id","text":"full_conversation",
                   "owner":"supporter_email","group":"team_leader_email"},
        "sampling": {"mode":"random","rate":0.6,"seed":42,"strata":""},  # census|random|stratified
    }),
    rubric=pharma_chat_v1(),                     # any RubricConfig (Stage-1)
    output=OutputConfig(sink="pg", table="qa_scores", group_by=["owner","intent"], csv_export=True),
    model=ModelConfig(tier="standard"),          # tier → provider/model via config_infra (env-swappable)
)
result = ScoringPipeline(cfg).run(run_id="run1", dsn=<pg-dsn>)          # real LLM via tier
# tests: .run(run_id=…, evaluate_fn=<mock>, sink=MemoryScoreSink())     # no LLM/DB
# result: PipelineResult(run_id, rows:list[ScoreRow], aggregates:{by:[GroupAggregate]}, written:int, csv:str|None)
```
Chain: `fetch_conversations(Input) → evaluate_rubric(text, Rubric, tier=Model) → aggregate() → build_score_row() → sink.write() + aggregate_scores()`.
Capability descriptor: `CONVERSATION_QA_CAPABILITY` / `list_scoring_capabilities()` / `get_scoring_capability(id)`.

## How to run — exit-gate evidence

**Gate 1 — compile + lint:** `py_compile` clean; `ruff check` clean; all new files ≤500 LOC (264/186/142/213).

**Gate 2 — unit (14 new; 30 with Stage-1, zero regression):**
```bash
export AGENTOPS_TEST_PG_URL="$(cat tmp/.test_pg_url)"   # kind PG via port-forward 5433
PYTHONPATH=. .venv/bin/python -m pytest \
  services/tests/test_scoring_aggregate.py services/tests/test_scoring_llm_dispatch.py \
  services/tests/test_scoring_pipeline.py -n0 -q          # 30 passed
```

**Gate 3 — E2E local (real ollama qwen → PG qa_scores, 6 real cases):**
```bash
export AGENTOPS_DB_URL="$(cat tmp/.test_pg_url)"
AGENTOPS_AI_SYNTHETIC_ONLY=false PYTHONPATH=. .venv/bin/python tmp/qa_pipeline_e2e.py
```
Sample output (run_id=e2e-03368c72, provider=openai_compat model=qwen3:30b-a3b-instruct-2507-q4_K_M).
NOTE: conversation ids + supporter emails below are REDACTED placeholders — the real
run scored 6 real customer cases whose ids/owners are PII (docs/requirements/ecom/**,
gitignored). Numbers preserved to show the score distribution; identities are synthetic.
```
conversation_id            owner                 intent        total  crit%
<conv-01>                  supporter1@example    tu_van_mua     0.50   50.0
<conv-02>                  supporter2@example    tu_van_mua     6.00    0.0
<conv-03>                  supporter3@example    hoi_chung     10.00    0.0
<conv-04>                  supporter4@example    hoi_chung      9.00    0.0
<conv-05>                  supporter5@example    tu_van_mua     5.00    0.0
<conv-06>                  supporter6@example    kiem_tra_don   8.00    0.0
=== AGGREGATE BY OWNER === (1 conversation each here; avg_max 10.00; supporter1 %critical=100)
aggregate() deterministic re-run: OK   ·   idempotent re-write: OK (still 6 rows)
```

**Gate 4 — provider swap config-only:** `test_provider_swap_is_config_only` + E2E header shows `ModelConfig(tier="standard").resolved()` flips openai_compat↔anthropic purely by `LLM_PROVIDER_STANDARD` env. No code change.

## Notes for Stage 3
- **Composer integration is intentionally deferred (thin follow-up).** Delivered a runnable `ScoringPipeline` + a DATA `CONVERSATION_QA_CAPABILITY` descriptor. Stage-3 may wire personas via `_agent_factory.op_to_agent` / `team_compose.compose_team_from_analysis` — READ `architecture-conformance.md §4` canonical refs first; do NOT mint a per-case builder.
- **D8 bake-off harness** can fold `tmp/qa_e2e.py` (Stage 1) + `tmp/qa_pipeline_e2e.py` (Stage 2) into `services/runtime/ai/eval/`, then delete both tmp files.
- **D9 helm ConfigMap** for tier endpoints (ollama→vLLM): set `LLM_PROVIDER_STANDARD` / `LLM_BASE_URL_STANDARD` / `LLM_MODEL_STANDARD` (+ `LLM_API_KEY_STANDARD` for vLLM auth). The pipeline needs no change.
- **s3/api fetch sources** are stubbed (`NotImplementedError`) — wire in Stage-3+ if a use case needs them.
- **PII / security (Stage-3 scan):** the case xlsx has real customer conversations + real `@fpt.com` supporter emails. `tmp/qa_pipeline_e2e.py` and `tmp/.test_pg_url` are gitignored; the case xlsx must stay OUT of git. No conversation text or keys are committed by this stage.
- **PG for tests/E2E:** kind cluster PG via port-forward `5433` → `tmp/.test_pg_url` (Stage-1 setup, still live).
