"""R-3 shared derive parity, opt-in isolation, codec fixtures and spawn ordering."""
from __future__ import annotations

import contextlib
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.api import _run_form_derive as form
from services.runtime.intent import run_input_derive as adapter
from services.runtime.intent import slot_derive, slots
from services.runtime.intent.slot_derive_spec import DERIVE_KEY, DeriveSpecError, parse
from services.runtime.triggers.targets import SpawnRefused, TargetWorkflow

HOSTS = frozenset({'jira.example.test', 'wiki.example.test'})
PROJECT = {'from_url': {'hosts_config': 'jira',
                       'path': ['/browse/{value}-{_}', '/projects/{value}/']}}
SPACE = {'from_url': {'hosts_config': 'wiki', 'decoder': 'confluence_tiny',
                     'path': ['/display/{value}', '/spaces/{value}/']},
         'from_tool': [{'server': 'wiki', 'tool': 'confluence_get_page',
                        'args': {'page_id': '{query.pageId}'}, 'take': '/space'}]}


def declaration(raw=SPACE, *, required=True, flag=True, name='space_key'):
    return {'name': name, 'type': 'string', 'required': required,
            DERIVE_KEY: {**copy.deepcopy(raw), 'on_handoff': flag}}


def items(raw=SPACE, **kw):
    return [{'name': 'access_request', 'type': 'string'},
            {'name': 'reference', 'type': 'string'}, declaration(raw, **kw)]


def derive(inputs, given):
    return adapter.derive_blank_inputs(None, inputs, given, wf_id='wf_target',
                                       tenant_id='t1', subject='parent-actor', worker_id='wk',
                                       hosts_of=lambda *_: HOSTS)


@pytest.fixture
def reads(monkeypatch):
    seen = []

    async def read(conn, step, args, **kw):
        seen.append((step.tool, args, kw))
        assert step.tool == 'confluence_get_page'
        assert args['page_id'] in ('341383244', '116011542', '900101')
        return {'space': 'AIN'}

    monkeypatch.setattr(slot_derive, 'call_read_tool', read)
    monkeypatch.setattr(slot_derive, 'workflow_worker', lambda *a, **kw: 'wk')
    return seen


@pytest.mark.parametrize('url,raw,name,value', [
    ('https://jira.example.test/browse/AMS-1', PROJECT, 'jira_project', 'AMS'),
    ('https://jira.example.test/projects/AMS/', PROJECT, 'jira_project', 'AMS'),
    ('https://wiki.example.test/display/AIN', SPACE, 'space_key', 'AIN'),
    ('https://wiki.example.test/spaces/AIN/', SPACE, 'space_key', 'AIN'),
    ('https://wiki.example.test/pages/viewpage.action?pageId=900101', SPACE, 'space_key', 'AIN'),
    ('https://wiki.example.test/x/TBhZF', SPACE, 'space_key', 'AIN'),
    ('https://wiki.example.test/x/FjLqBg', SPACE, 'space_key', 'AIN'),
])
def test_chat_form_handoff_parity(reads, url, raw, name, value):
    inputs = items(raw, name=name)
    given = {'access_request': url}
    expected = {**given, name: value}
    assert derive(inputs, given).inputs == expected
    assert form.derive_blank_inputs(None, inputs, given, wf_id='wf_target', tenant_id='t1',
                                    token=None, sub='parent-actor',
                                    hosts_of=lambda *_: HOSTS) == (expected, [])
    specs = [slots.spec_from_input(i) for i in inputs]
    chat = slot_derive.prepare(None, specs, label='workflow:wf_target', tenant_id='t1',
                               text=url, given=given, principal_token=None,
                               principal_sub='parent-actor', declarations={name: inputs[-1][DERIVE_KEY]},
                               hosts_of=lambda *_: HOSTS)
    assert chat.given == expected
    assert all(kw['principal_sub'] == 'parent-actor' and kw['principal_token'] is None
               and kw['worker_id'] == 'wk' for _, _, kw in reads)


@pytest.mark.parametrize('code,page_id', [('TBhZF', '341383244'), ('FjLqBg', '116011542')])
def test_settled_tiny_page_id(code, page_id):
    assert slot_derive.link_bindings(f'https://wiki.example.test/x/{code}', parse(SPACE),
                                     HOSTS) == {'query.pageId': page_id}


@pytest.mark.parametrize('value', [True, False])
def test_on_handoff_boolean(value):
    assert parse({**SPACE, 'on_handoff': value}).on_handoff is value
    assert not parse(SPACE).on_handoff


@pytest.mark.parametrize('value', [0, 1, None, 'true', [], {}])
def test_on_handoff_refuses_nonboolean(value):
    with pytest.raises(DeriveSpecError, match='boolean'):
        parse({**SPACE, 'on_handoff': value})


def test_codec_is_declarative_and_unknown_decoder_is_refused():
    raw = copy.deepcopy(SPACE)
    del raw['from_url']['decoder']
    assert slot_derive.link_bindings('https://wiki.example.test/x/TBhZF', parse(raw), HOSTS) == {}
    raw['from_url']['decoder'] = 'unknown'
    with pytest.raises(DeriveSpecError, match='decoder'):
        parse(raw)


@pytest.mark.parametrize('url', [
    'https://evil.example.test/x/TBhZF', 'https://user@wiki.example.test/x/TBhZF',
    'https://wiki.example.test/x/!', 'https://wiki.example.test/x/TBhZFA',
    'https://wiki.example.test/x/AAAAAA', 'https://wiki.example.test/x/abcdefg',
    'https://wiki.example.test/x/TBhZF/extra',
    'https://wiki.example.test/x/TBhZF?pageId=900101',
    'https://wiki.example.test/x/TBhZF%3D',
])
def test_unsafe_or_malformed_links_read_nothing(reads, url):
    result = derive(items(), {'access_request': url})
    assert result.required_unresolved == ('space_key',)
    assert result.reasons['space_key']
    assert reads == []


def test_explicit_values_win_and_reference_is_click_only(reads):
    given = {'access_request': 'https://wiki.example.test/x/TBhZF', 'space_key': 'EXPLICIT'}
    assert derive(items(), given).inputs == given
    result = derive(items(required=False), {'reference': given['access_request']})
    assert result.inputs == {'reference': given['access_request']}
    assert result.reasons['space_key'] and not result.required_unresolved
    assert reads == []


def test_from_slot_opt_in_both_passes_and_explicit_values(reads):
    raw = {'from_slot': {'slot': 'issue_key', 'pattern': r'^(?P<value>[A-Z]+)-'}}
    inputs = [{'name': 'issue_key', 'type': 'string'},
              declaration(raw, name='jira_project')]
    assert derive(inputs, {'issue_key': 'AMS-1'}).inputs['jira_project'] == 'AMS'
    given = {'issue_key': 'AMS-1', 'jira_project': 'MANUAL'}
    assert derive(inputs, given).inputs == given
    inputs[-1][DERIVE_KEY]['on_handoff'] = False
    given = {'issue_key': 'AMS-1', 'jira_project': ''}
    assert derive(inputs, given).inputs == given and reads == []


def test_read_fault_and_ambiguous_links_have_field_reasons(reads, monkeypatch):
    from services.runtime.tools.mcp_client_hub import McpCallError

    async def denied(*a, **kw):
        raise McpCallError('denied', reason='not_permitted')

    monkeypatch.setattr(slot_derive, 'call_read_tool', denied)
    result = derive(items(), {'access_request': 'https://wiki.example.test/x/TBhZF'})
    assert result.required_unresolved == ('space_key',) and 'tài khoản' in result.reasons['space_key']
    result = derive(items(PROJECT, name='jira_project'),
                    {'access_request': 'https://jira.example.test/projects/AMS/ '
                                       'https://jira.example.test/projects/OTHER/'})
    assert result.required_unresolved == ('jira_project',) and result.reasons['jira_project']


def test_all_54_finished_workflows_without_flag_are_byte_identical(reads):
    root = Path(__file__).parents[1] / 'runtime/workforce_seed/packs'
    seen = set()
    nested = []

    def scan(node):
        if isinstance(node, dict):
            if DERIVE_KEY in node:
                nested.append(node[DERIVE_KEY])
                assert node[DERIVE_KEY].get('on_handoff', False) is False
            for value in node.values():
                scan(value)
        elif isinstance(node, list):
            for value in node:
                scan(value)

    for path in sorted(root.glob('ams-w[2-7]-*.json')):
        pack = json.loads(path.read_text())
        for wf in pack['workflows']:
            # opted in: SR-10.1 / access grant; INC-02.3 product_ref (#2053, 8b5aae8e)
            if wf['id'] in ('wf_ams_sr_10_1', 'wf_ams_access_grant', 'wf_ams_inc_02_3'):
                continue
            scan(wf['definition'])
            inputs = wf['definition'].get('inputs', [])
            declared = [i for i in inputs if DERIVE_KEY in i]
            if not declared:
                continue
            seen.add(wf['id'])
            for blank in (True, False):
                given = {str(i.get('name') or i.get('key')): '' if blank else 'AMS-123'
                         for i in inputs}
                given['access_request'] = 'https://jira.example.test/browse/AMS-1'
                before = json.dumps(given, ensure_ascii=False).encode()
                actual = adapter.prepare_handoff(
                    SimpleNamespace(_conn=lambda: pytest.fail('no-flag opened store')),
                    SimpleNamespace(definition=wf['definition']), given,
                    tenant_id='t1', subject='actor')
                assert json.dumps(actual.inputs, ensure_ascii=False).encode() == before
                assert not actual.reasons and not actual.required_unresolved
    assert len(seen) == 59  # count on main de99eeea (INC-02.3 opted in above, #2053)
    assert {'wf_ams_inc_03_1', 'wf_ams_inc_01_1', 'wf_ams_sr_06_1'} <= seen
    assert nested and reads == []


@pytest.fixture
def handoff_boundary(monkeypatch):
    from services.runtime.activities import handoff
    from services.runtime.triggers import spawn, targets
    from services.runtime.intent import config

    events = []
    parent = {'run_id': 'parent', 'workflow_id': 'wf_parent', 'tenant_id': 't1',
              'initiator': 'other', 'inputs_json': {'_on_behalf_of': 'parent-actor'}}
    target = TargetWorkflow('wf_target', 't1', 'published', 'wk', 'owner', 'creator',
                            {'inputs': items(), 'steps': []})
    monkeypatch.setattr(handoff, '_run_row', lambda *a: parent)
    monkeypatch.setattr(handoff, 'ancestor_workflows', lambda *a: ['wf_parent'])
    monkeypatch.setattr(handoff, '_hold_system_fault', lambda *a: None)  # ledger read: PG only
    from services.runtime.activities import handoff_takeover
    monkeypatch.setattr(handoff_takeover, 'takeover', lambda *a, **k: ())  # chain read: PG only
    monkeypatch.setattr(handoff, 'tenant_instance', lambda s, t, tenant: t)
    monkeypatch.setattr(targets, 'load_target', lambda *a: target)
    monkeypatch.setattr(config, 'derive_hosts', lambda *_: HOSTS)

    def runnable(store, target, **kw):
        events.append(('runnable', kw))

    def mint(*a, **kw):
        events.append(('mint', kw))
        return SimpleNamespace(created=False, dispatched=False, as_dispatch=lambda: kw)

    monkeypatch.setattr(targets, 'assert_target_runnable', runnable)
    monkeypatch.setattr(spawn, 'mint_spawned_run', mint)
    store = SimpleNamespace(_conn=contextlib.nullcontext)
    payload = {'parent_run_id': 'parent', 'step_id': 'handoff', 'target_workflow': 'wf_target',
               'inputs': {'access_request': 'https://wiki.example.test/x/TBhZF'}}
    return handoff, store, payload, target, events


def test_real_handoff_derives_before_runnable_validation_and_claim(handoff_boundary, reads):
    handoff, store, payload, target, events = handoff_boundary
    handoff.start_handoff(store, payload)
    assert [e[0] for e in events] == ['runnable', 'mint']
    assert events[0][1]['inputs']['space_key'] == 'AIN'
    assert events[0][1]['subject_sub'] == 'parent-actor'
    assert events[1][1]['inputs']['space_key'] == 'AIN'
    assert reads[0][2]['principal_sub'] == 'parent-actor'
    assert reads[0][2]['worker_id'] == target.worker_id


@pytest.mark.parametrize('source', ['https://evil.example.test/x/TBhZF',
                                   'https://u@wiki.example.test/x/TBhZF',
                                   'https://wiki.example.test/x/!', ''])
def test_required_failure_refuses_before_claim(handoff_boundary, reads, source):
    handoff, store, payload, _, events = handoff_boundary
    payload['inputs']['access_request'] = source
    with pytest.raises(SpawnRefused, match='space_key') as err:
        handoff.start_handoff(store, payload)
    assert err.value.code == 'HandoffInputInvalid'
    assert events == [] and reads == []


def test_optional_failure_returns_field_reasons_without_refusing(handoff_boundary, reads):
    handoff, store, payload, target, events = handoff_boundary
    target.definition['inputs'][-1]['required'] = False
    payload['inputs']['access_request'] = 'https://wiki.example.test/x/!'
    result = handoff.start_handoff(store, payload)
    assert result['input_derive_reasons']['space_key']
    assert [e[0] for e in events] == ['runnable', 'mint']
    assert 'space_key' not in events[-1][1]['inputs']
    assert reads == []


def test_pinned_target_and_subject_are_required_before_reads(reads):
    target = SimpleNamespace(id='wf', worker_id='wk', tenant_id='other',
                             definition={'inputs': items()})
    store = SimpleNamespace(_conn=lambda: pytest.fail('foreign target opened connection'))
    with pytest.raises(SpawnRefused) as err:
        adapter.prepare_handoff(store, target, {}, tenant_id='t1', subject='actor')
    assert err.value.code == 'TargetForbidden' and reads == []


@pytest.mark.parametrize('failure', ['read_fault', 'ambiguous'])
def test_unresolved_reads_never_claim_a_child(handoff_boundary, monkeypatch, failure):
    from services.runtime.tools.mcp_client_hub import McpCallError

    handoff, store, payload, target, events = handoff_boundary
    if failure == 'read_fault':
        async def denied(*a, **kw):
            raise McpCallError('denied', reason='not_permitted')
        monkeypatch.setattr(slot_derive, 'call_read_tool', denied)
    else:
        target.definition['inputs'] = items(PROJECT, name='jira_project')
        payload['inputs']['access_request'] = ('https://jira.example.test/projects/AMS/ '
                                               'https://jira.example.test/projects/OTHER/')
    with pytest.raises(SpawnRefused) as err:
        handoff.start_handoff(store, payload)
    assert err.value.code == 'HandoffInputInvalid' and events == []


# ── #2167 merge review P2: a read ERROR never re-proposes a rejected item-keyed hand ──────

LINK = 'https://wiki.example.test/x/TBhZF'


def _outage(kind):
    from services.runtime.tools.mcp_client_hub import McpCallError

    async def down(*a, **kw):
        if kind in ('http', 'timeout', 'not_permitted', 'auth'):
            raise McpCallError(f'gateway {kind}', reason=kind)
        raise RuntimeError('vault unreachable')
    return down


@pytest.mark.parametrize('kind', ['http', 'timeout', 'infra'])
def test_rejected_then_read_outage_then_recovery_reuses_the_rejected_hand(
        handoff_boundary, reads, monkeypatch, kind):
    """Rejection → outage (refused RETRYABLE, nothing minted) → recovery (the rejected run
    is reused, no new card). Red when reverted: the outage hand derives no space_key, so
    its inputs differ from the rejected run's and a new hand is minted."""
    from services.runtime.triggers.targets import application_error

    handoff, store, payload, target, events = handoff_boundary
    target.definition['inputs'][-1]['required'] = False  # an OPTIONAL field
    payload['item_key'] = 'AMS-7'
    rejected = {'spawn_key': 'k1', 'run_id': 'run_rejected', 'dispatched_at': 'x',
                'item_version': '', 'status': 'succeeded', 'outcome': 'rejected',
                'inputs_json': {'access_request': LINK, 'space_key': 'AIN',
                                'worker_id': 'wk', '_on_behalf_of': 'parent-actor'}}
    monkeypatch.setattr(handoff, 'latest_hand', lambda *a, **kw: rejected)
    monkeypatch.setattr(handoff.logger, 'info', lambda *a, **kw: None)
    store.audit = lambda **kw: events.append(('audit', kw))

    healthy = slot_derive.call_read_tool
    monkeypatch.setattr(slot_derive, 'call_read_tool', _outage(kind))
    with pytest.raises(SpawnRefused) as err:
        handoff.start_handoff(store, dict(payload))
    assert err.value.code == 'HandoffInputReadFailed' and err.value.retryable
    assert 'space_key' in str(err.value)
    assert application_error(err.value).non_retryable is False
    assert events == []  # refused before runnable, reuse and the ledger claim

    monkeypatch.setattr(slot_derive, 'call_read_tool', healthy)
    out = handoff.start_handoff(store, dict(payload))
    assert out['run_id'] == 'run_rejected'
    assert [e[0] for e in events] == ['runnable', 'audit']  # reused: no mint
    assert events[-1][1]['payload']['reuse_reason'] == 'rejected_same_inputs'


def test_a_read_error_is_typed_apart_from_an_ordinary_no_match(reads, monkeypatch):
    """The engine's typed status: a raised read is a read error; a read that answered
    without a value is only a reason. Red when reverted: no ``read_errors``."""
    optional = items(required=False)
    monkeypatch.setattr(slot_derive, 'call_read_tool', _outage('http'))
    down = derive(optional, {'access_request': LINK})
    assert down.read_errors == {'space_key': 'transient'} and down.reasons['space_key']
    monkeypatch.setattr(slot_derive, 'call_read_tool', _outage('not_permitted'))
    denied = derive(optional, {'access_request': LINK})
    assert denied.read_errors == {'space_key': 'refused'} and denied.reasons['space_key']

    async def empty(*a, **kw):
        return {'space': ''}
    monkeypatch.setattr(slot_derive, 'call_read_tool', empty)
    miss = derive(optional, {'access_request': LINK})
    assert miss.read_errors == {} and miss.reasons['space_key']
    assert 'space_key' not in miss.inputs and miss.required_unresolved == ()


@pytest.mark.parametrize('source', [LINK, 'https://wiki.example.test/x/!'])
def test_an_item_keyed_optional_no_match_still_hands_with_the_field_blank(
        handoff_boundary, monkeypatch, source):
    """Ordinary no-match / manual entry is unchanged: the field stays blank and the hand
    is minted, with its reason. Red when reverted: the typed status is absent."""
    from services.runtime.intent import run_input_derive

    handoff, store, payload, target, events = handoff_boundary
    target.definition['inputs'][-1]['required'] = False
    payload['item_key'] = 'AMS-8'
    payload['inputs']['access_request'] = source
    monkeypatch.setattr(handoff, 'latest_hand', lambda *a, **kw: None)

    async def empty(*a, **kw):
        return {'space': ''}
    monkeypatch.setattr(slot_derive, 'call_read_tool', empty)
    seen = []
    real = run_input_derive.prepare_handoff

    def spy(*a, **kw):
        seen.append(real(*a, **kw))
        return seen[-1]
    monkeypatch.setattr(run_input_derive, 'prepare_handoff', spy)
    result = handoff.start_handoff(store, payload)
    assert seen[0].read_errors == {} and result['input_derive_reasons']['space_key']
    assert [e[0] for e in events] == ['runnable', 'mint']
    assert 'space_key' not in events[-1][1]['inputs']


@pytest.mark.parametrize('kind', ['not_permitted', 'auth'])
def test_an_item_keyed_account_refusal_leaves_the_field_blank_and_hands(
        handoff_boundary, monkeypatch, kind):
    """A permanent permission answer is not retried (a retry cannot fix it; failing every
    poll would block the ticket for good): blank field, visible reason, the hand is minted.
    Red when reverted to 84301fe9: every raised read refused HandoffInputReadFailed."""
    handoff, store, payload, target, events = handoff_boundary
    target.definition['inputs'][-1]['required'] = False
    payload['item_key'] = 'AMS-9'
    monkeypatch.setattr(handoff, 'latest_hand', lambda *a, **kw: None)
    monkeypatch.setattr(slot_derive, 'call_read_tool', _outage(kind))
    result = handoff.start_handoff(store, payload)
    assert 'tài khoản' in result['input_derive_reasons']['space_key']
    assert [e[0] for e in events] == ['runnable', 'mint']
    assert 'space_key' not in events[-1][1]['inputs']


# ── #2167 delta review 3: a field's fault is the WORST over all its reads ────────────────

HEALTHY, REFUSING = 'https://wiki.example.test/x/TBhZF', 'https://wiki.example.test/x/FjLqBg'


def _two_links(monkeypatch, up):
    from services.runtime.tools.mcp_client_hub import McpCallError

    async def read(conn, step, args, **kw):
        if args['page_id'] == '116011542':  # REFUSING: a permanent account answer
            raise McpCallError('denied', reason='not_permitted')
        if not up['on']:
            raise McpCallError('gateway 503', reason='http')
        return {'space': 'AIN'}
    monkeypatch.setattr(slot_derive, 'call_read_tool', read)


@pytest.mark.parametrize('order', ['outage_first', 'refusal_first'])
def test_two_links_mixed_outage_and_refusal_never_re_propose_a_rejected_hand(
        handoff_boundary, monkeypatch, order):
    """Rejection → outage on one link + refusal on the other (either order): no mint →
    recovery: the rejected run is reused. Red when reverted (outage_first): the later
    refusal overwrote the transient fault, so the outage hand was minted."""
    handoff, store, payload, target, events = handoff_boundary
    target.definition['inputs'][-1]['required'] = False
    links = [HEALTHY, REFUSING] if order == 'outage_first' else [REFUSING, HEALTHY]
    payload['inputs']['access_request'] = ' '.join(links)
    payload['item_key'] = 'AMS-10'
    rejected = {'spawn_key': 'k1', 'run_id': 'run_rejected', 'dispatched_at': 'x',
                'item_version': '', 'status': 'succeeded', 'outcome': 'rejected',
                'inputs_json': {'access_request': ' '.join(links), 'space_key': 'AIN'}}
    monkeypatch.setattr(handoff, 'latest_hand', lambda *a, **kw: rejected)
    store.audit = lambda **kw: events.append(('audit', kw))
    up = {'on': False}
    _two_links(monkeypatch, up)
    with pytest.raises(SpawnRefused) as err:
        handoff.start_handoff(store, dict(payload))
    assert err.value.code == 'HandoffInputReadFailed' and err.value.retryable
    assert events == []
    up['on'] = True
    assert handoff.start_handoff(store, dict(payload))['run_id'] == 'run_rejected'
    assert [e[0] for e in events] == ['runnable', 'audit']


def test_two_links_both_refused_leave_the_field_blank_and_hand(handoff_boundary, monkeypatch):
    handoff, store, payload, target, events = handoff_boundary
    target.definition['inputs'][-1]['required'] = False
    payload['inputs']['access_request'] = f'{HEALTHY} {REFUSING}'
    payload['item_key'] = 'AMS-11'
    monkeypatch.setattr(handoff, 'latest_hand', lambda *a, **kw: None)
    pages = []

    async def refuse(conn, step, args, **kw):
        from services.runtime.tools.mcp_client_hub import McpCallError

        pages.append(args['page_id'])
        raise McpCallError('denied', reason='not_permitted')
    monkeypatch.setattr(slot_derive, 'call_read_tool', refuse)
    result = handoff.start_handoff(store, payload)
    assert 'tài khoản' in result['input_derive_reasons']['space_key']
    assert [e[0] for e in events] == ['runnable', 'mint']
    assert 'space_key' not in events[-1][1]['inputs']
    assert sorted(pages) == ['116011542', '341383244']  # both links were read


@pytest.mark.parametrize('first,second', [('http', 'not_permitted'), ('not_permitted', 'http')])
def test_note_fault_keeps_the_worst_kind_in_either_order(first, second):
    """The one merge helper: transient > refused > none, whatever order the reads raise.
    Red when reverted: there is no merge (the last read wins)."""
    from services.runtime.intent.slot_derive_spec import note_fault
    from services.runtime.tools.mcp_client_hub import McpCallError

    faults: dict[str, str] = {}
    for reason in (first, second):
        note_fault(faults, 'space_key', McpCallError('x', reason=reason))
    assert faults == {'space_key': 'transient'}
    note_fault(faults, 'space_key', McpCallError('x', reason='auth'))
    assert faults == {'space_key': 'transient'}
