"""Run the FAQ-generation golden through the REAL pipeline (kb-faq-admin-restore R-1, T-2).

    python -m services.runtime.ai.eval.kb_faq_golden_run --out tmp/kb-faq-golden-runs/<ts>/ \
        [--data-dir tmp/kb-faq-golden-data] [--only doc-308] [--limit N] \
        [--worker-metrics-url http://127.0.0.1:<port>/metrics]

Each manifest document is uploaded through the ingress (``POST /kb/documents``) exactly
as an admin would, so it travels upload → MinIO → Temporal ingest → ``kb_derive`` on the
worker → publish gate with the live model and settings; nothing is called in-process
(rules §7.1). Isolation without a dedicated tenant:

* every document lands in its OWN collection ``eval-faq-golden-<run>-<key>``, so the
  per-collection content dedupe never folds two pair members (or two runs) together;
* one eval scope per document key (``eval-faq-golden <key>``), so gate condition 4
  (a rival question in an overlapping scope) cannot fire between pair members that
  share content, and no employee scope can retrieve the uploads;
* the category ``eval-faq-golden``; after reading, the document is archived (the
  production retire path) unless ``--keep``.

Before the first upload the LIVE KB settings are read through ``GET /admin/kb-settings``
into ``variant.json`` — the variant under test is what the server reports, never what
the caller assumes. ``agentos_kb_derive_max_tokens_hit_total`` is scraped before and
after from ``--worker-metrics-url`` (e.g. a port-forward of the worker metrics port);
without it the hit count is recorded as unknown and the scorer reports the gate as
NOT_CHECKABLE (fail-loud), never as 0.

Resume: ``results.jsonl`` is append-only; a document already in it is not re-run.
TLS verification and the ``demo`` password default apply to the local kind host only
(:mod:`.kb_eval_auth`).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Mapping

import httpx

from . import kb_faq_golden_data as gd
from .kb_eval_auth import LOCAL_DEV_PASSWORD, PASSWORD_ENV, resolve_password, tls_verify_for
from .kb_golden_run import DEFAULT_BASE, KbChatClient
from services.runtime.migrations._kb_vocab import EVAL_DEPARTMENT

#: Account with ``kb.admin`` (upload) and ``admin_flags.manage`` (read settings) on kind.
DEFAULT_USER = "admin.platform"
MAX_TOKENS_METRIC = "agentos_kb_derive_max_tokens_hit_total"
EVAL_PREFIX = "eval-faq-golden"
#: ``GET /kb/jobs`` statuses that mean "ingest still running".
_RUNNING = frozenset({"processing", "queued", "pending"})
_FAQ_FIELDS = ("id", "question", "answer", "answer_spans", "paraphrases", "section_ord",
               "section_path", "status", "needs_review_reason", "near_dup_of",
               "near_dup_score", "needs_dup_review", "origin")


def parse_metric(text: str, name: str = MAX_TOKENS_METRIC) -> float | None:
    """Sum of every sample of ``name`` in a Prometheus exposition (``None`` if absent)."""
    total, seen = 0.0, False
    for line in text.splitlines():
        if line.startswith("#") or not line.startswith(name):
            continue
        head, _, value = line.rpartition(" ")
        if head == name or head.startswith(name + "{"):
            try:
                total += float(value)
                seen = True
            except ValueError:
                continue
    return total if seen else None


class EvalClient:
    """Authenticated JSON calls against the API behind the ingress."""

    def __init__(self, http: httpx.AsyncClient, base_url: str, password: str, user: str):
        self.http, self.base, self.user = http, base_url.rstrip("/"), user
        self._auth = KbChatClient(http, base_url, password)

    async def call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        for attempt in range(2):
            headers = {"Authorization": f"Bearer {await self._auth.token(self.user)}"}
            response = await self.http.request(method, f"{self.base}{path}",
                                               headers=headers, **kwargs)
            if response.status_code == 401 and attempt == 0:
                self._auth._tokens.pop(self.user, None)  # token outlived: log in again
                continue
            return response
        return response

    async def json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = await self.call(method, path, **kwargs)
        if response.status_code >= 300:
            raise RuntimeError(f"{method} {path} → HTTP {response.status_code}: "
                               f"{response.text[:300]}")
        return response.json()


async def read_variant(client: EvalClient) -> dict[str, Any]:
    """Live ``kb.*`` settings as the server resolves them (value + source)."""
    rows = (await client.json("GET", "/admin/kb-settings")).get("settings") or []
    return {"kb_settings": {str(r["key"]): {"value": r.get("value"), "source": r.get("source")}
                            for r in rows if str(r.get("key", "")).startswith("kb.")}}


async def scrape(http: httpx.AsyncClient, url: str | None) -> float | None:
    if not url:
        return None
    response = await http.get(url)
    response.raise_for_status()
    # Absent series (a worker without the counter) stays None = unknown, never 0.
    return parse_metric(response.text)


async def ensure_isolation(client: EvalClient, keys: list[str]) -> dict[str, Any]:
    """One eval scope per document key + the eval category; created once, reused."""
    scopes = (await client.json("GET", "/kb/scopes")).get("scopes") or []
    by_label = {str(s.get("label")): int(s["id"]) for s in scopes}
    scope_ids: dict[str, int] = {}
    for key in keys:
        label = f"{EVAL_PREFIX} {key}"
        if label not in by_label:
            row = await client.json("POST", "/kb/scopes", json={"label": label})
            by_label[label] = int(row["id"])
        scope_ids[key] = by_label[label]
    cats = (await client.json("GET", "/kb/categories",
                              params={"include_archived": "true"})).get("categories") or []
    category = next((c for c in cats if c.get("slug") == EVAL_PREFIX), None)
    if category is None:
        category = await client.json("POST", "/kb/categories", json={
            "slug": EVAL_PREFIX, "label": "Đánh giá sinh FAQ (golden)", "ord": 9000,
            "owner_department_slug": EVAL_DEPARTMENT})  # R-25 / D-17: golden → ``eval``
    return {"scope_ids": scope_ids, "category_id": int(category["id"])}


async def _wait_job(client: EvalClient, job_id: str, deadline: float,
                    poll_s: float) -> dict[str, Any]:
    while True:
        job = await client.json("GET", f"/kb/jobs/{job_id}")
        if str(job.get("status") or "") not in _RUNNING or time.monotonic() > deadline:
            return job
        await asyncio.sleep(poll_s)


async def _gate_entries(client: EvalClient, document_id: int) -> list[dict[str, Any]]:
    rows = (await client.json("GET", "/kb/gate-log", params={"limit": 500})).get(
        "entries") or []
    return [{k: r.get(k) for k in ("id", "subject_kind", "subject_id", "decision",
                                   "reason_code", "actor")}
            for r in rows if r.get("document_id") == document_id]


#: How a document's derive ended, as recorded in ``results.jsonl`` (``settle``).
SETTLE_YIELDED, SETTLE_ZERO, SETTLE_TIMEOUT, SETTLE_NOT_READY, SETTLE_TRUNCATED = (
    "yielded", "zero_yield", "timeout", "document_not_ready", "truncated")


async def _settle(client: EvalClient, document_id: int, deadline: float, poll_s: float,
                  settle_s: float, zero_wait_s: float, *, clock=time.monotonic,
                  sleep=asyncio.sleep, hits=None) -> dict[str, Any]:
    """Wait for kb_derive to finish; return ``{settle, derive_s}``.

    kb_derive has no completion signal on the API, and it writes every FAQ in ONE
    publish at the END — during a long derive the FAQ count sits at 0, which looks
    "stable". So a document counts as done only once it has YIELDED (an FAQ row or a
    gate-log entry kb_derive wrote for it) and then stayed unchanged for ``settle_s``. A document that
    never yields is recorded EXPLICITLY — ``zero_yield`` after ``zero_wait_s``,
    ``timeout`` at the deadline, ``document_not_ready`` when ingest did not end
    ``ready`` (kb_derive skips it) — never as a silent passing 0.
    ``derive_s`` = start of the wait → last observed change (the latency measured).

    ``hits`` (async → the worker's ``agentos_kb_derive_max_tokens_hit_total``, or
    ``None``) is DETECTION of truncation, not a skipped check: every increase while this
    document is waited on is counted into ``truncations``; once it rose and the document
    still has yielded nothing for ``settle_s`` since the last increase, the wait ends early
    as ``truncated`` (the ``max_tokens_hits`` gate still FAILs on the run total).
    """
    started = clock()
    last, last_change = None, started
    base = await hits() if hits else None
    seen, last_hit = base, None
    while True:
        doc = await client.json("GET", f"/kb/documents/{document_id}")
        faqs = int((doc.get("processing") or {}).get("faq_total") or 0)
        # The runner's own admin writes (the category PATCH journals `recategorized`)
        # are not derive output — only entries kb_derive wrote count as a yield.
        gates = sum(1 for e in await _gate_entries(client, document_id)
                    if e.get("actor") != client.user)
        state, now = (faqs, gates, doc.get("status")), clock()
        if state != last:
            last, last_change = state, now
        yielded = faqs > 0 or gates > 0
        current = await hits() if hits else None
        if current is not None and seen is not None and current > seen:
            seen, last_hit = current, now
        truncations = int(seen - base) if seen is not None and base is not None else None
        if not yielded and last_hit is not None and now - last_hit >= settle_s:
            return {"settle": SETTLE_TRUNCATED, "derive_s": None, "truncations": truncations}
        if not yielded and doc.get("status") not in (None, "ready"):
            return {"settle": SETTLE_NOT_READY, "derive_s": 0.0}
        if yielded and now - last_change >= settle_s:
            return {"settle": SETTLE_YIELDED, "derive_s": round(last_change - started, 1),
                    "truncations": truncations}
        if not yielded and now - started >= zero_wait_s:
            return {"settle": SETTLE_ZERO, "derive_s": None}
        if now >= deadline:
            return {"settle": SETTLE_TIMEOUT, "derive_s": None}
        await sleep(poll_s)


async def run_document(client: EvalClient, doc: Mapping[str, Any], meta: Mapping[str, Any],
                       data_dir: Path, iso: Mapping[str, Any], run_id: str, *,
                       timeout_s: float, poll_s: float, settle_s: float,
                       zero_wait_s: float, hits=None,
                       keep: bool) -> dict[str, Any]:
    started = time.monotonic()
    deadline = started + timeout_s
    key = doc["key"]
    files = {"file": (meta.get("filename") or f"{key}{doc.get('ext') or ''}",
                      (data_dir / gd.rel_file(doc)).read_bytes(),
                      meta.get("mime") or "application/octet-stream")}
    form = {"title": meta.get("title") or key,
            "collection_name": f"{EVAL_PREFIX}-{run_id}-{key}",
            "scope_ids": json.dumps([iso["scope_ids"][key]]),
            "category_id": str(iso["category_id"])}
    accepted = await client.json("POST", "/kb/documents", data=form, files=files)
    job = await _wait_job(client, str(accepted["job_id"]), deadline, poll_s)
    record: dict[str, Any] = {"key": key, "job_id": accepted["job_id"],
                              "job_status": job.get("status"),
                              "document_id": job.get("document_id"),
                              "ingest_s": round(time.monotonic() - started, 1)}
    document_id = job.get("document_id")
    if document_id:
        document_id = int(document_id)
        await client.call("PATCH", f"/kb/documents/{document_id}",
                          json={"category_id": iso["category_id"]})
        record.update(await _settle(client, document_id, deadline, poll_s, settle_s,
                                    zero_wait_s, hits=hits))
        doc_row = await client.json("GET", f"/kb/documents/{document_id}")
        faqs = (await client.json("GET", "/kb/faq", params={
            "document_id": document_id, "limit": 500})).get("faq") or []
        content = await client.json("GET", f"/kb/documents/{document_id}/content",
                                    params={"limit": 500})
        record.update({
            "document_status": doc_row.get("status"),
            "faqs": [{k: f.get(k) for k in _FAQ_FIELDS} for f in faqs],
            "sections": [{k: s.get(k) for k in ("ord", "section_path", "text")}
                         for s in content.get("sections") or []],
            "gate_log": await _gate_entries(client, document_id)})
        if not keep:
            archived = await client.call("PATCH", f"/kb/documents/{document_id}",
                                         json={"status": "archived"})
            record["cleanup_status"] = archived.status_code
    record["elapsed_s"] = round(time.monotonic() - started, 1)
    return record


async def execute(args: argparse.Namespace, password: str) -> dict[str, Any]:
    manifest = gd.load_manifest(Path(args.manifest))
    data_dir, out_dir = Path(args.data_dir), Path(args.out)
    meta = gd.read_json(data_dir / gd.rel_meta())
    docs = gd.documents(manifest)
    if args.only:
        docs = [d for d in docs if d["key"] in set(args.only)]
    if args.limit:
        docs = docs[: args.limit]
    results_path = out_dir / "results.jsonl"
    done = {r.get("key") for r in gd.read_jsonl(results_path)}
    pending = [d for d in docs if d["key"] not in done]
    run_id = out_dir.name.lower().replace("_", "-")[:24] or "run"
    started = time.monotonic()
    async with httpx.AsyncClient(verify=tls_verify_for(args.base_url),
                                 timeout=args.http_timeout) as http:
        client = EvalClient(http, args.base_url, password, args.user)
        variant_path = out_dir / "variant.json"
        if not variant_path.is_file():
            gd.write_json(variant_path, {**await read_variant(client),
                                         "base_url": args.base_url, "user": args.user})
        before = await scrape(http, args.worker_metrics_url)

        async def hits() -> float | None:  # truncation detection while a document waits
            try:
                return await scrape(http, args.worker_metrics_url)
            except httpx.HTTPError:
                return None  # dropped port-forward: no early stop (run total stays authoritative)
        iso = await ensure_isolation(client, [d["key"] for d in pending])
        for doc in pending:
            print(f"[faq-golden] {doc['key']} …", file=sys.stderr)
            record = await run_document(
                client, doc, meta.get(doc["key"]) or {}, data_dir, iso, run_id,
                timeout_s=args.doc_timeout_s, poll_s=args.poll_s, settle_s=args.settle_s,
                zero_wait_s=args.zero_wait_s, hits=hits,
                keep=args.keep)
            with results_path.open("a", encoding="utf-8") as sink:
                sink.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(f"[faq-golden] {doc['key']} job={record['job_status']} "
                  f"settle={record.get('settle')} faqs={len(record.get('faqs') or [])} "
                  f"derive={record.get('derive_s')}s {record['elapsed_s']}s",
                  file=sys.stderr)
        after = await scrape(http, args.worker_metrics_url)
    hits = None if before is None or after is None else round(after - before)
    summary = {"documents": len(docs), "completed": len(pending),
               "resumed": len(docs) - len(pending), "base_url": args.base_url,
               "user": args.user, "worker_metrics_url": args.worker_metrics_url,
               "max_tokens_hits": hits, "elapsed_s": round(time.monotonic() - started, 1)}
    previous = gd.read_json(out_dir / "run.json") if (out_dir / "run.json").is_file() else {}
    if done:  # include prior documents even when --only selects a different document
        earlier = previous.get("max_tokens_hits")
        if not pending:
            summary["max_tokens_hits"] = earlier
        elif earlier is not None and hits is not None:
            summary["max_tokens_hits"] = int(earlier) + hits
        else:
            summary["max_tokens_hits"] = None
    gd.write_json(out_dir / "run.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the KB FAQ-generation golden")
    parser.add_argument("--out", required=True, help="run dir (results.jsonl, variant.json)")
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    parser.add_argument("--user", default=DEFAULT_USER)
    parser.add_argument("--password", default=None,
                        help=f"prefer {PASSWORD_ENV}; '{LOCAL_DEV_PASSWORD}' only for a "
                             "local dev host")
    parser.add_argument("--manifest", default=str(gd.MANIFEST_PATH))
    parser.add_argument("--data-dir", default=str(gd.DEFAULT_DATA_DIR))
    parser.add_argument("--only", action="append", default=[], metavar="DOC_KEY")
    parser.add_argument("--limit", type=int, default=None, help="first N manifest documents")
    parser.add_argument("--worker-metrics-url", default=None)
    parser.add_argument("--doc-timeout-s", type=float, default=1800.0)
    parser.add_argument("--poll-s", type=float, default=5.0)
    parser.add_argument("--settle-s", type=float, default=60.0,
                        help="quiet time after the FIRST FAQ / gate entry before reading")
    parser.add_argument("--zero-wait-s", type=float, default=900.0,
                        help="record a document with no FAQ and no gate entry as zero_yield")
    parser.add_argument("--http-timeout", type=float, default=120.0)
    parser.add_argument("--keep", action="store_true", help="do not archive the uploads")
    args = parser.parse_args(argv)
    try:
        password = resolve_password(args.base_url, args.password, os.environ)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    Path(args.out).mkdir(parents=True, exist_ok=True)
    if not args.worker_metrics_url:
        print("[faq-golden] WARNING: no --worker-metrics-url — max_tokens hits will be "
              "unknown and that gate NOT_CHECKABLE", file=sys.stderr)
    try:
        summary = asyncio.run(execute(args, password))
    except (RuntimeError, gd.ManifestError, FileNotFoundError, httpx.HTTPError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
