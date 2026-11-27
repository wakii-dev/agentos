"""#2403 ledger → live fetch → shared intake, with no PG needed."""
from __future__ import annotations

import asyncio
import json

import pytest

from services.runtime.activities import REGISTRY
from services.runtime.activities import ticket_agent_comments as cap
from services.runtime.activities.live_resolver import resolve_live_fetch_data
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.operations.base import OperationError
from services.runtime.specs.interpreter import Interpreter
from services.tests._ams_required_check import PACKS, required_check
from services.tests.test_ams_2394_inc211_required_fields import _rows
from services.tests.test_ams_2398_inc211_one_source import ticket_fields

RAW = '2026-11-22T11:18:38.713+0700'
UTC = '2026-11-22T04:18:38.713000Z'


from services.tests._golden_fake_agent_comments import Ledger


def ledger_row(response=None, **over):
    return {'tenant_id': 'fptshop', 'request_redacted': {'issue_key': 'FADS-2403'},
            'response_redacted': response if response is not None else {'id': '1603855', 'created': RAW},
            'tool_name': 'jira_add_comment', 'status': 'succeeded',
            'server_key': 'jira-write', **over}


def fetch_spec():
    lib = json.loads((PACKS / 'library-ams-intake.json').read_text())
    return bind_usage(next(e for e in lib['skills'] if e['skill_id'] == 'ticket_agent_comments'), {})


async def fetch_rows(store, tenant='fptshop', issue='FADS-2403'):
    spec = fetch_spec()
    fetch = await resolve_live_fetch_data(spec, {}, run_id='current', task_id='fetch',
                                          inputs={'issue_key': issue}, store=store, tenant_id=tenant)
    result = await Interpreter().run_skill_spec(spec, {'issue_key': issue}, extra=fetch)
    return result.outputs['rows'].to_dict('records')


@pytest.mark.parametrize('response', [
    {'id': '1603855', 'created': RAW}, {'comment_id': '1603855', 'created': RAW},
    {'data': {'id': '1603855', 'created': UTC}},
    {'data': {'comment_id': '1603855', 'created': RAW}},
])
def test_response_shapes_keep_ms_and_ids(response):
    assert cap.comment_record(response) == {'id': '1603855', 'created': UTC, 'unresolved': 0}


@pytest.mark.parametrize('response', [{}, {'created': 'bad'}, {'created': '2026-11-22'},
                                       {'__redaction_failed__': True},
                                       {'data': {'__redaction_failed__': True}}, None])
def test_unreadable_ledger_is_unresolved(response):
    assert cap.comment_record(response)['unresolved'] == 1


def test_all_writers_only_successful_same_tenant_ticket_and_audit():
    ledger = Ledger([ledger_row(), ledger_row({'comment_id': 'two', 'created': UTC},
                                             server_key='jira-confluence'),
                     ledger_row(tenant_id='long_chau'),
                     ledger_row(request_redacted={'issue_key': 'FADS-OTHER'}),
                     ledger_row(status='failed'), ledger_row(tool_name='jira_get_issue')])
    rows = asyncio.run(fetch_rows(ledger))
    assert [r['id'] for r in rows] == ['1603855', 'two']
    assert REGISTRY[cap.ACCESS_METHOD] is cap.ticket_agent_comments
    assert ledger.audits[0]['payload']['matched'] == 2
    assert ledger.audits[0]['tenant_id'] == 'fptshop'


@pytest.mark.parametrize('tenant,run_tenant', [('', 'fptshop'), ('fptshop', 'long_chau')])
def test_tenant_fail_closed(tenant, run_tenant):
    with pytest.raises(ValueError, match='tenant'):
        asyncio.run(fetch_rows(Ledger(tenant=run_tenant), tenant=tenant))


def test_missing_issue_fails_configuration():
    with pytest.raises(ValueError, match='issue_key'):
        asyncio.run(fetch_rows(Ledger(), issue=''))


def test_db_error_fails_fetch_and_empty_ledger_is_valid():
    with pytest.raises(RuntimeError, match='DB unavailable'):
        asyncio.run(fetch_rows(Ledger(error=RuntimeError('DB unavailable'))))
    assert asyncio.run(fetch_rows(Ledger())) == []


def row(comments=(), times=()):
    return {'summary': 'Không in được boom giá SKU 99000101', 'description': '',
            'comments': list(comments), 'agent_comment_times': list(times),
            'attachments': [{'filename': 'loi.png'}], 'provided': {'sku': '99000101'},
            'use_case': 'INC-21.1', 'required': _rows()}


def test_missing_or_null_ledger_input_fails_loud():
    r = row()
    del r['agent_comment_times']
    with pytest.raises(OperationError, match="agent_comment_times"):
        required_check([r])
    r['agent_comment_times'] = None
    with pytest.raises(OperationError, match="agent_comment_times"):
        required_check([r])


def test_own_comment_cannot_complete_missing_shop_and_manual_monitor_still_counts():
    times = asyncio.run(fetch_rows(Ledger([ledger_row()])))
    comments = [{'created': RAW, 'body': 'Mã shop 31438; boom giá / hotsale / cấu hình'}]
    result = required_check([row(comments, times)])[0]
    assert 'mã shop (5 số)' in result['missing_list']
    assert '31438' not in result['ticket_raw']
    manual = {'created': '2026-11-22T04:18:38.714Z', 'body': 'Mã shop 31221'}
    assert required_check([row([*comments, manual], times)])[0]['complete'] == 1


@pytest.mark.parametrize('created', [RAW, UTC, '2026-11-22T04:18:38.713Z'])
def test_chain_own_conclusion_cannot_add_groups(created):
    times = asyncio.run(fetch_rows(Ledger([ledger_row()])))
    facts, checked = ticket_fields('31438 Không in được boom giá SKU 99000101',
                                   comments=[{'body': 'kiểm boom giá / hotsale / cấu hình',
                                              'created': created}], agent_comment_times=times)
    assert facts['groups_wanted'] == ['BoomGia']
    assert 'hotsale' not in checked['key']
    assert 'trùng chính xác' in checked['agent_comment_note']


def test_unresolved_ledger_note_and_collision_policy_and_ms_difference():
    times = asyncio.run(fetch_rows(Ledger([ledger_row(), ledger_row({'created': 'bad'})])))
    comments = [{'created': UTC, 'body': 'Mã shop 31438'},
                {'created': '2026-11-22T04:18:38.714Z', 'body': 'Mã shop 31221'}]
    result = required_check([row(comments, times)])[0]
    assert '31438' not in result['ticket_raw'] and '31221' in result['ticket_raw']
    assert 'Có 1 bản ghi' in result['agent_comment_note']
    assert 'trùng chính xác' in result['agent_comment_note']


def test_multiple_tickets_keep_rows_separate_and_empty_comments_are_valid():
    r = row([{'body': 'Mã shop 31221'}])
    result = required_check([r, row(), r])
    assert len(result) == 3
    assert [r['complete'] for r in result] == [1, 0, 1]


def test_all_caller_copies_bind_the_right_ticket_and_dependency():
    found = []

    def walk(x, path):
        if isinstance(x, dict):
            steps = x.get('steps')
            if isinstance(steps, (list, dict)):
                by_id = steps if isinstance(steps, dict) else {s['id']: s for s in steps if 'id' in s}
                for sid, s in by_id.items():
                    if s.get('skill_ref', {}).get('skill_id') != 'ams_ticket_required_check':
                        continue
                    found.append(path)
                    fid = sid + '_agent_comments'
                    f = by_id[fid]
                    assert f['skill_ref'] == {'skill_id': 'ticket_agent_comments', 'version': '1.0.0'}
                    assert f['inputs']['issue_key'] == ('${ticket.key}' if sid == 's03r_required'
                                                       else '${issue_key}')
                    if 'authoring/ams-w2' not in str(path):
                        assert fid in s['depends_on']
                        assert set(f['depends_on']) == set(s['depends_on']) - {fid}
                    assert s['skill_ref']['version'] == '1.2.0'
                    assert all(r['agent_comment_times'] == '${' + fid + '.rows}'
                               for r in s['inputs']['rows'])
            for v in x.values():
                walk(v, path)
        elif isinstance(x, list):
            for v in x:
                walk(v, path)

    for path in PACKS.rglob('*.json'):
        if 'trials' not in path.parts:
            walk(json.loads(path.read_text()), path)
    # #2451: + SR-13.1 2.1.0 published + its authoring fragment (#2172, 6338feb4)
    # #2171: + INC-14.1 2.1.0 s00r_required (finished pack, overlay, draft)
    assert len(found) == 21


def test_golden_rerun_after_own_comment_keeps_8b(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    path = PACKS.parents[2] / 'tests/fixtures/workflow_golden/wf_ams_inc_21_1.jsonl'
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    case = next(c for c in rows[1:] if c['id'] == 'rerun_after_own_comment_keeps_8b')
    assert case['mock']['records']['agentos-tool-invocations'][0]['response_redacted']['id'] == '1603855'
    selected = tmp_path / 'golden.jsonl'
    selected.write_text('\n'.join(json.dumps(c) for c in [rows[0], case]) + '\n')
    pack = json.loads((PACKS / 'ams-w2-order-payment-investigation.json').read_text())
    code, scores, engine = run_golden(selected, tmp_path / 'run',
                                     compile_workflows(pack, 'fptshop'), tenant='fptshop')
    assert code == 0, scores
    assert scores['metrics']['decision_strict'] == 1.0


def test_undated_or_unreadable_ticket_comments_are_kept():
    comments = [{'body': 'Mã shop 31221', 'created': 'bad'}, {'body': 'nội dung tay'}]
    out = required_check([row(comments, [{'created': UTC}])])[0]
    assert '31221' in out['ticket_raw'] and 'nội dung tay' in out['ticket_raw']


def test_warnings_are_declared_on_result_cards():
    for name in ('ams-w1-ticket-coordination.json', 'ams-w2-order-payment-investigation.json'):
        pack = json.loads((PACKS / name).read_text())
        for wf in pack['workflows']:
            for step in wf['definition']['steps']:
                if step.get('skill_ref', {}).get('skill_id') == 'ams_ticket_required_check':
                    assert any(r['step'] == step['id'] and 'agent_comment_note' in r['columns']
                               for r in wf['definition']['result_steps'])


def test_reader_preserves_duplicate_bodies_order_and_whitespace():
    comments = [{'body': '  cùng nội dung  '}, {'body': 'khác'}, {'body': '  cùng nội dung  '}]
    out = required_check([row(comments)])[0]
    assert out['ticket_raw'] == out['summary'] + '\n  cùng nội dung  \nkhác\n  cùng nội dung  '
