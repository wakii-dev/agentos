"""#2556 PART A: the order number of a SR-23.3 ticket is ONE value, and the rules that deny or double it live in one table.

One source: ``ams_line_evidence`` (W1 pack) read by ONE guard step per workflow (W1-01 ``s03g_order_guard``, SR-23.3
``s00g_order_guard``); the required gate, the W1 value step and the W2 ticket facts all read the guard (never the line
step's own ``order_code``). Every vector below runs the real steps (``_ams_2556_flow``). A result is the (bits, code)
the gate, the W1 values and the W2 facts agree on.

Accepted limits (owner decision, no test pins them): a second number on the next line, a correction with no order word,
«other order» wordings, «Sai số đơn: N», bare «Mã số: N», and ``Mã đơn: N`` + ``Mã số giao dịch: N`` (same N: asks).
"""
from __future__ import annotations

import json
import re
from copy import deepcopy

import pytest

from services.tests import test_ams_2085_sr233_pack as pack
from services.tests import test_ams_2554_sr233_order_lookup as base
from services.tests._ams_2556_flow import N, REST, V, X, evidence_rows, flow, steps, verdict, with_guard_exprs

BR = "\n".join("* " + line for line in REST.split("\n"))
ROW_NAMES = ("deny-neg", "deny-qual", "also-chain", "also-cue", "also-clause", "also-other")
ROW_ROLES = ("deny", "deny", "also", "also", "also", "also")
FRAGMENT = pack.FRAGMENT
OLD_NUMBER_DATE = json.loads(r'''"^(?:hddt +|hoa don +)?(?:so +)?([0-9]{1,10})(?![\\w/])(?: *(?:[,/-] *)?(?:ky hieu|mau) +[\\w.-]+)?(?: +ngay +(\\d\\d?/\\d\\d?/\\d{4})(?![\\w/]))?(?: *(?:[,/-] *)?(?:ky hieu|mau) +[\\w.-]+)*[ .]*$"''')


def _t(s: str) -> str:
    return s.replace("@BREST", BR).replace("@REST", REST).replace("@N", N).replace("@X", X).replace("@V", V)


FIXED = (  # (name, text, comments, bits, code, the rows whose removal changes the result)
    ('D I1 N, X', 'Số đơn hàng: @N, @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N / X', 'Số đơn hàng: @N / @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N và X', 'Số đơn hàng: @N và @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N X space', 'Số đơn hàng: @N @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N<TAB>X', 'Số đơn hàng: @N\t@X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N (cũ), X (mới)', 'Số đơn hàng: @N (cũ), @X (mới)\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N và đơn hàng X', 'Số đơn hàng: @N và đơn hàng @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N hoặc X', 'Số đơn hàng: @N hoặc @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N & X', 'Số đơn hàng: @N & @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 N ; X', 'Số đơn hàng: @N ; @X\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 table | N | X |', '| *Số đơn hàng* | @N | @X |\n@REST', (), '01111', '', ('also-chain',)),
    ('D I1 Số đơn hàng khác: X', 'Số đơn hàng: @N\nSố đơn hàng khác: @X\n@REST', (), '01111', '', ('also-other',)),
    ('D I1 Số đơn hàng 2: X', 'Số đơn hàng: @N\nSố đơn hàng 2: @X\n@REST', (), '01111', '', ('also-other',)),
    ('D I1 Đơn thứ hai: X', 'Số đơn hàng: @N\nĐơn thứ hai: @X\n@REST', (), '01111', '', ('also-other',)),
    ('D I2 Mã số giao dịch: N', 'Mã số giao dịch: @N\n@REST', (), '01111', '', ('deny-qual',)),
    ('D I3 Không phải là số đơn: N', 'Không phải là số đơn: @N\n@REST', (), '01111', '', ('deny-neg',)),
    ('D I3 Ko phải mã đơn: N', 'Ko phải mã đơn: @N\n@REST', (), '01111', '', ('deny-neg',)),
    ('D I3 không phải N + Số đơn hàng X', 'Không phải là số đơn: @N\nSố đơn hàng: @X\n@REST', (), '11111', '@X', ('deny-neg',)),
    ('D I5 Mã đơn đúng là: X', 'Số đơn hàng: @N\n@REST', ('Mã đơn đúng là: @X', ), '01111', '', ('also-cue',)),
    ('D I5 Mã đơn hàng phải là X', 'Số đơn hàng: @N\n@REST', ('Mã đơn hàng phải là @X', ), '01111', '', ('also-cue',)),
    ('D I5 đơn đúng là X', 'Số đơn hàng: @N\n@REST', ('đơn đúng là @X', ), '01111', '', ('also-cue',)),
    ('D I5 Em nhầm, số đơn là X', 'Số đơn hàng: @N\n@REST', ('Em nhầm, số đơn là @X', ), '01111', '', ('also-cue',)),
    ('D I5 Xin lỗi, đúng là X', 'Số đơn hàng: @N\n@REST', ('Xin lỗi, đúng là @X', ), '01111', '', ('also-clause',)),
    ('D I5 Đơn hàng thực tế là X', 'Số đơn hàng: @N\n@REST', ('Đơn hàng thực tế là @X', ), '01111', '', ('also-cue',)),
    ('D I5 Em nhầm, đơn đúng là:\\nX', 'Số đơn hàng: @N\n@REST', ('Em nhầm, đơn đúng là:\n@X', ), '01111', '', ('also-cue',)),
    ('D I5 Đơn đúng:\\nX', 'Số đơn hàng: @N\n@REST', ('Đơn đúng:\n@X', ), '01111', '', ('also-cue',)),
    ('R1 N (X) paren num', 'Mã đơn hàng: @N (@V)\n@REST', (), '01111', '', ('also-chain',)),
    ('R1 jira table order|trk same row', '| *Số đơn hàng* | @N | @V |\n@REST', (), '01111', '', ('also-chain',)),
    ('R1 Số đơn hàng: N\nĐơn kia: X', 'Số đơn hàng: @N\nĐơn kia: @X\n@REST', (), '01111', '', ('also-other',)),
    ('R1 comment: đúng là X', 'Số đơn hàng: @N\n@REST', ('Đúng là @X', ), '01111', '', ('also-clause',)),
    ('R1 comment: N, rồi đơn mới tạo là X', 'Số đơn hàng: @N\n@REST', ('Em tạo lại rồi, đơn mới là @X', ), '01111', '', ('also-cue',)),
    ('R1 FP đơn đúng nằm ở dòng dưới', 'Số đơn hàng: @N\n@REST', ('Em nhầm, đơn đúng là\n@X', ), '01111', '', ('also-cue',)),
    ('R2 bullet Đơn hàng mới', 'Số đơn hàng: @N\n* Đơn hàng mới: @X\n@REST', (), '01111', '', ('also-cue',)),
    ('R2 Mã số giao dịch: V + Mã đơn: N', 'Mã đơn: @N\nMã số giao dịch: @V\n@REST', (), '11111', '@N', ('deny-qual',)),
)

HELD = (  # (name, text, comments, bits, code): the result is the same as before #2556
    ('Q Mã số đặt hàng: N + Số đơn hàng: N', 'Mã số đặt hàng: @N\nSố đơn hàng: @N\n@REST', (), '11111', '@N'),
    ('Q Mã số mua hàng: N + Mã đơn: N', 'Mã số mua hàng: @N\nMã đơn: @N\n@REST', (), '11111', '@N'),
    ('Q Số SO đặt hàng: N + Số đơn hàng: N', 'Số SO đặt hàng: @N\nSố đơn hàng: @N\n@REST', (), '11111', '@N'),
    ('D I1 N, N (same)', 'Số đơn hàng: @N, @N\n@REST', (), '11111', '@N'),
    ('D I2 Mã số hóa đơn: N', 'Mã số hóa đơn: @N\n@REST', (), '01111', ''),
    ('D I2 Mã số vận đơn: N', 'Mã số vận đơn: @N\n@REST', (), '01111', ''),
    ('D I3 Không phải mã đơn hàng: N', 'Không phải mã đơn hàng: @N\n@REST', (), '01111', ''),
    ('D I5 Số đơn đúng: X', 'Số đơn hàng: @N\n@REST', ('Số đơn đúng: @X', ), '01111', ''),
    ('D I5 Mã đơn hàng mới: X', 'Số đơn hàng: @N\n@REST', ('Mã đơn hàng mới: @X', ), '01111', ''),
    ('D M1 Mã vận đơn là X', 'Số đơn hàng: @N\nMã vận đơn là @V\n@REST', (), '11111', '@N'),
    ('D M1 Mã vận đơn mới: X', 'Số đơn hàng: @N\nMã vận đơn mới: @V\n@REST', (), '11111', '@N'),
    ('D M1 Mã giao dịch của đơn là X', 'Số đơn hàng: @N\nMã giao dịch của đơn là @V\n@REST', (), '11111', '@N'),
    ('D M1 Mã hóa đơn mới: X', 'Số đơn hàng: @N\nMã hóa đơn mới: @V\n@REST', (), '11111', '@N'),
    ('D M1 Hóa đơn đúng là X', 'Số đơn hàng: @N\nHóa đơn đúng là @V\n@REST', (), '11111', '@N'),
    ('D M1 Mã tra cứu hóa đơn là: X', 'Số đơn hàng: @N\nMã tra cứu hóa đơn là: @V\n@REST', (), '11111', '@N'),
    ('D M1 Phiếu thu đơn là X', 'Số đơn hàng: @N\nPhiếu thu đơn là @V\n@REST', (), '11111', '@N'),
    ('D R plain', 'Số đơn hàng: @N\n@REST', (), '11111', '@N'),
    ('D R Mã đơn hàng', 'Mã đơn hàng: @N\n@REST', (), '11111', '@N'),
    ('D R jira bold', '*Số đơn hàng:* @N\n@REST', (), '11111', '@N'),
    ('D R Đơn hàng số', 'Đơn hàng số @N\n@REST', (), '11111', '@N'),
    ('D R color macro', '{color:#172b4d}Số đơn hàng: @N{color}\n@REST', (), '11111', '@N'),
    ('D R SO label Mã SO N', 'Mã SO @N\n@REST', (), '11111', '@N'),
    ('D R Số SO: N', 'Số SO: @N\n@REST', (), '11111', '@N'),
    ('D R (SO)', 'Số đơn hàng (SO): @N\n@REST', (), '11111', '@N'),
    ('D R Số đơn giao dịch', 'Số đơn giao dịch: @N\n@REST', (), '11111', '@N'),
    ('D R Số đơn mới sole', 'Số đơn mới: @N\n@REST', (), '11111', '@N'),
    ('D R Mã số đơn: N', 'Mã số đơn: @N\n@REST', (), '11111', '@N'),
    ('D R +Mã vận đơn: X', 'Số đơn hàng: @N\nMã vận đơn: @X\n@REST', (), '11111', '@N'),
    ('D R +Mã hóa đơn: X', 'Số đơn hàng: @N\nMã hóa đơn: @X\n@REST', (), '11111', '@N'),
    ('D R +Mã giao dịch: X', 'Số đơn hàng: @N\nMã giao dịch: @X\n@REST', (), '11111', '@N'),
    ('D R +bare X', 'Số đơn hàng: @N\n@X\n@REST', (), '11111', '@N'),
    ('D R same line, mã vận đơn: X', 'Số đơn hàng: @N, mã vận đơn: @X\n@REST', (), '11111', '@N'),
    ('D R N - Mã giao dịch: X', 'Số đơn hàng: @N - Mã giao dịch: @X\n@REST', (), '11111', '@N'),
    ('D R N, mã hóa đơn X (no colon)', 'Số đơn hàng: @N, mã hóa đơn @X\n@REST', (), '11111', '@N'),
    ('D R không rõ, số đơn: N', 'Em không rõ vì sao, số đơn hàng: @N\n@REST', (), '11111', '@N'),
    ('D R không thấy hóa đơn. Mã đơn', 'Khách không thấy hóa đơn. Mã đơn: @N\n@REST', (), '11111', '@N'),
    ('D R (không phải đơn đã hủy)', 'Số đơn hàng: @N (không phải đơn đã hủy)\n@REST', (), '11111', '@N'),
    ('D R sai giá, mã đơn', 'Sai giá, mã đơn: @N\n@REST', (), '11111', '@N'),
    ('D R Không phải lỗi hệ thống. Số đơn', 'Không phải lỗi hệ thống. Số đơn: @N\n@REST', (), '11111', '@N'),
    ('D R Ko thấy đơn … mã đơn', 'Ko thấy đơn trên hệ thống, mã đơn: @N\n@REST', (), '11111', '@N'),
    ('D R Mã số SO giao dịch? (no) skip', 'Mã SO: @N\n@REST', (), '11111', '@N'),
    ('D R comment Em gửi mã đơn ạ', '@REST', ('Em gửi mã đơn ạ: @N', ), '11111', '@N'),
    ('D R same twice', 'Số đơn hàng: @N\n@REST', ('Em xác nhận số đơn hàng: @N', ), '11111', '@N'),
    ('D R Đơn hoàn: X other line', 'Số đơn hàng: @N\nĐơn hoàn: @X\n@REST', (), '11111', '@N'),
    ('D R Đơn gốc: X other line', 'Số đơn hàng: @N\nĐơn gốc: @X\n@REST', (), '11111', '@N'),
    ('D R Mã đơn trả hàng: X', 'Số đơn hàng: @N\nMã đơn trả hàng: @X\n@REST', (), '11111', '@N'),
    ('D R bulleted block', '* Số đơn hàng: @N\n@BREST\n@REST', (), '11111', '@N'),
    ('D R jira table row', '|| Số đơn hàng || @N ||\n@REST', (), '11111', '@N'),
    ('D R mã tracking dài', 'Số đơn hàng: @N\nMã tracking: @V\n@REST', (), '11111', '@N'),
    ('D R order then hóa đơn đúng là X same line', 'Số đơn hàng: @N; hóa đơn đúng là @X\n@REST', (), '11111', '@N'),
    ('R1 SO qual: Mã SO cần kiểm tra: N', 'Mã SO cần kiểm tra: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO đang lỗi: N', 'Mã SO đang lỗi: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO bị lỗi: N', 'Mã SO bị lỗi: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO bên em: N', 'Mã SO bên em: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO hiện tại: N', 'Mã SO hiện tại: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO online: N', 'Mã SO online: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO FPTShop: N', 'Mã SO FPTShop: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO hệ thống: N', 'Mã SO hệ thống: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO bán hàng: N', 'Mã SO bán hàng: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO của khách: N', 'Mã SO của khách: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO khách đặt: N', 'Mã SO khách đặt: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO cần check: N', 'Mã SO cần check: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO trên hóa đơn: N', 'Mã SO trên hóa đơn: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO đã hủy: N', 'Mã SO đã hủy: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO bị treo: N', 'Mã SO bị treo: @N\n@REST', (), '01111', ''),
    ('R1 SO qual: Mã SO sai: N', 'Mã SO sai: @N\n@REST', (), '01111', ''),
    ('R1 Số SO bị lỗi: N', 'Số SO bị lỗi: @N\n@REST', (), '01111', ''),
    ('R1 Mã số cần kiểm tra N', 'Mã số cần kiểm tra: @N\n@REST', (), '01111', ''),
    ('R1 Số số đơn N', 'Số số đơn: @N\n@REST', (), '11111', '@N'),
    ('R1 Mã SO đơn hàng: N', 'Mã SO đơn hàng: @N\n@REST', (), '11111', '@N'),
    ('R1 Mã SO (đơn hàng): N', 'Mã SO (đơn hàng): @N\n@REST', (), '01111', ''),
    ('R1 N then tracking same line comma', 'Số đơn hàng: @N, mã vận đơn: @V\n@REST', (), '11111', '@N'),
    ('R1 N - GD', 'Số đơn hàng: @N - mã giao dịch @V\n@REST', (), '11111', '@N'),
    ('R1 N and tracking number ngay', 'Số đơn hàng: @N và mã vận đơn @V\n@REST', (), '11111', '@N'),
    ('R1 N và mã giao dịch X', 'Mã đơn: @N và mã giao dịch: @V\n@REST', (), '11111', '@N'),
    ('R1 N hoặc mã hóa đơn', 'Mã đơn hàng: @N hoặc mã hóa đơn @V\n@REST', (), '11111', '@N'),
    ('R1 N / mã hóa đơn', 'Mã đơn hàng: @N / hóa đơn @V\n@REST', (), '11111', '@N'),
    ('R1 N (mã vận đơn X)', 'Mã đơn hàng: @N (mã vận đơn @V)\n@REST', (), '11111', '@N'),
    ('R1 jira table row 2 col labelled', '|| Số đơn hàng || Mã vận đơn ||\n| @N | @V |\n@REST', (), '01111', ''),
    ('R1 Mã đơn: N Mã đơn trả: X', 'Mã đơn: @N Mã đơn trả: @X\n@REST', (), '11111', '@N'),
    ('R1 Mã đơn: N Mã tra cứu: X same line', 'Mã đơn: @N Mã tra cứu HĐ: @V\n@REST', (), '11111', '@N'),
    ('R1 Đơn hàng: N, Hóa đơn: X (bare đơn word)', 'Số đơn hàng: @N\nĐơn hàng đã xuất hóa đơn: @V\n@REST', (), '11111', '@N'),
    ('R1 comment: ok đúng là X (kiểm tra xong)', 'Số đơn hàng: @N\n@REST', ('Vâng, đúng là @N', ), '11111', '@N'),
    ('R1 comment: đã gửi mã vận đơn đúng là V', 'Số đơn hàng: @N\n@REST', ('Mã vận đơn đúng là @V', ), '11111', '@N'),
    ('R1 comment: hóa đơn mới là', 'Số đơn hàng: @N\n@REST', ('Hóa đơn mới là @V', ), '11111', '@N'),
    ('R1 comment: lỗi đơn là: text', 'Số đơn hàng: @N\n@REST', ('Lỗi ở đơn là: không xuất được', ), '11111', '@N'),
    ('R2 bold đúng', 'Số đơn hàng: @N\n@REST', ('*Mã đơn đúng:* @X', ), '01111', ''),
    ('R2 Mã đơn phải xuất HĐ line', 'Số đơn hàng: @N\nĐơn hàng này phải xuất hóa đơn, mã GD @V\n@REST', (), '11111', '@N'),
    ('R2 Em xin lỗi, nhầm. Số đơn hàng: X (N sai)', 'Số đơn hàng: @N\n@REST', ('Em xin lỗi nhầm. Số đơn hàng: @X', ), '01111', ''),
    ('R2 confirm via comment label', 'Mã đơn: @N\n@REST', ('Mã đơn hàng phải là @N', ), '11111', '@N'),
    ('R2 tracking after paren order', 'Số đơn hàng: @N (Mã vận đơn: @V)\n@REST', (), '11111', '@N'),
    ('R2 Mã đơn: N / SĐT', 'Mã đơn: @N / SĐT 0909123456\n@REST', (), '11111', '@N'),
    ('R2 Mã đơn - N - trạng thái', 'Mã đơn - @N - đã giao\n@REST', (), '11111', '@N'),
    ("R2 2 orders two lines 'Mã đơn' x2", 'Mã đơn: @N\nMã đơn: @X\n@REST', (), '01111', ''),
    ('R2 Số đơn: N, Số đơn: X same line', 'Số đơn: @N, số đơn: @X\n@REST', (), '01111', ''),
    ('R2 Số đơn hàng: N Mã KH 0123456789012345678901 (21 digits id)', 'Số đơn hàng: @N Mã khách: 0123456789012345678901\n@REST', (), '11111', '@N'),
    ("R2 Số đơn hàng: N, CMND 20 digits after 'khách'", 'Số đơn hàng: @N, tài khoản ngân hàng: 12345678901234567890\n@REST', (), '11111', '@N'),
    ('R2 Số SO: N, Mã SO giao hàng V', 'Số SO: @N\nMã SO giao hàng: @V\n@REST', (), '11111', '@N'),
)


def _cases(table):
    return [pytest.param(*row, id=row[0].replace("\n", "\\n")) for row in table]


def _pins(name, text, comments, bits, code, *_):
    return _t(text), [_t(c) for c in comments], bits, _t(code)


# ------------------------------------------------------------------ one source: the guard, its table, its consumers
def _w1_wf():
    return next(w for w in json.loads(pack.W1.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_01")


def _w2_wfs():
    return (next(w for w in json.loads(pack.W2.read_text("utf-8"))["workflows"] if w["id"] == pack.WF),
            json.loads(FRAGMENT.read_text("utf-8"))["workflow"])


def test_guard_copies_are_equal():
    g1, g2 = steps("W1")["s03g_order_guard"], steps("W2")["s03g_order_guard"]
    assert g1["params"] == g2["params"]
    row2 = deepcopy(g2["inputs"]["rows"][0])
    assert g1["inputs"]["rows"][0] == json.loads(json.dumps(row2).replace("s00l_line_values", "s03l_line_values"))
    assert g1["depends_on"] == ["s03l_line_values"] and g2["depends_on"] == ["s00l_line_values"]
    assert g1["skill_ref"] == g2["skill_ref"] == {"skill_id": "column_derive", "version": "1.0.1"}
    finished, fragment = _w2_wfs()           # the fragment and the finished pack carry the same SR-23.3
    assert finished["definition"]["steps"] == fragment["definition"]["steps"] and finished["version"] == fragment["version"]
    assert "ams_line_evidence" in json.loads(FRAGMENT.read_text("utf-8"))["external_tables"]


def test_line_step_order_code_has_a_single_consumer_the_guard():
    for wf, line, guard in ((_w1_wf(), "s03l_line_values", "s03g_order_guard"),
                            (_w2_wfs()[0], "s00l_line_values", "s00g_order_guard")):
        text = json.dumps(wf["definition"], ensure_ascii=False)
        assert re.findall(rf"{line}\.rows_derived\.0\.order_code\b", text) == [f"{line}.rows_derived.0.order_code"], wf["id"]
        by_id = {s["id"]: s for s in wf["definition"]["steps"]}
        assert by_id[guard]["inputs"]["rows"][0]["order_code_in"] == f"${{{line}.rows_derived.0.order_code}}"
        gate = "s03r_required" if guard.startswith("s03") else "s00r_required"
        assert by_id[gate]["inputs"]["rows"][0]["provided"]["order_code"] == f"${{{guard}.rows_derived.0.order_code?}}"
        assert guard in by_id[gate]["depends_on"]
        assert text.count(f"{guard}.rows_derived") == 1          # nothing else reads the guard: one `provided`


def test_evidence_table_is_w1_owned_and_every_row_is_clean():
    w1 = json.loads(pack.W1.read_text("utf-8"))
    table = next(t for t in w1["tables"] if t["name"] == "ams_line_evidence")
    assert table["version"] == "1.0.0" and w1["pack_version"] == "0.1.0"
    assert [c["name"] for c in table["columns"]] == ["use_case", "field", "role", "pattern", "note"]
    assert "ams_line_evidence" not in {t["name"] for t in json.loads(pack.W2.read_text("utf-8"))["tables"]}
    rows = table["rows"]
    assert tuple(r["role"] for r in rows) == ROW_ROLES                    # the names of the mutants below follow this order
    for row in rows:
        assert (row["use_case"], row["field"]) == ("SR-23.3", "order_code")
        assert row["role"] in {"deny", "also"} and row["note"].strip()
        assert len(row["pattern"]) <= 200, row["note"]
        rx = re.compile(row["pattern"])
        assert rx.groups == 1 and rx.groupindex == {"line_value": 1}, row["note"]   # `regex_extract(m, pattern, 1)`
    primary = next(r for r in pack._table("ams_required_fields")["rows"] if r["use_case"] == "SR-23.3" and r["field"] == "order_code")
    assert "tier" not in primary or not primary["tier"]


def test_a_use_case_without_evidence_passes_the_line_value_through():
    g = steps("W1")["s03g_order_guard"]
    row = dict(use_case="SR-23.1", line_text="so don hang: 1", line_rules=[], line_matches=[], order_code_in="1", evidence=evidence_rows())
    assert base._derive(g, [row])[0]["order_code"] == "1"
    mutant = with_guard_exprs("W1", order_code="(col['cands'][0] if len(col['cands']) == 1 else '')")
    assert base._derive(mutant, [row])[0]["order_code"] == ""                                # red when the pass-through goes


# ------------------------------------------------------------------ the sentences the issue named
@pytest.mark.parametrize(("name", "text", "comments", "bits", "code", "rows"), _cases(FIXED))
def test_fixed_sentence_gets_the_result_all_three_places_agree_on(name, text, comments, bits, code, rows):
    text, comments, bits, code = _pins(name, text, comments, bits, code)
    for stage in ("W1", "W2"):
        assert verdict(flow(text, comments, stage=stage)) == (bits, code), (name, stage)


@pytest.mark.parametrize(("name", "text", "comments", "bits", "code"), _cases(HELD))
def test_regression_set_keeps_its_result_at_gate_w1_values_and_w2_facts(name, text, comments, bits, code):
    text, comments, bits, code = _pins(name, text, comments, bits, code)
    got = verdict(flow(text, comments))
    assert got == (bits, code), name
    assert verdict(flow(text, comments, evidence=[])) == got, name        # the same as with no evidence rows: nothing moved


def test_a_denied_number_also_given_by_the_positive_label_stays_a_question():
    # «Không phải là số đơn: N» + «Số đơn hàng: N» contradicts itself: letting the positive label win would run it silently
    both = f"Không phải là số đơn: {N}\nSố đơn hàng: {N}\n{REST}"
    assert verdict(flow(both)) == ("01111", "")


# ------------------------------------------------------------------ red when reverted: one mutant per row / term
def _vectors(row=None):
    return [_pins(*c[:5]) + (c[5],) for c in FIXED if row is None or row in c[5]]


@pytest.mark.parametrize("row", ROW_NAMES)
def test_removing_a_row_turns_its_vectors_red(row):
    vectors = _vectors(row)
    assert vectors, row
    ev = evidence_rows()
    mutant = [r for i, r in enumerate(ev) if ROW_NAMES[i] != row]
    for text, comments, bits, code, _ in vectors:
        assert verdict(flow(text, comments, evidence=mutant)) != (bits, code), (row, text)


OPEN_ENDED_DENY_QUAL = (r"\b(?:ma|so) so (?!(?:don|dung|moi|cua|a)\b)[a-z]+(?: [a-z]+){0,3}(?:[ \t\u00a0:*#|=–—-]|\{color(?::[#\w]+)?\})+"
                        r"(?P<line_value>[0-9]{20,25})(?![\w-])")


def test_a_denial_that_names_any_qualifier_would_block_order_kind_labels():
    # the qualifier must name ANOTHER kind of code; «đặt hàng / mua hàng» are order words and stay positive
    ev = evidence_rows()
    i = ROW_NAMES.index("deny-qual")
    mutant = [dict(r, pattern=OPEN_ENDED_DENY_QUAL) if j == i else r for j, r in enumerate(ev)]
    kept = [c for c in HELD if c[0].startswith("Q ")]
    assert len(kept) == 3
    for name, text, comments, bits, code, *_ in kept:
        assert verdict(flow(_t(text), [], evidence=mutant)) != (bits, _t(code)), name


def test_a_text_over_the_line_bound_asks_with_and_without_evidence_so_the_two_bounds_cannot_drift():
    bound = re.compile(r"len\(col\['line_text'\]\) <= (\d+)")
    for stage in ("W1", "W2"):
        st = steps(stage)
        ours = {bound.search(d["expr"]).group(1) for d in st["s03g_order_guard"]["params"]["derivations"] if d["as"] == "hits"}
        theirs = {bound.search(d["expr"]).group(1) for d in st["s03l_line_values"]["params"]["derivations"] if d["as"] == "line_matches"}
        assert ours == theirs == {"10000"}, stage
        for first in (f"Số đơn hàng: {N}", f"Số đơn hàng: {N}, {X}", f"Không phải số đơn: {N}"):
            text = first + "\n" + "x " * 5200 + REST
            assert len(text) > 10000
            for ev in (None, []):
                assert verdict(flow(text, stage=stage, evidence=ev)) == ("00000", ""), (stage, first)


@pytest.mark.parametrize(("term", "rows", "exprs"), [
    ("denied is not subtracted", ("deny-neg", "deny-qual"), dict(base="col['prim']")),
    ("alts never become candidates", ("also-chain", "also-cue", "also-clause", "also-other"), dict(cands="col['base']")),
    ("the first candidate wins", ("also-chain", "also-cue", "also-clause", "also-other"),
     dict(order_code="col['order_code_in'] if not col['ev'] else (col['cands'][0] if col['cands'] else '')")),
])
def test_removing_a_guard_term_turns_its_vectors_red(term, rows, exprs):
    guard = with_guard_exprs("W1", **exprs)
    vectors = [v for r in rows for v in _vectors(r)]
    assert vectors
    for text, comments, bits, code, _ in vectors:
        assert verdict(flow(text, comments, guard=guard)) != (bits, code), (term, text)


def test_a_number_the_ticket_denies_is_not_an_alternative_either():
    text = f"Số đơn hàng: {N}, {X}\nKhông phải là số đơn: {X}\n{REST}"          # N is the order, X is explicitly not
    assert verdict(flow(text)) == ("11111", N)
    mutant = with_guard_exprs("W1", cands="sorted(set(col['base'] + col['alts'])) if col['base'] else []")
    assert verdict(flow(text, guard=mutant)) != ("11111", N)                   # red when `alts - denied` becomes `alts`


def test_reading_the_line_step_instead_of_the_guard_turns_every_fixed_vector_red():
    ref = "${s03l_line_values.rows_derived.0.order_code?}"
    for text, comments, bits, code, _ in _vectors():
        assert verdict(flow(text, comments, provided_ref=ref)) != (bits, code), text


UNANCHORED_CUE = (r"don(?: hang)?(?: (?:dung|phai|moi|chinh xac|thuc te)(?: la)?| la)[^0-9a-z]{1,8}"
                  r"(?P<line_value>[0-9]{20,25})(?![\w-])")


def test_the_unanchored_correction_cue_would_block_the_vectors_that_must_keep_running():
    ev = evidence_rows()
    i = ROW_NAMES.index("also-cue")
    mutant = [dict(r, pattern=UNANCHORED_CUE) if j == i else r for j, r in enumerate(ev)]
    kept = [c for c in HELD if c[0].startswith("D M1 ")]
    assert len(kept) == 7
    for name, text, comments, bits, code, *_ in kept:                # «vận đơn / hóa đơn / thu đơn là X» are not the order
        assert verdict(flow(_t(text), [_t(x) for x in comments], evidence=mutant)) != (bits, _t(code)), name


# ------------------------------------------------------------------ the new scanner rows, replayed through the SR-23.3 workflow itself
def test_every_new_scanner_row_gives_the_w2_facts_the_same_order_and_asks_before_any_read():
    scanner = pack._cases(pack.GOLDEN.with_name("wf_ams_w1_01.jsonl"))
    rows = {k: v for k, v in scanner.items() if k.startswith("sr233_2556_")}
    assert len(rows) == len(FIXED)
    definitions = pack.compile_workflows(pack._load(pack.W2), pack.TENANT)
    for name, case in rows.items():
        jira = case["mock"]["records"]["jira"][0]["outputs"]["jira_get_issue"]
        want = case["expect"]["decisions"]["outputs.s03r_required_values.rows_derived.0.values.order_code"]
        engine, run = pack._run_case("a_missing_info", definitions, edit_issue=lambda issue, jira=jira: issue.update(
            description=jira["description"], reporter=jira["reporter"], comments=jira["comments"]))
        facts = pack._records(run, "s00b_ticket_facts")[0]
        assert facts["code"] == want, name
        if not want:
            assert (facts["present"], facts["pre_stop"]) == ([0, 1, 1, 1, 1], "missing_info"), name
            assert run["outputs"][pack.READ]["count"] == 0, name
            for server in ("ict-order-read", "ict-einvoice-read"):
                assert not engine.mocks.state(server).stats()["calls"], (name, server)


# ------------------------------------------------------------------ I-4: the invoice number / date regex
INVOICE_VECTORS = (  # (invoice text after the header, numbers, dates)
    ("Số HĐ: 201, ký hiệu 1C26TYY", ["201"], []), ("Số HĐ: 123, ký hiệu 1C26TYY", ["123"], []),
    ("Số: 201", ["201"], []), ("Số: 0000123", ["0000123"], []), ("Số: 0000201", ["0000201"], []),
    ("Số 201 - Ký hiệu: C26TYY - Ngày: 04/11/2026", ["201"], ["04/11/2026"]),
    ("Số 201 - Ký hiệu: C26TYY - Ngày: 05/11/2026", ["201"], ["05/11/2026"]),
    ("Số 0000123 - Ký hiệu: C26TYY - Ngày: 04/11/2026", ["0000123"], ["04/11/2026"]),
    ("số 201, mẫu số 1/001", ["201"], []), ("số 0000123, mẫu số 1/001", ["0000123"], []),
    ("Số 201, mẫu số: 1", ["201"], []), ("Số 201 ngày 03/11/2026", ["201"], ["03/11/2026"]),
    ("Số 201, ngày 31/02/2026", ["201"], ["31/02/2026"]),   # not a date: the comparison ignores it
    ("Số 201, ngày đặt hàng 04/11/2026", [], []), ("Số 3 hóa đơn", [], []), ("Số 201/C26TYY", [], []),
    ("Số 201-C26TYY", [], []), ("Số 201 ngày 04/11", [], []), ("Ngày: 04/11/2026", [], []),
)


def _invoice_facts(number_date, content):
    step = pack._steps()["s00b_ticket_facts"]
    patterns = {"number_date": number_date, "date_label": step["inputs"]["rows"][0]["date_label"]}
    row = base._order_rule_rows()[0] | {"description": base.WHOLE.replace(base._I, f"Thông tin hóa đơn điện tử: {content}")}
    (g,) = base.ticket_required_check([row])
    (facts,) = base._derive(step, [dict(rules=g["rules"], initial_present=g["present"], provided=g["provided"], key=g["key"],
                                        text=g["text"], ticket_raw=g["ticket_raw"], incoming_so="",
                                        monitor_email_raw="monitor@mock.example", ticket_error="", **patterns)])
    return facts["invoice_numbers"], facts["invoice_dates"]


@pytest.mark.parametrize(("content", "numbers", "dates"), [pytest.param(*v, id=v[0]) for v in INVOICE_VECTORS])
def test_invoice_number_and_date_forms_the_old_regex_dropped(content, numbers, dates):
    step = pack._steps()["s00b_ticket_facts"]
    assert _invoice_facts(step["inputs"]["rows"][0]["number_date"], content) == (numbers, dates)


def test_the_old_invoice_regex_turns_the_new_forms_red():
    old = [v for v in INVOICE_VECTORS if _invoice_facts(OLD_NUMBER_DATE, v[0]) != (v[1], v[2])]
    assert {v[0] for v in old} >= {"Số HĐ: 201, ký hiệu 1C26TYY", "Số: 201", "Số 201 - Ký hiệu: C26TYY - Ngày: 04/11/2026",
                                   "số 201, mẫu số 1/001"}
    assert len(old) >= 10
