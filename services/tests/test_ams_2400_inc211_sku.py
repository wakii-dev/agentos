"""#2400: extract typed SKU cells using the W1 rule before any lookup."""
from __future__ import annotations

import copy

import pytest

from services.tests.test_ams_2398_inc211_one_source import C, _rows, _step, ticket_fields

LOOKUPS = ('s01_get_boom_status', 's02_get_product_by_sku', 's03a_get_shop_stock')


def _assert_lookups(got, expected):
    from services.runtime.executor import _resolve_value
    from services.runtime.specs.guard import eval_guard_tristate

    assert got['run_skus'] == expected
    assert [item['sku'] for item in got['lookup']] == expected
    for sid in LOOKUPS:
        step = _step(sid)
        vars_ = {C: {'rows_derived': [got]}}
        assert eval_guard_tristate(step['guard'], vars_) is bool(expected)
        for item in got['lookup']:
            params = _resolve_value(step['params'], {**vars_, 'item': item}, fail_loud=True)
            assert params['sku' if sid == 's02_get_product_by_sku' else 'item_code'] == item['sku']
            assert len(item['sku']) == 8 and item['sku'].isdigit()


@pytest.mark.parametrize('typed,expected', [
    ('00922445 - Củ sạc nhanh Belkin Trắng', ['00922445']),
    ('00922445, 00922446', ['00922445', '00922446']),
    ('Củ sạc Belkin', ['00922447']),
    ('00922445, 00922445 - Củ sạc', ['00922445']),
])
def test_raw_sku_cell_is_extracted_before_all_three_lookups(typed, expected):
    got, _ = ticket_fields('Shop 31438 boom giá SKU 00922447', sku_typed=typed)
    _assert_lookups(got, expected)


def test_each_list_cell_is_extracted_in_order_then_deduplicated():
    got, _ = ticket_fields('Shop 31438 boom giá',
                          skus_typed=['00922446 - Cáp', 'không có mã', '00922445, 00922446'],
                          sku_typed='00922447 - Sạc')
    _assert_lookups(got, ['00922446', '00922445', '00922447'])


def test_no_valid_sku_asks_for_information_without_any_lookup():
    got, _ = ticket_fields('Shop 31438 boom giá', sku_typed='Củ sạc Belkin')
    assert 'mã sản phẩm (SKU)' in got['missing']
    _assert_lookups(got, [])


@pytest.mark.parametrize('duplicate', [False, True])
def test_missing_or_duplicate_w1_sku_row_is_a_configuration_error(duplicate):
    from services.runtime.operations.base import OperationError

    rows = copy.deepcopy(_rows())
    row = next(r for r in rows if r['use_case'] == 'INC-21.1' and r['field'] == 'sku')
    if duplicate:
        rows.append(copy.deepcopy(row))
    else:
        rows.remove(row)
    with pytest.raises(OperationError, match='Cấu hình INC-21.1 cần đúng một dòng mã sản phẩm'):
        ticket_fields('Shop 31438 boom giá SKU 00922445', rows=rows)


def test_changed_w1_pattern_drives_both_typed_and_ticket_extraction():
    rows = copy.deepcopy(_rows())
    row = next(r for r in rows if r['use_case'] == 'INC-21.1' and r['field'] == 'sku')
    row['pattern'] = '(?<![0-9])00922446(?![0-9])'
    for typed in ('00922445, 00922446 - Cáp', 'Cáp'):
        got, _ = ticket_fields('Shop 31438 boom giá SKU 00922445, 00922446',
                              sku_typed=typed, rows=rows)
        # #2513: a code the W1 pattern does not match is still looked up (owner 2026-11-26).
        _assert_lookups(got, ['00922446', '00922445'])


def test_fallback_uses_the_normalized_ticket_key_and_excludes_shop_prefix():
    got, _ = ticket_fields('Shop 31438 boom giá SKU 0092*2445, 31438123',
                          sku_typed='Cáp')
    # W1 strips wiki markup, leaving the first token split: no valid SKU survives.
    _assert_lookups(got, [])
    assert got['sku_pattern'] == next(r['pattern'] for r in _rows()
                                    if r['use_case'] == 'INC-21.1' and r['field'] == 'sku')


@pytest.mark.parametrize('over', [
    {'has_media': False}, {'monitor_email': ''},
    {'skus_typed': [f'{9224400 + i:08d} - Sản phẩm' for i in range(11)]},
])
def test_extracted_raw_cells_still_obey_media_monitor_and_cap(over):
    got, _ = ticket_fields('Shop 31438 boom giá SKU 00922445',
                          sku_typed='00922445 - Sạc', **over)
    _assert_lookups(got, [])
