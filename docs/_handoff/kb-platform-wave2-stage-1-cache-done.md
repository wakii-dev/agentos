# kb-platform-wave2 — Stage 1 · S1-cache — DONE (lib only)

> Agent S1-cache. Deliverables T-1, T-2, T-4, T-5 (library only; wiring = Stage 2 S2-cachewire).
> Branch `feat/khoipd-kb-policy-chatbot`. No commit. Spec: `docs/specs/llm-cache-and-serving.html`.

## Files written (new — no shared-file conflict with other Stage-1 agents)
| File | LOC | What |
|---|---|---|
| `services/runtime/ai/answer_cache.py` | 464 | Verified-answer cache: dataclasses, keys, get/put/evict, version re-validation, metric. |
| `services/runtime/ai/answer_cache_acl.py` | 77 | Per-asker ACL/scope re-check (mirrors `hybrid._FILTERS`; TD-0314). |
| `services/runtime/ai/answer_cache_semantic.py` | 150 | Minimal semantic hit (R-4), default OFF; embed+cosine. |
| `services/runtime/ai/singleflight.py` | 215 | Redis SET-NX lock + result handoff; in-proc threading fallback; timeout-computes-itself. |
| `services/tests/test_answer_cache.py` | 335 | PG lane + FakeRedis double. |
| `services/tests/test_singleflight.py` | 130 | Threads + FakeRedis; roles via metric. |

NOT edited (per task): `metrics.py`, `config*.py`, `hybrid.py`, `kb_answer*.py`. New metrics live IN their own modules.

## Public API (precise — Stage 2 depends on these)

### `services.runtime.ai.answer_cache`
```python
CACHE_SCHEMA_VERSION: int = 1
ANSWER_CACHE_TOTAL: Counter  # labels: result∈{hit,miss,stale,acl_miss,error}, kind∈{exact,semantic}

@dataclass(frozen=True)
class CitedChunk:
    chunk_id: int; document_id: int; doc_version: int; chunk_hash: str
    def to_dict(self) -> dict; @classmethod def from_dict(cls, d) -> CitedChunk

@dataclass(frozen=True)
class CachedAnswer:
    reply: str; verdict: str; tier: str
    scope: dict | None = None                 # == resolution.scope.as_option() (done-frame shape)
    citations: tuple[dict, ...] = ()          # == done-frame citations[] (citation_from_hit shape)
    contact: str = ""
    cited_chunk_ids: tuple[int, ...] = ()      # kept == [cv.chunk_id for cv in chunk_versions]
    chunk_versions: tuple[CitedChunk, ...] = ()
    created_at: float = 0.0
    def to_json(self, *, signature: str = "") -> str
    @classmethod def from_json(cls, raw: str) -> CachedAnswer | None

def normalize_question(question: str) -> str
def lookup_key(tenant_id: str, standalone_question_normalized: str, scope_id: int | None) -> str
def make_key(tenant_id: str, standalone_question_normalized: str,
             scope_id: int | None, cited: Sequence[CitedChunk]) -> str
def fetch_chunk_versions(conn, tenant_id: str, chunk_ids: Sequence[int]) -> list[CitedChunk]

def get(conn, *, tenant_id: str, question: str, scope_id: int | None,
        groups: Sequence[str], roles: Sequence[str]) -> CachedAnswer | None
def put(conn, *, tenant_id: str, question: str, scope_id: int | None,
        answer: CachedAnswer, verified_and_guarded: bool,
        cited_chunk_ids: Sequence[int] | None = None) -> bool    # raises ValueError on misuse
def evict_documents(tenant_id: str, document_ids: Sequence[int]) -> int
def _redis()  # test seam (monkeypatch with a FakeRedis)
```

### `services.runtime.ai.answer_cache_acl`
```python
def acl_visible_chunk_ids(conn, *, tenant_id: str, chunk_ids: Sequence[int],
                          groups: Sequence[str], roles: Sequence[str],
                          scope_id: int | None) -> set[int]
```

### `services.runtime.ai.answer_cache_semantic`
```python
def index_entry(client, *, tenant_id: str, scope_id: int | None,
                lookup_key: str, question: str, ttl: int) -> None
def semantic_lookup(client, *, tenant_id: str, question_normalized: str,
                    question: str, scope_id: int | None) -> tuple[str, CachedAnswer] | None
def _embed(question: str) -> list[float] | None   # test seam; default = faq_store.embed_question
```

### `services.runtime.ai.singleflight`
```python
SINGLEFLIGHT_TOTAL: Counter  # labels: role∈{leader,follower,timeout}
def singleflight(key: str, fn: Callable[[], T], *, wait_s: float,
                 serialize=json.dumps, deserialize=json.loads, redis=<gateway>) -> T
```

## Stage-2 wiring contract (S2-cachewire)
- **Pass the SAME `question` + `scope_id` to `get` and `put`** — use the standalone/search question (post-rewrite). `normalize_question` is applied internally; do NOT fold diacritics yourself.
- **Read (before T1/T2):** `hit = answer_cache.get(conn, tenant_id=..., question=search_q, scope_id=resolved_scope_or_None, groups=principal.groups, roles=principal.roles)`. On hit, map field-by-field to the `done` frame via `emit_done`: `reply=hit.reply`, `citations=list(hit.citations)`, `scope` already in `as_option()` shape, `contact=hit.contact`, `verdict="answered"`, `tier="T2"` (or a cache tier). No reshape needed.
- **Write (ONLY after Verifier + `check_output` pass, verdict==answered):**
  `answer_cache.put(conn, tenant_id=..., question=search_q, scope_id=..., answer=CachedAnswer(reply, "answered", "T2", scope=scope_option, citations=tuple(citations), contact=contact), verified_and_guarded=True)`. `put` derives `cited_chunk_ids` from citations (chunk_id present) and stamps `doc_version`+`md5(text)` from the DB; a cited chunk that is not `ready`/missing ⇒ it declines to cache (returns False).
- **Singleflight (R-5):** wrap the T2 compute keyed by `lookup_key(tenant_id, normalize_question(search_q), scope_id)`. Either (a) `serialize=lambda a: a.to_json()`, `deserialize=CachedAnswer.from_json`, or (b) the "poll the cache key" idiom — leader runs compose→verify→guard→`put`, followers fall through to `answer_cache.get`. Use `wait_s=getattr(settings,"singleflight_wait_s",60.0)`.
- **Invalidation (T-3):** on supersede/archive/`kb_conflict` call `answer_cache.evict_documents(tenant_id, [doc_ids])` (reverse index doc→keys).

## Version-tagging (verified against live schema 2026-10-11)
`kb_chunk` has NO own `updated_at`/hash ⇒ per-chunk signature = `md5(kb_chunk.text)` + `kb_document.version` + require `kb_document.status='ready'`. Any changed hash OR version OR non-ready doc OR deleted chunk ⇒ **stale** (entry dropped). `acl_miss` does NOT drop (another asker may still see it).

## Tests (PG lane via `bash tmp/pgtest.sh`, FakeRedis double)
- `test_singleflight.py` + `test_answer_cache.py`: **22 passed** (`-q -p no:cacheprovider`).
- Required guard regression `test_guard_engine.py`: **19 passed** (shared Redis gateway unaffected).
- `ruff` clean; all new source files ≤ 500 LOC; no `os.getenv/environ` in runtime modules.
- Covered: key stability + order-independence; hit/miss; doc-version bump ⇒ stale; chunk-text change ⇒ stale; superseded doc ⇒ stale; ACL — user B without audience ⇒ acl_miss (entry kept, user A still hits); put refuses non-answered + missing guard flag + no-cited; evict drops entry; Redis down ⇒ miss (no raise); semantic hit when enabled / miss when far / off by default; singleflight N threads (in-proc + Redis) ⇒ fn once; follower timeout ⇒ computes itself; leader exception propagates + frees key.

## Debt / notes
- **TD-0314** (ledgered): `answer_cache_acl._ACL_SQL` duplicates `hybrid._FILTERS` (S1 slice forbids editing `hybrid.py`). S2-entitywire edits `hybrid.py` → extract one shared predicate fragment there.
- `CACHE_SCHEMA_VERSION` folds the "policy/persona version" slot of the lookup key; bump invalidates all entries. Today invalidation is source-version (R-3) + 7-day TTL (OQ-2); persona/guard-policy versioning is a documented extension point, not added (minimal scope).
- Semantic (R-4) default OFF (OQ-1); embeddings via `faq_store.embed_question` (e5 `query:` vector). `get`/`put` still re-validate versions + ACL on a semantic match.
