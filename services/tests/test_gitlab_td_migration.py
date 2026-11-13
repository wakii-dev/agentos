"""Unit tests for scripts/gitlab/td_to_issues.py + ensure_labels.py (no network; synthetic rows).

Spec: docs/specs/rules-global-gitlab-tracker.html T-2/T-3.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_DIR = ROOT / "scripts" / "gitlab"


def _load(name: str):
    sys.path.insert(0, str(_DIR))
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", _DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses resolve annotations via sys.modules
    spec.loader.exec_module(mod)
    return mod


td = _load("td_to_issues")
el = _load("ensure_labels")
AMAP = el.load_spec()["area_map"]
TODAY = "2026-10-30"


def _row(rid="TD-0042", sev="P2", area="api", desc="Mô tả ngắn", status="Open"):
    return f"| {rid} | 2026-10-01 | {sev} | {area} | MR !1 | {desc} | Sửa đi | {status} |"


# ── row splitting ────────────────────────────────────────────────────────────

def test_split_row_keeps_pipes_inside_code_and_escaped():
    cells = td.split_row(r"| a | `x | y` | b \| c | d |")
    assert cells == ["a", "`x | y`", "b | c", "d"]


def test_split_row_rejects_unterminated_row():
    with pytest.raises(ValueError):
        td.split_row("| a | b ")


def test_parse_ledger_reports_wrong_cell_count_with_line_number():
    text = "\n".join(["# head", _row(), "| TD-0043 | d | P1 | api | s | x | y | Open | extra |"])
    rows, failures = td.parse_ledger(text)
    assert [r["id"] for r in rows] == ["TD-0042"] and rows[0]["line"] == 2
    assert failures == [(3, "9 cells, expected 8")]


def test_parse_ledger_flags_duplicate_ids():
    rows, failures = td.parse_ledger("\n".join([_row(), _row(desc="khác")]))
    assert len(rows) == 1 and failures == [(2, "duplicate id TD-0042")]


# ── mapping ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,want", [
    ("Open", ("status::todo", False)),
    ("In-progress (stage 2)", ("status::doing", False)),
    ("Phần (a) Done, (b) Open", ("status::doing", False)),
    ("Deferred — chờ B", ("status::blocked", False)),
    ("**Done (MR !443)**", (None, True)),
    ("Done** (x)", (None, True)),
])
def test_map_status(raw, want):
    label, closed, _ = td.map_status(raw)
    assert (label, closed) == want


def test_map_status_unknown_is_todo_with_note():
    label, closed, note = td.map_status("Won't fix")
    assert label == "status::todo" and not closed and "không nhận ra" in note


def test_map_sev_p0_becomes_p1_with_note():
    assert td.map_sev("**P0**")[0] == "P1" and "P0" in td.map_sev("**P0**")[1]
    assert td.map_sev("**P1**") == ("P1", None)


@pytest.mark.parametrize("raw,want", [
    ("api", "api"),
    ("runtime/ai (Context)", "ai"),
    ("runtime", "worker"),
    ("ai/teach", "teach"),
    ("infra/keycloak (realm local)", "keycloak"),
    ("test (đỏ sẵn trên `ci`)", "test"),
    ("apps/cowork (Windows)", "cowork"),
    ("api/ui", "api"),
    ("ui-v2 (`components/teach/TeachActivatePanel.tsx`)", "ui"),
    ("`_op_grounding.py` 500/500", "ai"),
    ("zzz unknown", "misc"),
])
def test_map_area(raw, want):
    assert td.map_area(raw, AMAP) == want


def test_every_mapped_area_has_a_label():
    names = {lab["name"] for lab in el.load_spec()["labels"]}
    areas = set(AMAP["tokens"].values()) | {a for _, a in AMAP["text_rules"]} | {AMAP["fallback"]}
    assert {f"area::{a}" for a in areas} <= names


def test_short_title_strips_markdown_and_caps_length():
    t = td.short_title("**Đậm** `code` [link](http://x) " + "từ " * 60)
    assert t.startswith("Đậm code link") and len(t) <= td.TITLE_MAX and t.endswith("…")


def test_td_item_done_row_is_closed_with_evidence_and_footer():
    rows, _ = td.parse_ledger(_row(status="Done (commit abc123)"))
    it = td.td_item(rows[0], AMAP, TODAY)
    assert it.title.startswith("TD-0042 · ") and it.closed
    assert "abc123" in it.close_note and not any(x.startswith("status::") for x in it.labels)
    assert "Migrated from `docs/techdebt/TECHDEBT.md` (row TD-0042, line 1) on 2026-10-30" \
        in it.body
    assert it.labels[:3] == ["kind::tech-debt", "P2", "area::api"]


def test_title_regex_round_trips_for_idempotency():
    rows, _ = td.parse_ledger(_row())
    it = td.td_item(rows[0], AMAP, TODAY)
    assert td.TD_TITLE_RE.match(it.title).group(1) == it.key


# ── tracker ──────────────────────────────────────────────────────────────────

_TRACKER = """# T
## 2. Đang làm
| Ưu tiên | Việc | Trạng thái | Ghi chú |
|---|---|---|---|
| 0a | **Xưởng kb** — spec | 🟡 | x |
| 0a | **Xưởng kb** — spec | ✅ | bản trùng do merge |
| 1c | MR !5 xong | ✅ | |
| 4 | TD-0470 — đỏ | ⬜ | |
| 2026-10-28 | log lạc chỗ | x | |
## 3. Task
| ID | Việc | TT | Ghi chú |
|---|---|---|---|
| T-30 | `routes_catalog.py` | â¬œ | |
| 0b | dòng §2 lạc vào §3 | 🟡 | |
## 4. Bug
| ID | Mảng | Tóm tắt |
|---|---|---|
| TD-0198 | api | IDOR |
## 5. OQ
| ID | Câu hỏi | Chặn việc |
|---|---|---|
| OQ-39 | Cert ký số | T-21 |
## 6. Nhật ký
| 2026-10-30 | x | y |
"""


def test_parse_tracker_dedupes_fixes_mojibake_and_skips_covered():
    items, stats = td.parse_tracker(_TRACKER, AMAP, TODAY)
    by_key = {i.key: i for i in items}
    assert set(by_key) == {"TRK-S2-0a", "TRK-S3-T-30", "TRK-S5-OQ-39"}
    assert "status::doing" in by_key["TRK-S2-0a"].labels           # first occurrence wins
    assert "status::todo" in by_key["TRK-S3-T-30"].labels          # 'â¬œ' repaired to ⬜
    assert by_key["TRK-S5-OQ-39"].labels[0] == "kind::chore"
    assert "status::blocked" in by_key["TRK-S5-OQ-39"].labels
    assert stats["covered_by_td_issue"] == 2 and stats["done_skipped"] == 1
    assert stats["duplicate_row"] == 1 and stats["log_row_outside_s6"] == 1
    assert stats["s3_row_foreign_id"] == 1 and stats["mojibake_fixed"] == 1
    assert td.TRK_TITLE_RE.match(by_key["TRK-S3-T-30"].title).group(1) == "S3-T-30"


# ── secret scan + verify + labels plan ───────────────────────────────────────

def test_secret_scan_blocks_only_the_leaky_body():
    clean = td.Item(key="TD-0001", title="TD-0001 · ok", body="không có gì", labels=[])
    fake_key = "AKIA" + "QWERTYUIOPASDFGH"  # synthetic, assembled to keep this file clean
    leaky = td.Item(key="TD-0002", title="TD-0002 · lộ", body=f"key={fake_key}", labels=[])
    assert td.secret_scan([clean, leaky]) == {"TD-0002"}


def test_verify_reports_missing_extra_and_state_mismatch(capsys):
    rows, _ = td.parse_ledger("\n".join([_row("TD-0001"), _row("TD-0002", status="Done (x)")]))
    items = [td.td_item(r, AMAP, TODAY) for r in rows]
    have = {"TD-0002": {"state": "opened"}, "TD-0009": {"state": "opened"}}
    assert td.verify(items, have) == 1
    out = capsys.readouterr().out
    assert "missing=1 ['TD-0001']" in out and "extra=1 ['TD-0009']" in out
    assert "state_mismatch=1 ['TD-0002']" in out
    have_ok = {"TD-0001": {"state": "opened"}, "TD-0002": {"state": "closed"}}
    assert td.verify(items, have_ok) == 0


def test_plan_labels_creates_missing_and_updates_drift_only():
    wanted = [{"name": "P1", "color": "#c0392b", "description": "d"},
              {"name": "P2", "color": "#e67e22", "description": "d"},
              {"name": "P3", "color": "#95a5a6", "description": "d"}]
    existing = [{"id": 1, "name": "P1", "color": "#C0392B", "description": "d"},
                {"id": 2, "name": "P2", "color": "#000000", "description": "d"}]
    create, update = el.plan_labels(wanted, existing)
    assert [w["name"] for w in create] == ["P3"] and [u[0] for u in update] == [2]


def test_gitlab_client_refuses_paths_outside_the_project():
    gl = el.GitLab()
    with pytest.raises(el.GitLabError):
        gl._path("projects/999/issues")
    assert gl._path("labels") == "projects/frt-public-projects%2Faix-bo%2Fagentos/labels"


# ── review pass 1: duplicates, crash-resume close, no blind write retry ─────

def test_index_issues_reports_duplicate_title_prefixes():
    issues = [{"title": "TD-0001 · a", "iid": 1}, {"title": "TD-0001 · a (lặp)", "iid": 2},
              {"title": "TRK · S3-T-30 · x", "iid": 3}, {"title": "khác", "iid": 4}]
    found, dupes = td.index_issues(issues)
    assert found["TD-0001"]["iid"] == 1 and "TRK-S3-T-30" in found and dupes == ["TD-0001"]
    rows, _ = td.parse_ledger(_row("TD-0001"))
    items = [td.td_item(rows[0], AMAP, TODAY)]
    assert td.verify(items, {"TD-0001": {"state": "opened"}}, dupes) == 1


class _FakeGL:
    def __init__(self):
        self.calls = []

    def list_all(self, sub, params=""):
        return [{"title": "backlog", "id": 7}]

    def call(self, method, sub, body=None):
        self.calls.append((method, sub))
        return {"iid": 99, "web_url": "u"}


def test_apply_finishes_close_of_an_issue_left_open_by_a_crash(monkeypatch, tmp_path):
    monkeypatch.setattr(td, "ISSUE_MAP", tmp_path / "map.json")
    monkeypatch.setattr(td.subprocess, "run", lambda *a, **k: type("P", (), {"stdout": '{"id": 5}'}))
    rows, _ = td.parse_ledger(_row("TD-0001", status="Done (x)"))
    items = [td.td_item(rows[0], AMAP, TODAY)]
    gl = _FakeGL()
    have = {"TD-0001": {"iid": 12, "web_url": "u", "state": "opened"}}
    td.apply(gl, items, have)
    assert ("PUT", "issues/12") in gl.calls and not any(c == ("POST", "issues") for c in gl.calls)
    gl2 = _FakeGL()
    td.apply(gl2, items, {"TD-0001": {"iid": 12, "web_url": "u", "state": "closed"}})
    assert gl2.calls == []                                   # already closed: no write


def test_write_is_not_retried_on_an_ambiguous_failure(monkeypatch):
    attempts = []

    def fake_run(cmd, **kw):
        attempts.append(cmd)
        return type("P", (), {"stdout": "", "stderr": "HTTP 504 gateway timeout", "returncode": 1})
    monkeypatch.setattr(el.subprocess, "run", fake_run)
    monkeypatch.setattr(el.time, "sleep", lambda s: None)
    gl = el.GitLab(retries=3)
    with pytest.raises(el.GitLabError):
        gl.call("POST", "issues", {"title": "x"})
    assert len(attempts) == 1                                 # a 504 may have created it
    attempts.clear()
    with pytest.raises(el.GitLabError):
        gl.call("GET", "issues")
    assert len(attempts) == 4                                 # reads retry
