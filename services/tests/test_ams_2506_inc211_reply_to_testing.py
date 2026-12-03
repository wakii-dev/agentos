"""#2506: conclusion data decides whether W1 may move an answered ticket to Testing."""
import json

import pytest

from services.runtime.executor import _resolve_value
from services.tests import test_ams_2498_inc211_sku_tokens as fixture


# #2513: a code that is not an 8-digit SKU is looked up like any SKU (no bad_codes); a code PIM does
# not know is need_info, so it keeps the status like every other need_info.
@pytest.mark.parametrize(('branches', 'expected'), [
    (['boom_shown'], True),
    (['no_stock'], True),
    (['no_masterdata'], True),
    (['no_hotsale_promotion'], True),
    (['need_info'], False),
    (['lookup_failed'], False),
    (['need_info', 'boom_shown'], False),
    (['not_in_boom_data'], False),
    (['price_not_positive'], False),
    (['print_config_suspect'], False),
    (['boom_shown', 'need_info'], False),
    (['boom_shown', 'lookup_failed'], False),
    (['boom_shown', 'no_stock', 'no_masterdata', 'no_hotsale_promotion'], True),
])
def test_conclusion_status_is_a_boolean_bound_into_the_handoff(branches, expected):
    pack = fixture.pack()
    rows = fixture.branch_rows(pack)
    _, rendered = fixture.render(pack, [rows[b] for b in branches], {
        'shop': '99901', 'source': 'nhập khi chạy', 'ready': 1,
    })
    assert rendered['reply_to_testing'] is expected
    handoff = fixture.steps(pack)['s05h_handoff']['params']
    bound = _resolve_value(handoff['handoff_inputs']['reply_to_testing'], {
        's05f_ticket_text': {'rows_derived': [rendered]},
    }, fail_loud=True)
    assert bound is expected
    assert 'reply_to_testing' in handoff['business_keys']


def test_published_and_authoring_have_one_derivation_and_the_same_handoff():
    pack = fixture.pack()
    steps = fixture.steps(pack)
    overlay = json.loads((fixture.PACKS / f'authoring/{fixture.W2}.json').read_text('utf-8'))
    authored = overlay['workflows'][fixture.WF]
    assert next(w for w in pack['workflows'] if w['id'] == fixture.WF)['version'] == '1.13.0'  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406: 1.11.0; #2515: 1.10.0 (PL Data chỉ phân loại)
    assert authored['version'] == '1.13.0'  # #2535: 1.13.0 (không lỗi ⇒ Support Request); #2518: 1.12.0 (dòng đội quyết định giao đội); #2406: 1.11.0; #2515: 1.10.0 (PL Data chỉ phân loại)
    for sid in ('s05f_ticket_text', 's05h_handoff'):
        assert {k: steps[sid].get(k) for k in authored['steps'][sid]} == authored['steps'][sid]
    assert sum(d['as'] == 'reply_to_testing'
               for d in steps['s05f_ticket_text']['params']['derivations']) == 1
    for comments in (pack['_comment'], overlay['pack']['_comment']):
        assert sum(c.startswith('#2506 (2026-11-26') for c in comments) == 1
