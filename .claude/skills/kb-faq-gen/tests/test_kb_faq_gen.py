"""Tests of the kb-faq-gen skill (spec kb-faq-gen-skill) — no infrastructure, synthetic text.

The gate and payload tests import the pipeline code, so they need the repo's packages
(skipped when absent). The upload test drives the CLI against a local fake API.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
REPO = SKILL.parents[2]
SCRIPT = SKILL / "scripts" / "kb_faq_gen.py"
PASSWORD = "fixture-pass-not-real"     # test fixture, never a real credential

sys.path.insert(0, str(REPO))
_spec = importlib.util.spec_from_file_location("kb_faq_gen_under_test", SCRIPT)
K = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(K)

SECTION_TEXT = ("Điều 3. Phụ cấp đi lại\n"
                "Nhân viên cửa hàng được hỗ trợ 500.000 đồng mỗi tháng khi làm việc\n"
                "cách nhà trên 20 km.\n"
                "Khoản hỗ trợ được trả cùng kỳ lương tháng.")
SECTIONS = [{"section_id": 11, "ord": 0, "section_path": "Điều 3. Phụ cấp đi lại",
             "chunk_count": 1, "text": SECTION_TEXT}]
DOC = {"id": 900, "title": "Quy định mẫu về phụ cấp (synthetic)"}


def faq(q, spans):
    return {"question": q, "paraphrases": ["a", "b", "khong dau"], "answer_spans": spans}


# ── R-1 · one skill for Claude and Kiro ──────────────────────────────────────

def test_kiro_skill_is_the_claude_skill():
    kiro = REPO / ".kiro" / "skills" / "kb-faq-gen"
    assert kiro.is_symlink()
    assert kiro.resolve() == SKILL.resolve()


# ── R-3 · find ───────────────────────────────────────────────────────────────

def test_pending_documents_counts_pipeline_faq_and_skips_documents_waiting_for_review():
    generated = [{"source_document_id": 1}, {"source_document_id": 1},
                 {"source_document_id": 2}, {"source_document_id": None}]
    waiting = [{"source_document_id": 2}]
    assert K.pending_documents(generated, waiting) == {1: 2}


# ── R-4 · payload = the pipeline's payload ───────────────────────────────────

def test_windows_are_substrings_within_the_cap():
    text = "\n".join(f"| dòng {i} | {'x' * 50} |" for i in range(200))
    parts = K.windows(text, 600)
    assert len(parts) > 1 and all(len(p) <= 600 and p in text for p in parts)


def test_payload_is_the_pipeline_payload_for_the_same_section():
    pytest.importorskip("psycopg")
    from services.runtime.knowledge import faq_gen_context as ctx_mod
    from services.runtime.knowledge import faq_gen_prompts, faq_gen
    payload = K.build_payload(DOC, SECTIONS)
    ctx = ctx_mod.build_context(SECTIONS, 0, document_title=DOC["title"])
    want = ctx_mod.derive_payload(SECTIONS[0], ctx, include_context=True,
                                  max_chars=faq_gen.MAX_SECTION_CHARS)
    assert payload["sections"] == [{"ord": 0, "section_id": 11, "part": "1/1", "payload": want}]
    assert (payload["system_prompt"], payload["tool"]) == faq_gen_prompts.prompt_for("A")


# ── R-6 · the pipeline gate ──────────────────────────────────────────────────

def _rows(faqs):
    return K.check_rows(SECTIONS, {"sections": [{"ord": 0, "section_id": 11, "faqs": faqs}]})


def test_verbatim_span_across_a_line_break_passes():
    pytest.importorskip("psycopg")
    span = ("Nhân viên cửa hàng được hỗ trợ 500.000 đồng mỗi tháng khi làm việc\n"
            "cách nhà trên 20 km.")
    [row] = _rows([faq("Nhân viên cửa hàng được phụ cấp đi lại bao nhiêu mỗi tháng?", [span])])
    assert row["gate"] == "ok", row
    assert "500.000 đồng" in row["answer"]


def test_invented_span_fails_the_gate():
    pytest.importorskip("psycopg")
    [row] = _rows([faq("Phụ cấp đi lại của nhân viên cửa hàng là bao nhiêu?",
                       ["Nhân viên được hỗ trợ 900.000 đồng."])])
    assert row["gate"] != "ok"


def test_only_five_per_item_and_a_repeated_question_is_dropped():
    pytest.importorskip("psycopg")
    span = "Khoản hỗ trợ được trả cùng kỳ lương tháng."
    q = "Phụ cấp đi lại của nhân viên cửa hàng được trả vào kỳ nào?"
    rows = _rows([faq(q, [span])] * 7)
    assert len(rows) == 5
    assert rows[0]["gate"] == "ok"
    assert {r["gate"] for r in rows[1:]} == {"duplicate_question"}


def test_output_naming_an_unknown_section_is_refused():
    pytest.importorskip("psycopg")
    with pytest.raises(K.Bad):
        K.check_rows(SECTIONS, {"sections": [{"ord": 9, "faqs": []}]})


# ── R-7 · upload: preview, then import only with --write ─────────────────────

@pytest.fixture()
def fake():
    calls: list[str] = []
    state = {"created": 1}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _handle(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path == "/api/auth/login":
                out = {"access_token": "access-1", "expires_in": 3600}
            else:
                dry = b'name="dry_run"\r\n\r\ntrue' in raw
                calls.append(f"{self.command} {self.path} dry_run={dry}")
                out = ({"summary": {"total": 1, "new": 1, "skip": 0, "error": 0}, "rows": []}
                       if dry else {"applied": {"created": state["created"], "faq_ids": [41]}})
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = _handle

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", calls, state
    server.shutdown()
    server.server_close()


def _upload(tmp_path, url, *extra):
    prof = tmp_path / ".config" / "agentos-api"
    prof.mkdir(parents=True, mode=0o700, exist_ok=True)
    (prof / "ci.env").write_text(f"AGENTOS_URL={url}\nAGENTOS_USERNAME=test.user\n"
                                 f"AGENTOS_PASSWORD={PASSWORD}\nAGENTOS_TIER=ci\n")
    (prof / "ci.env").chmod(0o600)
    work = tmp_path / "work"
    (work / "900").mkdir(parents=True)
    (work / "900" / "content.json").write_text(json.dumps({"sections": SECTIONS}))
    (work / "900" / "rows.json").write_text(json.dumps([
        {"ord": 0, "section_path": "Điều 3. Phụ cấp đi lại", "question": "Q?",
         "answer": "Khoản hỗ trợ được trả cùng kỳ lương tháng.", "paraphrases": ["a"],
         "gate": "ok", "detail": ""},
        {"ord": 0, "section_path": "", "question": "Bad?", "answer": "x", "paraphrases": [],
         "gate": "answer_not_verbatim", "detail": ""}]))
    # run the module with WORK_DIR pointed at the temp dir
    code = (f"import sys, importlib.util, pathlib; spec = importlib.util.spec_from_file_location("
            f"'k', {str(SCRIPT)!r}); k = importlib.util.module_from_spec(spec); "
            f"spec.loader.exec_module(k); k.WORK_DIR = pathlib.Path({str(work)!r}); "
            f"sys.exit(k.main(['upload', '900', *{list(extra)!r}]))")
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={"HOME": str(tmp_path), "PATH": os.environ.get("PATH", "")},
                          timeout=60), work


def test_upload_without_write_only_previews(tmp_path, fake):
    pytest.importorskip("openpyxl")
    url, calls, _ = fake
    out, work = _upload(tmp_path, url)
    assert out.returncode == 0, out.stderr
    assert calls == ["POST /api/kb/faq/import dry_run=True"]
    assert "preview only" in out.stdout
    assert PASSWORD not in out.stdout + out.stderr
    from openpyxl import load_workbook
    ws = load_workbook(work / "900" / "import-900.xlsx").active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0] == K.IMPORT_HEADER and len(rows) == 2      # the failed row is not uploaded


def test_upload_with_write_imports_after_the_preview(tmp_path, fake):
    pytest.importorskip("openpyxl")
    url, calls, _ = fake
    out, _ = _upload(tmp_path, url, "--write")
    assert out.returncode == 0, out.stderr
    assert calls == ["POST /api/kb/faq/import dry_run=True",
                     "POST /api/kb/faq/import dry_run=False"]
    result = json.loads(out.stdout)
    assert result["created"] == 1 and result["status"] == "Chờ duyệt"


def test_upload_reports_an_error_when_fewer_rows_were_created_than_previewed(tmp_path, fake):
    pytest.importorskip("openpyxl")
    url, _, state = fake
    state["created"] = 0
    out, _ = _upload(tmp_path, url, "--write")
    assert out.returncode == 1


# ── review fixes (Pass 1): find, paging, dedupe, shapes, write gate, cells, no leak ─────

class _KbApi:
    """A fake KB API: FAQ list, documents, paged content, import."""

    def __init__(self):
        self.calls: list[str] = []
        self.sections = [{"section_id": 100 + i, "ord": i, "section_path": f"Mục {i}",
                          "chunk_count": 1, "text": f"Dòng {i}."} for i in range(5)]
        self.faq = {("generated", "published"): [{"source_document_id": 1},
                                                 {"source_document_id": 2},
                                                 {"source_document_id": 3}],
                    ("manual", "candidate"): [{"source_document_id": 2}]}
        self.docs = {1: {"id": 1, "title": "Văn bản A", "lifecycle_status": "effective"},
                     3: {"id": 3, "title": "Văn bản C", "lifecycle_status": "removed"}}


@pytest.fixture()
def kbapi():
    import urllib.parse
    state = _KbApi()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _send(self, status, out):
            data = json.dumps(out).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _handle(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            url = urllib.parse.urlsplit(self.path)
            q = dict(urllib.parse.parse_qsl(url.query))
            if url.path == "/api/auth/login":
                return self._send(200, {"access_token": "tok-secret-value", "expires_in": 3600})
            state.calls.append(f"{self.command} {url.path} {sorted(q.items())}")
            if url.path == "/api/kb/faq":
                return self._send(200, {"faq": state.faq.get((q.get("origin"), q.get("status")),
                                                             []), "truncated": False})
            if url.path.endswith("/content"):
                off, lim = int(q.get("offset", 0)), min(int(q.get("limit", 50)), 2)
                return self._send(200, {"sections": state.sections[off:off + lim],
                                        "total": len(state.sections)})
            doc = state.docs.get(int(url.path.rsplit("/", 1)[-1]))
            return self._send(200, doc) if doc else self._send(404, {"error": "NOT_FOUND"})

        do_GET = do_POST = _handle

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", state
    server.shutdown()
    server.server_close()


def _run(tmp_path, url, *argv):
    prof = tmp_path / ".config" / "agentos-api"
    prof.mkdir(parents=True, mode=0o700, exist_ok=True)
    (prof / "ci.env").write_text(f"AGENTOS_URL={url}\nAGENTOS_USERNAME=test.user\n"
                                 f"AGENTOS_PASSWORD={PASSWORD}\nAGENTOS_TIER=ci\n")
    (prof / "ci.env").chmod(0o600)
    work = tmp_path / "work"
    code = (f"import sys, importlib.util, pathlib; sys.path.insert(0, {str(REPO)!r}); "
            f"spec = importlib.util.spec_from_file_location('k', {str(SCRIPT)!r}); "
            f"k = importlib.util.module_from_spec(spec); spec.loader.exec_module(k); "
            f"k.WORK_DIR = pathlib.Path({str(work)!r}); sys.exit(k.main({list(argv)!r}))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         env={"HOME": str(tmp_path), "PATH": os.environ.get("PATH", "")},
                         timeout=60)
    assert "tok-secret-value" not in out.stdout + out.stderr
    assert PASSWORD not in out.stdout + out.stderr
    return out, work


def test_find_lists_serving_documents_not_waiting_for_review(tmp_path, kbapi):
    url, _ = kbapi
    out, _ = _run(tmp_path, url, "find")
    assert out.returncode == 0, out.stderr
    # doc 2 has a hand-made FAQ waiting, doc 3 is removed: only doc 1 is left
    assert json.loads(out.stdout) == [{"document_id": 1, "title": "Văn bản A",
                                       "lifecycle": "effective", "generated_faq": 1}]


def test_prep_reads_every_page_of_the_content(tmp_path, kbapi):
    pytest.importorskip("psycopg")
    url, state = kbapi
    state.docs[7] = {"id": 7, "title": "Văn bản dài"}
    out, work = _run(tmp_path, url, "prep", "7")
    assert out.returncode == 0, out.stderr
    payload = json.loads((work / "7" / "payload.json").read_text())
    assert [i["ord"] for i in payload["sections"]] == [0, 1, 2, 3, 4]      # 3 pages of 2
    assert sum("/content" in c for c in state.calls) == 3


def test_prep_removes_stale_rows_and_import_files(tmp_path, kbapi):
    pytest.importorskip("psycopg")
    url, state = kbapi
    state.docs[7] = {"id": 7, "title": "x"}
    (tmp_path / "work" / "7").mkdir(parents=True)
    for name in ("output.json", "rows.json", "import-7.xlsx"):
        (tmp_path / "work" / "7" / name).write_text("old")
    _run(tmp_path, url, "prep", "7")
    assert not any((tmp_path / "work" / "7" / n).exists()
                   for n in ("output.json", "rows.json", "import-7.xlsx"))


def test_a_failed_question_does_not_block_the_same_question_that_passes():
    pytest.importorskip("psycopg")
    q = "Phụ cấp đi lại của nhân viên cửa hàng được trả vào kỳ nào?"
    rows = _rows([faq(q, ["Câu bịa không có trong văn bản."]),
                  faq(q, ["Khoản hỗ trợ được trả cùng kỳ lương tháng."])])
    assert [r["gate"] != "ok" for r in rows] == [True, False]


@pytest.mark.parametrize("bad", [
    {"ord": 0, "faqs": [{"question": "Q?", "answer_spans": "một chuỗi, không phải danh sách"}]},
    {"ord": 0, "faqs": [{"question": "Q?", "answer_spans": [1, 2]}]},
    {"faqs": []},
])
def test_malformed_agent_output_is_refused_not_guessed(bad):
    pytest.importorskip("psycopg")
    with pytest.raises(K.Bad):
        K.check_rows(SECTIONS, {"sections": [bad]})


def test_the_real_import_needs_write_even_when_called_directly(tmp_path, kbapi):
    url, _ = kbapi
    prof = tmp_path / ".config" / "agentos-api"
    prof.mkdir(parents=True, mode=0o700)
    (prof / "ci.env").write_text(f"AGENTOS_URL={url}\nAGENTOS_USERNAME=u\n"
                                 f"AGENTOS_PASSWORD={PASSWORD}\nAGENTOS_TIER=ci\n")
    (prof / "ci.env").chmod(0o600)
    (tmp_path / "x.xlsx").write_bytes(b"x")
    old_home = os.environ.get("HOME")
    os.environ["HOME"] = str(tmp_path)
    try:
        with pytest.raises(K.A.Refused):
            K._import(K.Api("ci"), 1, tmp_path / "x.xlsx", dry_run=False, write=False)
    finally:
        os.environ["HOME"] = old_home or ""


def test_a_cell_starting_with_equals_is_written_as_text(tmp_path):
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook
    rows = [{"ord": 0, "section_path": "", "question": "=Q?", "answer": "=SUM(A1)",
             "paraphrases": [], "gate": "ok"}]
    K.write_xlsx(rows, SECTIONS, tmp_path / "f.xlsx")
    ws = load_workbook(tmp_path / "f.xlsx").active
    assert [c.value for c in ws[2]][:2] == ["=Q?", "=SUM(A1)"]
    assert ws.cell(2, 2).data_type == "s"
