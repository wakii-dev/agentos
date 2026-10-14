"""Generic Conversation/Document QA scoring (config-driven, reusable).

Public API:
    RubricConfig / RubricStep / RubricPenalty — the rule config surface (data).
    aggregate() / ScoreResult / StepScore     — deterministic score arithmetic.
    pharma_chat_v1()                          — seed fixture rubric.

The LLM judge (:mod:`evaluate`) produces per-step scores + flags that
:func:`aggregate` turns into a final deterministic score. See
docs/plans/conversation-qa-scoring.html.
"""
from __future__ import annotations

from .aggregate import ScoreResult, StepScore, aggregate
from .evaluate import EvaluateParseError, evaluate_rubric, score_conversation
from .fetch import (
    ConversationRecord,
    FetchConfigError,
    InputConfig,
    SamplingConfig,
    fetch_conversations,
    sample_records,
)
from .images import extract_image_urls
from .pipeline import (
    CONVERSATION_QA_CAPABILITY,
    ModelConfig,
    PipelineConfig,
    PipelineResult,
    ScoringPipeline,
    get_scoring_capability,
    list_scoring_capabilities,
)
from .report import (
    GroupAggregate,
    OutputConfig,
    ScoreRow,
    aggregate_scores,
    build_score_row,
    rows_to_csv,
)
from .rubric import RubricConfig, RubricPenalty, RubricStep, pharma_chat_v1, pharma_chat_ai_v2
from .sink import MemoryScoreSink, PgScoreSink, ScoreSink, make_sink

__all__ = [
    "RubricConfig", "RubricStep", "RubricPenalty", "pharma_chat_v1", "pharma_chat_ai_v2",
    "aggregate", "ScoreResult", "StepScore",
    "evaluate_rubric", "score_conversation", "EvaluateParseError",
    # D5 — fetch + sampling
    "ConversationRecord", "InputConfig", "SamplingConfig", "FetchConfigError",
    "fetch_conversations", "sample_records",
    # V1 (Stage-4 vision) — image url extraction
    "extract_image_urls",
    # D6 — report + sink
    "ScoreRow", "GroupAggregate", "OutputConfig",
    "build_score_row", "aggregate_scores", "rows_to_csv",
    "ScoreSink", "MemoryScoreSink", "PgScoreSink", "make_sink",
    # D7 — pipeline + capability
    "ModelConfig", "PipelineConfig", "PipelineResult", "ScoringPipeline",
    "CONVERSATION_QA_CAPABILITY", "list_scoring_capabilities", "get_scoring_capability",
]
