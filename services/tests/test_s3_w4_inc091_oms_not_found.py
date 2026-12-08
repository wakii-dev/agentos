"""INC-09.1 1.8.1 (#2176, #2526; the INC-12.1 AD-69 pattern) — OMS answers an unknown order code with HTTP 403
``OMSAPI:00602``: that is the system's ANSWER «không tìm thấy đơn», not a read error. The three golden cases run the
FINISHED pack on the real ict-order-read mock contract (aegis ``tool_error_hook`` → ``report[].upstream_code``).
Any other 403 stays a lookup error. Red when reverted: ``test_reading_the_403_as_an_error_again_turns_red``.
PG-free (``pytest --noconftest``)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / "wf_ams_inc_09_1.jsonl"
PACK_ID, WF, TENANT = "ams-w4-channel-integration-check", "wf_ams_inc_09_1", "fptshop"
GONE = ("inc091_b3a_oms_403_not_found", "inc091_b7_b_oms_403_not_found")
OTHER = "inc091_b2_order_403_other_code"
CASES = (*GONE, OTHER)
REPLY = "s06f_reply_handoff"


def _pack() -> dict:
    return load_pack(PACK_ID)


def _step(pack: dict, sid: str) -> dict:
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    return next(s for s in wf["definition"]["steps"] if s["id"] == sid)


def _run(tmp_path: Path, pack: dict):
    config, *cases = GOLDEN.read_text(encoding="utf-8").splitlines()
    picked = [c for c in cases if c and json.loads(c)["id"] in CASES]
    assert len(picked) == len(CASES)
    golden = tmp_path / GOLDEN.name
    golden.write_text("\n".join([config, *picked]) + "\n", encoding="utf-8")
    code, scores, _ = run_golden(golden, tmp_path / "run", compile_workflows(pack, TENANT), tenant=TENANT)
    return code, sorted(c["id"] for c in scores["cases"] if not c["strict"])


def test_not_found_asks_the_requester_and_another_403_stays_a_lookup_error(tmp_path):
    assert _run(tmp_path, _pack()) == (0, [])


def _derivation(pack: dict, sid: str, name: str) -> dict:
    return next(d for d in _step(pack, sid)["params"]["derivations"] if d["as"] == name)


@pytest.mark.parametrize(("sid", "name", "case"), [
    ("s01b_trace", "a_read", "inc091_b3a_oms_403_not_found"),
    ("s01d_origin", "b_read", "inc091_b7_b_oms_403_not_found")])
def test_reading_the_403_as_an_error_again_turns_red(tmp_path, sid, name, case):
    pack = _pack()
    d = _derivation(pack, sid, name)
    assert "== 'OMSAPI:00602'" in d["expr"]
    d["expr"] = d["expr"].replace("== 'OMSAPI:00602'", "== 'never'")
    assert _run(tmp_path, pack) == (1, [case])


def test_taking_every_system_403_as_not_found_turns_red(tmp_path):
    pack = _pack()
    d = _derivation(pack, "s01b_trace", "a_read")
    d["expr"] = d["expr"].replace("== 'OMSAPI:00602'", "!= ''")
    assert _run(tmp_path, pack) == (1, [OTHER])


def test_the_not_found_texts_carry_no_technical_code():
    rows = next(t for t in _pack()["tables"] if t["name"] == "ams_w4_inc_09_1_guidance")["rows"]
    found = [r for r in rows if r["conclusion"].startswith("order_not_found")]
    assert len(found) == 3
    text = json.dumps(found, ensure_ascii=False)
    assert not [w for w in ("OMSAPI", "00602", "403", "API", "run_") if w in text]
