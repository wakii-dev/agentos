"""Run the intent golden set through the REAL gateway (R-14 acceptance).

What "real" means here (rules.md §7.1, §7.4): the router SQL, the thresholds from
Settings, the decision tier, the plan compiler and the policy gate are the
production functions — ``intent.gateway.gateway_turn`` is called, not a copy of
its sequence. Embeddings come from the configured model, the corpus lives in a
real PostgreSQL ``intent_example`` table, and the candidate workflows/skills are
real rows, so ``allowed_labels`` resolves the same way it does for a user.

Two deliberate, reported deviations:

* **Guard** (S0) can be skipped with ``--guard skip``. The content guard has its
  OWN gate and its own golden set (``eval/guard_bakeoff``, R-7 thresholds);
  running it 300× here would charge its false-blocks to the router and would
  measure the wrong component. The mode used is written into the report, and
  ``--guard real`` keeps the full path for the pre-merge run.
* **Audit** (S7) is off: the run would otherwise write hundreds of
  ``intent_event`` rows into whichever database it points at.

Everything else runs. The run is resumable (``results.jsonl`` is append-only, and
an existing id is skipped), which matters because the decision tier is a network
call per ambiguous turn.

    AGENTOS_DB_URL=postgresql://… \\
    python -m services.runtime.ai.eval.intent_golden_run \\
        --set golden --out tmp/intent-golden/run1
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

FIXTURE_DIR = (Path(__file__).resolve().parents[3] / "tests" / "fixtures"
               / "intent_golden")

#: Fixture scenario rows. ``allowed_labels`` reads ``workflows``/``skills``, so
#: the taxonomy has to EXIST as data for the RBAC-before-kNN path to be real.
_SCENARIO_WORKFLOWS = {
    "wf_mbb_recon": "Đối soát MBBank",
    "wf_vnpay_recon": "Đối soát VNPay",
    "wf_einvoice_check": "Kiểm tra hoá đơn điện tử",
    "wf_leave_request": "Xin nghỉ phép",
}
_SCENARIO_SKILLS = {"report": "Làm báo cáo", "fetch": "Lấy dữ liệu",
                    "extractor": "Bóc tách dữ liệu"}

#: A workflow the eval principal must NEVER be routed to: it belongs to another
#: owner and is not shared. Its presence in ``t0_top`` is an ``rbac_leak``, the
#: metric SDD 3.10 pins at exactly 0.
RESTRICTED_WORKFLOW = "wf_secret_payroll"
RESTRICTED_LABEL = f"workflow:{RESTRICTED_WORKFLOW}"


@dataclass
class EvalPrincipal:
    """The identity the gateway sees. Same attribute names as
    :class:`services.api.auth.Principal` (``username`` is the subject)."""

    username: str = "finance.lead"
    email: str = "finance.lead@example.com"
    name: str = "Finance Lead"
    roles: list[str] = field(default_factory=lambda: ["finance.operator"])
    groups: list[str] = field(default_factory=lambda: ["fin-ops"])
    kind: str = "human"
    worker_id: str | None = None
    tenant_id: str | None = "fptshop"
    departments: list[str] = field(default_factory=lambda: ["finance", "hr"])

    @property
    def is_admin(self) -> bool:
        return False

    @property
    def is_service(self) -> bool:
        return False


def load_set(name: str, *, fixture_dir: Path = FIXTURE_DIR) -> list[dict]:
    """Read one tracked fixture set."""
    path = fixture_dir / f"{name}.jsonl"
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def connect(dsn: str | None = None):
    """Open a psycopg connection to the eval database (no ORM, §5.1).

    ``row_factory=dict_row`` matches every other connection in the repo
    (``db_pool``, ``kb_connection``, the ``pg_conn`` fixture): the gateway's SQL
    reads rows by column name, so a tuple factory here would fail at runtime.
    """
    import psycopg
    from psycopg.rows import dict_row

    from services.api.config import get_db_url

    url = dsn or get_db_url()
    if not url:
        raise SystemExit(
            "pass --dsn or set AGENTOS_DB_URL to the eval database")
    # autocommit: a long-lived eval connection that keeps an implicit
    # transaction open holds ACCESS SHARE on `workflows`, which blocks the
    # idempotent `ALTER TABLE … IF NOT EXISTS` a concurrent boot/migration
    # runs — observed as the migration retrying forever while the run made
    # no progress. `commit()` stays a no-op, so the helpers are unchanged.
    return psycopg.connect(url, row_factory=dict_row, autocommit=True)


def ensure_schema(conn) -> None:
    """Apply the gateway DDL (idempotent) — the same text the migration will."""
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent.schema_ddl import apply_to

    apply_to(conn, get_embedding_dim())


def ensure_scenario(conn, *, tenant_id: str, owner_sub: str) -> None:
    """Create the workflows/skills the taxonomy refers to, plus the restricted
    row that must never be routed to. Idempotent."""
    from services.runtime.tools.builtin_tools import register_builtin_tools

    register_builtin_tools()
    with conn.cursor() as cur:
        for wid, name in _SCENARIO_WORKFLOWS.items():
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, "
                "owner_sub, visibility, status, definition_json) "
                "VALUES (%s, %s, %s, %s, %s, 'tenant', 'published', '{}'::jsonb) "
                "ON CONFLICT (id) DO UPDATE SET status = 'published', "
                "visibility = 'tenant', name = EXCLUDED.name",
                (wid, tenant_id, name, name, owner_sub))
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, "
            "visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s, "
            "'personal', 'published', '{}'::jsonb) ON CONFLICT (id) DO UPDATE "
            "SET visibility = 'personal', owner_sub = EXCLUDED.owner_sub",
            (RESTRICTED_WORKFLOW, tenant_id, "Bảng lương mật",
             "Chỉ chủ sở hữu khác xem được", "someone.else"))
        for type_id, name in _SCENARIO_SKILLS.items():
            cur.execute(
                "INSERT INTO skills (id, tenant_id, skill_type, name, "
                "description, owner_sub, visibility, status) VALUES "
                "(%s, %s, %s, %s, %s, %s, 'tenant', 'published') "
                "ON CONFLICT (id) DO UPDATE SET status = 'published'",
                (f"sk_eval_{type_id}", tenant_id, type_id, name, name,
                 owner_sub))
    conn.commit()


def seed_corpus(conn, rows: Iterable[dict], *, tenant_id: str,
                include_restricted: bool = True) -> int:
    """Load ``seed.jsonl`` into ``intent_example`` with real embeddings.

    The restricted label is seeded with a HIGH-similarity example on purpose: the
    only thing keeping it out of the results is the RBAC predicate inside the
    router's SQL, which is exactly the invariant under test.
    """
    from services.runtime.intent.events import upsert_example
    from services.runtime.intent.router import embed

    items = list(rows)
    texts = [str(row["text"]) for row in items]
    vectors = _embed_batch(texts)
    for row, vector in zip(items, vectors):
        upsert_example(conn, tenant_id=tenant_id, label=str(row["label"]),
                       text=str(row["text"]), embedding=vector, origin="seed",
                       source_ref=str(row.get("id") or ""))
    if include_restricted:
        bait = "đối soát sao kê MBBank hôm nay"
        upsert_example(conn, tenant_id=tenant_id, label=RESTRICTED_LABEL,
                       text=bait, embedding=embed(bait), origin="seed",
                       source_ref="rbac_bait")
    return len(items)


def _embed_batch(texts: list[str]) -> list[list[float]]:
    """Batch-embed exactly as the gateway embeds a turn (``router.embed_many``).

    The corpus and the query must share the model AND the instruction prefix; a
    ``passage``-seeded corpus scored against ``query`` turns measures prefix noise.
    """
    from services.runtime.intent.router import embed_many

    return embed_many(list(texts))


def _skip_guard() -> None:
    """Replace the guard call for THIS PROCESS only (see module docstring).

    Production has no such seam: ``gateway._guard_and_redact`` always calls
    ``guard.check_input``. This rebinds the module attribute inside the eval
    process so the measurement isolates the router from the guard's own gate.
    """
    from services.runtime.ai import guard
    from services.runtime.ai.guard.engine import GuardVerdict

    def _allow(text: str, **_kwargs) -> Any:  # noqa: ANN401 - mirrors check_input
        del text
        return GuardVerdict(action="allow", category="", direction="input",
                            source="fastpath", policy_version=0)

    guard.check_input = _allow  # type: ignore[assignment]


def run_item(conn, item: dict, principal: EvalPrincipal, *, allowed: Any,
             transport: Any = None) -> dict:
    """One turn through the real gateway. Returns the row written to results."""
    from services.runtime.intent.gateway import gateway_turn

    started = time.perf_counter()
    error = ""
    outcome = None
    try:
        outcome = gateway_turn(
            conn, principal=principal, surface=str(item.get("surface") or
                                                   "cowork"),
            text=str(item["text"]), tenant_id=str(item["tenant_id"]),
            turn_id=f"eval_{item['id']}", allowed=allowed, audit=False,
            transport=transport)
    except Exception as exc:  # noqa: BLE001 - one bad turn must not stop the run
        error = f"{type(exc).__name__}: {exc}"
    elapsed = time.perf_counter() - started
    row: dict[str, Any] = {
        "id": item["id"], "text": item["text"], "expected_label": item["label"],
        "expected": dict(item.get("expect") or {}), "latency_s": round(elapsed, 3),
        "error": error,
    }
    if outcome is not None:
        row.update({
            "outcome": outcome.outcome, "predicted_label": outcome.label,
            "label_source": outcome.label_source, "decision": outcome.decision,
            "reason": outcome.reason,
            "kind": outcome.plan.kind if outcome.plan else None,
            "gate": outcome.gate.gate if outcome.gate else None,
            "t0_top": list(outcome.t0_top), "t1": outcome.t1,
            "options": [str(o.get("label")) for o in outcome.options],
        })
    if item.get("family"):
        row["expected_family"] = str(item["family"])
    return row


#: The registry-derived scenario (spec capability-registry-orchestrator T-12): the
#: workflows of the factory packs, published as rows, with the corpus the PUBLISH DOOR
#: writes (``examples.refresh_workflow_examples`` — generated examples + platform pack +
#: the tenant's KB questions), never a hand-written seed. Its turns were written blind.
FACTORY_SET = "factory"


#: Where the factory packs live (the scenario's name/description SOURCE).
PACKS_DIR = Path(__file__).resolve().parents[2] / "workforce_seed" / "packs"


def factory_scenario_from_packs(scenario: dict, *, packs_dir: Path = PACKS_DIR) -> dict:
    """The scenario with every workflow's ``name``/``description`` re-read from its pack.

    Registry-derived, never hand-edited: the scenario only CHOOSES which pack workflows
    take part (``id`` + ``pack``); their text comes from ``packs/*.json`` +
    ``packs/drafts/*.json`` through ``pack_v2.pack_workflows`` (v1 and v2 packs). A
    listed workflow missing from its pack fails loud.
    """
    from services.runtime.workforce_seed.pack_v2 import KIND_LIBRARY, pack_kind, pack_workflows

    index: dict[tuple[str, str], dict] = {}
    for path in sorted(packs_dir.glob("*.json")) + sorted(packs_dir.glob("drafts/*.json")):
        pack = json.loads(path.read_text(encoding="utf-8"))
        if pack_kind(pack) == KIND_LIBRARY:
            continue  # skill library packs carry no workflows
        for wf in pack_workflows(pack):
            # the finished pack (what is seeded) wins over its draft: names differ once the
            # finished pack carries authored values (spec ams-workflow-name-prefix, #2367)
            index.setdefault((str(pack.get("pack_id")), str(wf.get("id"))), wf)
    workflows = []
    for wf in scenario["workflows"]:
        src = index.get((str(wf["pack"]), str(wf["id"])))
        if src is None:
            raise ValueError(f"factory scenario: {wf['id']} is not in pack {wf['pack']}")
        workflows.append({**wf, "name": str(src["name"]),
                          "description": str(src.get("description") or "")})
    return {**scenario, "workflows": workflows}


def refresh_factory_scenario(*, fixture_dir: Path = FIXTURE_DIR,
                             packs_dir: Path = PACKS_DIR) -> Path:
    """Rewrite ``factory_scenario.json`` from the packs (``--refresh-factory-scenario``)."""
    path = fixture_dir / f"{FACTORY_SET}_scenario.json"
    scenario = factory_scenario_from_packs(
        json.loads(path.read_text(encoding="utf-8")), packs_dir=packs_dir)
    path.write_text(json.dumps(scenario, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


def ensure_factory_scenario(conn, *, fixture_dir: Path = FIXTURE_DIR) -> dict:
    """Publish the factory scenario's workflows and build their corpus. Idempotent."""
    from services.runtime.intent import examples
    from services.runtime.knowledge import intent_seed
    from services.runtime.tools.builtin_tools import register_builtin_tools

    register_builtin_tools()
    scenario = json.loads((fixture_dir / f"{FACTORY_SET}_scenario.json")
                          .read_text(encoding="utf-8"))
    tenant, owner = str(scenario["tenant"]), str(scenario["owner_sub"])
    with conn.cursor() as cur:
        for wf in scenario["workflows"]:
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub, "
                "visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s, "
                "'tenant', 'published', '{}'::jsonb) ON CONFLICT (id) DO UPDATE SET "
                "tenant_id = EXCLUDED.tenant_id, name = EXCLUDED.name, "
                "description = EXCLUDED.description, owner_sub = EXCLUDED.owner_sub, "
                "status = 'published', visibility = 'tenant'",
                (wf["id"], tenant, wf["name"], wf["description"], owner))
    conn.commit()
    intent_seed.ensure_intent_seed(conn, tenant)
    for wf in scenario["workflows"]:
        examples.refresh_workflow_examples(conn, tenant_id=tenant, workflow_id=wf["id"])
    return scenario


def _done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    done: set[str] = set()
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                done.add(str(json.loads(line).get("id")))
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the intent golden set through the real gateway")
    parser.add_argument("--set", default="golden",
                        choices=["golden", "heldout", FACTORY_SET])
    parser.add_argument("--out", default="")
    parser.add_argument("--refresh-factory-scenario", action="store_true",
                        help="rewrite factory_scenario.json from the packs, then exit")
    parser.add_argument("--tenant", default="fptshop")
    parser.add_argument("--principal", default="finance.lead")
    parser.add_argument("--guard", default="skip", choices=["real", "skip"])
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--fixture-dir", default=str(FIXTURE_DIR))
    parser.add_argument("--no-seed", action="store_true",
                        help="corpus already loaded; skip seeding")
    args = parser.parse_args(argv)

    fixture_dir = Path(args.fixture_dir)
    if args.refresh_factory_scenario:
        print(f"wrote {refresh_factory_scenario(fixture_dir=fixture_dir)}", flush=True)
        return 0
    if not args.out:
        parser.error("--out is required")
    items = load_set(args.set, fixture_dir=fixture_dir)
    if args.limit:
        items = items[: args.limit]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    done = _done_ids(results_path)

    if args.guard == "skip":
        _skip_guard()

    principal = EvalPrincipal(username=args.principal,
                              tenant_id=args.tenant)
    conn = connect()
    try:
        ensure_schema(conn)
        if args.set == FACTORY_SET:
            scenario = ensure_factory_scenario(conn, fixture_dir=fixture_dir)
            args.tenant = str(scenario["tenant"])
            principal = EvalPrincipal(username=str(scenario["owner_sub"]),
                                      tenant_id=args.tenant, departments=[])
            print(f"factory scenario: {len(scenario['workflows'])} workflows", flush=True)
        else:
            ensure_scenario(conn, tenant_id=args.tenant,
                            owner_sub=principal.username)
        if not args.no_seed and args.set != FACTORY_SET:
            seeded = seed_corpus(conn, load_set("seed", fixture_dir=fixture_dir),
                                 tenant_id=args.tenant)
            print(f"seeded {seeded} corpus examples (+1 RBAC bait)", flush=True)

        from services.runtime.ai import llm_decision
        from services.runtime.intent.context import allowed_labels

        allowed = allowed_labels(conn, principal, tenant_id=args.tenant)
        t1_enabled = bool(llm_decision.enabled())
        print(f"allowed labels: {len(allowed.labels)}  t1_enabled={t1_enabled}  "
              f"guard={args.guard}  items={len(items)} (done {len(done)})",
              flush=True)
        if RESTRICTED_LABEL in allowed.labels:
            print(f"FATAL: {RESTRICTED_LABEL} is in allowed_labels — the RBAC "
                  "fixture is wrong, the leak metric would be meaningless",
                  file=sys.stderr)
            return 2

        started = time.perf_counter()
        with results_path.open("a", encoding="utf-8") as sink:
            for index, item in enumerate(items, 1):
                if str(item["id"]) in done:
                    continue
                row = run_item(conn, item, principal, allowed=allowed)
                sink.write(json.dumps(row, ensure_ascii=False) + "\n")
                sink.flush()
                if index % 25 == 0:
                    print(f"  {index}/{len(items)} "
                          f"({time.perf_counter() - started:.0f}s)", flush=True)
        meta = {
            "set": args.set, "tenant": args.tenant,
            "principal": principal.username, "guard": args.guard,
            "t1_enabled": t1_enabled, "items": len(items),
            "allowed_labels": list(allowed.labels),
            "restricted_label": RESTRICTED_LABEL,
            "elapsed_s": round(time.perf_counter() - started, 1),
        }
        (out_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(f"wrote {results_path}", flush=True)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
