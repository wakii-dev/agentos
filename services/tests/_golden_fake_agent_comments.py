"""Golden ledger adapter: seed tool_invocations rows and execute the REAL capability.

This double filters SQL-scoped rows in memory; test_ams_2403_agent_comments_pg
executes the query on PostgreSQL. No prepared timestamp list bypasses the reader.
The same rows answer the content version's ledger read (``operations._platform_writes``,
#2375; its 90-day window is not modelled offline — the PG test pins it).
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pandas as pd

from services.runtime.activities import ticket_agent_comments as cap

LEDGER_STORE = 'agentos-tool-invocations'


class Ledger:
    def __init__(self, rows=(), tenant='fptshop', error=None):
        self.rows, self.tenant, self.error = list(rows), tenant, error
        self.audits = []

    @contextmanager
    def _conn(self):
        yield None

    def _fetchone(self, c, sql, params):
        assert sql == 'SELECT tenant_id FROM runs WHERE run_id = %s'
        return {'tenant_id': self.tenant}

    def _fetchall(self, c, sql, params):
        from services.runtime.operations import _platform_writes as pw

        if sql == pw._SQL:   # #2375: what AgentOS wrote, read by requester_version (content)
            if self.error:
                raise self.error
            tenant, tools, keys = params[0], set(params[1]), set(params[2])
            return [{'tool_name': r['tool_name'],
                     'issue_key': r['request_redacted'].get('issue_key'),
                     'response': r.get('response_redacted')} for r in self.rows
                    if r['tenant_id'] == tenant and r['status'] == 'succeeded'
                    and r['tool_name'] in tools and r['request_redacted'].get('issue_key') in keys]
        assert sql == cap.FIND_SQL
        assert "tenant_id = %s" in sql
        assert "server_key =" not in sql and "workflow_id =" not in sql
        assert "tool_name = 'jira_add_comment'" in sql and "status = 'succeeded'" in sql
        assert "request_redacted->>'issue_key' = %s" in sql
        if self.error:
            raise self.error
        return [r for r in self.rows if r['tenant_id'] == params[0]
                and r['request_redacted'].get('issue_key') == params[1]
                and r['tool_name'] == 'jira_add_comment' and r['status'] == 'succeeded']

    def audit(self, **event):
        self.audits.append(event)


    def reset(self):
        self.rows = []
        self.audits = []

    def seed_records(self, records):
        if not records or not all(isinstance(r, dict) and 'response_redacted' in r for r in records):
            raise ValueError('ledger records require response_redacted')
        self.rows.extend(records)
        return len(self.rows)

    def stats(self):
        return {'calls': {}, 'writes': [], 'records': len(self.rows)}


def fetch_data(engine, run, step_id, op, inputs):
    store = engine.mocks.state(LEDGER_STORE)
    store.tenant = engine.tenant
    ctx = {'store': store, 'tenant_id': engine.tenant, 'task_id': step_id, 'inputs': inputs}
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(asyncio.run, cap.ticket_agent_comments(
            ctx, run_id=run['run_id'], fetch=op['params'])).result()
    return pd.DataFrame(result['records'])
