"""Public, redacted Pydantic contracts for ER-3 questions and answers."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MaskedValue(BaseModel):
    display: str
    masked: Literal[True] = True


class QuestionField(BaseModel):
    name: str
    label: str
    type: str


class MaskedCandidate(BaseModel):
    entity_id: str
    display: str
    masked: Literal[True] = True


class QuestionEntity(BaseModel):
    source_entity_id: str


class QuestionItem(BaseModel):
    question_id: str
    version: int = Field(ge=1)
    kind: Literal["field_verification", "entity_mapping"]
    step_id: str
    field: QuestionField | None = None
    entity: QuestionEntity | None = None
    offered_value: MaskedValue | None = None
    candidates: list[MaskedCandidate] = Field(default_factory=list)
    reason_code: str
    allowed_actions: list[str]
    state: Literal[
        "open", "answered", "applying", "resolved", "failed", "superseded",
        "unknown", "kept_separate", "deferred",
    ]


class QuestionCounts(BaseModel):
    open: int = 0
    applying: int = 0
    resolved: int = 0
    failed: int = 0


class QuestionsResponse(BaseModel):
    run_id: str
    status: Literal["available", "not_available"]
    reason: Literal["not_requested", "legacy_run", "no_reconciliation"] | None = None
    items: list[QuestionItem] = Field(default_factory=list)
    counts: QuestionCounts = Field(default_factory=QuestionCounts)
    next_cursor: str | None = None


class _AnswerBase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str = Field(min_length=1, max_length=200)
    question_version: int = Field(ge=1)
    comment: str | None = Field(default=None, max_length=1000)


class AcceptOfferedAnswer(_AnswerBase):
    action: Literal["accept_offered"]


class ProvideValueAnswer(_AnswerBase):
    action: Literal["provide_value"]
    value: Any


class MarkUnknownAnswer(_AnswerBase):
    action: Literal["mark_unknown"]


class DeferAnswer(_AnswerBase):
    action: Literal["defer"]


class MapEntityAnswer(_AnswerBase):
    action: Literal["map"]
    target_entity_id: str = Field(min_length=1, max_length=200)


class KeepSeparateAnswer(_AnswerBase):
    action: Literal["keep_separate"]


Answer = Annotated[
    AcceptOfferedAnswer | ProvideValueAnswer | MarkUnknownAnswer | DeferAnswer |
    MapEntityAnswer | KeepSeparateAnswer,
    Field(discriminator="action"),
]


class AnswersRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=200)
    answers: list[Answer] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_questions(self) -> "AnswersRequest":
        ids = [answer.question_id for answer in self.answers]
        if len(ids) != len(set(ids)):
            raise ValueError("answers must contain each question_id at most once")
        return self


class AnswersAcceptedResponse(BaseModel):
    resolution_id: str
    status: Literal["queued"] = "queued"
    accepted_question_ids: list[str]
