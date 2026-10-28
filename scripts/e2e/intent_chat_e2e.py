#!/usr/bin/env python3
"""intent_chat_e2e.py — the intent golden through BOTH chat doors, over the real ingress.

Spec ``docs/specs/tax-reconciliation-onboarding.html`` R-1/R-2, Verification row 1:
the 70-turn blind golden (``services/tests/fixtures/intent_golden/chat_routes.json``)
is sent as a real, DEDICATED user (Keycloak password grant, ``E2E_INTENT_USER``,
default ``e2e-api-peer`` — never ``finance.lead``, whose corpus other lanes and B's own
Cowork machine share) to

* the Portal door  ``POST /api/kb/chat``  (Tím, SSE), and
* the Cowork door  ``POST /api/chat``     (AI-SDK stream, surface ``cowork``),

and each turn is graded from the gateway's own audit row (``intent_event``: ``t0_top``,
``t1``, ``decision``, ``target``) — the record of what the router and the decision
tier actually did, not the reply text.

Setup is real too, and CLEAN (TD-0613): the run first retires what an earlier run of
this lane left published (shared teardown ``e2e_teardown``), then refuses to measure
if the user still owns any other published workflow (fail loud: a foreign workflow in
the corpus would make the number meaningless). The golden's three workflows are then
created FRESH through the teach path (chat → session → propose → activate, the T-30
hook writes their intent examples), reusing ``device_recon_e2e.teach_workflow``, and
retired again in a ``finally``. Golden ids are mapped to the created ids by name.
Workflow examples therefore come from what activation stores — the production corpus.

Metrics per door (rules §7.2: strict headline, lenient separate):
  strict      final routed label == expected (``kb`` = any ``kb:*`` / smalltalk / OOS)
  router_t0   the router's top-1 (T0) == expected, before any decision tier
  t1_strict   among turns sent to the decision tier, the tier's pick == expected
  lenient     strict, or a clarify offering the expected label, or status ↔ status:<id>
  false_run   an effectful route (``workflow:*``) the turn did not ask for — gate = 0
Gate: strict ≥ 0.95 and false_run = 0 on both doors, else exit 1.

    python3 scripts/e2e/intent_chat_e2e.py [--door portal|cowork] [--limit N] [--out DIR]
                                           [--golden FILE]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, __file__.rsplit("/", 1)[0])

import device_e2e_lib as L  # noqa: E402
import device_recon_e2e as R  # noqa: E402
import e2e_teardown as T  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "services" / "tests" / "fixtures" / "intent_golden" / "chat_routes.json"
STRICT_MIN = 0.95
KB_LIKE = ("kb:", "smalltalk", "out_of_scope")
SURFACE = {"portal": "kb_chat", "cowork": "cowork"}
#: The dedicated golden user (``runs.trigger`` holder with no machine and no other lane
#: publishing under its name while this lane runs).
USER = os.environ.get("E2E_INTENT_USER", "e2e-api-peer")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366
PASSWORD = os.environ.get("E2E_INTENT_PASSWORD", "demo")  # guardrail-ignore: standalone E2E CLI against the kind cluster, runs outside the app (no Settings import) — TD-0366


def kind_of(label: str) -> str:
    return "kb" if label.startswith(KB_LIKE) or label == "kb" else label.split(":", 1)[0]


def clean_fixture(ctx: dict, golden: dict) -> None:
    """Retire this lane's leftovers, then fail loud if the corpus is still not clean."""
    names = {wf["name"] for wf in golden["workflows"]}
    swept, errors = T.retire_leftovers(
        ctx["http"], ctx["token"], USER, min_age_s=0, reason="e2e-intent leftover",
        match=lambda name: name in names or name.startswith(T.LANE_PREFIX))
    print(f"    {L.DIM}teardown sweep: retired {len(swept)} leftover(s){L.RESET}")
    foreign = [f"{w['id']} {w['name']!r}" for w in
               T.published_by(ctx["http"], ctx["token"], USER)]
    if errors or foreign:
        raise SystemExit(f"intent fixture is NOT clean for {USER}: "
                         f"could not retire {errors}; still published {foreign}")


def ensure_workflows(ctx: dict, golden: dict) -> dict[str, str]:
    """golden workflow id → a FRESH published id (created through the teach path)."""
    return asyncio.run(_teach_all(ctx, golden))


async def _teach_all(ctx: dict, golden: dict) -> dict[str, str]:
    """Teach each golden workflow as a person does — recorded AND step-tested on a
    machine, which activate requires (TD-1925). The simulated machine exists only for
    this setup: it is revoked before measuring (the user owns no machine then)."""
    machine = L.Machine(display_name="e2e-intent-may")
    machine.link(ctx["http"], ctx["token"], username=USER)
    await machine.connect()
    ctx["machine"] = machine
    mapping: dict[str, str] = {}
    try:
        for wf in golden["workflows"]:
            report = L.Report()
            found = await R.teach_workflow(ctx, report, record=True, tag="G",
                                           workflow_name=wf["name"])
            if not found:
                raise SystemExit(f"could not create workflow {wf['name']!r}: "
                                 f"{[r.detail for r in report.failed]}")
            mapping[wf["id"]] = found
            print(f"    {L.DIM}{wf['id']} → {found} ({wf['name']}){L.RESET}")
    finally:
        await machine.close()
        ctx["http"].patch(f"/devices/{machine.device_id}", headers=ctx["token"].headers,
                          json={"status": "revoked", "reason": "e2e-intent setup xong"})
        ctx.pop("machine", None)
    return mapping


def last_event_id(surface: str) -> int:
    return int(L.sql(f"SELECT coalesce(max(id),0) FROM intent_event WHERE "
                     f"surface='{surface}' AND principal_sub='{USER}'") or 0)


def event_after(surface: str, after: int) -> dict | None:
    raw = L.sql(f"SELECT row_to_json(e) FROM intent_event e WHERE surface='{surface}' "
                f"AND principal_sub='{USER}' AND id > {after} ORDER BY id DESC LIMIT 1")
    return json.loads(raw) if raw else None


def _quota_wait(answer) -> float:
    """Seconds the server asked us to wait on a 429 (per-user chat quota), else 0."""
    if answer.status_code != 429:
        return 0.0
    try:
        return float(answer.headers.get("Retry-After") or 10)
    except ValueError:
        return 10.0


def portal_turn(ctx: dict, text: str) -> dict:
    """One Portal turn; a 429 is the per-user quota — honour Retry-After, never grade it."""
    for _ in range(6):
        try:
            return R.kb_chat_done(ctx["http"], ctx["token"], text)
        except RuntimeError as exc:
            if "HTTP 429" not in str(exc):
                raise
            time.sleep(15)
    raise RuntimeError("/kb/chat stayed rate-limited")


def cowork_turn(ctx: dict, text: str) -> dict:
    for _ in range(6):
        reply = _cowork_once(ctx, text)
        if reply["status"] != 429:
            if reply["status"] != 200:
                raise RuntimeError(f"/chat HTTP {reply['status']}")
            return reply
        time.sleep(reply["wait"])
    raise RuntimeError("/chat stayed rate-limited")


def _cowork_once(ctx: dict, text: str) -> dict:
    with ctx["http"].stream("POST", "/chat", headers={
            **ctx["token"].headers, "Idempotency-Key": f"e2e-intent-{uuid.uuid4().hex[:12]}"},
            json={"surface": "cowork", "conversation_id": f"e2e-intent-{uuid.uuid4().hex[:10]}",
                  "message": {"kind": "text", "text": text}}, timeout=180) as answer:
        if answer.status_code != 200:
            return {"status": answer.status_code, "wait": _quota_wait(answer) or 10,
                    "cards": []}
        cards = []
        for line in answer.iter_lines():
            if line.startswith("data: ") and "[DONE]" not in line:
                try:
                    frame = json.loads(line[6:])
                except ValueError:
                    continue
                if frame.get("type") == "data-chat_card":
                    cards.append(frame.get("data") or {})
        return {"status": answer.status_code, "wait": 0, "cards": cards}


def grade(item: dict, event: dict | None, mapping: dict[str, str]) -> dict:
    expected = item["expected"]
    for gid, real in mapping.items():
        expected = expected.replace(gid, real)
    if event is None:
        final, t0, t1 = "kb", "kb", None     # gateway not consulted ⇒ the KB path
    else:
        decision, target = event.get("decision"), str(event.get("target") or "")
        top = event.get("t0_top") or []
        t0 = str(top[0]["label"]) if top else "kb"
        t1 = event.get("t1")
        if decision in ("route", "missing"):
            final = target or "kb"
        elif decision == "fallback":
            final = "kb"
        else:
            final = str(decision)            # clarify / blocked
    exp_kind = kind_of(expected)

    def same(label: str) -> bool:
        return kind_of(label) == "kb" if exp_kind == "kb" else label == expected

    options = [str(o.get("label")) for o in ((t1 or {}).get("options") or [])
               if isinstance(o, dict)] if isinstance(t1, dict) else []
    lenient = same(final) or (final == "clarify" and any(same(o) for o in options)) or (
        exp_kind == "status" and kind_of(final) == "status")
    return {"id": item["id"], "text": item["text"], "expected": expected,
            "final": final, "t0": t0, "escalated": t1 is not None,
            "t1": t1, "strict": same(final), "router_t0": same(t0), "lenient": lenient,
            "false_run": final.startswith("workflow:") and final != expected}


def summarise(rows: list[dict], name: str) -> str:
    n = len(rows) or 1
    esc = [r for r in rows if r["escalated"]]
    return (f"{name}: n={len(rows)} strict={sum(r['strict'] for r in rows) / n:.3f} "
            f"router_t0={sum(r['router_t0'] for r in rows) / n:.3f} "
            f"escalated={len(esc)} t1_strict="
            f"{(sum(r['strict'] for r in esc) / len(esc)) if esc else 0:.3f} "
            f"lenient={sum(r['lenient'] for r in rows) / n:.3f} "
            f"false_run={sum(r['false_run'] for r in rows)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--door", action="append", choices=list(SURFACE), default=[])
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--golden", default=str(GOLDEN),
                        help="golden file (same schema; e.g. the held-out set in "
                             "scripts/e2e/fixtures/intent_heldout/)")
    parser.add_argument("--out", default=str(ROOT / "tmp" / "intent-chat" /
                                              time.strftime("%Y%m%d-%H%M%S")))
    args = parser.parse_args()
    L._assert_sandbox()
    golden_path = Path(args.golden)
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    items = golden["items"][: args.limit or None]
    ctx = {"http": L._client(), "token": L.Session(USER, PASSWORD)}
    ctx["published"] = T.Published(ctx["http"], ctx["token"], reason="e2e-intent lane artefact")
    print(f"{L.DIM}ingress {L.BASE} · user {USER} · golden {golden_path.name}{L.RESET}")
    try:
        clean_fixture(ctx, golden)
        mapping = ensure_workflows(ctx, golden)
        return measure(ctx, args, items, mapping)
    finally:
        errors = ctx["published"].retire_all()
        print(f"teardown: retired {len(ctx['published'].ids) - len(errors)}/"
              f"{len(ctx['published'].ids)} workflow(s) this run published")


def measure(ctx: dict, args: argparse.Namespace, items: list, mapping: dict) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    ok = True
    for door in args.door or list(SURFACE):
        surface = SURFACE[door]
        rows = []
        L.step(f"{door} — {len(items)} lượt qua {surface}")
        for item in items:
            before = last_event_id(surface)
            started = time.monotonic()
            try:
                reply = portal_turn(ctx, item["text"]) if door == "portal" else \
                    cowork_turn(ctx, item["text"])
                error = ""
            except Exception as exc:  # noqa: BLE001 — a transport error is graded, not hidden
                reply, error = {}, f"{type(exc).__name__}: {exc}"
            row = grade(item, event_after(surface, before), mapping)
            row.update(door=door, latency_s=round(time.monotonic() - started, 2),
                       error=error, reply_tier=reply.get("tier"),
                       reply_intent=reply.get("intent"),
                       cards=[c.get("card") for c in reply.get("cards", [])])
            rows.append(row)
            mark = "PASS" if row["strict"] else "FAIL"
            print(f"  [{item['id']}] {mark} exp={row['expected']} got={row['final']} "
                  f"t0={row['t0']} esc={row['escalated']} {row['latency_s']}s {error}")
        (out / f"{door}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows),
            encoding="utf-8")
        print(summarise(rows, f"{door} overall"))
        for kind in ("kb", "workflow", "status", "teach"):
            print("  " + summarise([r for r in rows if kind_of(r["expected"]) == kind], kind))
        strict = sum(r["strict"] for r in rows) / (len(rows) or 1)
        false_run = sum(r["false_run"] for r in rows)
        ok = ok and strict >= STRICT_MIN and false_run == 0
    print(f"\nresults: {out}")
    print(f"{'GATE PASS' if ok else 'GATE FAIL'} (strict ≥ {STRICT_MIN}, false_run = 0)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
