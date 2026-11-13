"""Registry T-1 / factory R-13 — ``workflow_versions.set_published`` is the ONE door.

* a registered pre-publish hook (Stage 0B: credential readiness) keeps a seeded
  workflow ``tested``; without it the same pack publishes;
* the hook sees the workflow, tenant and version it guards;
* a missing row is a loud refusal, never a silent zero-row UPDATE;
* the template seed goes through the door too;
* grep gate: no other module writes ``workflows.status='published'`` (documented
  exemptions only), and every caller finishes with the corpus refresh.
"""
from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

import pytest

from services.runtime.workflow_versions import (
    PublishRefused, register_pre_publish_hook, set_published, unregister_pre_publish_hook,
)
from services.runtime.workflow_versions.seed import seed_one_template
from services.runtime.workforce_seed import seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    TENANT, fetch, install_library, store, worker_pack_v2,
)

REPO = Path(__file__).resolve().parents[2]
HOOK = "test_dwf_lib_refuse"


@pytest.fixture
def refusing_hook():
    seen: list = []

    def _refuse(cur, ctx):
        seen.append(ctx)
        raise PublishRefused("binding_missing", f"{ctx.workflow_id} has no credential")

    register_pre_publish_hook(HOOK, _refuse)
    yield seen
    unregister_pre_publish_hook(HOOK)


def _status(store, wf_id: str) -> str:
    return fetch(store, "SELECT status FROM workflows WHERE id=%s", (wf_id,))[0]["status"]


def test_a_refusing_hook_keeps_the_seeded_workflow_tested(store, refusing_hook):
    install_library(store)
    summary = seed_worker_pack(store, worker_pack_v2(second=False), tenant_id=TENANT)
    assert summary["published"] == []
    assert summary["unpublished"]["wf_dwf_lib_main"].startswith("binding_missing")
    assert _status(store, "wf_dwf_lib_main") == "tested"
    assert fetch(store, "SELECT COUNT(*) AS n FROM intent_example WHERE tenant_id=%s AND "
                        "label=%s AND origin='generated'",
                 (TENANT, "workflow:wf_dwf_lib_main"))[0]["n"] == 0
    ctx = refusing_hook[0]
    assert (ctx.workflow_id, ctx.tenant_id, ctx.source) == (
        "wf_dwf_lib_main", TENANT, "pack:dwf-lib-demo")
    assert ctx.version_id


def test_a_refusal_is_a_state_with_an_audited_reason_not_an_error(store, refusing_hook):
    """Orchestrator contract: a refusing hook leaves the version ``tested`` (the pack
    installs, nothing half-publishes) and the reason is in the result AND the audit."""
    install_library(store)
    summary = seed_worker_pack(store, worker_pack_v2(), tenant_id=TENANT)  # no raise
    assert set(summary["unpublished"]) == {"wf_dwf_lib_main", "wf_dwf_lib_second"}
    assert {_status(store, w) for w in summary["workflow_ids"]} == {"tested"}
    audit = fetch(store, "SELECT payload_json FROM audit_events WHERE tenant_id=%s AND "
                         "event_type='workflow.publish_refused' ORDER BY id", (TENANT,))
    assert [(a["payload_json"]["workflow_id"], a["payload_json"]["status"]) for a in audit] \
        == [("wf_dwf_lib_main", "tested"), ("wf_dwf_lib_second", "tested")]
    assert all(a["payload_json"]["reason"].startswith("binding_missing") for a in audit)


def test_once_the_gate_passes_the_same_workflow_publishes(store, refusing_hook):
    install_library(store)
    seed_worker_pack(store, worker_pack_v2(second=False), tenant_id=TENANT)
    unregister_pre_publish_hook(HOOK)  # "the owner bound a credential"
    with store._conn() as conn:
        published = set_published(conn.cursor(), "wf_dwf_lib_main", tenant_id=TENANT,
                                  actor="owner.sub-0001", source="test")
        conn.commit()
    assert published.workflow_id == "wf_dwf_lib_main"
    assert _status(store, "wf_dwf_lib_main") == "published"


def test_a_missing_row_is_refused_loudly(store):
    with store._conn() as conn:
        with pytest.raises(PublishRefused) as exc:
            set_published(conn.cursor(), "wf_does_not_exist", tenant_id=TENANT)
    assert exc.value.reason == "workflow_missing"


def test_another_tenants_row_is_not_published(store):
    install_library(store)
    seed_worker_pack(store, worker_pack_v2(second=False), tenant_id=TENANT)
    with store._conn() as conn:
        with pytest.raises(PublishRefused):
            set_published(conn.cursor(), "wf_dwf_lib_main", tenant_id="long_chau")


def test_the_template_seed_goes_through_the_door(store, refusing_hook):
    data = {"id": "wf_dwf_lib_tpl", "name": "Bản mẫu thử", "domain": "", "version": "1.0.0",
            "steps": [{"id": "a", "type": "approval", "approver_role": "finance.approver"}]}
    with store._conn() as conn:
        with conn.cursor() as cur:
            action = seed_one_template(cur, data, tenant_id=TENANT)
        conn.commit()
    assert action == "created_unpublished"
    assert _status(store, "wf_dwf_lib_tpl") == "tested"


# ── grep gate ────────────────────────────────────────────────────────────────

_WRITE_SQL = re.compile(r"^\s*(UPDATE\s+workflows\s+SET\b|INSERT\s+INTO\s+workflows\s*\()",
                        re.I | re.S)

#: Writers of ``workflows.status='published'`` that are NOT the catalog door, each
#: with the reason it is allowed (ledgered in the A-lib handoff).
EXEMPT = {
    "services/runtime/intent/dispatch.py":
        "ephemeral chat-compiled plan rows (ephemeral=TRUE, personal) — never routable",
    "services/runtime/ai/eval/intent_golden_run.py": "eval fixture writer",
    "services/runtime/migrations_phase3.py": "superseded seeder, no production caller",
    "scripts/seed_db.py": "dev-only bootstrap script",
}

#: Callers of set_published whose post-commit corpus refresh lives elsewhere.
REFRESH_ELSEWHERE = {
    "services/runtime/ai/activate_flow.py": "refreshed by services/api/routes_teach.py",
    "services/runtime/ai/_activate_publish.py":
        "activation's publish step (#1585); refreshed by services/api/routes_teach.py",
    "services/runtime/cross_domain/enterprise_service.py":
        "compiled orchestration row; corpus via the registry backfill (handoff debt)",
}


def _code_tokens(src: str) -> list:
    tree = ast.parse(src)
    docs: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None),
                                                     ast.Constant) \
                and isinstance(node.value.value, str):
            docs.update(range(node.lineno, node.end_lineno + 1))
    skip = (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE)
    return [t for t in tokenize.generate_tokens(io.StringIO(src).readline)
            if t.type not in skip and t.start[0] not in docs]


def published_writes(src: str) -> list[int]:
    """Lines of SQL that write 'published' into workflows (literal or bound param)."""
    toks, hits, i = _code_tokens(src), [], 0
    while i < len(toks):
        if toks[i].type != tokenize.STRING:
            i += 1
            continue
        j, parts = i, []
        while j < len(toks) and toks[j].type == tokenize.STRING:
            try:
                parts.append(str(ast.literal_eval(toks[j].string)))
            except (ValueError, SyntaxError):
                parts.append(toks[j].string)
            j += 1
        sql = " ".join(parts)
        if _WRITE_SQL.match(sql):
            bad, depth, k = "'published'" in sql, 0, j
            while k < len(toks) and not bad:
                text = toks[k].string
                if text in "([{":
                    depth += 1
                elif text in ")]}":
                    depth -= 1
                    if depth < 0:
                        break
                elif toks[k].type == tokenize.STRING and text.strip("'\"") == "published":
                    bad = True
                k += 1
            if bad:
                hits.append(toks[i].start[0])
        i = j
    return hits


def _production_files():
    for root in ("services", "scripts"):
        for path in sorted((REPO / root).rglob("*.py")):
            rel = path.relative_to(REPO).as_posix()
            if "/tests/" not in rel and "/node_modules/" not in rel:
                yield rel, path.read_text(encoding="utf-8", errors="ignore")


def test_the_detector_catches_the_old_writers():
    old_route = ('store._exec(c, "UPDATE workflows SET status=\'published\', definition_json=%s "\n'
                 '             "WHERE id=%s", (a, b))\n')
    old_insert = ('store._exec(conn, "INSERT INTO workflows (id, status) VALUES (?, ?)",\n'
                  '            (wf_id, "published"))\n')
    assert published_writes(old_route) == [1]
    assert published_writes(old_insert) == [1]
    assert published_writes('x = "UPDATE workflows SET status=\'draft\'"\n') == []


def test_no_second_writer_of_the_published_status():
    offenders = [f"{rel}:{line}" for rel, src in _production_files()
                 if "workflows" in src and rel not in EXEMPT
                 for line in published_writes(src)]
    assert offenders == [], f"write 'published' only via set_published: {offenders}"


def test_every_caller_of_the_door_refreshes_the_corpus():
    missing = [rel for rel, src in _production_files()
               if "set_published(" in src and not rel.endswith("workflow_versions/published.py")
               and "refresh_published_examples" not in src and rel not in REFRESH_ELSEWHERE]
    assert missing == []
    assert "refresh_published_examples" in (REPO / "services/api/routes_teach.py").read_text()
