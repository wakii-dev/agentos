"""Synthetic golden pack: load the YAML, seed a DB, mock the LLM (T-8, T-18).

Companion of :mod:`.kb_golden_synth` (which runs + scores). Split out so each
file stays inside the 500-LOC guardrail and so the two concerns can be read
apart: *what the world looks like* (here) vs *what the assistant did with it*.

Three things live here:

:class:`Pack`
    The fixture directory parsed into dataclasses. Pure data — no DB, no model —
    so the test can assert on the pack itself (every case kind present, no real
    data markers) without touching Postgres.

:func:`seed`
    Materialises the pack into a real connection through the **production**
    ingest path: ``KnowledgeIngestor.ingest_document`` → ``extract_doc_date`` →
    ``store_doc_date`` → ``apply_date_supersede``, in that order and in the
    fixture's document order. That order is the point: it is what the Temporal
    ingest activity does (``activities/kb_ingest``), so the supersede and
    conflict cases are produced by the real generic machinery rather than by a
    test writing ``kb_conflict`` rows by hand.

:class:`DeterministicComposer`
    The LLM double, installed at the SAME seam the cascade uses in production
    (``LLMService.complete_stream``). It parses the ``<kb_chunk id="…">`` blocks
    out of the prompt it was handed and replies with a VERBATIM excerpt of the
    top passage plus its ``[c:<id>]`` marker, so the real deterministic verifier
    (``kb_answer_verify``) runs and accepts for the right reason — grounding is
    still being proved, only the prose generation is removed. It also stubs the
    R-29 rewrite (a second, independent model call) to a no-op, because a
    follow-up turn must not depend on a provider.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import yaml

from .kb_golden_synth_parse import parsed_markdown, source_file
from .kb_golden_synth_split import cases_filename

#: The fixture directory shipped with the repo (tracked, synthetic only).
DEFAULT_PACK_DIR = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "kb_golden_synth"
)

COLLECTION = "policy"

#: Question SHAPES a pack may measure (T-1 / R-22). A pack that sets ``shape`` on
#: a case or a retrieval row is a *benchmark* pack: the shape is the bucket its
#: numbers are reported in (``gate_report``'s ``by_shape``), so a typo would
#: silently invent a bucket — hence the closed vocabulary, validated on load.
#: Five are LENGTH buckets from the real chat-log distribution; the rest failed independently of length.
QUESTION_SHAPES = (
    "terse", "short", "medium", "long", "narrative",       # length buckets
    "no_diacritics", "abbreviation", "synonym", "paraphrase",
    "followup", "excel_row", "cross_topic",
)

#: R-22 case LABELS — what the corpus can HONESTLY do with the question. This is
#: what makes a fair false-refusal number possible: a refusal on a
#: ``content_gap`` / ``out_of_scope`` / ``transactional`` question is correct
#: behaviour and must never be counted as a retrieval defect (rules.md §7.2).
#: A shape-carrying case must use one of these as its ``kind``.
CASE_LABELS = ("answerable", "content_gap", "out_of_scope", "transactional",
               "needs_clarify", "greeting")

#: Chunk blocks in the composer prompt (``kb_answer_prompt.build_context_block``).
_CHUNK_RE = re.compile(
    r'<kb_chunk id="(?P<id>\d+)"[^>]*>\n(?P<text>.*?)\n</kb_chunk>', re.DOTALL)


# ── pack ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ScopeSpec:
    key: str
    tenant: str
    business_unit: str | None
    label: str
    aliases: tuple[str, ...] = ()
    departments: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocSpec:
    key: str
    tenant: str
    title: str
    doc_code: str
    scopes: tuple[str, ...]
    markdown: str
    audience: tuple[dict[str, Any], ...] = ({"kind": "all"},)
    owner_contact: str = ""


@dataclass(frozen=True)
class TurnSpec:
    question: str
    chosen_scope: str | None = None
    expect: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CaseSpec:
    id: str
    kind: str
    tenant: str
    user: str
    turns: tuple[TurnSpec, ...]
    groups: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    departments: tuple[str, ...] = ()
    #: Benchmark packs only: one of :data:`QUESTION_SHAPES` (empty = not measured
    #: per shape). When set, ``kind`` must be one of :data:`CASE_LABELS`.
    shape: str = ""


@dataclass(frozen=True)
class RetrievalSpec:
    id: str
    tenant: str
    question: str
    gold_document: str
    gold_contains: str
    scope: str | None = None
    groups: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    shape: str = ""


@dataclass(frozen=True)
class IntentSpec:
    tenant: str
    intent: str
    text: str


@dataclass(frozen=True)
class Pack:
    scopes: tuple[ScopeSpec, ...]
    documents: tuple[DocSpec, ...]
    cases: tuple[CaseSpec, ...]
    retrieval: tuple[RetrievalSpec, ...]
    intent_examples: tuple[IntentSpec, ...]

    @property
    def tenants(self) -> tuple[str, ...]:
        return tuple(sorted({s.tenant for s in self.scopes}))

    @property
    def case_kinds(self) -> tuple[str, ...]:
        return tuple(sorted({c.kind for c in self.cases}))


def _tuple(raw: Any) -> tuple[str, ...]:
    return tuple(str(x) for x in (raw or ()))


def _read(path: Path, key: str) -> list[dict[str, Any]]:
    """One YAML list, failing LOUD on a typo instead of silently running empty."""
    if not path.is_file():
        raise FileNotFoundError(f"golden pack file missing: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = data.get(key)
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path.name}: expected a non-empty '{key}:' list")
    return [dict(r) for r in rows]


def load_pack(pack_dir: Path | str = DEFAULT_PACK_DIR, *, split: str = "") -> Pack:
    """Parse the fixture directory. Validates every cross-reference by key.

    ``split`` picks WHICH case file is read — ``""``/``"cases"`` = ``cases.yaml``,
    ``"heldout"`` = ``heldout.yaml``. Scopes and documents are shared by every
    split on purpose (see :mod:`.kb_golden_synth_split`)."""
    base = Path(pack_dir)
    cases_path = base / cases_filename(split)
    scopes = tuple(
        ScopeSpec(
            key=str(row["key"]), tenant=str(row["tenant"]),
            business_unit=row.get("business_unit") or None,
            label=str(row["label"]), aliases=_tuple(row.get("aliases")),
            departments=_tuple(row.get("departments")),
        )
        for row in _read(base / "scopes.yaml", "scopes")
    )
    documents = tuple(
        DocSpec(
            key=str(row["key"]), tenant=str(row["tenant"]), title=str(row["title"]),
            doc_code=str(row["doc_code"]), markdown=parsed_markdown(row["markdown"]),
            scopes=_tuple(row["scopes"]), owner_contact=str(row.get("owner_contact") or ""),
            audience=tuple(row.get("audience") or [{"kind": "all"}]),
        )
        for row in _read(base / "documents.yaml", "documents")
    )
    raw_cases = _read(cases_path, "cases")
    cases = tuple(
        CaseSpec(
            id=str(row["id"]), kind=str(row["kind"]), tenant=str(row["tenant"]),
            user=str(row["user"]), groups=_tuple(row.get("groups")),
            roles=_tuple(row.get("roles")), departments=_tuple(row.get("departments")),
            shape=str(row.get("shape") or ""),
            turns=tuple(
                TurnSpec(question=str(t["question"]),
                         chosen_scope=t.get("chosen_scope") or None,
                         expect=dict(t.get("expect") or {}))
                for t in row["turns"]
            ),
        )
        for row in raw_cases
    )
    cases_doc = yaml.safe_load(cases_path.read_text(encoding="utf-8")) or {}
    retrieval = tuple(
        RetrievalSpec(
            id=str(row["id"]), tenant=str(row["tenant"]), question=str(row["question"]),
            gold_document=str(row["gold"]["document"]),
            gold_contains=str(row["gold"]["contains"]),
            scope=row.get("scope") or None, groups=_tuple(row.get("groups")),
            roles=_tuple(row.get("roles")), shape=str(row.get("shape") or ""),
        )
        for row in (cases_doc.get("retrieval") or [])
    )
    intents = tuple(
        IntentSpec(tenant=str(row["tenant"]), intent=str(row["intent"]),
                   text=str(row["text"]))
        for row in (cases_doc.get("intent_examples") or [])
    )
    _validate(Pack(scopes, documents, cases, retrieval, intents))
    return Pack(scopes, documents, cases, retrieval, intents)


def _validate(pack: Pack) -> None:
    """Fail loud on a dangling key — a silent typo would weaken the gate."""
    scope_keys = {s.key for s in pack.scopes}
    doc_keys = {d.key for d in pack.documents}
    for doc in pack.documents:
        unknown = set(doc.scopes) - scope_keys
        if unknown:
            raise ValueError(f"document {doc.key}: unknown scope key(s) {sorted(unknown)}")
    for case in pack.cases:
        if case.shape and case.shape not in QUESTION_SHAPES:
            raise ValueError(f"case {case.id}: unknown shape {case.shape!r}")
        if case.shape and case.kind not in CASE_LABELS:
            raise ValueError(
                f"case {case.id}: a shape-carrying case needs kind ∈ {CASE_LABELS}, "
                f"got {case.kind!r}")
        for index, turn in enumerate(case.turns):
            refs = {turn.chosen_scope} if turn.chosen_scope else set()
            refs |= {turn.expect.get("scope")} | set(turn.expect.get("scope_options") or ())
            unknown = {r for r in refs if r} - scope_keys
            if unknown:
                raise ValueError(
                    f"case {case.id} turn {index}: unknown scope key(s) {sorted(unknown)}")
            bad_docs = set(turn.expect.get("citations_from") or ()) - doc_keys
            bad_docs |= set(turn.expect.get("cites_all") or ()) - doc_keys
            if bad_docs:
                raise ValueError(
                    f"case {case.id} turn {index}: unknown document key(s) {sorted(bad_docs)}")
    for row in pack.retrieval:
        if row.gold_document not in doc_keys:
            raise ValueError(f"retrieval {row.id}: unknown document key {row.gold_document}")
        if row.shape and row.shape not in QUESTION_SHAPES:
            raise ValueError(f"retrieval {row.id}: unknown shape {row.shape!r}")
    if not pack.retrieval:
        raise ValueError("cases.yaml: expected a non-empty 'retrieval:' list")


# ── seeding ──────────────────────────────────────────────────────────────────


@dataclass
class Seeded:
    """Database ids of the materialised pack, keyed by fixture key."""

    scope_ids: dict[str, int] = field(default_factory=dict)
    document_ids: dict[str, int] = field(default_factory=dict)
    scope_labels: dict[str, str] = field(default_factory=dict)
    #: ``{document_key: {status, doc_date, superseded}}`` — the ingest outcome.
    document_state: dict[str, dict[str, Any]] = field(default_factory=dict)
    conflicts: list[int] = field(default_factory=list)

    def scope_key_of(self, scope_id: int | None) -> str | None:
        if scope_id is None:
            return None
        for key, value in self.scope_ids.items():
            if value == int(scope_id):
                return key
        return None


def _insert_scope(conn: Any, spec: ScopeSpec) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label, aliases, "
            "    source_department_codes) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label, aliases = EXCLUDED.aliases, "
            "    source_department_codes = EXCLUDED.source_department_codes "
            "RETURNING id",
            (spec.tenant, spec.business_unit, spec.label, list(spec.aliases),
             list(spec.departments)),
        )
        return int(cur.fetchone()["id"])


def _insert_intent_example(conn: Any, spec: IntentSpec) -> None:
    """Seed one T0 router example.

    The text is stored NORMALISED (``kb_query_norm``) because the router embeds
    ``turn.search_question``, which is the normalised question — seeding the raw
    form would silently miss by a token.
    """
    import json

    from services.runtime.ai.kb_query_norm import normalize_query
    from services.runtime.knowledge.ingest import _embed_text

    text = normalize_query(spec.text)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example (tenant_id, intent, text, embedding) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (spec.tenant, spec.intent, text,
             json.dumps(_embed_text(text, kind="query"))),
        )


def _document_state(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.status, d.doc_date, d.doc_date_kind FROM kb_document d "
            "JOIN kb_collection c ON c.id = d.collection_id "
            "WHERE d.id = %s AND c.tenant_id = %s", (int(document_id), tenant_id))
        row = cur.fetchone()
    if row is None:
        return {}
    date_value = row.get("doc_date")
    return {
        "status": row.get("status"),
        "doc_date": date_value.isoformat() if date_value else None,
        "doc_date_kind": row.get("doc_date_kind") or None,
    }


def seed(conn: Any, pack: Pack) -> Seeded:
    """Materialise ``pack`` into ``conn`` through the production ingest path."""
    from services.runtime.knowledge.doc_dates import extract_doc_date
    from services.runtime.knowledge.ingest import KnowledgeIngestor
    from services.runtime.knowledge.supersede import apply_date_supersede, store_doc_date

    out = Seeded()
    for spec in pack.scopes:
        out.scope_ids[spec.key] = _insert_scope(conn, spec)
        out.scope_labels[spec.key] = spec.label
    for intent in pack.intent_examples:
        _insert_intent_example(conn, intent)
    conn.commit()

    for doc in pack.documents:
        result = KnowledgeIngestor(conn, doc.tenant).ingest_document(
            collection_name=COLLECTION, markdown=doc.markdown, title=doc.title,
            scope_ids=[out.scope_ids[k] for k in doc.scopes],
            audience=[dict(a) for a in doc.audience], doc_code=doc.doc_code,
            owner_contact=doc.owner_contact,
            **source_file(doc.key, doc.title, doc.markdown),   # TD-0540
        )
        document_id = int(result["document_id"])
        out.document_ids[doc.key] = document_id
        # Same order as ``activities/kb_ingest``: the date is extracted and stored
        # AFTER the document is ready, then versions are ordered by it (R-27).
        store_doc_date(conn, document_id, extract_doc_date(doc.markdown))
        applied = apply_date_supersede(conn, doc.tenant, document_id)
        out.conflicts.extend(int(c) for c in applied.get("conflict_ids") or ())
        conn.commit()

    for doc in pack.documents:
        out.document_state[doc.key] = _document_state(
            conn, doc.tenant, out.document_ids[doc.key])
    return out


def chunk_with(conn: Any, document_id: int, needle: str) -> int | None:
    """Id of the chunk of ``document_id`` that actually carries ``needle``.

    The retrieval golden is graded on THIS chunk, not on the document: citing a
    policy's preamble is not the same as finding the figure (same reasoning as
    ``test_kb_answer_cascade._chunk_with``).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM kb_chunk WHERE document_id = %s AND text LIKE %s "
            "ORDER BY ord LIMIT 1", (int(document_id), f"%{needle}%"))
        row = cur.fetchone()
    return int(row["id"]) if row else None


# ── LLM doubles ──────────────────────────────────────────────────────────────


def chunks_in_prompt(prompt: str) -> list[tuple[int, str]]:
    """``[(chunk_id, text), …]`` parsed out of a composer prompt, in order."""
    return [(int(m.group("id")), m.group("text"))
            for m in _CHUNK_RE.finditer(prompt or "")]


class DeterministicComposer:
    """The LLM, replaced at ``LLMService.complete_stream`` (production seam).

    Answers by quoting the TOP passage of the prompt verbatim and citing it, so
    the real verifier still has to accept the answer on grounding grounds. Every
    call's kwargs are recorded in :attr:`calls`, which is how the R-08 prompt
    contract (passages framed as inert data) is asserted without a second
    mechanism.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self._restore: list[tuple[Any, str, Any]] = []

    # -- the reply ---------------------------------------------------------
    def reply_for(self, prompt: str) -> str:
        from services.runtime.ai.kb_answer_frames import mock_answer
        from services.runtime.ai.kb_answer_prompt import NO_ANSWER_TOKEN

        found = chunks_in_prompt(prompt)
        if not found:
            # No passage reached the model — the honest answer is the contract
            # token, never invented prose (which the verifier would reject for the
            # wrong reason and hide the real defect).
            return NO_ANSWER_TOKEN
        chunk_id, text = found[0]
        return mock_answer([{"chunk_id": chunk_id, "text": text}])

    def _stream(self, **kwargs: Any) -> Iterator[dict[str, Any]]:
        self.calls.append(kwargs)
        text = self.reply_for(str(kwargs.get("user_prompt") or ""))
        yield {"type": "text", "text": text}
        yield {
            "type": "final",
            "message": SimpleNamespace(content=[], stop_reason="end_turn"),
            "mock": False, "model": "golden-synth", "usage": {}, "latency_ms": 0.1,
            "cost_usd": 0.0, "text": text, "stop_reason": "end_turn",
        }

    # -- install / restore -------------------------------------------------
    def install(self) -> "DeterministicComposer":
        """Patch the two model seams; call :meth:`restore` when done.

        Context-manager-free so the CLI and pytest share one path (the test may
        still use ``monkeypatch`` for its own patches). Idempotent per instance.
        """
        from services.runtime.ai import kb_answer_stages, kb_rewrite
        from services.runtime.ai.llm_service import LLMService

        if self._restore:
            return self
        outer = self

        def fake_complete_stream(self: Any, **kwargs: Any) -> Iterator[dict[str, Any]]:
            return outer._stream(**kwargs)

        def skip_rewrite(turn: Any, **_kwargs: Any) -> Any:
            # R-29 is a SECOND model call with its own tests
            # (``test_kb_conversation``). Here it is a no-op so a follow-up turn
            # exercises the scope protocol instead of a provider.
            return kb_rewrite.Rewrite(question=turn.clean_question,
                                      outcome=kb_rewrite.OUTCOME_SKIPPED)

        self._restore = [
            (LLMService, "complete_stream", LLMService.complete_stream),
            (kb_answer_stages, "rewrite_phase", kb_answer_stages.rewrite_phase),
        ]
        LLMService.complete_stream = fake_complete_stream  # type: ignore[assignment]
        kb_answer_stages.rewrite_phase = skip_rewrite  # type: ignore[assignment]
        return self

    def restore(self) -> None:
        for target, name, original in reversed(self._restore):
            setattr(target, name, original)
        self._restore = []

    def __enter__(self) -> "DeterministicComposer":
        return self.install()

    def __exit__(self, *_exc: Any) -> None:
        self.restore()


__all__ = [
    "CASE_LABELS", "COLLECTION", "DEFAULT_PACK_DIR", "QUESTION_SHAPES",
    "CaseSpec", "DeterministicComposer", "DocSpec", "IntentSpec", "Pack",
    "RetrievalSpec", "ScopeSpec", "Seeded", "TurnSpec", "chunk_with",
    "chunks_in_prompt", "load_pack", "seed",
]
