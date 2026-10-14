"""D7 — the generic, config-driven ScoringPipeline (fetch → judge → aggregate → report).

A ``ScoringPipeline`` is driven ENTIRELY by the four config surfaces — Input
(:class:`~services.runtime.scoring.fetch.InputConfig`), Rubric
(:class:`~services.runtime.scoring.rubric.RubricConfig`), Output
(:class:`~services.runtime.scoring.report.OutputConfig`) and Model
(:class:`ModelConfig`, just the LLM ``tier``). It chains the Stage-1 building blocks:

    fetch_conversations(Input)                    # D5 — records (+ deterministic sampling)
      → evaluate_rubric(text, Rubric, tier=Model) # D3 — LLM judges per-step (config-built prompt)
      → aggregate(...)                            # D4 — DETERMINISTIC final score
      → build_score_row(...)                      # D6 — the qa_scores row shape
      → sink.write(rows) + aggregate_scores(...)  # D6 — persist + roll up by owner/group/intent

Nothing use-case specific lives here: the pharmacist chat is just an (Input, Rubric,
Output, Model) tuple. The MODEL is chosen purely by config via ``tier`` — flipping
``LLM_PROVIDER_STANDARD`` (ollama ↔ vLLM ↔ anthropic) needs NO code change (Stage-1
provider dispatch). ``evaluate_fn`` is injectable so a test can chain the whole
pipeline with a MOCKED judge (no LLM), and ``sink`` can be injected for the same.

Composer note (architecture-conformance): this pipeline REUSES the generic scoring
ops rather than minting a per-case builder. Wiring it as personas through the core
``op_to_agent``/``team_compose`` path is a THIN follow-up (Stage-3); the runnable
pipeline + a discoverable capability descriptor are delivered here WITHOUT touching
the core composer (so no risk to the composer invariants).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from .aggregate import aggregate
from .evaluate import evaluate_rubric
from .fetch import ConversationRecord, InputConfig, fetch_conversations
from .report import GroupAggregate, OutputConfig, ScoreRow, aggregate_scores, build_score_row, rows_to_csv
from .rubric import RubricConfig
from .sink import ScoreSink, make_sink

logger = logging.getLogger("agentops.scoring.pipeline")


@dataclass(frozen=True)
class ModelConfig:
    """The MODEL config surface — just the routing ``tier`` (light|standard|heavy). The
    concrete provider/base_url/model resolve from env per tier (config_infra), so a
    provider swap is config-only."""
    tier: str = "standard"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ModelConfig":
        return cls(tier=str((d or {}).get("tier", "standard")))

    def resolved(self) -> dict[str, str]:
        """The resolved ``{provider, base_url, model, api_key}`` for this tier (from
        config_infra) — used for the ``model`` provenance column and provider-swap proof."""
        from services.api.config import get_llm_tier_config

        return get_llm_tier_config(self.tier)


@dataclass(frozen=True)
class PipelineConfig:
    """The four config surfaces that fully define a scoring run."""
    input: InputConfig
    rubric: RubricConfig
    output: OutputConfig = field(default_factory=OutputConfig)
    model: ModelConfig = field(default_factory=ModelConfig)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PipelineConfig":
        return cls(
            input=InputConfig.from_dict(d["input"]),
            rubric=RubricConfig.from_dict(d["rubric"]),
            output=OutputConfig.from_dict(d.get("output") or {}),
            model=ModelConfig.from_dict(d.get("model") or {}),
        )


@dataclass(frozen=True)
class PipelineResult:
    """The outcome of a run: the persisted rows, the aggregate roll-ups keyed by each
    requested dimension, the rows-written count, and (optional) CSV text."""
    run_id: str
    rows: list[ScoreRow]
    aggregates: dict[str, list[GroupAggregate]]
    written: int
    csv: str | None = None


# The judge signature evaluate_fn must satisfy — mirrors evaluate_rubric's contract so
# the real judge is the default and a mock is a drop-in for tests.
EvaluateFn = Callable[..., dict[str, Any]]


class ScoringPipeline:
    """Runs the 4-config scoring chain. Construct with a :class:`PipelineConfig`, then
    :meth:`run`. All behaviour comes from the config; ``evaluate_fn`` / ``sink`` /
    ``service`` are injectable seams for tests + custom wiring."""

    def __init__(self, config: PipelineConfig) -> None:
        self.config = config

    def _judge(
        self, record: ConversationRecord, *, tier: str,
        evaluate_fn: EvaluateFn, service: Any,
    ) -> dict[str, Any]:
        return evaluate_fn(
            record.text, self.config.rubric, tier=tier,
            intent=record.intent, service=service,
        )

    def run(
        self,
        *,
        run_id: str,
        evaluate_fn: EvaluateFn | None = None,
        service: Any = None,
        sink: ScoreSink | None = None,
        dsn: str | None = None,
    ) -> PipelineResult:
        """Execute fetch → judge → aggregate → report for every fetched conversation.

        Args:
            run_id: the scoring-run id (stamped on every row; idempotency key).
            evaluate_fn: the judge (default :func:`evaluate_rubric`; inject a mock for
                a no-LLM test). Must return the ``evaluate_rubric`` dict shape.
            service: an injected LLMService (forwarded to the judge); ``None`` uses the
                shared gateway with the tier's configured provider.
            sink: an injected :class:`ScoreSink`; ``None`` builds one from OutputConfig.
            dsn: Postgres DSN override for a pg sink / pg fetch (else ``get_db_url()``).
        """
        cfg = self.config
        evaluate_fn = evaluate_fn or evaluate_rubric
        model_id = ""
        try:
            model_id = cfg.model.resolved().get("model", "")
        except Exception:  # noqa: BLE001 - provenance only; never fail the run on config read
            model_id = cfg.model.tier

        records = fetch_conversations(cfg.input, dsn=dsn)
        logger.info("scoring run %s: %d conversation(s) fetched", run_id, len(records))

        rows: list[ScoreRow] = []
        for rec in records:
            ev = self._judge(rec, tier=cfg.model.tier, evaluate_fn=evaluate_fn, service=service)
            result = aggregate(
                rubric=cfg.rubric,
                intent=ev["intent"],
                per_step=ev["per_step"],
                communication_deduction=ev.get("communication_deduction", 0.0),
                critical_pct=ev.get("critical_pct", 0.0),
                critical_reason=ev.get("critical_reason", ""),
            )
            rows.append(build_score_row(
                result,
                conversation_id=rec.id,
                rubric_id=cfg.rubric.id,
                owner=rec.owner,
                group_key=rec.group_key,
                model=model_id,
                run_id=run_id,
            ))

        the_sink = sink or make_sink(cfg.output, dsn=dsn)
        written = the_sink.write(rows)

        aggregates = {by: aggregate_scores(rows, by=by) for by in cfg.output.group_by}
        csv_text = rows_to_csv(rows) if cfg.output.csv_export else None
        return PipelineResult(run_id=run_id, rows=rows, aggregates=aggregates,
                              written=written, csv=csv_text)


# ── Capability descriptor (config — discoverable, generic) ────────────────────
# A lightweight, DATA descriptor so the platform can DISCOVER the QA-scoring
# capability (its config schema + entrypoint) WITHOUT a per-case builder and WITHOUT
# touching the core composer. Wiring it as personas via op_to_agent/team_compose is a
# thin Stage-3 follow-up; this descriptor is the discovery seam in the meantime.
CONVERSATION_QA_CAPABILITY: dict[str, Any] = {
    "id": "conversation_qa_scoring",
    "version": "1",
    "title": "Conversation/Document QA Scoring",
    "generic": True,
    "entrypoint": "services.runtime.scoring.pipeline:ScoringPipeline",
    "config_surfaces": {
        "input": "services.runtime.scoring.fetch:InputConfig",
        "rubric": "services.runtime.scoring.rubric:RubricConfig",
        "output": "services.runtime.scoring.report:OutputConfig",
        "model": "services.runtime.scoring.pipeline:ModelConfig",
    },
    "ops": ["fetch", "evaluate_rubric", "aggregate", "report"],
    "sink_table": "qa_scores",
    # D8 — the model×case bake-off / golden-calibration harness for this capability
    # (discoverable alongside the runnable pipeline; used to pick/validate a model
    # tier vs a human golden). Data-only reference — no composer coupling.
    "bakeoff_entrypoint": "services.runtime.ai.eval.qa_scoring_bakeoff:bake_off",
}

_CAPABILITIES: dict[str, dict[str, Any]] = {
    CONVERSATION_QA_CAPABILITY["id"]: CONVERSATION_QA_CAPABILITY,
}


def list_scoring_capabilities() -> list[dict[str, Any]]:
    """Discoverable scoring capabilities (config descriptors)."""
    return list(_CAPABILITIES.values())


def get_scoring_capability(cap_id: str) -> dict[str, Any] | None:
    """Look up a scoring capability descriptor by id."""
    return _CAPABILITIES.get(cap_id)


__all__ = [
    "ModelConfig", "PipelineConfig", "PipelineResult", "ScoringPipeline",
    "CONVERSATION_QA_CAPABILITY", "list_scoring_capabilities", "get_scoring_capability",
]
