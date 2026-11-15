"""WF-W1-03 (nhắc ticket im lặng >24h) golden trên fake engine — spec
ams-w1-03-stale-comment-remind, issue #1751.

Pinned (synthetic, PII-clean): 4 nhánh ra đúng 4 comment khi được duyệt; 0 ticket ⇒
không duyệt, không ghi; duyệt từ chối ⇒ không ghi; ticket có comment <24h hoặc chỉ
comment ack ngắn ⇒ op loại, không ghi; ticket đã được nhắc hôm nay ⇒ không nhắc lại (R-9, #2106). ``now`` cố định qua ``_param_clock`` trong
``extra.run_inputs`` để op ``comment_staleness`` tất định (không đọc wall clock)."""
from __future__ import annotations

from pathlib import Path

from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.runtime.workforce_seed import load_pack

PACK_ID = "ams-w1-ticket-coordination"
TENANT = "long_chau"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_w1_03.jsonl"

#: Frozen run clock the op measures staleness against (golden comments are dated against it).
CLOCK = {"run_inputs": {"_param_clock": {"at": "2026-10-31T17:00:00+07:00",
                                         "tz": "Asia/Ho_Chi_Minh"}}}


def test_w1_03_golden_passes(tmp_path):
    workflows = compile_workflows(load_pack(PACK_ID), TENANT)
    code, scores, _ = run_golden(GOLDEN, tmp_path, workflows, tenant=TENANT, extra=CLOCK)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["unapproved_writes"] == 0
