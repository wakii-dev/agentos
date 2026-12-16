#!/usr/bin/env python3
"""kb_faq_gen.py — FAQ of a knowledge-base document written by the agent, checked by the
pipeline's own gate, uploaded to Chờ duyệt.

Spec: docs/specs/kb-faq-gen-skill.html. Every AgentOS call goes through the agentos-api
skill (``agentos_api.py``: profile 0600 outside the repo, allowlist, write gate). The prompt,
the payload and the gate are imported from ``services/runtime/knowledge`` — one source with
the pipeline — so run it from the repo root with the repo's Python (``.venv/bin/python``).

  find                     documents that still have live FAQ made by the pipeline model
  prep   <doc_id>          download the document, write payload.json for the agent
  check  <doc_id>          verify the agent's output.json with the pipeline gate → rows.json
  upload <doc_id> [--write]  preview the import; with --write import it (rows land in Chờ duyệt)

Exit codes: 0 done · 1 the API answered with an error · 2 refused / bad input · 3 sign-in.
Never approves a FAQ and never removes or cancels one.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / ".claude" / "skills" / "agentos-api" / "scripts"))
import agentos_api as A  # noqa: E402  (the one AgentOS client)

WORK_DIR = ROOT / "tmp" / "kb-faq-gen"
PROMPT_VARIANT = "A"
LIST_LIMIT = 500                          # the API's own maximum for GET /kb/faq
CONTENT_PAGE = 200                        # the API's own maximum for GET .../content
LIVE_GENERATED = ("published", "candidate", "changes_requested")
NOT_SERVING = frozenset({"removed", "expired", "superseded", "replace_rejected"})
IMPORT_HEADER = ("Câu hỏi*", "Đáp án*", "Mục nguồn", "Cách hỏi khác")


class Bad(Exception):
    """Bad input or a missing file — nothing sent. Exit 2."""


def _pipeline():
    """Import the pipeline code lazily: ``find``/``upload`` must not need it."""
    sys.path.insert(0, str(ROOT))
    try:
        from services.runtime.knowledge import faq_gate, faq_gen, faq_gen_context, faq_gen_prompts
        from services.runtime.knowledge import faq_store
    except ImportError as exc:
        raise Bad(f"the repo's Python packages are missing ({exc}); run with .venv/bin/python "
                  "from the repo root") from None
    return faq_gate, faq_gen, faq_gen_context, faq_gen_prompts, faq_store


# ── API (through agentos_api) ────────────────────────────────────────────────

class Api:
    def __init__(self, profile_name: str):
        self.name = profile_name
        self.profile = A.load_profile(profile_name)
        A.check_url(self.profile["AGENTOS_URL"])
        self.routes = A.load_routes()
        _, self.cache = A.profile_paths(profile_name)

    def call(self, method: str, path: str, query=(), *, body: bytes | None = None,
             ctype: str = "application/json", write: bool = False):
        A.check_gates(self.routes, method, path, write=write, tier=A.tier_of(self.profile))
        _, raw = A.call_api(self.profile, self.cache, method, path, list(query), body, ctype)
        return A._parse(raw)

    def faq(self, **query) -> list[dict]:
        rows = self.call("GET", "/kb/faq", [*query.items(), ("limit", str(LIST_LIMIT))])
        truncated = isinstance(rows, dict) and bool(rows.get("truncated"))
        rows = rows.get("faq", []) if isinstance(rows, dict) else []
        if truncated or len(rows) >= LIST_LIMIT:
            print(f"warning: GET /kb/faq {query} hit the {LIST_LIMIT}-row limit; "
                  "the list may be incomplete", file=sys.stderr)
        return rows


def doc_dir(doc_id: int) -> Path:
    return WORK_DIR / str(doc_id)


def _load(path: Path):
    if not path.is_file():
        raise Bad(f"{path} is missing (run the earlier step first)")
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# ── find ─────────────────────────────────────────────────────────────────────

def pending_documents(generated: list[dict], manual_waiting: list[dict]) -> dict[int, int]:
    """Document id → number of live pipeline FAQ, minus documents that already have a
    hand-made FAQ waiting for approval (a previous upload a human has not reviewed yet)."""
    waiting = {int(r["source_document_id"]) for r in manual_waiting if r.get("source_document_id")}
    out: dict[int, int] = {}
    for row in generated:
        doc = row.get("source_document_id")
        if doc and int(doc) not in waiting:
            out[int(doc)] = out.get(int(doc), 0) + 1
    return dict(sorted(out.items()))


def cmd_find(api: Api, _args) -> int:
    generated = [r for s in LIVE_GENERATED for r in api.faq(origin="generated", status=s)]
    waiting = api.faq(origin="manual", status="candidate")
    found = []
    for doc_id, n in pending_documents(generated, waiting).items():
        try:
            doc = api.call("GET", f"/kb/documents/{doc_id}")
        except A.ApiError as exc:
            if exc.status != 404:                 # 401/403/5xx: say so, never an empty list
                raise
            print(f"warning: document {doc_id}: not found; skipped", file=sys.stderr)
            continue
        doc = doc.get("document", doc) if isinstance(doc, dict) else {}
        lifecycle = doc.get("lifecycle_status") or "legacy"
        if lifecycle in NOT_SERVING:
            continue
        found.append({"document_id": doc_id, "title": doc.get("title"), "lifecycle": lifecycle,
                      "generated_faq": n})
    print(json.dumps(found, ensure_ascii=False, indent=1))
    return A.EXIT_OK


# ── prep ─────────────────────────────────────────────────────────────────────

def windows(text: str, cap: int) -> list[str]:
    """Split a section longer than ``cap`` at line ends (a wider line at a cell bar or a
    space), so the whole section gets FAQ; every window is a substring of the section."""
    lines: list[str] = []
    for line in text.split("\n"):
        while len(line) > cap:
            cut = max(line.rfind("|", 0, cap), line.rfind(" ", 0, cap))
            cut = cut if cut > cap // 2 else cap - 1
            lines.append(line[:cut + 1])
            line = line[cut + 1:]
        lines.append(line)
    parts, cur = [], ""
    for line in lines:
        if cur and len(cur) + 1 + len(line) > cap:
            parts.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts


def build_payload(document: dict, sections: list[dict]) -> dict:
    _, faq_gen, ctx_mod, prompts, _ = _pipeline()
    system, tool = prompts.prompt_for(PROMPT_VARIANT)
    items = []
    for sec in sections:
        text = sec.get("text") or ""
        if not text.strip():
            continue
        ctx = ctx_mod.build_context(sections, int(sec["ord"]), document_title=document.get("title", ""))
        cap = faq_gen.MAX_SECTION_CHARS
        parts = windows(text, cap) if len(text) > cap else [text]
        for i, part in enumerate(parts):
            payload = ctx_mod.derive_payload({**sec, "text": part}, ctx, include_context=True,
                                             max_chars=cap)
            items.append({"ord": sec["ord"], "section_id": sec["section_id"],
                          "part": f"{i + 1}/{len(parts)}", "payload": payload})
    return {"document_id": document.get("id"), "title": document.get("title"),
            "prompt_variant": PROMPT_VARIANT, "system_prompt": system, "tool": tool,
            "sections": items}


def read_content(api: Api, doc_id: int) -> dict:
    """Every section, page by page (the API caps a page at ``CONTENT_PAGE``)."""
    sections: list[dict] = []
    while True:
        page = api.call("GET", f"/kb/documents/{doc_id}/content",
                        [("limit", str(CONTENT_PAGE)), ("offset", str(len(sections)))])
        if not isinstance(page, dict):
            raise Bad(f"document {doc_id}: the content answer is not an object")
        got = page.get("sections") or []
        sections.extend(got)
        if not got or len(sections) >= int(page.get("total") or 0):
            break
    if len(sections) < int(page.get("total") or 0):
        raise Bad(f"document {doc_id}: read {len(sections)} of {page.get('total')} sections")
    return {"document_id": doc_id, "sections": sections, "total": len(sections)}


def cmd_prep(api: Api, args) -> int:
    doc = api.call("GET", f"/kb/documents/{args.doc_id}")
    doc = doc.get("document", doc) if isinstance(doc, dict) else {}
    content = read_content(api, args.doc_id)
    sections = content["sections"]
    if not sections:
        raise Bad(f"document {args.doc_id} has no sections (not ingested, or OCR not reviewed)")
    out = doc_dir(args.doc_id)
    _dump(out / "document.json", doc)
    _dump(out / "content.json", content)
    payload = build_payload(doc, sections)
    _dump(out / "payload.json", payload)
    for stale in ("output.json", "rows.json", f"import-{args.doc_id}.xlsx"):
        (out / stale).unlink(missing_ok=True)           # never check or upload a stale answer
    print(json.dumps({"document_id": args.doc_id, "title": doc.get("title"),
                      "items": len(payload["sections"]), "payload": str(out / "payload.json"),
                      "write_output_to": str(out / "output.json")}, ensure_ascii=False, indent=1))
    return A.EXIT_OK


# ── check ────────────────────────────────────────────────────────────────────

def _item_faqs(item) -> tuple[int, list]:
    """The shape the pipeline's tool answer has; anything else is refused, never guessed."""
    if not isinstance(item, dict) or type(item.get("ord")) is not int:
        raise Bad(f"output.json: every section entry needs an integer 'ord', got {item!r:.80}")
    faqs = item.get("faqs") or []
    if not isinstance(faqs, list) or any(
            not isinstance(f, dict) or not isinstance(f.get("answer_spans"), list)
            or not all(isinstance(x, str) for x in f["answer_spans"]) for f in faqs):
        raise Bad(f"output.json section {item['ord']}: 'faqs' must be a list of objects whose "
                  "'answer_spans' is a list of strings")
    return item["ord"], faqs


def check_rows(sections: list[dict], output: dict) -> list[dict]:
    """Every proposal through the pipeline's own steps: coerce + cap (``_coerce_faqs``) →
    widen to whole sentences → verbatim gate + answer quality gate → one row per question
    (the first that passes wins)."""
    gate, faq_gen, ctx_mod, _, store = _pipeline()
    by_ord = {int(s["ord"]): s for s in sections}
    rows, seen = [], set()
    for item in output.get("sections") or []:
        ord_, faqs = _item_faqs(item)
        if ord_ not in by_ord:
            raise Bad(f"output.json names section ord {ord_}, which the document does not have")
        text = str(by_ord[ord_].get("text") or "")
        props = faq_gen._coerce_faqs(faqs, ord_)
        if len(props) < len(faqs):
            print(f"note: section {ord_}: {len(faqs) - len(props)} FAQ dropped (over the cap, "
                  "or no question / no answer span)", file=sys.stderr)
        for prop in props:
            prop = faq_gen._with_full_sentences(prop, text)
            verdict = gate.verify_spans(text, prop.answer_spans)
            if verdict.ok:
                ctx = ctx_mod.build_context(sections, ord_)
                verdict = gate.verify_answer_quality(
                    prop.question, prop.answer_spans,
                    heading_lines=ctx_mod.heading_lines(ctx, text, prop.answer_spans),
                    qualifier_context=ctx_mod.qualifier_context(ctx, text, prop.answer_spans,
                                                                scopes=()), scopes=())
            key = store.question_key(prop.question)
            status = "ok" if verdict.ok else verdict.reason
            if verdict.ok and key in seen:
                status = "duplicate_question"
            if status == "ok":
                seen.add(key)
            rows.append({"ord": ord_, "section_path": by_ord[ord_].get("section_path") or "",
                         "question": prop.question,
                         "answer": store.answer_from_spans(prop.answer_spans),
                         "paraphrases": list(prop.paraphrases), "gate": status,
                         "detail": "" if verdict.ok else getattr(verdict, "detail", "")})
    return rows


def cmd_check(_api, args) -> int:
    out = doc_dir(args.doc_id)
    sections = _load(out / "content.json")["sections"]
    rows = check_rows(sections, _load(out / "output.json"))
    _dump(out / "rows.json", rows)
    ok = [r for r in rows if r["gate"] == "ok"]
    for r in rows:
        print(f"{'ok  ' if r['gate'] == 'ok' else 'FAIL'} [{r['ord']}] {r['question']}"
              + ("" if r["gate"] == "ok" else f"  — {r['gate']}: {r['detail']}"))
    print(f"{len(ok)} of {len(rows)} pass; rows.json written")
    return A.EXIT_OK if ok else A.EXIT_REFUSED


# ── upload ───────────────────────────────────────────────────────────────────

def write_xlsx(rows: list[dict], sections: list[dict], path: Path) -> int:
    try:
        from openpyxl import Workbook
    except ImportError:
        raise Bad("openpyxl is missing; run with .venv/bin/python") from None
    paths = [s.get("section_path") or "" for s in sections if (s.get("text") or "").strip()]
    wb = Workbook()
    ws = wb.active
    ws.title = "FAQ"
    ws.append(list(IMPORT_HEADER))
    n = 0
    for r in rows:
        if r["gate"] != "ok":
            continue
        unique_path = r["section_path"] if paths.count(r["section_path"]) == 1 else ""
        ws.append([r["question"], r["answer"], unique_path,
                   "; ".join(p.replace(";", ",") for p in r["paraphrases"][:10])])
        for cell in ws[ws.max_row]:
            cell.data_type = "s"                  # text, never a formula ("=…" stays text)
        n += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return n


def _import(api: Api, doc_id: int, xlsx: Path, *, dry_run: bool, write: bool):
    from form_upload import encode             # sibling module of agentos_api
    body, ctype = encode([("document_id", str(doc_id)), ("dry_run", "true" if dry_run else "false")],
                         [("file", xlsx)])
    # The preview (dry_run=true) is a pure read on the server (routes_kb_faq_import.py), so it
    # passes the write gate without --write; the import itself goes through the gate with the
    # user's own --write.
    return api.call("POST", "/kb/faq/import", body=body, ctype=ctype, write=dry_run or write)


def cmd_upload(api: Api, args) -> int:
    out = doc_dir(args.doc_id)
    sections = _load(out / "content.json")["sections"]
    xlsx = out / f"import-{args.doc_id}.xlsx"
    if write_xlsx(_load(out / "rows.json"), sections, xlsx) == 0:
        raise Bad("rows.json has no row that passed the gate; nothing to upload")
    preview = _import(api, args.doc_id, xlsx, dry_run=True, write=False)
    summary = preview.get("summary", {}) if isinstance(preview, dict) else {}
    issues = [f"{r.get('line')}:{r.get('action')}:{r.get('reason')}"
              for r in (preview.get("rows") or []) if r.get("action") != "new"]
    result = {"document_id": args.doc_id, "preview": summary, "preview_issues": issues}
    if args.write and summary.get("new"):
        applied = _import(api, args.doc_id, xlsx, dry_run=False, write=True).get("applied", {})
        result["created"] = applied.get("created", len(applied.get("faq_ids") or []))
        result["faq_ids"] = applied.get("faq_ids") or []
        result["status"] = "Chờ duyệt"
    elif not args.write:
        result["note"] = "preview only; rerun with --write after the user agreed"
    else:
        result["note"] = "nothing new to import (every line is a skip or an error)"
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if args.write and summary.get("new") and result.get("created") != summary.get("new"):
        return A.EXIT_API
    return A.EXIT_OK


# ── command line ─────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kb_faq_gen.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--profile", help="agentos-api profile (default: $AGENTOS_PROFILE, else ci)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("find")
    for name in ("prep", "check", "upload"):
        p = sub.add_parser(name)
        p.add_argument("doc_id", type=int)
        if name == "upload":
            p.add_argument("--write", action="store_true",
                           help="import for real (only after the user agreed)")
    return ap


COMMANDS = {"find": cmd_find, "prep": cmd_prep, "check": cmd_check, "upload": cmd_upload}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    profile = (args.profile
               or os.environ.get("AGENTOS_PROFILE")  # guardrail-ignore: profile picker of a dev CLI outside services/, same as agentos_api.py
               or A.DEFAULT_PROFILE)
    try:
        api = None if args.cmd == "check" else Api(profile)
        return COMMANDS[args.cmd](api, args)
    except (A.Refused, Bad, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return A.EXIT_REFUSED
    except A.LoginFailed as exc:
        print(f"login: {exc}", file=sys.stderr)
        return A.EXIT_LOGIN
    except A.ApiError as exc:
        print(A.render(A.error_view(exc.status, exc.body), A.DEFAULT_MAX_BYTES))
        return A.EXIT_API


if __name__ == "__main__":
    sys.exit(main())
