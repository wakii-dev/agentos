"""The ONE place that builds Redis keys (spec ``enterprise-scale-25k`` R-17 / T-15).

Every Redis key in the platform is built here so the whole keyspace obeys ONE
convention (R-17 best practice):

    <feature>:v<schema>:<tenant>:<kind>:<discriminator…>

Guarantees this module enforces for every key:

* **namespace + schema version + tenant** are always present. A blank tenant uses
  ``""`` so a tenant-less key can never collide with a real tenant's.
* **free text is hashed, never embedded raw** — a question / answer / composed
  caller key is folded to ``sha256`` so a key carries no accidental PII, no control
  chars, and a bounded length (R-17 "giá trị nhỏ / key nhỏ").
* a hard :data:`MAX_KEY_LEN` cap — a pathological tenant/scope has its tail folded
  into a hash so Redis keys stay small.
* **per-feature TTL defaults** live here as named constants. Callers normally read
  the live value from Settings, but the safe GC backstop is one import away so no
  write path can forget a TTL (R-17 "MỌI key có TTL").
* **bumping a feature's schema version ages out its whole keyspace** — old keys are
  simply never read again and are TTL-reaped. The enterprise-scale migration bumps
  answer/guard/rewrite/semantic so pre-existing keys drain cleanly.

Logical-DB separation by purpose (cache vs lock vs pub/sub) is enforced in
:mod:`services.runtime.cache` (a distinct client per purpose). This module groups
its builders by that same purpose so key naming and client routing stay aligned —
locks under ``sf:`` go to the LOCK client, cache keys to the CACHE client.

Pure string building only: NO Redis client, NO I/O, NO env reads — so it is cheap
to import anywhere and trivial to unit-test.
"""
from __future__ import annotations

import hashlib

# ── schema versions ──────────────────────────────────────────────────────────
# Bump a feature's version to retire its whole keyspace (old keys age out by TTL).
# enterprise-scale-25k bumps the pre-existing caches from their v1/unversioned
# scheme to the convention below.
#: v3 (kb-dialog-quality G1): a stored answer now holds the frame-LESS ``body``,
#: not the persona-wrapped reply. Every v2 entry carries the opener/closer of
#: whatever conversation first composed it, so replaying one repeats a greeting in
#: a thread that already had its own — those entries must never be read again.
#: v4 (kb-harness-wave-3 Stage 5 final): the stored body is now also free of a
#: model-written ANNOUNCEMENT of the answer (:func:`kb_display.meta_lead_in`,
#: removed at compose time where a verifier can re-prove what is left). A replay
#: goes through the display door with NO verifier, so it may not guess — it can
#: only serve what was stored, and 2 of the 79 live v3 entries open with exactly
#: such a line. Without the rotation the fix would hold for a fresh compose and be
#: silently undone on every cache hit for the whole TTL.
#: v5 (kb-role-clarify-conflict-precision R-1/R-3): a question naming a case is now
#: answered from THAT case only, and an unnamed multi-document case is asked back.
#: v4 entries hold answers composed from the whole pool (CI 2026-10-29: "nhân viên
#: bán thuốc" answered from the TVDVKH document) and a replay runs no verifier, so
#: without the rotation the fix would be silently undone on every hit for the TTL.
#: v6 (#2877): the condition audit now adds a clause only from a DOCUMENT the answer
#: cited; v5 entries may hold a "Lưu ý thêm" line quoted from an unrelated document
#: (GMT-HS-01 under a GMT-DL-01 answer), and a replay re-runs no audit.
#: v7 (#2871): showing a ``kb_calc`` total is switched off (owner 2026-12-09) and a
#: body carrying such a block is no longer cached at all. v6 entries may hold a
#: calculation block — including the wrong totals this issue is about (13.4, 11) —
#: and a replay runs neither the judge nor the display switch.
#: v8 (#2889): a question naming a table ROW ("CBQL") is now answered from that row's
#: document only. v7 entries hold answers composed from the whole pool (CI 2026-12-09:
#: "CBQL hỗ trợ mỗi lần sinh con" replayed as "nhân viên nữ 3.200.000 đồng" on
#: T2_cache) and a replay runs no verifier.
ANSWER_SCHEMA_VERSION = 8        # verified-answer cache (+ reverse index); was v7
GUARD_SCHEMA_VERSION = 2         # guard verdict cache; was an implicit v1 (no schema tag)
#: v3 (kb-harness-wave-3 Stage 5 fix round 2): a stored rewrite is now the
#: frame-REPAIRED resolved question (:mod:`kb_rewrite_standalone`) produced by a
#: greedy call. Every v2 entry was written by the old contract — serving one would
#: hand the grounding chain back the conversational frame the repair removes, for
#: the whole TTL, so those entries must never be read again.
#: v4 (kb-faq-generation-coverage D-10, #2817): a stored rewrite has now passed the
#: slot check against the cited passages; v3 entries may hold a subject switch that
#: carried the old subject's condition (served as ``applied``, the check skipped).
#: v5 (#2843): a stored rewrite has passed the referent rule; v4 entries may hold a
#: guessed referent ("còn mức kia?" → one branch of several) served as ``applied``.
#: v6 (#2850): the referent rule now also reads the noun of a fixed deictic phrase
#: ("còn mức này?"); v5 entries may hold such a guess served as ``applied``.
#: v7 (#2868): a stored rewrite has passed the stale-subject rule; v6 entries may hold
#: a follow-up that carries a term of a subject the thread left, served as ``applied``.
#: v8 (#2876): a stored rewrite has passed the answer-leak rule; v7 entries may hold a
#: follow-up whose referent was taken from the assistant's reply, served as ``applied``.
REWRITE_SCHEMA_VERSION = 8       # follow-up rewrite cache; was v7
#: Bumped WITH the answer version: the semantic index does not store a reply, it
#: stores POINTERS (lookup keys) to answer entries. A pointer would survive its
#: retired entry and could still win the cosine race, shadowing a fresh one (a
#: miss, never a wrong answer — but a pointless one).
SEMANTIC_SCHEMA_VERSION = 7      # answer-cache semantic index; was v6
SINGLEFLIGHT_SCHEMA_VERSION = 1  # singleflight lock / result; was unversioned "sf:"

# ── per-feature TTL defaults (seconds) ───────────────────────────────────────
# Safe GC backstops so NO key can live forever (R-17). Callers may override with a
# live Settings value; these are the fallback when Settings is unavailable.
ANSWER_TTL_S = 7 * 24 * 3600          # OQ-2: 7-day safety TTL for a verified answer
ANSWER_INDEX_TTL_BUFFER_S = 3600      # reverse / semantic index outlives its entries by this
GUARD_VERDICT_TTL_S = 900             # guard verdict cache (15 min)
REWRITE_TTL_S = 24 * 3600             # follow-up rewrite cache (1 day)
SINGLEFLIGHT_RESULT_TTL_S = 90        # singleflight result handoff (short — leadership window)
SOT_DEFAULT_TTL_S = 300               # sot cache-aside default
SOT_SECURITY_TTL_S = 30               # sot security namespaces (rbac/redaction/nist)
SOT_VERSION_TTL_S = 30 * 24 * 3600    # sot namespace version counter GC backstop (see note)
STM_TTL_FALLBACK_S = 3600             # short-term memory default (ADR-0031 serving tier)
SCHEDULED_ALERT_SUPPRESSION_TTL_S = 3600  # scheduled-lane dead-session alert window (1 h)

# ── bounded reverse index (R-17: "index ngược phải giới hạn kích thước") ─────
#: Max members kept in a reverse-index SET (doc→answer-keys, scope→semantic-keys).
#: A doc/scope referenced by more than this many distinct cached answers trims the
#: excess so the SET can never grow into an unbounded >1 MB bigkey. Trimming only
#: drops the EAGER-eviction pointer for the trimmed entries; those entries still
#: carry their own TTL and are re-validated on read (answer_cache R-3), so bounding
#: the index never serves a stale answer — it only bounds memory.
MAX_REVERSE_INDEX_MEMBERS = 2000

#: Overall key-length cap. Redis tolerates far larger, but short keys keep memory
#: and the keyspace scan (``--bigkeys``) healthy (R-17).
MAX_KEY_LEN = 200
#: A single discriminator longer than this is hashed rather than embedded raw.
_MAX_RAW_SEGMENT = 48


def sha(text: str) -> str:
    """Hex ``sha256`` of ``text`` — the one hash used for every key segment so key
    building is uniform and collision-safe."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _tenant(tenant_id: str | None) -> str:
    """A safe tenant token: no ``:`` (would break the key structure), bounded length
    (a pathological tenant is hashed). Blank → ``""`` (never collides with a real id
    because a real id is non-empty)."""
    t = (tenant_id or "").replace(":", "_").strip()
    return t if len(t) <= _MAX_RAW_SEGMENT else sha(t)[:32]


def _seg(value: str) -> str:
    """Bound one free-ish discriminator (scope token, kind): strip ``:``; hash when
    over the raw-segment cap so it never bloats the key."""
    v = (value or "").replace(":", "_")
    return v if len(v) <= _MAX_RAW_SEGMENT else sha(v)[:32]


def _cap(key: str) -> str:
    """Final guard: a key over :data:`MAX_KEY_LEN` has its tail folded into a hash so
    the stored key stays small. Deterministic (same input → same output) and
    collision-safe (the full key is hashed into the tail)."""
    if len(key) <= MAX_KEY_LEN:
        return key
    head = key[: MAX_KEY_LEN - 65]  # leave room for ":" + 64-hex digest
    return f"{head}:{sha(key)}"


# ── answer cache — purpose: CACHE (spec llm-cache-and-serving R-1…R-4) ────────
def answer_lookup_key(tenant_id: str | None, question_normalized: str,
                      scope_token: str) -> str:
    """Storage/retrieval key for a verified answer:
    ``answer:v<ver>:<tenant>:lk:<scope>:<sha256(question)>``. Scope + tenant fork the
    key; the question is hashed (bounded, PII-free)."""
    return _cap(f"answer:v{ANSWER_SCHEMA_VERSION}:{_tenant(tenant_id)}:lk:"
                f"{_seg(scope_token)}:{sha(question_normalized)}")


def answer_signature_key(tenant_id: str | None, question_normalized: str,
                         scope_token: str, cited_parts_sorted: list[str]) -> str:
    """R-1 version-tagged content signature stamped into a stored entry:
    ``answer:v<ver>:sig:<sha256(tenant + q + scope + sorted(cited))>``. Order-
    independent (caller sorts ``cited_parts_sorted``)."""
    raw = "\x1f".join([tenant_id or "", question_normalized or "",
                       scope_token, *cited_parts_sorted])
    return f"answer:v{ANSWER_SCHEMA_VERSION}:sig:{sha(raw)}"


def answer_doc_index_key(tenant_id: str | None, document_id: int) -> str:
    """Reverse index doc→answer-keys (bounded SET), for eager eviction (R-3):
    ``answer:v<ver>:<tenant>:doc:<document_id>``."""
    return _cap(f"answer:v{ANSWER_SCHEMA_VERSION}:{_tenant(tenant_id)}:doc:{int(document_id)}")


# ── answer cache semantic index — purpose: CACHE (spec R-4) ───────────────────
def answer_semantic_index_key(tenant_id: str | None, scope_token: str) -> str:
    """Per-scope index of answer keys with a stored embedding (bounded SET):
    ``answer:v<ver>:<tenant>:sem:<scope>``."""
    return _cap(f"answer:v{SEMANTIC_SCHEMA_VERSION}:{_tenant(tenant_id)}:sem:{_seg(scope_token)}")


def answer_embedding_key(lookup_key: str) -> str:
    """Embedding blob for one answer key:
    ``answer:v<ver>:emb:<sha256(lookup_key)>`` (hashed so an already-long lookup key
    cannot blow the embedding key's length)."""
    return f"answer:v{SEMANTIC_SCHEMA_VERSION}:emb:{sha(lookup_key)}"


# ── guard verdict — purpose: CACHE (spec llm-guardrails R-3/R-4) ──────────────
def guard_verdict_key(direction: str, surface: str, tenant_id: str | None,
                      policy_version: int, *free_parts: str,
                      policy_fingerprint: str | None = None) -> str:
    """Guard verdict cache key:
    ``guard:v<ver>:<tenant>:<direction>:<surface>:pv<policy_version>[:pf<fp>]:<sha256(parts)>``.

    ``free_parts`` are the normalised message (and, for a follow-up, the preceding
    context) — joined + hashed so a different context yields a different key (a
    verdict is never replayed under another situation), while no context reproduces
    the single-part key (backward-compatible hit). ``pv`` folds the live policy
    version in so a policy edit rotates the verdict keyspace.

    ``policy_fingerprint`` (R-38, TD-0577) folds in a hash of the EXACT behaviour the
    verdict was computed under (the built policy system prompt — see
    :func:`services.runtime.ai.guard.prompt.policy_fingerprint`). ``policy_version``
    alone misses the two content changes that leave the version untouched: a fixture
    edit (always ``version = 0``) and a prompt-BUILDER edit. Without this segment a
    verdict cached under an older policy/prompt — e.g. the ``block/illegal`` for "số
    CCCD của người phụ thuộc" decided BEFORE the dependents allow-example was added —
    is replayed for the whole TTL. It is OPTIONAL and appended only when present, so
    an unset fingerprint reproduces the pre-R-38 key (backward compatible)."""
    digest = sha("\x1f".join(free_parts))
    pf = f":pf{_seg(policy_fingerprint)}" if policy_fingerprint else ""
    return _cap(f"guard:v{GUARD_SCHEMA_VERSION}:{_tenant(tenant_id)}:"
                f"{_seg(direction)}:{_seg(surface)}:pv{int(policy_version)}{pf}:{digest}")


# ── follow-up rewrite cache — purpose: CACHE (spec R-6) ───────────────────────
def rewrite_key(tenant_id: str | None, history: list[dict] | tuple,
                question: str) -> str:
    """Rewrite cache key:
    ``kbrw:v<ver>:<tenant>:<sha256(redacted history window + question)>``. The window
    is the EXACT redacted text the model would see, so a hit serves a rewrite
    computed from a byte-identical input (correctness = recompute)."""
    parts: list[str] = []
    for row in history or ():
        parts.append(str((row or {}).get("role") or ""))
        parts.append(str((row or {}).get("content") or ""))
    parts.append("\x00Q\x00")
    parts.append(question or "")
    return _cap(f"kbrw:v{REWRITE_SCHEMA_VERSION}:{_tenant(tenant_id)}:"
                f"{sha(chr(0x1f).join(parts))}")


# ── singleflight — purpose: LOCK + short-lived RESULT (spec R-5) ──────────────
def singleflight_lock_key(key: str) -> str:
    """Leader lock for a shared computation: ``sf:v<ver>:lock:<key>`` (the caller key
    already carries tenant + version via :func:`answer_lookup_key`)."""
    return _cap(f"sf:v{SINGLEFLIGHT_SCHEMA_VERSION}:lock:{key}")


def singleflight_result_key(key: str) -> str:
    """Published result followers poll: ``sf:v<ver>:res:<key>``."""
    return _cap(f"sf:v{SINGLEFLIGHT_SCHEMA_VERSION}:res:{key}")


# ── sot cache-aside — purpose: CACHE (registry caching layer) ─────────────────
# NOTE on format: sot keys intentionally DO NOT carry the <tenant> segment — they
# cache tenant-AGNOSTIC platform registries (RBAC / domains / redaction) and already
# embed a DYNAMIC per-namespace version counter (bumped on invalidate) plus a TTL, so
# they satisfy R-17 (namespaced + versioned + bounded + TTL) with their own scheme.
# The format is kept byte-stable so the version-rotation invalidation still works.
def sot_entry_key(namespace: str, key: str, version: int) -> str:
    """One cache-aside entry: ``sot:<namespace>:v<version>:<key>``. A version bump
    logically drops the whole namespace (old-version keys are never read again)."""
    return _cap(f"sot:{namespace}:v{int(version)}:{key}")


def sot_version_key(namespace: str) -> str:
    """Namespace version counter: ``sotver:<namespace>``. A tiny, bounded-cardinality
    coordination key (one per registry namespace); given a long GC-backstop TTL on
    write (:data:`SOT_VERSION_TTL_S`) — far longer than any entry TTL — so an idle
    namespace's counter aging out only triggers a safe cache-miss reload, never a
    stale read."""
    return f"sotver:{namespace}"


# ── short-term worker memory — purpose: CACHE (ADR-0031 serving tier) ──────────
def short_term_memory_key(tenant_id: str | None, worker_id: str, key: str) -> str:
    """Short-term memory read/write-through entry:
    ``stm:v1:<tenant>:<worker>:<sha256(key)>`` — one entry per (tenant, worker, key),
    the user key hashed so an arbitrary memory key stays bounded."""
    return _cap(f"stm:v1:{_tenant(tenant_id)}:{_seg(worker_id)}:{sha(key)}")


# ── scheduled-lane alert suppression — purpose: CACHE (TD-0141) ────────────────
def scheduled_alert_suppression_key(tenant_id: str | None, workflow_def_id: str,
                                    session_key: str, reason: str) -> str:
    """Shared "already alerted" marker for one (workflow, session, reason) refusal on
    the Autopilot lane: ``schedalert:v1:<tenant>:sup:<sha256(wf, session, reason)>``.
    Set NX with a TTL = the suppression window, so every worker pod shares ONE window.
    The fingerprint is hashed (session keys never appear raw in the keyspace)."""
    digest = sha("\x1f".join([workflow_def_id or "", session_key or "", reason or ""]))
    return _cap(f"schedalert:v1:{_tenant(tenant_id)}:sup:{digest}")


__all__ = [
    "ANSWER_SCHEMA_VERSION", "GUARD_SCHEMA_VERSION", "REWRITE_SCHEMA_VERSION",
    "SEMANTIC_SCHEMA_VERSION", "SINGLEFLIGHT_SCHEMA_VERSION",
    "ANSWER_TTL_S", "ANSWER_INDEX_TTL_BUFFER_S", "GUARD_VERDICT_TTL_S",
    "REWRITE_TTL_S", "SINGLEFLIGHT_RESULT_TTL_S", "SOT_DEFAULT_TTL_S",
    "SOT_SECURITY_TTL_S", "SOT_VERSION_TTL_S", "STM_TTL_FALLBACK_S",
    "MAX_REVERSE_INDEX_MEMBERS", "MAX_KEY_LEN",
    "sha", "answer_lookup_key", "answer_signature_key", "answer_doc_index_key",
    "answer_semantic_index_key", "answer_embedding_key", "guard_verdict_key",
    "rewrite_key", "singleflight_lock_key", "singleflight_result_key",
    "sot_entry_key", "sot_version_key", "short_term_memory_key",
    "SCHEDULED_ALERT_SUPPRESSION_TTL_S", "scheduled_alert_suppression_key",
]
