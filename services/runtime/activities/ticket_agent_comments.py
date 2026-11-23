"""Read the tenant's successful Jira comment ledger (#2403), across all writers.

Only tool_invocations is authoritative. Unknown timestamps remain unresolved; no
body/author inference. DB failures propagate, including for allow_empty fetches.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from . import register
from ._db_uow import activity_audit, activity_connection

ACCESS_METHOD = 'ticket_agent_comments'
AUDIT_EVENT = 'workflow.ticket_agent_comments_read'
FIND_SQL = (
    "SELECT response_redacted FROM tool_invocations "
    "WHERE tenant_id = %s AND tool_name = 'jira_add_comment' AND status = 'succeeded' "
    "AND request_redacted->>'issue_key' = %s"
)


def comment_record(response: Any) -> dict:
    """Flat/data MCP responses; retain milliseconds, never round or guess a zone."""
    if isinstance(response, dict) and '__redaction_failed__' not in response:
        response = response.get('data', response)
        if isinstance(response, dict) and '__redaction_failed__' not in response:
            try:
                created = datetime.fromisoformat(str(response.get('created') or '').replace('Z', '+00:00'))
                if created.tzinfo is not None:
                    return {'created': created.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ'),
                            'id': response.get('id') or response.get('comment_id'), 'unresolved': 0}
            except ValueError:
                pass  # succeeded but unidentifiable: counted and surfaced to the reader
    return {'created': None, 'id': None, 'unresolved': 1}


@register(ACCESS_METHOD)
async def ticket_agent_comments(ctx: dict, *, run_id: str | None = None,
                                fetch: dict | None = None, **_: Any) -> dict:
    """Records are UTC instants/id, plus a counted unresolved record if necessary."""
    from ..specs.live_capabilities import validate_live_config

    _, params = validate_live_config(ACCESS_METHOD, (fetch or {}).get('params'))
    tenant = str(ctx.get('tenant_id') or '').strip()
    store = ctx.get('store')
    issue = str((ctx.get('inputs') or {}).get(params['issue_key_input']) or '').strip()
    if not tenant or store is None or not run_id or not ctx.get('task_id') or not issue:
        raise ValueError(f'{ACCESS_METHOD}: thiếu tenant / run / step / issue_key')
    with activity_connection(ctx, store) as connection:
        row = store._fetchone(connection, 'SELECT tenant_id FROM runs WHERE run_id = %s', (run_id,))
        if not row or str(dict(row).get('tenant_id') or '') != tenant:
            raise ValueError(f'{ACCESS_METHOD}: không thấy lượt chạy của tenant')
        rows = store._fetchall(connection, FIND_SQL, (tenant, issue))
    records = [comment_record(dict(row).get('response_redacted')) for row in rows]
    unresolved = sum(r['unresolved'] for r in records)
    records = [r for r in records if not r['unresolved']]
    if unresolved:
        records.append({'created': None, 'id': None, 'unresolved': unresolved})
    activity_audit(ctx, store, run_id=run_id, tenant_id=tenant, event_type=AUDIT_EVENT,
                   payload={'step_id': ctx['task_id'], 'issue_key': issue,
                            'matched': len(rows) - unresolved, 'unresolved': unresolved})
    return {'records': records}
