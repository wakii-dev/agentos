#!/usr/bin/env python3
"""cross_tenant_staff_e2e.py — the `cross_tenant_staff` lane of scripts/e2e-local.sh.

Spec ``docs/specs/cross-tenant-staff.html`` §Verification, the rows that need no real Jira
ticket and no company SSO session. Everything HTTP goes through the REAL ingress of dev EKS
with real CI-realm logins (``e2e_target``; ``AGENTOS_DEV_AUTH`` stays 0). Server state is
read with SELECT only (``device_e2e_lib.sql``); the run-step code paths with no HTTP door
run inside the worker pod (``cross_tenant_staff_inpod.py``, the ``external_e2e_inpod``
shape).

| E2E-1 | lead (``hr.lead``, home fptshop) has ``people.cross_tenant.manage`` (= the nav item),
|       | lists only people of department ``hr``; grants ``hr.approver`` work in long_chau;
|       | repeat = 200 + no 2nd message; DB row active; ``granted`` audit in BOTH tenants;
|       | the FPT Chat send recorded (``notification`` + ``people.cross_tenant.notified``);
|       | operator ``hr.operator``: no capability, GET/POST/DELETE → 403 |
| E2E-4 | (no Jira / SSO part) the lead revokes it; DB row revoked; audit in both tenants;
|       | send recorded; step ``item_actor_pat`` in long_chau then refuses the person with
|       | "đã bị gỡ quyền"; a 2nd DELETE is idempotent |
| E2E-5 | a fptshop person who never had a grant, named approver / Monitor of a long_chau
|       | run: final R-7 refusal, no wait parked (no inbox task) |
| E2E-7 | backfill dry-run lists every live migration grant; ``--apply`` twice ⇒ the 2nd run
|       | creates 0; a lead's list shows the migration row with ``source`` + ``last_used_at`` |

The lane's own grant is revoked before exit (rows are soft-deleted history, never deleted);
the migration grants already on the env are only read. FPT Chat RECEIPT in the chat app
cannot be observed from here: delivery is PASS only when the send path answered ``sent``,
SKIP (with the outcome) otherwise. Exit 0 = no FAIL.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import device_e2e_lib as L  # noqa: E402
import external_e2e_lib as X  # noqa: E402

HOME, TARGET = "fptshop", "long_chau"
LEAD, GRANTEE, NON_LEAD, OTHER_DEPT = "hr.lead", "hr.approver", "hr.operator", "finance.approver"
DEPT = "hr"
#: People who may stand in as "a fptshop person who never had a grant" (E2E-5): the first
#: one with NO grant row for long_chau at all is used.
NO_GRANT_CANDIDATES = ("finance.approver", "builder.finance", "hr.operator")
#: Leads whose list may show a migration row (E2E-7); a row none of them covers is OQ-11.
MIGRATION_LEADS = ("hr.lead", "finance.lead")
MANAGE = "people.cross_tenant.manage"
REVOKED_TEXT = "đã bị gỡ quyền"
INPOD = (HERE / "cross_tenant_staff_inpod.py").read_text(encoding="utf-8")
RUN_ID = f"e2e-xts-{int(time.time())}"
_GRANT_ID = re.compile(r"xts_[0-9a-f]{20}")
_NAME = re.compile(r"[A-Za-z0-9._@-]+")


# ── reporting: "[id] PASS|FAIL|SKIP …" (e2e-local.sh counts these) ───────────

class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, cid: str, status: str, detail: str = "") -> bool:
        self.rows.append((cid, status, detail))
        color = {"PASS": L.GREEN, "FAIL": L.RED}.get(status, L.YELLOW)
        print(f"[{cid}] {color}{status}{L.RESET} {detail}", flush=True)
        return status == "PASS"

    def check(self, cid: str, ok: bool, detail: str = "") -> bool:
        return self.add(cid, "PASS" if ok else "FAIL", detail)

    def summary(self) -> int:
        n = {s: sum(1 for r in self.rows if r[1] == s) for s in ("PASS", "FAIL", "SKIP")}
        print("\n| check | status | detail |\n|---|---|---|")
        for cid, status, detail in self.rows:
            print(f"| {cid} | {status} | {detail.replace('|', '/')[:160]} |")
        skipped = [r[0] for r in self.rows if r[1] == "SKIP"]
        print(f"\n{n['PASS']}/{n['PASS'] + n['FAIL']} checks passed"
              + (f" ({n['SKIP']} skipped: {', '.join(skipped)})" if skipped else ""))
        return 1 if n["FAIL"] else 0


R = Report()


# ── helpers ──────────────────────────────────────────────────────────────────

def name(value: str) -> str:
    if not _NAME.fullmatch(value or ""):
        raise RuntimeError(f"refusing to put {value!r} in SQL")
    return value


def rows(query: str) -> list[dict]:
    """SELECT only, as JSON (``device_e2e_lib.sql``: psql in the PG pod, pinned context)."""
    if not query.lstrip().upper().startswith("SELECT"):
        raise RuntimeError("read-only helper: SELECT only")
    return json.loads(L.sql(f"SELECT COALESCE(json_agg(t), '[]') FROM ({query}) t") or "[]")


def grant_row(gid: str) -> dict:
    if not _GRANT_ID.fullmatch(gid or ""):
        raise RuntimeError(f"unexpected grant id {gid!r}")
    found = rows("SELECT id, tenant_id, person_sub, target_tenant, status, source, granted_by, "
                 f"revoked_by, revoked_at FROM cross_tenant_staff_grants WHERE id = '{gid}'")
    return found[0] if found else {}


def audit(event: str, gid: str) -> list[dict]:
    return rows("SELECT tenant_id, actor, payload_json->>'action' AS action, "
                "payload_json->>'outcome' AS outcome FROM audit_events "
                f"WHERE event_type = '{name(event)}' AND payload_json->>'grant_id' = '{gid}'")


def inpod(phase: str, request: dict) -> dict:
    """One phase of ``cross_tenant_staff_inpod.py`` in the worker pod (``external_e2e_lib``)."""
    return X._result(X.kexec("agentos", "deploy/agentos-worker",
                             ["sh", "-c", 'cd /app && exec python -c "$0" "$1"', INPOD, phase],
                             container="worker", stdin=json.dumps(request), timeout=180))


def backfill(apply: bool) -> dict:
    """The documented CLI (spec T-9) in the worker pod; its JSON report."""
    argv = ["python", "-m", "services.runtime.workers.cross_tenant_staff_backfill"]
    text = X.kexec("agentos", "deploy/agentos-worker",
                   ["sh", "-c", 'cd /app && exec "$@"', "sh", *argv,
                    *(["--apply"] if apply else [])], container="worker", stdin="", timeout=300)
    doc, _end = json.JSONDecoder().raw_decode(text[text.index("{"):])
    return doc


def capabilities(http, session) -> list[str]:
    return list(must_json(http.get("/auth/me", headers=session.headers), "/auth/me")
                .get("capabilities") or [])


def must_json(response, what: str) -> dict:
    if response.status_code >= 300:
        raise RuntimeError(f"{what} → {response.status_code}: {response.text[:300]}")
    return response.json()



def staff(http, session) -> dict:
    return must_json(http.get("/people/department-staff", headers=session.headers),
                     "GET /people/department-staff")


def revoke(http, session, gid: str, note: str = ""):
    return http.request("DELETE", f"/people/cross-tenant-grants/{gid}",
                        headers=session.headers, json={"note": note})


def deployed_image() -> str:
    return X.run([*X.KCTX, "get", "deploy", "agentos-api", "-n", "agentos", "-o",
                  "jsonpath={.spec.template.spec.containers[0].image}"]).rsplit("/", 1)[-1]


# ── preconditions ────────────────────────────────────────────────────────────

def preflight(http, lead) -> bool:
    L.step("Pre-flight — the feature is on the env")
    answer = http.get("/people/department-staff", headers=lead.headers)
    if answer.status_code == 404:
        return R.add("PRE.route", "FAIL", "GET /api/people/department-staff → 404: "
                     f"cross-tenant-staff is not deployed (api image {deployed_image()})")
    R.check("PRE.route", answer.status_code == 200,
            f"GET /api/people/department-staff as {lead.username} → {answer.status_code}")
    try:
        probe = inpod("probe", {"target": TARGET, "people": []})
    except RuntimeError as exc:
        return R.add("PRE.worker", "FAIL", f"worker lacks cross_tenant_staff: {exc}")
    return R.check("PRE.worker", bool(probe.get("ok")), "worker imports cross_tenant_staff") \
        and answer.status_code == 200


# ── E2E-1 ────────────────────────────────────────────────────────────────────

def e2e_1(http, lead, grantee, operator) -> str | None:
    L.step("E2E-1 — lead grants a department person work in long_chau")
    R.check("E2E-1.nav-lead", MANAGE in capabilities(http, lead),
            f"{lead.username} /auth/me capabilities ∋ {MANAGE} (nav item gate)")
    R.check("E2E-1.nav-operator", MANAGE not in capabilities(http, operator),
            f"{operator.username} /auth/me capabilities ∌ {MANAGE}")
    listing = staff(http, lead)
    users = {i["username"]: i for i in listing["items"]}
    wrong = [u for u, i in users.items()
             if not i["roles_in_scope"] or any(not r.startswith(f"{DEPT}.")
                                               for r in i["roles_in_scope"])]
    R.check("E2E-1.list-scope", listing["home_tenant"] == HOME
            and listing["dept_keys"] == [DEPT] and not wrong
            and grantee.username in users and L.user(OTHER_DEPT) not in users,
            f"home={listing['home_tenant']} dept_keys={listing['dept_keys']} "
            f"{len(users)} people, all {DEPT}.*; {grantee.username} in, "
            f"{L.user(OTHER_DEPT)} (finance) out" + (f"; out of dept: {wrong}" if wrong else ""))
    R.check("E2E-1.tenants", TARGET in listing["tenants_selectable"]
            and HOME not in listing["tenants_selectable"],
            f"tenants_selectable={listing['tenants_selectable']}")
    body = {"person_sub": grantee.username, "target_tenant": TARGET}
    for method, path, kw in (("GET", "/people/department-staff", {}),
                             ("POST", "/people/cross-tenant-grants", {"json": body}),
                             ("DELETE", "/people/cross-tenant-grants/xts_00000000000000000000",
                              {"json": {}})):
        code = http.request(method, path, headers=operator.headers, **kw).status_code
        R.check(f"E2E-1.403-{method.lower()}", code == 403,
                f"{operator.username} {method} /api{path} → {code}")
    # A live grant left by an earlier run of THIS lane is revoked first (nothing else).
    for g in users[grantee.username]["grants"]:
        if g["target_tenant"] == TARGET and g["status"] == "active":
            if g["granted_by"] != lead.username:
                R.add("E2E-1.grant", "FAIL", f"{grantee.username} already holds a live "
                      f"{TARGET} grant by {g['granted_by']} — not this lane's, left alone")
                return None
            must_json(revoke(http, lead, g["id"], "e2e: dọn lượt trước"), "pre-clean revoke")
    answer = http.post("/people/cross-tenant-grants", headers=lead.headers, json=body)
    doc = answer.json() if answer.headers.get("content-type", "").startswith("application/json") \
        else {}
    grant, sent = doc.get("grant") or {}, doc.get("notification")
    gid = str(grant.get("id") or "")
    if not R.check("E2E-1.grant", answer.status_code == 201 and grant.get("status") == "active"
                   and grant.get("source") == "lead" and bool(_GRANT_ID.fullmatch(gid)),
                   f"POST → {answer.status_code} id={gid} status={grant.get('status')} "
                   f"source={grant.get('source')}"):
        return gid if _GRANT_ID.fullmatch(gid) else None
    again = http.post("/people/cross-tenant-grants", headers=lead.headers, json=body)
    a2 = again.json()
    R.check("E2E-1.idempotent", again.status_code == 200 and a2["grant"]["id"] == gid
            and a2["notification"] is None,
            f"repeat POST → {again.status_code}, same id, notification={a2['notification']}")
    row = grant_row(gid)
    R.check("E2E-1.db-row", row.get("status") == "active" and row.get("tenant_id") == HOME
            and row.get("target_tenant") == TARGET and row.get("person_sub") == grantee.username
            and row.get("granted_by") == lead.username,
            f"cross_tenant_staff_grants: {row}")
    tenants = sorted(a["tenant_id"] for a in audit("people.cross_tenant.granted", gid))
    R.check("E2E-1.audit", tenants == sorted([HOME, TARGET]),
            f"people.cross_tenant.granted in tenants {tenants}")
    notify_checks("E2E-1", gid, "granted", sent)
    item = next(i for i in staff(http, lead)["items"] if i["username"] == grantee.username)
    listed = next((g for g in item["grants"] if g["id"] == gid), {})
    R.check("E2E-1.listed", listed.get("status") == "active" and "last_used_at" in listed,
            f"lead list shows the grant (status={listed.get('status')}, "
            f"last_used_at={'present' if 'last_used_at' in listed else 'MISSING'})")
    return gid


def notify_checks(prefix: str, gid: str, action: str, sent: dict | None) -> None:
    recorded = [a for a in audit("people.cross_tenant.notified", gid) if a["action"] == action]
    outcome = (sent or {}).get("outcome")
    R.check(f"{prefix}.notify-recorded",
            bool(sent) and len(recorded) == 1 and recorded[0]["tenant_id"] == HOME
            and recorded[0]["outcome"] == outcome,
            f"response notification.outcome={outcome}; audit people.cross_tenant.notified "
            f"({action}) rows={[(a['tenant_id'], a['outcome']) for a in recorded]}")
    if outcome == "sent":
        R.add(f"{prefix}.fptchat", "PASS", "FPT Chat API accepted the message (receipt in the "
              "chat app is not observable from here)")
    elif outcome == "empty_template":
        R.add(f"{prefix}.fptchat", "FAIL", "send path composed an empty message")
    else:
        R.add(f"{prefix}.fptchat", "SKIP", f"delivery not verifiable: outcome={outcome} "
              f"error={(sent or {}).get('error')}")


# ── E2E-4 ────────────────────────────────────────────────────────────────────

def e2e_4(http, lead, grantee, gid: str) -> None:
    L.step("E2E-4 — the lead revokes; the next home-PAT use is refused")
    answer = revoke(http, lead, gid, "e2e: gỡ quyền")
    doc = answer.json()
    grant = doc.get("grant") or {}
    R.check("E2E-4.revoke", answer.status_code == 200 and grant.get("status") == "revoked"
            and grant.get("revoked_by") == lead.username,
            f"DELETE → {answer.status_code} status={grant.get('status')} "
            f"revoked_by={grant.get('revoked_by')} woken_runs={doc.get('woken_runs')}")
    row = grant_row(gid)
    R.check("E2E-4.db-row", row.get("status") == "revoked" and bool(row.get("revoked_at")),
            f"status={row.get('status')} revoked_at={row.get('revoked_at')}")
    tenants = sorted(a["tenant_id"] for a in audit("people.cross_tenant.revoked", gid))
    R.check("E2E-4.audit", tenants == sorted([HOME, TARGET]),
            f"people.cross_tenant.revoked in tenants {tenants}")
    notify_checks("E2E-4", gid, "revoked", doc.get("notification"))
    used = inpod("home_pat", {"target": TARGET, "person": grantee.username,
                              "server_key": "jira-confluence", "run_id": RUN_ID})
    if used.get("own_run_tenant_pat"):
        R.add("E2E-4.pat-refused", "SKIP", f"{grantee.username} has an own PAT in {TARGET} "
              "(AD-1: the run-tenant PAT wins), the home-PAT path is not reached")
    else:
        R.check("E2E-4.pat-refused", used.get("raised") and used.get("final")
                and REVOKED_TEXT in used.get("message", "") and TARGET in used["message"],
                f"item_actor_pat in {TARGET}: {used.get('type')} final={used.get('final')} "
                f"— {used.get('message', '')[:140]}")
    again = revoke(http, lead, gid)
    R.check("E2E-4.idempotent", again.status_code == 200
            and again.json().get("notification") is None,
            f"2nd DELETE → {again.status_code}, notification={again.json().get('notification')}")


# ── E2E-5 ────────────────────────────────────────────────────────────────────

def e2e_5() -> None:
    L.step("E2E-5 — a person with no grant, named approver / Monitor of a long_chau run")
    person = next((L.user(p) for p in NO_GRANT_CANDIDATES if not rows(
        "SELECT id FROM cross_tenant_staff_grants WHERE person_sub = "
        f"'{name(L.user(p))}' AND target_tenant = '{TARGET}'")), None)
    if person is None:
        R.add("E2E-5.person", "SKIP", f"every candidate {NO_GRANT_CANDIDATES} has a grant row")
        return
    t0 = L.sql("SELECT NOW()")
    if not re.fullmatch(r"[0-9 :.+-]+", t0):
        raise RuntimeError(f"unexpected NOW() {t0!r}")
    got = inpod("deny", {"target": TARGET, "person": person, "run_id": RUN_ID})
    fragments = (f"{person} thuộc đơn vị {HOME} nên chưa được làm việc ở đơn vị {TARGET}",
                 "Nhân sự của phòng")
    approver = got["approver"]
    R.check("E2E-5.approver", approver.get("type") == "ApproverMissing"
            and all(f in approver.get("message", "") for f in fragments),
            f"resolve_assignee({person}, run {TARGET}): {approver.get('type')} — "
            f"{approver.get('message', '')[:140]}")
    for key in ("monitor_pat", "monitor_session"):
        m = got[key]
        R.check(f"E2E-5.{key.replace('_', '-')}", not m.get("parked") and m.get("final")
                and all(f in m.get("message", "") for f in fragments),
                f"park_if_person_wait: parked={m.get('parked')} final={m.get('final')} — "
                f"{m.get('message', '')[:120]}")
    tasks = rows(f"SELECT id FROM human_tasks WHERE tenant_id = '{TARGET}' AND created_at >= "
                 f"'{t0}' AND (title ILIKE "
                 f"'%{name(person)}%' OR description ILIKE '%{name(person)}%')")
    R.check("E2E-5.no-wait", tasks == [], f"inbox tasks for {person} in {TARGET} since the "
            f"call: {len(tasks)}")


# ── E2E-7 ────────────────────────────────────────────────────────────────────

def e2e_7(http) -> None:
    L.step("E2E-7 — backfill: dry-run, --apply twice, the lead sees the migration row")
    migrated = rows("SELECT id, person_sub, tenant_id, target_tenant FROM "
                    "cross_tenant_staff_grants WHERE source = 'migration' AND status = 'active' "
                    "ORDER BY person_sub, target_tenant")
    if not migrated:
        R.add("E2E-7.rows", "SKIP", "no live source='migration' grant on this env")
        return
    expect = {(m["person_sub"], m["tenant_id"], m["target_tenant"]) for m in migrated}
    dry = backfill(apply=False)
    pairs = {tuple(p) for p in dry["pairs"]}
    R.check("E2E-7.dry-run", dry["apply"] is False and expect <= pairs,
            f"planned={dry['planned']} pairs={sorted(pairs)} ⊇ live migration rows "
            f"{sorted(expect)}; skipped={ {k: len(v) for k, v in dry['skipped'].items()} } "
            f"admin_only={dry['admin_only']}")
    first = backfill(apply=True)
    second = backfill(apply=True)
    R.check("E2E-7.apply-idempotent", second["created"] == 0
            and second["existing"] == second["planned"] and not second["refused"],
            f"1st --apply created={first['created']} existing={first['existing']}; "
            f"2nd created={second['created']} existing={second['existing']} "
            f"refused={second['refused']}")
    after = rows("SELECT id FROM cross_tenant_staff_grants WHERE source = 'migration' "
                 "AND status = 'active'")
    R.check("E2E-7.no-new-rows", len(after) == len(migrated) + first["created"],
            f"live migration rows {len(migrated)} → {len(after)}")
    for m in migrated:
        seen = None
        for persona in MIGRATION_LEADS:
            lead = L.Session(persona)
            listing = staff(http, lead)
            if listing["home_tenant"] != m["tenant_id"]:
                continue
            item = next((i for i in listing["items"] if i["username"] == m["person_sub"]), None)
            seen = next((g for g in (item or {}).get("grants", []) if g["id"] == m["id"]), None)
            if seen:
                break
        cid = f"E2E-7.lead-list-{m['target_tenant']}"
        if seen:
            R.check(cid, seen.get("source") == "migration" and "last_used_at" in seen,
                    f"{lead.username} sees {m['id']} source={seen.get('source')} "
                    f"last_used_at={'present' if 'last_used_at' in seen else 'MISSING'}")
        elif (probe := inpod("lead_list", {"person": m["person_sub"],
                                           "home": m["tenant_id"]}))["leads"]:
            # no lane persona leads the person's department: the real list code in the pod
            R.check(cid, all(probe["seen"].values()),
                    f"{m['id']}: no lane lead of {probe['roles']}; in the pod "
                    f"department_people({m['tenant_id']}) as {probe['leads']} → {probe['seen']}")
        elif m["person_sub"] in dry["admin_only"]:
            R.add(cid, "SKIP", f"{m['id']}: person holds no lead department role (OQ-11: "
                  "platform.admin only) and the env has no platform.admin account of "
                  f"{m['tenant_id']}")
        else:
            R.add(cid, "FAIL", f"{m['id']} not on the list of any of {MIGRATION_LEADS} "
                  "and not admin_only — or those leads are not the person's department")


# ── main ─────────────────────────────────────────────────────────────────────

def main() -> int:
    L._assert_sandbox()
    print(f"cross_tenant_staff E2E · {L.BASE} (dial {L.DIAL}) · run marker {RUN_ID}")
    http = L._client()
    lead, grantee, operator = (L.Session(p) for p in (LEAD, GRANTEE, NON_LEAD))
    if not preflight(http, lead):
        return R.summary()
    gid = None
    try:
        gid = e2e_1(http, lead, grantee, operator)
        if gid:
            e2e_4(http, lead, grantee, gid)
        else:
            R.add("E2E-4", "SKIP", "no grant from E2E-1")
    except Exception as exc:  # noqa: BLE001 - recorded as a FAIL, the other rows still run
        R.add("E2E-1/4.error", "FAIL", f"{type(exc).__name__}: {str(exc)[:300]}")
    finally:
        if gid and grant_row(gid).get("status") == "active":
            print(f"teardown: revoking the lane's grant {gid}")
            revoke(http, lead, gid, "e2e: teardown")
    for cid, section in (("E2E-5", e2e_5), ("E2E-7", lambda: e2e_7(http))):
        try:
            section()
        except Exception as exc:  # noqa: BLE001 - recorded as a FAIL, the next row still runs
            R.add(f"{cid}.error", "FAIL", f"{type(exc).__name__}: {str(exc)[:300]}")
    return R.summary()


if __name__ == "__main__":
    raise SystemExit(main())
