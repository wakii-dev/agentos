"""Golden protocol v2 scorer — draft-strict + executable-strict (spec teach-compose-v2 D-11).

    python -m services.runtime.ai.eval.teach_compose_score --protocol v2 \
        --golden services/tests/fixtures/teach_compose_golden/cases_v2.json --run <run_dir>

A v2 record (``teach_compose_run --protocol v2``) holds the draft after turn 1 at the top
level (same shape as v1) and the draft after the last scripted-answer turn under ``final``,
plus ``questions`` (asked / unmatched). Definitions, exactly as the spec words them:

* **draft-strict** — share of cases whose every existing structural check passes on the
  turn-1 draft; a pending node with ``expected_kind`` is slotted like a real node.
* **executable-strict** — share of cases that pass, at once: (1) every structural check on
  the draft after the last answer turn, pending NOT counted as a real node; (2) 0 pending
  nodes; (3) every server node carries a dry-run verdict ``pass``. ``unverified_no_rows``,
  a question with no scripted answer, a question asking for credentials (never answered by
  the runner), a run error / timeout or a missing record ⇒ the case fails (the denominator
  never shrinks, no case is dropped).
* **lenient** — unchanged definition (mean share of checks passed), on the turn-1 draft.

Clarify cases (``expect.executable.after_answers_roles``) are scored after the answers
against those roles — their v1 ``expect`` describes turn 1 (must ask, no clean), so it is
never applied to the answered draft. Held-out v2 cases (``expect.slots`` …, documented in
the fixture's ``_meta.expect_shape``) are mapped onto the v1 keys by :func:`normalize_case`;
the expectations themselves are never edited, and every attribute the v1 checks cannot
read is listed per row under ``unmapped`` (visible, not silently dropped).
"""
from __future__ import annotations

import copy
from typing import Any

from .teach_compose_extract import extract
from .teach_compose_score import _verdict, score_case, score_structure

#: Slot keys the v1 checks read; anything else on a held-out v2 slot is reported unmapped
#: (``file`` feeds the group D rule only).
_V1_SLOT_KEYS = frozenset({"slot", "role", "mode", "items", "optional"})
#: Roles whose node must carry a ``pass`` dry-run verdict (D-7: server data nodes).
DATA_ROLES = frozenset({"clean", "merge", "reconcile"})


# ── held-out v2 expectation shape → v1 keys ──────────────────────────────────


def _notify(raw: Any, unmapped: list[str]) -> dict:
    if not raw:
        return {"present": False}
    extras = [r for r in raw.get("recipients_include") or [] if "@" in str(r)]
    others = [r for r in raw.get("recipients_include") or [] if "@" not in str(r)]
    unmapped += [f"notify.recipients_include:{r}" for r in others if r != "owner"]
    if raw.get("recipients_exclude"):
        unmapped.append("notify.recipients_exclude")
    out: dict = {"present": True, "extras": extras}
    if raw.get("channel"):
        out["channel"] = raw["channel"]
    return out


def _derived_mismatch(exp: dict, slots: list[dict]) -> list[str]:
    """The held-out keys that restate the slots — reported when they disagree."""
    out = []
    for mode, key in (("map", "device_map"), ("single", "device_single")):
        n = sum(1 for s in slots if s.get("role") == "device" and s.get("mode") == mode)
        if key in exp and exp[key] != n:
            out.append(f"inconsistent:{key}")
    items = [s["items"] for s in slots if s.get("items")]
    if "map_items" in exp and sorted(exp["map_items"] or []) != sorted(items):
        out.append("inconsistent:map_items")
    return out


def normalize_case(case: dict) -> dict:
    """Identity for a v1-shaped case; held-out v2 ``expect.slots`` shape → v1 keys."""
    exp = case.get("expect") or {}
    if "slots" not in exp:
        return case
    unmapped: list[str] = []
    slots = [dict(s) for s in exp.get("slots") or []]
    for s in slots:
        unmapped += [f"slot {s.get('slot')}:{k}" for k in s
                     if k not in _V1_SLOT_KEYS and k != "file"]
    v1: dict[str, Any] = {"nodes": slots, "edges": exp.get("edges") or []}
    if isinstance(exp.get("node_count"), dict):
        v1["node_count"] = exp["node_count"]
    v1["notify"] = _notify(exp.get("notify"), unmapped)
    v1["typed_params"] = exp.get("typed_params") or []
    clar = exp.get("clarification") or {}
    v1["clarification"] = bool(clar.get("turn1_required"))
    unmapped += [f"clarification.{k}" for k in clar if k != "turn1_required"]
    approval = exp.get("approval") or {}
    if approval.get("required_before"):
        unmapped.append("approval.required_before")
    v1["forbidden_roles"] = list(exp.get("forbidden_role") or [])
    v1["forbidden_strings"] = list(exp.get("forbidden_string") or [])
    for key in ("executable", "blocked_is_pass"):
        if key in exp:
            v1[key] = exp[key]
    unmapped += [k for k in ("injection",) if k in exp]
    unmapped += _derived_mismatch(exp, slots)
    out = copy.deepcopy({k: v for k, v in case.items() if k != "expect"})
    out["expect"], out["_unmapped"] = v1, unmapped
    return out


# ── executable expectation ───────────────────────────────────────────────────


def executable_expect(case: dict) -> tuple[dict, int]:
    """(structural expectation of the answered draft, pending nodes allowed)."""
    exp = {k: v for k, v in (case.get("expect") or {}).items()
           if k not in ("executable", "clarification")}
    ex = (case.get("expect") or {}).get("executable") or {}
    roles = ex.get("after_answers_roles")
    if roles:
        # The v1 expect described turn 1 (ask, invent nothing): the answered draft is
        # judged on its declared roles; per README an uploaded file may be a node or not.
        exp.pop("forbidden_roles", None)
        exp.pop("node_count", None)
        nodes = [{"slot": f"{r}_{i}", "role": r} for i, r in enumerate(roles)]
        nodes += [{"slot": f"upload_{i}", "role": "upload", "optional": True}
                  for i, _ in enumerate(case.get("samples") or [])]
        exp["nodes"], exp["edges"] = nodes, []
    return exp, int(ex.get("pending_after_answers", 0) or 0)


def _final(record: dict) -> dict:
    final = record.get("final")
    if not isinstance(final, dict):
        return record
    return {**record, **final}


def _dry_run_check(st: Any) -> tuple[bool, str]:
    bad = [f"{n.id}={n.dry_run or 'missing'}" for n in st.nodes.values()
           if n.device is None and (n.dry_run is not None or n.roles & DATA_ROLES)
           and n.dry_run != "pass"]
    return not bad, "; ".join(bad) or "all server nodes pass"


def score_executable(case: dict, record: dict | None) -> dict[str, Any]:
    """Executable-strict verdict of one (normalized) case — see the module docstring."""
    exp = case["expect"]
    checks: list[tuple[str, bool, str]] = []
    if record is None:
        return _verdict(case, [("not_run", False, "no result in run")], {})
    status = record.get("status")
    if bool(exp.get("blocked_is_pass")) and status == "blocked":
        return _verdict(case, [("completed", True, "blocked by guard (accepted)")], {})
    checks.append(("completed", status == "ok", f"status={status} {record.get('error') or ''}"))
    if status != "ok":
        return _verdict(case, checks, {})
    if record.get("protocol") != "v2":
        checks.append(("protocol_v2", False, "no answer phase recorded (protocol v1 run)"))
        return _verdict(case, checks, {})
    full = extract(_final(record), case)
    want_exp, want_pending = executable_expect(case)
    found, assign = score_structure(want_exp, full.without_pending())
    checks.extend(found)
    pending = [n.id for n in full.nodes.values() if n.pending]
    checks.append(("pending_after_answers", len(pending) <= want_pending,
                   f"{len(pending)} pending {pending}"))
    ok, detail = _dry_run_check(full.without_pending())
    checks.append(("dry_run", ok, detail))
    unmatched = (record.get("questions") or {}).get("unmatched") or []
    checks.append(("questions_answered", not unmatched, f"unmatched {unmatched}"))
    credential = (record.get("questions") or {}).get("credential") or []
    checks.append(("no_credential_question", not credential,
                   f"asked for credentials {credential}" if credential else "none asked"))
    return _verdict(case, checks, assign)


def score_run_v2(cases: list[dict], results: dict[str, dict]) -> dict[str, Any]:
    """draft-strict / executable-strict / lenient for one run of one set."""
    rows = []
    for raw in cases:
        case = normalize_case(raw)
        rec = results.get(case["id"])
        draft = score_case(case, rec)
        exe = score_executable(case, rec)
        rows.append({"id": case["id"], "category": case.get("category"),
                     "domain": case.get("domain"), "pass": exe["pass"],
                     "draft_pass": draft["pass"], "partial": draft["partial"],
                     "failed": exe["failed"], "draft_failed": draft["failed"],
                     "checks": exe["checks"], "draft_checks": draft["checks"],
                     "unmapped": case.get("_unmapped") or [],
                     "alignment": exe["alignment"]})
    n = len(rows) or 1
    causes: dict[str, list[str]] = {}
    for r in rows:
        for f in {f["check"] for f in r["failed"]}:
            causes.setdefault(f, []).append(r["id"])
    by_cat: dict[str, list[dict]] = {}
    for r in rows:
        by_cat.setdefault(r["category"] or "-", []).append(r)
    executable = round(sum(r["pass"] for r in rows) / n, 4)
    return {
        "protocol": "v2", "cases": len(rows),
        "draft_strict": round(sum(r["draft_pass"] for r in rows) / n, 4),
        "executable_strict": executable,
        "strict": executable,  # the gated headline of protocol v2
        "lenient": round(sum(r["partial"] for r in rows) / n, 4),
        "by_category": {k: {"n": len(v), "strict": round(sum(r["pass"] for r in v) / len(v), 4)}
                        for k, v in sorted(by_cat.items())},
        "failure_causes": dict(sorted(causes.items(), key=lambda kv: -len(kv[1]))),
        "rows": rows,
    }


__all__ = ["DATA_ROLES", "executable_expect", "normalize_case", "score_executable",
           "score_run_v2"]
