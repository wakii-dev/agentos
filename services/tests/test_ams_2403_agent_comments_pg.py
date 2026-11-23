"""#2403 real PostgreSQL scope/JSONB and audit; orchestrator runs on EKS."""
from __future__ import annotations

import pytest

from services.runtime.activities import ticket_agent_comments as cap


@pytest.mark.asyncio
async def test_successful_comment_ledger_scope_across_writers(pg_store):
    store = pg_store
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                      "ON CONFLICT (id) DO NOTHING", ('wf_comments_pg', 'comments'))
    current = store.create_run('wf_comments_pg', '1.0', {'chain': 'comments_t1'}, '/tmp/ws')
    with store._conn() as c:
        for i, (tenant, issue, status, server, tool, response) in enumerate([
            ('comments_t1', 'FADS-2403', 'succeeded', 'jira-write', 'jira_add_comment',
             {'id': 'one', 'created': '2026-11-22T11:18:38.713+0700'}),
            ('comments_t1', 'FADS-2403', 'succeeded', 'jira-confluence', 'jira_add_comment',
             {'data': {'comment_id': 'two', 'created': '2026-11-22T04:18:38.714Z'}}),
            ('comments_t2', 'FADS-2403', 'succeeded', 'jira-write', 'jira_add_comment', {}),
            ('comments_t1', 'FADS-OTHER', 'succeeded', 'jira-write', 'jira_add_comment', {}),
            ('comments_t1', 'FADS-2403', 'failed', 'jira-write', 'jira_add_comment', {}),
            ('comments_t1', 'FADS-2403', 'succeeded', 'jira-write', 'jira_get_issue', {}),
            ('comments_t1', 'FADS-2403', 'succeeded', 'jira-write', 'jira_add_comment',
             {'__redaction_failed__': True}),
        ]):
            store._exec(c, 'INSERT INTO tool_invocations '
                        '(idempotency_key, tenant_id, run_id, step_id, server_key, tool_name, '
                        'status, request_redacted, response_redacted) '
                        'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                        (f'{current}-{i}', tenant, current, f's{i}', server, tool, status,
                         store._json({'issue_key': issue}), store._json(response)))
    ctx = {'store': store, 'tenant_id': 'comments_t1', 'task_id': 'read',
           'inputs': {'issue_key': 'FADS-2403'}}
    fetch = {'params': {'issue_key_input': 'issue_key'}}
    rows = (await cap.ticket_agent_comments(ctx, run_id=current, fetch=fetch))['records']
    assert {r['id'] for r in rows if r['created']} == {'one', 'two'}
    assert sum(r['unresolved'] for r in rows) == 1
    assert {r['created'] for r in rows if r['created']} == {
        '2026-11-22T04:18:38.713000Z', '2026-11-22T04:18:38.714000Z'}
    with store._conn() as c:
        audit = store._fetchone(c, 'SELECT payload_json FROM audit_events '
                                  'WHERE run_id = %s AND event_type = %s',
                               (current, cap.AUDIT_EVENT))
    assert audit is not None
    ctx['inputs']['issue_key'] = 'FADS-EMPTY'
    assert (await cap.ticket_agent_comments(ctx, run_id=current, fetch=fetch))['records'] == []
    ctx['tenant_id'] = 'comments_t2'
    with pytest.raises(ValueError, match='tenant'):
        await cap.ticket_agent_comments(ctx, run_id=current, fetch=fetch)


def test_golden_rerun_loads_postgres_history_and_reaches_8b(pg_store, monkeypatch, tmp_path):
    """The golden loads tool_invocations, never a precomputed timestamp snapshot."""
    import asyncio
    import json
    from concurrent.futures import ThreadPoolExecutor

    import pandas as pd

    from services.tests import _golden_fake_agent_comments as adapter
    from services.tests._ams_required_check import PACKS
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    source = PACKS.parents[2] / 'tests/fixtures/workflow_golden/wf_ams_inc_21_1.jsonl'
    rows = [json.loads(line) for line in source.read_text().splitlines()]
    case = next(c for c in rows[1:] if c['id'] == 'rerun_after_own_comment_keeps_8b')
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                         "ON CONFLICT (id) DO NOTHING", ('wf_comments_golden_pg', 'golden'))
    current = pg_store.create_run('wf_comments_golden_pg', '1.0', {'chain': 'fptshop'}, '/tmp/ws')
    for i, record in enumerate(case['mock']['records']['agentos-tool-invocations']):
        with pg_store._conn() as c:
            pg_store._exec(c, 'INSERT INTO tool_invocations '
                           '(idempotency_key, tenant_id, run_id, server_key, tool_name, status, '
                           'request_redacted, response_redacted) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                           (f'{current}-{i}', record['tenant_id'], current, record['server_key'],
                            record['tool_name'], record['status'],
                            pg_store._json(record['request_redacted']),
                            pg_store._json(record['response_redacted'])))
    called = []

    def fetch(engine, run, step_id, op, inputs):
        ctx = {'store': pg_store, 'tenant_id': engine.tenant, 'task_id': step_id, 'inputs': inputs}
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(asyncio.run, cap.ticket_agent_comments(
                ctx, run_id=current, fetch=op['params'])).result()
        called.append(result)
        return pd.DataFrame(result['records'])

    monkeypatch.setattr(adapter, 'fetch_data', fetch)
    selected = tmp_path / 'golden.jsonl'
    selected.write_text('\n'.join(json.dumps(r) for r in [rows[0], case]) + '\n')
    pack = json.loads((PACKS / 'ams-w2-order-payment-investigation.json').read_text())
    code, scores, _ = run_golden(selected, tmp_path / 'run', compile_workflows(pack, 'fptshop'),
                                 tenant='fptshop')
    assert code == 0, scores
    assert called[0]['records'][0]['id'] == '1603855'
