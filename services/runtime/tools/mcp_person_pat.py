"""Per-person PAT (BYOT for personal access tokens) — spec mcp-aegis-jira-confluence R-11/R-12.

Harness component (rules.md §0): **Security** (WHOSE PAT a call presents; the value only
through the vault door, only in ``CallIdentity.headers``) + **Governance** (a governed write
acts as the person who APPROVED it) + **Validation** (a missing PAT degrades to the existing
resolvable ``awaiting_login`` wait, never to another person's credential).

Two token strategies, declared per (workflow, server) through the EXISTING AD-S5-1 usage
strategy (``mcp_usage_strategies`` ← the pack's ``mcp_servers[].token_strategy``):

* ``runner_pat``   — the person the run acts for (``session_runner_gate.resolve_run_actor``:
  the initiator, or the schedule's creator) presents THEIR PAT + their own bearer (the
  run-scoped slot the dispatch already vaults, ``mcp_user_token``).
* ``approver_pat`` — the person who approved the approval step that GATES this step
  (``mcp_gate._gating_approvals`` over the run's own definition → ``approvals.decided_by``,
  newest human decision) presents THEIR PAT + their bearer (vaulted at decide time,
  ``mcp_user_token.store_approver_token``).

ONE CONNECTION PER SYSTEM (R-12): a server row may name ``credential_system`` (e.g. ``jira``).
A person's credential registered against ANY server of that system serves every server of
it; ``NULL`` ⇒ the credential serves its own server only. Nothing here ever falls back to
another person's PAT, to the skill owner's binding, or to the runner on an approver step.

Called only from ``mcp_client_hub`` (identity, 403 wording) and the ``mcp_call`` activity
(park on a missing PAT). Lazy imports keep the hub import graph unchanged.
"""
from __future__ import annotations

from typing import Any

from .mcp_client_hub import CallIdentity, McpCallError
from .mcp_person_session import LOGIN_PATH, PersonSessionExpired, bearer_expired

RUNNER_PAT = "runner_pat"
APPROVER_PAT = "approver_pat"
PERSON_PAT_STRATEGIES: tuple[str, ...] = (RUNNER_PAT, APPROVER_PAT)
#: ``approvals.decided_by`` of an approval an auto-approve rule decided; the person it acts
#: for is ``payload_json.on_behalf_of`` (``runtime/approval_auto_rules.py``).
AUTO_DECIDER = "system:auto"

#: ``McpCallError.code`` of "this person has no live PAT for this system" (resolvable).
PAT_MISSING_CODE = "pat_missing"
#: ``human_tasks.source_system`` of a PAT wait: namespaced so a portal login named like a
#: system can never clear it (and a PAT registration never clears a portal-login wait).
WAIT_SOURCE_PREFIX = "mcp-pat:"
#: Where the person registers a PAT (Portal route of "Kết nối của tôi").
CONNECTIONS_PATH = "/my-connections"
CONNECTIONS_LABEL = "Kết nối của tôi"


def missing_message(person: str, label: str) -> str:
    """What the person sees (run status + step error) when they have no live PAT."""
    return (f"Anh/chị {person} chưa đăng ký PAT {label} (hoặc PAT đã hết hạn/bị thu hồi). "
            f"Vào {CONNECTIONS_LABEL} → {label} để đăng ký; quy trình sẽ tự chạy tiếp từ "
            "bước này. Quy trình không dùng PAT của người khác.")


def refused_message(person: str, label: str, detail: str) -> str:
    """What the person sees when the system refused their PAT (no retry, R-11 b)."""
    return (f"Tài khoản {label} của anh/chị {person} không có quyền thực hiện bước này nên "
            f"chưa làm được. Nhờ quản trị {label} cấp quyền rồi chạy lại quy trình. "
            f"Chi tiết từ {label}: {detail}")


class PersonPatMissing(McpCallError):
    """``person`` has no active PAT for ``system`` — resolvable by THAT person (R-11 a)."""

    def __init__(self, message: str, *, person: str, system: str, label: str) -> None:
        super().__init__(message, reason="auth", code=PAT_MISSING_CODE)
        self.person, self.system, self.label = person, system, label


def is_person_pat(strategy: str | None) -> bool:
    return strategy in PERSON_PAT_STRATEGIES


def wait_source(system: str) -> str:
    """The park/resume key of a PAT wait for ``system`` (one definition, both sides)."""
    return f"{WAIT_SOURCE_PREFIX}{system}"


def _one(conn, sql: str, params: tuple) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row is not None else None


def system_of(conn, *, tenant_id: str, server_key: str) -> str:
    """The connection key of ``server_key``: its ``credential_system``, else itself."""
    from .mcp_schema_ddl import TABLE_SERVERS

    row = _one(conn, f"SELECT credential_system FROM {TABLE_SERVERS} "
               "WHERE tenant_id = %s AND server_key = %s", (tenant_id, server_key))
    return str((row or {}).get("credential_system") or server_key)


def system_label(conn, *, tenant_id: str, system: str) -> str:
    """Display name of a system: the representative server's (shortest key of the system,
    the same one ``Kết nối của tôi`` lists), else the server's own, else the key."""
    from .mcp_schema_ddl import TABLE_SERVERS

    row = _one(conn, f"SELECT display_name FROM {TABLE_SERVERS} WHERE tenant_id = %s "
               "AND (credential_system = %s OR (credential_system IS NULL AND server_key = %s)) "
               "ORDER BY length(server_key), server_key LIMIT 1", (tenant_id, system, system))
    return str((row or {}).get("display_name") or system)


def approver_of(conn, *, run_id: str | None, step_id: str | None) -> dict | None:
    """``{approval_id, decided_by, auto}`` of the newest HUMAN approval of ``run_id`` that
    gates ``step_id`` in the run's own definition (never the step's inputs), else ``None``.

    An approval decided by an auto-approve rule (``system:auto``, spec
    auto-approve-and-access-confirmation R-A5) counts as decided by the person who turned
    the rule on (``payload_json.on_behalf_of``) — that person's own PAT, never anyone else's.
    Any other system decision (policy, skip) names no person and is passed over.

    ``auto`` is ``True`` exactly for such an auto-approved gate: there was no human sign-in,
    so no approver BEARER was ever vaulted (``store_approver_token`` runs only when a person
    decides). The caller must then present the platform service JWT for the gateway hop
    instead of the (absent) approver bearer — the person's PAT still scopes the write (R-A5),
    so attribution stays the enabler, never another person's credential (R-A6)."""
    from .mcp_egress_guard import _SYSTEM_DECIDER
    from .mcp_external_call import run_definition
    from .mcp_gate import _gating_approvals

    if not run_id or not step_id:
        return None
    definition, _ = run_definition(conn, run_id)
    base = str(step_id).split("[", 1)[0]  # a for_each item keeps its usage id
    gating = [str(a.get("id")) for a in _gating_approvals(
        list(definition.get("steps") or []), base)]
    if not gating:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT approval_id, decided_by, payload_json->>'on_behalf_of' AS obo "
                    "FROM approvals WHERE run_id = %s "
                    "AND step_id = ANY(%s) AND status = 'approved' "
                    "ORDER BY decided_at DESC NULLS LAST", (run_id, gating))
        rows = [dict(r) for r in cur.fetchall()]
    for row in rows:
        decider = str(row.get("decided_by") or "")
        if decider == AUTO_DECIDER and row.get("obo"):
            return {"approval_id": row["approval_id"], "decided_by": str(row["obo"]),
                    "auto": True}
        if decider and not _SYSTEM_DECIDER.match(decider):
            return {"approval_id": row["approval_id"], "decided_by": decider, "auto": False}
    return None


_PAT_SQL = """
    SELECT c.id, c.vault_ref FROM mcp_credentials c
      JOIN mcp_servers s ON s.tenant_id = c.tenant_id AND s.server_key = c.server_key
     WHERE c.tenant_id = %s AND c.owner_sub = %s AND c.credential_kind = 'pat'
       AND c.status = 'active' AND c.expires_at > NOW()
       AND (c.server_key = %s OR s.credential_system = %s)
       AND (%s::text IS NULL OR c.consent_text_version = %s)
     ORDER BY c.updated_at DESC, c.created_at DESC LIMIT 1
"""


def person_credential(conn, *, tenant_id: str, person: str, server_key: str,
                      system: str, consent_text_version: str | None = None) -> dict | None:
    """``person``'s OWN live PAT for ``server_key``'s system (R-12) — no one else's.

    ``consent_text_version`` (spec ams-w1-03-monitor-pat-auto R-3): when given, ONLY a PAT
    registered under that consent is returned — so an UNATTENDED auto-comment read
    (``item_actor_identity``) never picks a PAT the person consented only to use themselves
    (``PERSONAL_PAT_CONSENT_VERSION``, TD-2089). ``None`` (the default) keeps the legacy
    runner/approver behaviour (any live PAT of the person)."""
    return _one(conn, _PAT_SQL, (tenant_id, person, server_key, system,
                                 consent_text_version, consent_text_version))


def actor_can_comment(conn, *, tenant_id: str, person: str | None, server_key: str) -> bool:
    """Whether ``person`` can have an UNATTENDED ``item_actor_pat`` comment attributed to
    them on ``server_key`` (spec ams-w1-03-monitor-pat-auto R-5): they named a sub AND hold
    a live PAT for the server's system carrying :data:`AUTO_COMMENT_CONSENT_VERSION`. ONE
    reading shared by the pre-approval split (``operations/actor_readiness``) and the
    run-time identity (:func:`item_actor_identity`), so the readiness check and the credential
    read can never disagree (a ticket marked auto-ready that then fails at comment time, or
    vice-versa). Only a person the platform knows (they registered the PAT) can pass — so
    "is a real user" is answered by the PAT's existence, not a separate directory lookup."""
    from ..directory_subject import subject_of

    sub = subject_of(person)  # an email (Jira Monitor) ⇒ its AgentOS username (R-10)
    if not sub:
        return False
    system = system_of(conn, tenant_id=tenant_id, server_key=server_key)
    return person_credential(conn, tenant_id=tenant_id, person=sub, server_key=server_key,
                             system=system,
                             consent_text_version=AUTO_COMMENT_CONSENT_VERSION) is not None


def _needs_bearer(policy: Any) -> bool:
    """aegis and the gateway authenticate the caller's JWT; legacy_http sends none."""
    if policy.transport == "aegis":
        return True
    from services.api.config_integrations import get_mcp_transport

    try:
        return get_mcp_transport() == "gateway"
    except ValueError as exc:
        raise McpCallError(str(exc), reason="policy") from exc


def _final(message: str, reason: str = "auth") -> McpCallError:
    """A refusal no retry and no wait can fix — the step stops with this reason."""
    exc = McpCallError(message, reason=reason)
    exc.final = True  # type: ignore[attr-defined]
    return exc


def _acting(conn, policy: Any, *, principal_sub: str | None,
            usage: dict[str, Any]) -> tuple[str, str | None, bool]:
    """``(person, approval_id, auto)`` acting at this step — fail-closed, never widened.

    ``auto`` is ``True`` only on an ``approver_pat`` step gated by an auto-approved
    decision (no human sign-in ⇒ no approver bearer was vaulted); ``runner_pat`` and a
    human approval are both ``False``."""
    if policy.token_strategy == RUNNER_PAT:
        if not principal_sub:
            raise _final(f"Không xác định được người chạy quy trình để gọi "
                         f"{policy.server_key} bằng mã truy cập của chính họ.")
        return principal_sub, None, False
    approval = approver_of(conn, run_id=usage.get("run_id"), step_id=usage.get("usage_id"))
    if approval is None:
        raise _final(f"Bước gọi {policy.server_key}.{policy.tool_name} chạy bằng mã truy cập "
                     "của người duyệt nhưng chưa có người duyệt (người thật) cho bước này.",
                     reason="not_permitted")
    return str(approval["decided_by"]), str(approval["approval_id"]), bool(approval.get("auto"))


#: Per-item acting person, token-strategy and vault consent (spec ams-w1-03-monitor-pat-auto).
#: Unlike ``runner_pat``/``approver_pat`` the acting person is NOT the run's initiator/approver
#: but a value stamped per for_each item by ``step_for_each.child_step`` (``_item_actor_sub``),
#: so one auto run can comment on many tickets each as ITS OWN monitor — never one shared actor.
ITEM_ACTOR_PAT = "item_actor_pat"
#: ``usage`` key carrying the per-item acting person's sub (set by ``mcp_call`` from the
#: platform-stamped ``inputs._item_actor_sub``). Absent ⇒ the strategy fails closed.
ITEM_ACTOR_SUB_KEY = "item_actor_sub"
#: Consent a PAT must carry to be used UNATTENDED on the owner's behalf (R-3). Distinct from
#: ``mcp_credentials.PERSONAL_PAT_CONSENT_VERSION`` (TD-2089), which forbids unattended use — so a
#: PAT registered under the personal-only consent is NEVER picked here (no silent widening).
from .mcp_credentials import AUTO_COMMENT_CONSENT_VERSION  # noqa: E402 — one owner of the value


def _home(conn, policy: Any, person: str, system: str, consent: str | None) -> tuple:
    from .mcp_person_pat_home import home_pat  # AD-1: run tenant has no PAT ⇒ HOME PAT
    return home_pat(conn, policy, person=person, system=system, consent=consent) or (None, None)


def _read_person_pat(policy: Any, vault: Any, worker_id: str | None, *, conn: Any,
                     person: str, cred: dict, system: str, grant: Any = None,
                     usage: dict[str, Any] | None = None) -> tuple[str, dict[str, str]]:
    """Read ``person``'s PAT secret for ``cred`` and the server's credential headers, binding
    the worker to the vault key (same door as ``mcp_credentials.bind_credential``). ONE place
    the vault read lives so ``person_identity`` and ``item_actor_identity`` cannot drift.
    ``grant`` ⇒ ``cred`` is the HOME-tenant PAT (cross-tenant-staff R-5): secret from the home
    vault, headers of the run tenant's server, bind tagged ``xts:<grant>``, use audited (R-8).
    Raises on a missing worker / unreadable / absent secret (fail-loud)."""
    from ..api_credentials import load_api_secret
    from .mcp_credentials import vault_op_ref
    from .mcp_credentials_resolve import (
        CredentialUnavailable, build_credential_headers, credential_headers,
    )

    try:
        spec = credential_headers(conn, tenant_id=policy.tenant_id,
                                  server_key=policy.server_key)
    except CredentialUnavailable as exc:
        raise McpCallError(str(exc), reason="policy") from None
    if not worker_id:
        raise _final("Không xác định được nhân viên số của lượt chạy để đọc mã truy cập.")
    if worker_id not in vault.bound_workers(cred["vault_ref"]):
        vault.bind_worker(cred["vault_ref"], worker_id,
                          bound_by=f"xts:{grant.id}" if grant is not None else person)
    try:
        secret = load_api_secret(vault, tenant_id=grant.tenant_id if grant is not None
                                 else policy.tenant_id,
                                 op_ref=vault_op_ref(cred["id"]), kind="token",
                                 caller_kind="service", caller_worker_id=worker_id)
    except PermissionError as exc:
        raise McpCallError(f"Mã truy cập {system} của {person} không đọc được ({exc}).",
                           reason="auth") from None
    if not secret:
        raise McpCallError(f"Mã truy cập {system} của {person} không còn trong vault — "
                           "cần đăng ký lại.", reason="auth")
    if grant is not None:
        from .mcp_person_pat_home import note_use
        note_use(conn, policy, grant=grant, kind="pat", usage=usage or {})
    return secret, build_credential_headers(spec, secret)


def item_actor_identity(policy: Any, *, vault: Any, worker_id: str | None, conn: Any,
                        usage: dict[str, Any]) -> CallIdentity:
    """The ``item_actor_pat`` identity (spec ams-w1-03-monitor-pat-auto): the PAT of the
    person named per-item (``usage['item_actor_sub']`` — e.g. the ticket's Monitor), used
    UNATTENDED, so the write is attributed to THAT person. Runs with the platform service
    JWT as the bearer (no human signs in on an auto run — same posture as the auto-approve
    branch of ``person_identity``), while the person's PAT scopes the write.

    Fail-closed, never widened to another person (R-5): no actor named ⇒ ``_final``; actor
    has no PAT carrying :data:`AUTO_COMMENT_CONSENT_VERSION` ⇒ :class:`PersonPatMissing`
    (resolvable — register/consent the PAT, or the step falls back to human approval)."""
    if conn is None or vault is None:
        raise McpCallError("Không có kết nối dữ liệu/vault để đọc mã truy cập cá nhân.",
                           reason="auth")
    person = str(usage.get(ITEM_ACTOR_SUB_KEY) or "").strip()
    if not person:
        raise _final(f"Không xác định được người đứng tên (Monitor) cho lượt gọi "
                     f"{policy.server_key}.{policy.tool_name} — không chọn được mã truy cập.")
    from .mcp_actor_subject import actor_subject

    person = actor_subject(person)
    system = system_of(conn, tenant_id=policy.tenant_id, server_key=policy.server_key)
    cred = person_credential(conn, tenant_id=policy.tenant_id, person=person,
                             server_key=policy.server_key, system=system,
                             consent_text_version=AUTO_COMMENT_CONSENT_VERSION)
    cred, grant = (cred, None) if cred is not None else _home(
        conn, policy, person, system, AUTO_COMMENT_CONSENT_VERSION)
    if cred is None:  # R-6 (cross-tenant-person-pat): the sentence names the real cause
        from .mcp_person_pat_reason import missing_reason
        label = system_label(conn, tenant_id=policy.tenant_id, system=system)
        raise PersonPatMissing(missing_reason(
            conn, tenant_id=policy.tenant_id, person=person, server_key=policy.server_key,
            system=system, label=label, consent=AUTO_COMMENT_CONSENT_VERSION,
            fallback=missing_message(person, label)), person=person, system=system, label=label)
    _secret, headers = _read_person_pat(policy, vault, worker_id, conn=conn, person=person,
                                        cred=cred, system=system, grant=grant, usage=usage)
    bearer = ""
    if _needs_bearer(policy):
        from .mcp_gateway_identity import service_bearer
        bearer = service_bearer(policy.tenant_id)
    return CallIdentity(kind="user", sub=person, token=bearer,
                        credential_id=cred["id"], headers=headers)


def person_identity(policy: Any, *, principal_token: str | None, principal_sub: str | None,
                    vault: Any, worker_id: str | None, conn: Any,
                    usage: dict[str, Any]) -> CallIdentity:
    """The ``runner_pat`` / ``approver_pat`` identity: the acting person's own PAT in the
    server's ``credential_headers`` + that person's bearer. Raises
    :class:`PersonPatMissing` (resolvable) when the person has no live PAT for the system."""
    if conn is None or vault is None:
        raise McpCallError("Không có kết nối dữ liệu/vault để đọc mã truy cập cá nhân.",
                           reason="auth")
    person, approval_id, auto = _acting(conn, policy, principal_sub=principal_sub, usage=usage)
    system = system_of(conn, tenant_id=policy.tenant_id, server_key=policy.server_key)
    cred = person_credential(conn, tenant_id=policy.tenant_id, person=person,
                             server_key=policy.server_key, system=system)
    cred, grant = (cred, None) if cred is not None else _home(conn, policy, person, system, None)
    if cred is None:
        label = system_label(conn, tenant_id=policy.tenant_id, system=system)
        raise PersonPatMissing(missing_message(person, label),
                               person=person, system=system, label=label)
    _secret, headers = _read_person_pat(policy, vault, worker_id, conn=conn, person=person,
                                        cred=cred, system=system, grant=grant, usage=usage)
    bearer = principal_token
    if policy.token_strategy == APPROVER_PAT:
        if auto:
            # Auto-approve (R-A5): no human signed in, so no approver bearer was vaulted.
            # The person's PAT above already scopes the write as the enabler (R-A6: never
            # another person's credential); the gateway hop just needs a LIVE platform
            # identity, so present the runtime service JWT instead of the absent approver
            # bearer. Without this the step wrongly waited forever on a login that an
            # auto-approved run never gets (run_62a46ca…/run_dd2a75…, 2026-11-03).
            from .mcp_gateway_identity import service_bearer
            bearer = service_bearer(policy.tenant_id)
        else:
            from .mcp_user_token import load_approver_token
            bearer = load_approver_token(vault, tenant_id=policy.tenant_id,
                                         run_id=str(usage.get("run_id") or ""),
                                         approval_id=approval_id or "", worker_id=worker_id)
    if _needs_bearer(policy) and not auto:
        from .mcp_person_pat_home import guard_session  # R-6: another tenant's bearer ⇒ grant
        guard_session(conn, policy, person=person, bearer=bearer, usage=usage,
                      recorded=grant is not None)
    if _needs_bearer(policy) and bearer_expired(bearer):  # review P1-1: a wait, not a stop
        raise PersonSessionExpired(person, approval_id=approval_id)
    return CallIdentity(kind="user", sub=person, token=bearer or "",
                        credential_id=cred["id"], headers=headers)


def refused_by_system(exc: McpCallError, conn: Any, policy: Any,
                      identity: CallIdentity | None,
                      usage: dict[str, Any] | None = None) -> McpCallError:
    """How a refused person-PAT call reads (``exc`` unchanged for any other call):

    * gateway 401 (``mcp_wire.GATEWAY_UNAUTHENTICATED``) — the person's BEARER was refused:
      :class:`PersonSessionExpired`, a wait for that person to sign in again (P1-1);
    * upstream 401 (``upstream_unauthorized``) — the system did not accept the PAT itself
      (expired/revoked on its side): :class:`PersonPatMissing`, a wait to register it again;
    * any other ``auth`` / ``not_permitted`` (gateway or upstream 403, ``upstream_forbidden``)
      — R-11 b: a FINAL step error naming the system and the person. The upstream text
      (already masked by ``scrub_secrets``) is kept — it names the project."""
    from .mcp_wire import GATEWAY_UNAUTHENTICATED

    if (not is_person_pat(policy.token_strategy) or identity is None
            or exc.reason not in ("auth", "not_permitted")):
        return exc
    person = identity.sub or ""
    if exc.code == GATEWAY_UNAUTHENTICATED:
        approval = (approver_of(conn, run_id=(usage or {}).get("run_id"),
                                step_id=(usage or {}).get("usage_id"))
                    if policy.token_strategy == APPROVER_PAT else None)
        return PersonSessionExpired(person, approval_id=(approval or {}).get("approval_id"))
    system = system_of(conn, tenant_id=policy.tenant_id, server_key=policy.server_key)
    label = system_label(conn, tenant_id=policy.tenant_id, system=system)
    if exc.code == "upstream_unauthorized":
        return PersonPatMissing(missing_message(person, label), person=person, system=system,
                                label=label)
    return _final(refused_message(person, label, str(exc)), reason=exc.reason)


async def park_if_person_wait(exc: BaseException, store: Any, *, run_id: str | None,
                              tenant_id: str, step_id: str | None,
                              worker_id: str | None) -> McpCallError | None:
    """Activity side of a resolvable person wait: a missing PAT (R-11 a) or an expired
    session (P1-1) parks the run on the EXISTING ``awaiting_login`` wait (inbox task to
    THAT person, run status, the workflow waits for the resume signal) and raises
    ``AwaitingLoginError``; a person who can never clear it (R-11) gets a final error back."""
    from ..session_resume import park_and_raise_awaiting_login

    if isinstance(exc, PersonPatMissing):
        source, target = wait_source(exc.system), CONNECTIONS_PATH
        title = f"Cần đăng ký PAT {exc.label}"
    elif isinstance(exc, PersonSessionExpired):
        # ``exc.source`` names the slot the resumed step reads: runner, approver of ONE
        # approval, or the per-item actor (``item_actor_sso``, ADR-0103) — never rebuilt here.
        source = exc.source
        target = f"{LOGIN_PATH}?next=/runs/{run_id or ''}"
        title = "Cần đăng nhập lại để quy trình chạy tiếp"
    else:
        return None
    from .mcp_person_pat_home import park_refusal  # R-11: never a wait nobody can clear
    if (refusal := park_refusal(store, person=exc.person, tenant_id=tenant_id)) is not None:
        return refusal  # the caller raises it as the step's FINAL error (no wait, no retry)
    await park_and_raise_awaiting_login(
        store, run_id=str(run_id or ""), tenant_id=tenant_id, step_id=step_id,
        on_behalf_of=exc.person, source_system=source, target_url=target,
        worker_id=worker_id, message=str(exc), title=title)


def gates_approver_step(conn, *, run_id: str, approval_id: str) -> dict | None:
    """The run row (``tenant_id``, ``worker_id``) when approval ``approval_id`` of ``run_id``
    GATES (is an ancestor of) a step of THIS run's definition whose usage presents
    ``approver_pat`` — else ``None`` (review P2: never every approval of the tenant)."""
    from .mcp_credentials_resolve import definition_usages, usage_strategies
    from .mcp_external_call import run_definition
    from .mcp_gate import _gating_approvals

    run = _one(conn, "SELECT r.tenant_id, r.workflow_id, r.worker_id, a.step_id FROM runs r "
               "JOIN approvals a ON a.run_id = r.run_id AND a.approval_id = %s "
               "WHERE r.run_id = %s", (approval_id, run_id))
    if not run or not run.get("workflow_id"):
        return None
    strategies = usage_strategies(conn, tenant_id=run["tenant_id"],
                                  workflow_id=run["workflow_id"])
    definition, _ = run_definition(conn, run_id)
    steps = list(definition.get("steps") or [])
    for usage in definition_usages(definition):
        if strategies.get(usage["server_key"]) != APPROVER_PAT:
            continue
        if str(run["step_id"]) in {str(a.get("id"))
                                   for a in _gating_approvals(steps, usage["usage_id"])}:
            return run
    return None


def vault_approver_bearer(conn, vault: Any, *, run_id: str, approval_id: str,
                          token: str | None, actor: str) -> bool:
    """Decide side of ``approver_pat``: keep the approver's bearer for THIS run + approval
    (run-scoped, TTL, worker-bound — ``mcp_user_token``), only when that approval gates an
    ``approver_pat`` step of the run (:func:`gates_approver_step`; no token at rest for a
    run that never presents it). Bound to ``runs.worker_id`` — stamped at run start, the
    same value the dispatch gives the activity. Returns whether it was stored. A vault
    fault propagates (the caller decides)."""
    from .mcp_user_token import store_approver_token

    if not token or not run_id or not approval_id:
        return False
    run = gates_approver_step(conn, run_id=run_id, approval_id=approval_id)
    if run is None:
        return False
    store_approver_token(vault, tenant_id=run["tenant_id"], run_id=run_id,
                         approval_id=approval_id, token=token, actor=actor,
                         worker_id=run.get("worker_id") or None)
    return True


__all__ = [
    "AUTO_COMMENT_CONSENT_VERSION", "APPROVER_PAT", "AUTO_DECIDER", "CONNECTIONS_PATH",
    "ITEM_ACTOR_PAT", "ITEM_ACTOR_SUB_KEY", "PAT_MISSING_CODE", "PERSON_PAT_STRATEGIES",
    "RUNNER_PAT", "WAIT_SOURCE_PREFIX", "PersonPatMissing", "actor_can_comment",
    "approver_of", "gates_approver_step", "is_person_pat", "item_actor_identity",
    "missing_message", "park_if_person_wait", "person_credential", "person_identity",
    "refused_by_system", "refused_message", "system_label", "system_of",
    "vault_approver_bearer", "wait_source",
]
