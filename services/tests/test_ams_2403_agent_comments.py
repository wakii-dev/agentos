"""#2403 ledger → live fetch → shared intake, with no PG needed."""
from __future__ import annotations

import asyncio
import copy
import json
import re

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


CALLER = 'ams_ticket_required_check'
READER = {'skill_id': 'ticket_agent_comments', 'version': '1.0.0'}
W1_READER = 's03r_required_agent_comments'  # the reader that reads ${ticket.key}
#: #3230: s05k reads the ledger AGAIN after s05r_reread_comments (a parallel run's ask counts as AgentOS) for s05l
W1_READERS = (W1_READER, 's05k_required_agent_comments')
TABLE = '${table.ams_required_fields}'
TIMES = re.compile(r'\$\{(\w+)\.rows\}')
FINISHED = ('ams-w1-ticket-coordination.json', 'ams-w2-order-payment-investigation.json')
NOTE = 'agent_comment_note'


def _containers(x, path=()):
    """Every dict that holds `steps`: (path, dict, {step_id: step}). Same reach as the old walker."""
    if isinstance(x, dict):
        steps = x.get('steps')
        if isinstance(steps, (list, dict)):
            by = steps if isinstance(steps, dict) else {
                s['id']: s for s in steps if isinstance(s, dict) and 'id' in s}
            yield path, x, by
        for k, v in x.items():
            yield from _containers(v, (*path, str(k)))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _containers(v, (*path, str(i)))


def _scope(path, x):
    return x.get('workflow_id') or '/'.join(path) or '<root>'


def _callers(by):
    return {sid: s for sid, s in by.items()
            if (s.get('skill_ref') or {}).get('skill_id') == CALLER}


def _step_rows(s):
    rows = (s.get('inputs') or {}).get('rows')
    return rows if isinstance(rows, list) else []


def _deps(s):
    return set(s.get('depends_on') or [])


def _is_history(s):
    """A step that only reads history: it has rows and every row has `required` == []."""
    rows = _step_rows(s)
    return bool(rows) and all(r.get('required') == [] for r in rows)


def _gate_partners(by, sid):
    """Gate callers (some row has a real `required`) whose `comments` and `agent_comment_times`
    are string-equal to this step's, row by row. Non-empty: a twin must name a real gate."""
    mine = [(r.get('comments'), r.get('agent_comment_times')) for r in _step_rows(by[sid])]
    if not mine or not all(isinstance(c, str) and c and isinstance(t, str) and t for c, t in mine):
        return []
    return [g for g, v in _callers(by).items() if g != sid and not _is_history(v)
            and [(r.get('comments'), r.get('agent_comment_times')) for r in _step_rows(v)] == mine]


def _only_excluded_indexes_consumed(by, sid):
    """True when every other step reads this step's output only as `<sid>.rows_derived.0._excluded_indexes`
    (depends_on is ordering, not consumption)."""
    use = re.compile(r'(?<![\w])' + re.escape(sid) + r'\.(?!rows_derived\.0\._excluded_indexes\b)')
    return not any(use.search(json.dumps({k: v for k, v in s.items() if k != 'depends_on'}))
                   for o, s in by.items() if o != sid)


def _twin_partners(by, sid):
    """Gates a history step can borrow its card from: same comments+times AND its output is consumed
    only via _excluded_indexes (a pure function of comments+times, see the note premise test)."""
    if not _is_history(by[sid]) or not _only_excluded_indexes_consumed(by, sid):
        return []
    return _gate_partners(by, sid)


def _downstream(by, rid):
    """Steps that transitively depend on `rid`, proven from the depends_on graph."""
    out, grew = set(), True
    while grew:
        grew = False
        for sid, s in by.items():
            if sid not in out and (rid in _deps(s) or out & _deps(s)):
                out.add(sid)
                grew = True
    return out


#: Versions of ams_ticket_required_check that drop the AgentOS ledger comments (#2403: 1.2.0;
#: #2613: 1.3.0 = 1.2.0 + source template_attachment, same ledger filter;
#: TADS-68538: 1.4.0 = 1.3.0 + image_attachment counts the images, same ledger filter).
LEDGER_VERSIONS = ('1.2.0', '1.3.0', '1.4.0')


def _binding_violations(rel, scope, by):
    bad = []
    for sid, s in _callers(by).items():
        def fail(msg, sid=sid):
            bad.append(f'{rel}::{scope}::{sid}: {msg}')

        if (s.get('skill_ref') or {}).get('version') not in LEDGER_VERSIONS:
            fail(f"skill version {(s.get('skill_ref') or {}).get('version')!r} not in {LEDGER_VERSIONS}")
        rows = _step_rows(s)
        if not rows:
            fail('no rows to bind agent_comment_times on')
            continue
        matches = [TIMES.fullmatch(r['agent_comment_times']) if isinstance(
            r.get('agent_comment_times'), str) else None for r in rows]
        if not all(matches):
            fail('every row must bind agent_comment_times to ${<reader>.rows}, got '
                 f"{[r.get('agent_comment_times') for r in rows]!r}")
            continue
        readers = {m[1] for m in matches}
        if len(readers) != 1:
            fail(f'rows bind agent_comment_times to different readers {sorted(readers)}')
            continue
        rid = readers.pop()
        reader = by.get(rid)
        if reader is None:
            fail(f'agent_comment_times reader {rid!r} is not a step of this workflow')
            continue
        if reader.get('skill_ref') != READER:
            fail(f"reader {rid!r} is {reader.get('skill_ref')!r}, not {READER!r}")
        want = '${ticket.key}' if rid in W1_READERS else '${issue_key}'
        if (reader.get('inputs') or {}).get('issue_key') != want:
            fail(f"reader {rid!r} issue_key {(reader.get('inputs') or {}).get('issue_key')!r} != {want!r}")
        if 'authoring/ams-w2' in rel:
            continue
        if rid not in _deps(s):
            fail(f'depends_on does not contain its reader {rid!r}')
        # only a step between the reader and this caller (e.g. <wf>_line_values) is forgiven; the
        # caller's own descendants are not (that would be a cycle)
        forgiven = _downstream(by, rid) - _downstream(by, sid) - {sid}
        extra = _deps(s) - {rid} - forgiven
        twin = bool(_twin_partners(by, sid)) and _deps(s) == {rid}
        if extra != _deps(reader) and not twin:
            fail(f'depends_on (minus reader and its downstream) {sorted(extra)} != reader depends_on '
                 f'{sorted(_deps(reader))}')
    return bad


def _structure_violations(rel, scope, by):
    """Cross-checks independent of the caller walk: no silently dropped caller, no orphan reader."""
    bad = []
    callers = _callers(by)
    if not callers and any(TABLE in json.dumps(s) for s in by.values()):
        bad.append(f'{rel}::{scope}: binds {TABLE} but has no {CALLER} caller')
    bound = [r.get('agent_comment_times') for s in callers.values() for r in _step_rows(s)]
    for sid, s in by.items():
        if (s.get('skill_ref') or {}).get('skill_id') == 'ticket_agent_comments' \
                and '${' + sid + '.rows}' not in bound:
            bad.append(f'{rel}::{scope}::{sid}: reader is bound by no caller (orphan)')
    return bad


def _card_violations(rel, scope, x, by):
    def has_note(sid):
        return any(r.get('step') == sid and NOTE in (r.get('columns') or [])
                   for r in x.get('result_steps') or [])

    return [f'{rel}::{scope}::{sid}: {NOTE} is not declared on a result card for this step'
            + ('' if not _is_history(s) else ' (and no gate twin declares it)')
            for sid, s in _callers(by).items()
            if not has_note(sid) and not any(has_note(g) for g in _twin_partners(by, sid))]


def contract_violations(doc, rel, cards=False):
    """The #2403 caller contract over one loaded pack dict; [] when it holds."""
    bad = []
    for path, x, by in _containers(doc):
        scope = _scope(path, x)
        bad += _binding_violations(rel, scope, by)
        bad += _structure_violations(rel, scope, by)
        if cards:
            bad += _card_violations(rel, scope, x, by)
    return bad


def inventory(doc, rel):
    return [f'{rel}::{_scope(p, x)}::{sid}' for p, x, by in _containers(doc) for sid in _callers(by)]


def all_packs():
    for path in sorted(PACKS.rglob('*.json')):
        if 'trials' not in path.parts:
            yield path.relative_to(PACKS).as_posix(), json.loads(path.read_text())


def _card_cases():
    out = []
    for rel in FINISHED:
        doc = json.loads((PACKS / rel).read_text())
        for path, x, by in _containers(doc):
            if _callers(by):
                scope = _scope(path, x)
                out.append(pytest.param(rel, scope, id=scope))
    return out


# Pinned inventory of every ams_ticket_required_check caller the walker visits (trials excluded):
# a dropped or added caller is a diff here AND fails the table / orphan-reader cross-checks.
# + the callers of the workflows added since (#2681 INC-26.1, SR-20.1, SR-01.2 #2746, SR-14.1, SR-18.1
# #2922, SR-17.1, SR-03.1 #2837/#2983)
CALLER_INVENTORY = [
    'ams-w1-ticket-coordination.json::wf_ams_w1_01::s03l_comment_history',
    'ams-w1-ticket-coordination.json::wf_ams_w1_01::s03r_required',
    'ams-w1-ticket-coordination.json::wf_ams_w1_01::s05l_comment_history',  # #3230
    'ams-w2-order-payment-investigation.json::wf_ams_inc_14_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_inc_15_1::ib_required',
    'ams-w2-order-payment-investigation.json::wf_ams_inc_21_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_inc_24_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_inc_26_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_02_1_vac::s00l_comment_history',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_02_1_vac::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_02_2_vac::s00l_comment_history',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_02_2_vac::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_02_3_vac::s00l_comment_history',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_02_3_vac::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_03_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_13_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_20_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_22_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_22_2::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_23_1::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_23_2::s00r_required',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_23_3::s00l_comment_history',
    'ams-w2-order-payment-investigation.json::wf_ams_sr_23_3::s00r_required',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_01_1::s00r_required',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_01_2::s00r_required',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_04_2::s00d_comment_history',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_14_1::s00l_comment_history',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_14_1::s00r_required',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_15_1::s00r_required',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_18_1::s00l_comment_history',
    'ams-w5-customer-vaccination-data.json::wf_ams_sr_18_1::s00r_required',
    'ams-w6-access-config-admin.json::wf_ams_sr_09_1::s00l_comment_history',  # #3167
    'ams-w6-access-config-admin.json::wf_ams_sr_17_1::s00r_required',
    'authoring/ams-w2-order-payment-investigation.json::workflows/wf_ams_inc_14_1::s00r_required',
    'authoring/ams-w2-order-payment-investigation.json::workflows/wf_ams_inc_21_1::s00r_required',
    'authoring/blocks/ams_ticket_intake.json::<root>::ib_required',
    'authoring/fragments/wf_ams_inc_24_1.json::wf_ams_inc_24_1::s00r_required',
    'authoring/fragments/wf_ams_inc_26_1.json::wf_ams_inc_26_1::s00r_required',
    'authoring/fragments/wf_ams_sr_01_1.json::wf_ams_sr_01_1::s00r_required',
    'authoring/fragments/wf_ams_sr_01_2.json::wf_ams_sr_01_2::s00r_required',
    'authoring/fragments/wf_ams_sr_02_1_vac.json::wf_ams_sr_02_1_vac::s00l_comment_history',
    'authoring/fragments/wf_ams_sr_02_1_vac.json::wf_ams_sr_02_1_vac::s00r_required',
    'authoring/fragments/wf_ams_sr_02_2_vac.json::wf_ams_sr_02_2_vac::s00l_comment_history',
    'authoring/fragments/wf_ams_sr_02_2_vac.json::wf_ams_sr_02_2_vac::s00r_required',
    'authoring/fragments/wf_ams_sr_02_3_vac.json::wf_ams_sr_02_3_vac::s00l_comment_history',
    'authoring/fragments/wf_ams_sr_02_3_vac.json::wf_ams_sr_02_3_vac::s00r_required',
    'authoring/fragments/wf_ams_sr_03_1.json::wf_ams_sr_03_1::s00r_required',
    'authoring/fragments/wf_ams_sr_04_2.json::wf_ams_sr_04_2::s00d_comment_history',
    'authoring/fragments/wf_ams_sr_09_1.json::wf_ams_sr_09_1::s00l_comment_history',  # #3167
    'authoring/fragments/wf_ams_sr_13_1.json::wf_ams_sr_13_1::s00r_required',
    'authoring/fragments/wf_ams_sr_14_1.json::wf_ams_sr_14_1::s00l_comment_history',
    'authoring/fragments/wf_ams_sr_14_1.json::wf_ams_sr_14_1::s00r_required',
    'authoring/fragments/wf_ams_sr_15_1.json::wf_ams_sr_15_1::s00r_required',
    'authoring/fragments/wf_ams_sr_18_1.json::wf_ams_sr_18_1::s00l_comment_history',
    'authoring/fragments/wf_ams_sr_18_1.json::wf_ams_sr_18_1::s00r_required',
    'authoring/fragments/wf_ams_sr_20_1.json::wf_ams_sr_20_1::s00r_required',
    'authoring/fragments/wf_ams_sr_22_1.json::wf_ams_sr_22_1::s00r_required',
    'authoring/fragments/wf_ams_sr_22_2.json::wf_ams_sr_22_2::s00r_required',
    'authoring/fragments/wf_ams_sr_23_1.json::wf_ams_sr_23_1::s00r_required',
    'authoring/fragments/wf_ams_sr_23_2.json::wf_ams_sr_23_2::s00r_required',
    'authoring/fragments/wf_ams_sr_23_3.json::wf_ams_sr_23_3::s00l_comment_history',
    'authoring/fragments/wf_ams_sr_23_3.json::wf_ams_sr_23_3::s00r_required',
    'drafts/ams-w2-order-payment-investigation.json::wf_ams_inc_14_1::s00r_required',
    'drafts/ams-w2-order-payment-investigation.json::wf_ams_inc_21_1::s00r_required',
    'drafts/ams-w6-access-config-admin.json::wf_ams_sr_17_1::s00r_required',
]


def test_caller_inventory_is_pinned():
    found = sorted(x for rel, doc in all_packs() for x in inventory(doc, rel))
    assert found == CALLER_INVENTORY, (
        f'dropped: {sorted(set(CALLER_INVENTORY) - set(found))} added: {sorted(set(found) - set(CALLER_INVENTORY))}')


def test_all_caller_copies_bind_the_right_ticket_and_dependency():
    seen = 0
    problems = []
    for rel, doc in all_packs():
        problems += contract_violations(doc, rel)
        seen += len(inventory(doc, rel))
    assert seen and not problems, '\n'.join(problems)


def _wf_def(doc, wid):
    return next(w['definition'] for w in doc['workflows'] if w['definition'].get('workflow_id') == wid)


def _step(doc, wid, sid):
    return next(s for s in _wf_def(doc, wid)['steps'] if s['id'] == sid)


def _drop_step(doc, wid, sid):
    d = _wf_def(doc, wid)
    d['steps'] = [s for s in d['steps'] if s['id'] != sid]


def _drop_card(doc, wid, sid):
    d = _wf_def(doc, wid)
    d['result_steps'] = [r for r in d['result_steps'] if r['step'] != sid]


W1, W2 = FINISHED
G1, T1 = 's03r_required', 's03l_comment_history'          # W1-01 gate and its history twin
L5, R5 = 's05l_comment_history', 's05k_required_agent_comments'  # #3230: W1-01 re-ask history and its late reader
R1 = W1_READER
GW, RW = 's00r_required', 's00r_required_agent_comments'  # a plain W2 gate and its reader


def _mut_no_times(doc):
    del _step(doc, 'wf_ams_w1_01', T1)['inputs']['rows'][0]['agent_comment_times']


def _mut_empty_times(doc):
    _step(doc, 'wf_ams_sr_23_1', GW)['inputs']['rows'][0]['agent_comment_times'] = []


def _mut_wrong_skill(doc):
    _step(doc, 'wf_ams_sr_23_1', GW)['inputs']['rows'][0]['agent_comment_times'] = '${s00a_jira_get_issue.rows}'


def _mut_wrong_version(doc):
    _step(doc, 'wf_ams_sr_23_1', RW)['skill_ref']['version'] = '1.0.1'


def _mut_key(want, wid, rid):
    def go(doc):
        _step(doc, wid, rid)['inputs']['issue_key'] = want
    return go


def _mut_dep_gone(wid, sid, rid):
    def go(doc):
        s = _step(doc, wid, sid)
        s['depends_on'] = [d for d in s['depends_on'] if d != rid]
    return go


def _mut_reader_loses_gate(doc):
    r = _step(doc, 'wf_ams_w1_01', R1)
    r['depends_on'] = [d for d in r['depends_on'] if d != 's08k_confirm_gate']


def _mut_late_reader_loses_gate(doc):
    r = _step(doc, 'wf_ams_w1_01', R5)
    r['depends_on'] = [d for d in r['depends_on'] if d != 's08k_confirm_gate']


def _mut_gate_gains_dep(doc):
    s = _step(doc, 'wf_ams_sr_23_1', GW)
    by = {x['id']: x for x in _wf_def(doc, 'wf_ams_sr_23_1')['steps']}
    skip = {GW, RW, *_deps(s), *_downstream(by, RW)}
    s['depends_on'] = [*s['depends_on'], next(i for i in by if i not in skip)]


def _mut_gate_gains_own_descendant(doc):
    s = _step(doc, 'wf_ams_sr_23_1', GW)
    by = {x['id']: x for x in _wf_def(doc, 'wf_ams_sr_23_1')['steps']}
    own = sorted(_downstream(by, GW))
    assert own, 'the SR-23.1 gate has no downstream step to turn into a cycle'
    s['depends_on'] = [*s['depends_on'], own[0]]


def _mut_twin_consumed_elsewhere(doc):
    s = _step(doc, 'wf_ams_w1_01', 's03l_line_values')
    s['inputs']['rows'][0]['leak'] = '${s03l_comment_history.rows}'


def _mut_twin_comments(doc):
    _step(doc, 'wf_ams_w1_01', T1)['inputs']['rows'][0]['comments'] = '${s01a_jira_get_issue.description?}'


def _mut_twin_required(doc):
    _step(doc, 'wf_ams_w1_01', T1)['inputs']['rows'][0]['required'] = '${s03l_line_values.rows_derived.0.required?}'


def _mut_orphan_reader(doc):
    d = _wf_def(doc, 'wf_ams_inc_21_1')
    d['steps'].append({**copy.deepcopy(_step(doc, 'wf_ams_inc_21_1', RW)), 'id': 'zz_unbound_reader'})


def _mut_version(doc):
    _step(doc, 'wf_ams_sr_22_1', GW)['skill_ref']['version'] = '1.1.0'


def _mut_original_2403_defect(doc):
    # a caller with no reader at all: no binding, no reader step
    _drop_step(doc, 'wf_ams_inc_21_1', RW)
    del _step(doc, 'wf_ams_inc_21_1', GW)['inputs']['rows'][0]['agent_comment_times']


def _mut_drop_both_callers(doc):
    _drop_step(doc, 'wf_ams_w1_01', T1)
    _drop_step(doc, 'wf_ams_w1_01', G1)
    _drop_step(doc, 'wf_ams_w1_01', L5)  # #3230: the third W1-01 caller


def _lost_caller(doc, rel):
    return [f'inventory lost {x}' for x in sorted(
        {i for i in CALLER_INVENTORY if i.startswith(rel + '::')} - set(inventory(doc, rel)))]


def _plain(cards=False):
    return lambda doc, rel: contract_violations(doc, rel, cards=cards)


# (label, file, mutation, detector, text the NEW failure must contain)
MUTATIONS = [
    ('a1 caller without agent_comment_times (history twin)', W1, _mut_no_times, _plain(), f'{T1}: every row must bind'),
    ('a2 agent_comment_times set to []', W2, _mut_empty_times, _plain(), f'wf_ams_sr_23_1::{GW}: every row must bind'),
    ('b1 bound to a step of the wrong skill', W2, _mut_wrong_skill, _plain(), "reader 's00a_jira_get_issue' is"),
    ('b2 reader at the wrong version', W2, _mut_wrong_version, _plain(), f'reader {RW!r} is'),
    ('c1 W1 reader issue_key changed to ${issue_key}', W1, _mut_key('${issue_key}', 'wf_ams_w1_01', R1), _plain(), "issue_key '${issue_key}' != '${ticket.key}'"),
    ('c2 W2 reader issue_key changed to ${ticket.key}', W2, _mut_key('${ticket.key}', 'wf_ams_sr_23_1', RW), _plain(), "issue_key '${ticket.key}' != '${issue_key}'"),
    ('c3 W2 reader issue_key changed to another expression', W2, _mut_key('${other.key}', 'wf_ams_sr_23_1', RW), _plain(), "issue_key '${other.key}' != '${issue_key}'"),
    ('d1 gate no longer depends on its reader', W2, _mut_dep_gone('wf_ams_sr_23_1', GW, RW), _plain(), 'does not contain its reader'),
    ('d2 history twin no longer depends on its reader', W1, _mut_dep_gone('wf_ams_w1_01', T1, R1), _plain(), f'{T1}: depends_on does not contain'),
    ('d3 reader lost the confirm gate the caller has', W1, _mut_reader_loses_gate, _plain(), f'{G1}: depends_on (minus'),
    ('d4 gate gained a dependency the reader lacks', W2, _mut_gate_gains_dep, _plain(), f'wf_ams_sr_23_1::{GW}: depends_on (minus'),
    ('d5 gate depends on its own descendant (cycle)', W2, _mut_gate_gains_own_descendant, _plain(), f'wf_ams_sr_23_1::{GW}: depends_on (minus'),
    ('d6 re-ask history no longer depends on its late reader (#3230)', W1, _mut_dep_gone('wf_ams_w1_01', L5, R5), _plain(), f'{L5}: depends_on does not contain'),
    ('d7 late reader lost the confirm gate the re-ask history has (#3230)', W1, _mut_late_reader_loses_gate, _plain(), f'{L5}: depends_on (minus'),
    ('e1 gate card removed (gate and its twin fail)', W1, lambda d: _drop_card(d, 'wf_ams_w1_01', G1), _plain(True), f'{T1}: agent_comment_note'),
    ('e3 re-ask history card removed (#3230: not a twin of a gate, declares its own)', W1, lambda d: _drop_card(d, 'wf_ams_w1_01', L5), _plain(True), f'{L5}: agent_comment_note'),
    ('e2 gate card removed in a plain workflow', W2, lambda d: _drop_card(d, 'wf_ams_sr_23_1', GW), _plain(True), f'wf_ams_sr_23_1::{GW}: agent_comment_note'),
    ('f2 twin output consumed beyond _excluded_indexes', W1, _mut_twin_consumed_elsewhere, _plain(True), f'{T1}: '),
    ('f twin whose comments binding differs', W1, _mut_twin_comments, _plain(True), f'{T1}: '),
    ('g twin with a non-empty required', W1, _mut_twin_required, _plain(True), f'{T1}: '),
    ('h1 caller deleted from W1-01 (inventory)', W1, lambda d: _drop_step(d, 'wf_ams_w1_01', T1), _lost_caller, f'{T1}'),
    ('h3 re-ask history caller deleted from W1-01 (inventory, #3230)', W1, lambda d: _drop_step(d, 'wf_ams_w1_01', L5), _lost_caller, f'{L5}'),
    ('h2 both W1-01 callers deleted (table cross-check)', W1, _mut_drop_both_callers, _plain(), 'has no ams_ticket_required_check caller'),
    ('i extra reader nobody binds', W2, _mut_orphan_reader, _plain(), 'zz_unbound_reader: reader is bound by no caller'),
    ('j caller on skill version 1.1.0', W2, _mut_version, _plain(), "skill version '1.1.0'"),
    ('k original #2403 defect: caller with no reader at all', W2, _mut_original_2403_defect, _plain(), f'wf_ams_inc_21_1::{GW}: every row must bind'),
]


def test_the_contract_rejects_the_known_defects():
    docs = {rel: json.loads((PACKS / rel).read_text()) for rel in FINISHED}
    for rel, doc in docs.items():  # unmutated baseline: the contract holds with no exception
        assert contract_violations(doc, rel, cards=True) == []
    missed = []
    for label, rel, mutate, detect, expect in MUTATIONS:
        before = set(detect(docs[rel], rel))
        doc = copy.deepcopy(docs[rel])
        mutate(doc)
        assert doc != docs[rel], f'{label}: the mutation changed nothing'
        new = [m for m in detect(doc, rel) if m not in before]
        if not any(expect in m for m in new):
            missed.append(f'{label}: expected {expect!r}, new violations {new!r}')
    assert not missed, '\n'.join(missed)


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


@pytest.mark.parametrize('rel,scope', _card_cases())
def test_warnings_are_declared_on_result_cards(rel, scope):
    doc = json.loads((PACKS / rel).read_text())
    mine = [m for m in contract_violations(doc, rel, cards=True) if m.startswith(f'{rel}::{scope}::')]
    assert not mine, '\n'.join(mine)


def test_agent_comment_note_depends_only_on_comments_and_times():
    # premise of the history-twin rule: same comments + times => same note, whatever else differs
    times = asyncio.run(fetch_rows(Ledger([ledger_row(), ledger_row({'created': 'bad'})])))
    comments = [{'created': UTC, 'body': 'Mã shop 31438'},
                {'created': '2026-11-22T04:18:38.714Z', 'body': 'Mã shop 31221'}]
    gate = row(comments, times)
    twin = {**gate, 'required': [], 'summary': 'khác', 'description': 'khác', 'attachments': [],
            'provided': {}, 'use_case': 'SR-23.3'}
    notes = [required_check([r])[0]['agent_comment_note'] for r in (gate, twin)]
    assert notes[0] == notes[1]
    assert 'Có 1 bản ghi' in notes[0] and 'Đã bỏ 1 bình luận' in notes[0]


def test_reader_preserves_duplicate_bodies_order_and_whitespace():
    comments = [{'body': '  cùng nội dung  '}, {'body': 'khác'}, {'body': '  cùng nội dung  '}]
    out = required_check([row(comments)])[0]
    assert out['ticket_raw'] == out['summary'] + '\n  cùng nội dung  \nkhác\n  cùng nội dung  '
