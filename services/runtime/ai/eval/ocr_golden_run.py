"""OCR golden runner — the production image read on every golden image (ocr-core-quality R-1).

    python -m services.runtime.ai.eval.ocr_golden_run \
        --golden s3://agentos-eval/ocr-golden/v1/ --golden-dir /work/golden \
        --out /work/out/<run-id> [--input shrunk|original] [--concurrency 4] [--limit N] \
        [--partition v1|added]
    python -m services.runtime.ai.eval.ocr_golden_score --golden /work/golden --run <out> \
        [--partition v1|added]
    python -m services.runtime.ai.eval.ocr_golden_report --run <out>   # | --compare A B

A COMPONENT eval: per image it calls exactly what a workflow step calls —
``_ref_document.read_document`` (the OCR of ``document_text_extract``) and, for an image
of a workflow that reads fields on the image, op ``extract`` with that pack step's own
``fields``, the OCR text as ``cross_text`` and — when that step binds ``code_candidates``
(R-5 source c) — the item's ``ticket_codes`` — on the real ``vision`` tier (H100). The
ingress / Temporal path is measured by the workflow golden (spec §Verification), not here.

It runs as a Job on dev EKS (launched through ``scripts/lib/eks-job.sh``, command in the
T-1 handoff), never ``kubectl exec`` into a serving pod, and inside
:class:`.ocr_golden_sandbox.Sandbox`: no ``Store()`` / migration, no import of the API app,
no DB or object-store write; the golden bucket is only read.

Output (``--out``, mode 0600, PII: OCR text of customer images — keep under ``tmp/``)::

    results.jsonl   one record per image: key, ocr_text, ocr_error, ocr_s, ocr_meta,
                    extraction {data, evidence, validation, image} | extract_error,
                    extract_s, pack {pack, version, step_id}, calls [{feature, status,
                    error_code, latency_ms, in, out}]   (append-only, resumable)
    run.json        run id, partition, input, concurrency, golden uri + sha256 per file, counts,
                    sandbox ledger (writes skipped, model calls), timings

Exit: 0 when every image was attempted (per-image failures are DATA, scored as such) ·
1 when the run stopped (sandbox violation, golden unreadable) · 2 on a usage error.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .ocr_golden_data import (
    DEFAULT_PARTITION, PARTITIONS, GoldenError, INPUT_DIRS, fetch_golden, image_key,
    load_golden, pack_fields,
)
from .ocr_golden_sandbox import MemoryDocumentStore, Sandbox, SandboxViolation

#: Calls in flight to the H100 vision tier (brief T-1: ≤ 4 — the shared serving GPU).
MAX_CONCURRENCY = 4
RESULTS = "results.jsonl"
RUN_META = "run.json"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def done_keys(out: Path) -> set[str]:
    path = out / RESULTS
    if not path.is_file():
        return set()
    keys = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            keys.add(json.loads(line)["key"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue  # a torn last line: that image is redone
    return keys


def golden_ref(item: dict[str, Any]) -> str:
    """The ref the production step would see, under the run tenant's scope."""
    name = Path(str((item.get("filenames") or ["image"])[0])).name or "image"
    return f"minio://ocr-golden/tenants/{item['tenant']}/ocr-golden/{item['key']}/{name}"


class Runner:
    def __init__(self, sandbox: Sandbox, *, golden_uri: str, input_kind: str, run_id: str,
                 fields_for: dict[str, dict[str, Any]]):
        self.sandbox, self.golden_uri, self.input_kind = sandbox, golden_uri, input_kind
        self.run_id, self.fields_for = run_id, fields_for

    def _bytes(self, item: dict[str, Any]) -> bytes:
        bucket, key = image_key(self.golden_uri, item, self.input_kind)
        return self.sandbox.raw_s3.get_object(Bucket=bucket, Key=key)["Body"].read()

    def one(self, item: dict[str, Any]) -> dict[str, Any]:
        from services.runtime.document_transport import resolve_document
        from services.runtime.operations import _ref_document
        from services.runtime.operations import extract as extract_op
        from services.runtime.operations.base import OpContext
        from services.runtime.specs.expr_engine import ExprEngine

        out: dict[str, Any] = {"key": item["key"], "input": self.input_kind}
        ref, mime = golden_ref(item), str(item.get("mime") or "")
        docs = MemoryDocumentStore()
        ctx = OpContext(expr=ExprEngine(), extra={
            "tenant_id": item["tenant"], "run_id": f"ocr-golden-{self.run_id}",
            "step_id": "ocr_golden", "dataset_kind": "synthetic", "document_store": docs})
        try:
            body = self._bytes(item)
        except Exception as exc:  # noqa: BLE001 — recorded per image, scored as not read
            out.update(ocr_error=f"golden_read: {type(exc).__name__}", ocr_text=None, calls=[])
            return out
        with self.sandbox.item(ref, body) as calls:
            t0 = time.perf_counter()
            text = None
            try:
                env = _ref_document.read_document([{"ref": ref, "mime": mime}],
                                                  {"max_files": 1}, ctx)
                text = resolve_document(env, store=docs)
                out["ocr_meta"] = {"ocr_low_text_pages":
                                   (env.get("metadata") or {}).get("ocr_low_text_pages")}
            except Exception as exc:  # noqa: BLE001 — the production refusal IS the result
                out["ocr_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
            out["ocr_s"] = round(time.perf_counter() - t0, 3)
            out["ocr_text"] = text
            spec = self.fields_for.get(item.get("pack_workflow") or "")
            if spec and text:
                out["pack"] = {k: spec[k] for k in ("pack", "version", "step_id")}
                t1 = time.perf_counter()
                try:
                    params = {"fields": spec["fields"], "cross_text": text}
                    if spec.get("code_candidates"):  # the step binds the ticket's codes (R-5 c)
                        params["code_candidates"] = item.get("ticket_codes") or []
                    res = asyncio.run(extract_op.execute(params, {"ref": ref, "mime": mime},
                                                         ctx))
                    out["extraction"] = {k: res.get(k) for k in
                                         ("data", "evidence", "validation", "image")}
                except Exception as exc:  # noqa: BLE001 — recorded, scored as held
                    out["extract_error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                out["extract_s"] = round(time.perf_counter() - t1, 3)
            out["calls"] = list(calls)
        return out


def _fields_for(golden: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for key, item in golden.items.items():
        pw, label = item.get("pack_workflow"), golden.labels.get(key) or {}
        if pw and label.get("pack_fields") and pw not in out:
            out[pw] = pack_fields(pw, label["pack_fields"])
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run the OCR golden on the production read path")
    p.add_argument("--golden", required=True, help="s3://bucket/prefix/ of the golden")
    p.add_argument("--golden-dir", required=True, type=Path,
                   help="where the golden JSONL files are mirrored (read by the scorer)")
    p.add_argument("--out", required=True, type=Path, help="run dir")
    p.add_argument("--input", choices=sorted(INPUT_DIRS), default="shrunk",
                   help="shrunk = the bytes production stored (default); original = source")
    p.add_argument("--concurrency", type=int, default=MAX_CONCURRENCY)
    p.add_argument("--limit", type=int, default=None, help="first N images (smoke)")
    p.add_argument("--partition", choices=sorted(PARTITIONS), default=DEFAULT_PARTITION,
                   help="v1 = the 82-image gate (default); added = the R-8 images (OQ-4)")
    p.add_argument("--no-resume", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 1 <= args.concurrency <= MAX_CONCURRENCY:
        print(f"ERROR: --concurrency must be 1..{MAX_CONCURRENCY}", file=sys.stderr)
        return 2
    from services.api.config import get_db_url

    started, t0 = _now(), time.perf_counter()
    sandbox = Sandbox()
    try:
        sandbox.install(get_db_url())
        fetch_golden(sandbox.raw_s3, args.golden, args.golden_dir, partition=args.partition)
        golden = load_golden(args.golden_dir, use_review=False, partition=args.partition)
        fields_for = _fields_for(golden)
    except (GoldenError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    os.chmod(args.out, 0o700)
    if args.no_resume and (args.out / RESULTS).exists():
        (args.out / RESULTS).unlink()
    done = done_keys(args.out)
    items = [golden.items[k] for k in sorted(golden.items)][: args.limit]
    todo = [i for i in items if i["key"] not in done]
    print(f"[run] {len(items)} image(s), {len(done & {i['key'] for i in items})} done, "
          f"{len(todo)} to run · partition {args.partition} · input {args.input} · "
          f"concurrency {args.concurrency}",
          flush=True)
    runner = Runner(sandbox, golden_uri=args.golden, input_kind=args.input,
                    run_id=args.out.name, fields_for=fields_for)
    lock = threading.Lock()
    results = args.out / RESULTS

    def run(item: dict[str, Any]) -> None:
        record = runner.one(item)
        with lock, results.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        os.chmod(results, 0o600)

    rc = 0
    pool = ThreadPoolExecutor(args.concurrency)
    try:
        for future in [pool.submit(run, item) for item in todo]:
            future.result()
    except SandboxViolation as exc:
        print(f"ERROR: sandbox violation — {exc}", file=sys.stderr)
        rc = 1
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    meta = {"run_id": args.out.name, "started": started, "finished": _now(),
            "wall_s": round(time.perf_counter() - t0, 1), "golden": args.golden,
            "golden_sha256": golden.sha256, "partition": golden.partition, "input": args.input,
            "concurrency": args.concurrency, "limit": args.limit,
            "images": len(items), "images_recorded": len(done_keys(args.out)),
            "packs": {pw: {k: s[k] for k in ("pack", "version", "step_id")}
                      for pw, s in sorted(fields_for.items())},
            "sandbox": dict(sandbox.ledger), "stopped": rc != 0}
    (args.out / RUN_META).write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
                                     encoding="utf-8")
    os.chmod(args.out / RUN_META, 0o600)
    print(f"[run] {meta['images_recorded']}/{len(items)} recorded · {meta['wall_s']} s · "
          f"sandbox {meta['sandbox']}", flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
