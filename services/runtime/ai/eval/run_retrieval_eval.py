"""CI-runnable retrieval eval gate (Wave B1, R-04).

Measures **recall@k** and **nDCG@k** of the knowledge retrieval + lexical
re-rank pipeline against a per-domain golden set, and enforces a minimum recall
threshold — the retrieval analogue of the narrative-grounding ``run_corpus``
gate.

Golden sets live at ``services/tests/eval_corpus/retrieval/<domain>.json``::

    {
      "domain": "finance",
      "documents": [{"id": "d1", "text": "..."}, ...],
      "queries":   [{"query": "...", "relevant": ["d1"]}, ...]
    }

The gate runs over an in-memory SQLite knowledge base (the ``PgLikeConn`` test
double), so it needs **no PostgreSQL** and no GPU. In CI the embedding backend is
the deterministic **mock** (sentence-transformers is not installed), so ranking
quality here is driven by the lexical re-ranker + plumbing — this gate protects
the *retrieve+rerank pipeline*. True semantic-embedding recall (real multilingual
model) is a separate model-image / nightly job (see ``test_retrieval_eval.py``
``requires_embedding_model``).

Exit codes:
    0 — every gated domain met the recall threshold
    1 — a domain fell below the threshold
    2 — usage error (no golden sets, malformed file)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

GOLDEN_DIR = Path(__file__).resolve().parents[3] / "tests" / "eval_corpus" / "retrieval"

DEFAULT_MIN_RECALL = 0.8


def _discover_domains() -> list[str]:
    if not GOLDEN_DIR.exists():
        return []
    return sorted(f.stem for f in GOLDEN_DIR.glob("*.json"))


def _load_golden(domain: str) -> dict:
    path = GOLDEN_DIR / f"{domain}.json"
    if not path.exists():
        print(f"ERROR: golden set not found: {path}", file=sys.stderr)
        sys.exit(2)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not data.get("documents") or not data.get("queries"):
        print(f"ERROR: golden set {path} needs non-empty documents+queries", file=sys.stderr)
        sys.exit(2)
    return data


def _build_kb(domain: str, documents: list[dict]):
    """Ingest the golden documents into the (PostgreSQL) KB; return (conn, retriever).

    PG-only: connects to AGENTOPS_DB_URL (kb_* tables come from the migration; pgvector
    optional). Documents are isolated under an ``eval_{domain}`` tenant.
    """
    import psycopg
    from psycopg.rows import dict_row

    from services.api.config import get_db_url
    from services.runtime.knowledge.ingest import KnowledgeIngestor
    from services.runtime.knowledge.retrieve import KnowledgeRetriever

    conn = psycopg.connect(get_db_url(), row_factory=dict_row, autocommit=True)

    tenant = f"eval_{domain}"
    ingestor = KnowledgeIngestor(conn, tenant_id=tenant, namespace="general")
    for doc in documents:
        ingestor.ingest(
            "golden",
            doc["text"],
            source_uri=doc["id"],
            metadata={"doc_id": doc["id"]},
        )
    return conn, KnowledgeRetriever(conn, tenant_id=tenant)


def _dcg(relevances: list[int]) -> float:
    return sum(rel / math.log2(i + 2) for i, rel in enumerate(relevances))


def _ndcg_at_k(ranked_doc_ids: list[str], relevant: set[str], k: int) -> float:
    gains = [1 if d in relevant else 0 for d in ranked_doc_ids[:k]]
    ideal = sorted(gains, reverse=True)
    idcg = _dcg(ideal)
    return (_dcg(gains) / idcg) if idcg > 0 else 0.0


def _run_domain(domain: str, k: int, min_recall: float) -> dict:
    golden = _load_golden(domain)
    conn, retriever = _build_kb(domain, golden["documents"])

    recall_hits = 0
    ndcg_sum = 0.0
    n = 0
    per_query = []
    for q in golden["queries"]:
        relevant = set(q["relevant"])
        results = retriever.retrieve(q["query"], collection_name="golden", top_k=max(k * 4, 20), top_n=k)
        ranked = [r.get("metadata", {}).get("doc_id", "") for r in results]
        hit = any(d in relevant for d in ranked[:k])
        ndcg = _ndcg_at_k(ranked, relevant, k)
        recall_hits += 1 if hit else 0
        ndcg_sum += ndcg
        n += 1
        per_query.append({
            "query": q["query"], "relevant": sorted(relevant),
            "ranked": ranked[:k], "hit": hit, "ndcg": round(ndcg, 4),
        })

    recall = recall_hits / n if n else 0.0
    ndcg = ndcg_sum / n if n else 0.0
    failed = recall < min_recall
    return {
        "domain": domain, "k": k, "queries": n,
        "recall_at_k": round(recall, 4), "ndcg_at_k": round(ndcg, 4),
        "min_recall": min_recall, "failed": failed, "per_query": per_query,
    }


def main() -> None:
    from services.api.config import get_retrieval_eval_k, get_retrieval_min_recall

    parser = argparse.ArgumentParser(description="Run retrieval eval gate")
    parser.add_argument("--domain", default=None)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--k", type=int, default=None)
    parser.add_argument("--min-recall", type=float, default=None)
    args = parser.parse_args()

    k = args.k if args.k is not None else get_retrieval_eval_k()
    min_recall = args.min_recall if args.min_recall is not None else get_retrieval_min_recall()

    if args.all:
        domains = _discover_domains()
        if not domains:
            print(f"ERROR: no golden sets under {GOLDEN_DIR}", file=sys.stderr)
            sys.exit(2)
    elif args.domain:
        domains = [args.domain]
    else:
        print("ERROR: pass --domain <name> or --all", file=sys.stderr)
        sys.exit(2)

    any_failed = False
    reports = []
    for domain in domains:
        report = _run_domain(domain, k, min_recall)
        reports.append(report)
        any_failed = any_failed or report["failed"]
        status = "FAIL" if report["failed"] else "PASS"
        print(f"[{status}] domain={domain} k={k} recall@k={report['recall_at_k']} "
              f"ndcg@k={report['ndcg_at_k']} (min_recall={min_recall})", file=sys.stderr)

    print(json.dumps(reports if args.all else reports[0], indent=2, ensure_ascii=False))
    if any_failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
