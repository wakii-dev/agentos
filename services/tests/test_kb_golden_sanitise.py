"""kb-v2-port T-10 / R-30 — the KB golden sanitiser.

All values below are synthetic (invented names, sample numbers); no golden text is
read here. Each test pins one rule so reverting that rule turns exactly it red.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai.eval import kb_golden_sanitise as S

NAME = "Nguyễn Văn Thử"  # invented
PHONE = "0912345678"  # sample shape
EMAIL = "thu.nguyen@example-corp.vn"
CARD = "4111 1111 1111 1111"  # published test card (Luhn-valid)


def _conv(question: str, answer: str = "", key_facts=None, **extra) -> dict:
    return {
        "id": "g_direct_000001", "kind": "direct", "tenant": "fptshop",
        "user": "finance.lead", "category": "Nghỉ phép",
        "turns": [{"user": question, "expect": {
            "verdict": "answered", "reference_answer": answer,
            "key_facts": list(key_facts or []), "must_not": [], "accept": [],
        }}],
        "source": {"sheet": "Sheet1", "row": 7},
        **extra,
    }


def _dump(conv: dict) -> str:
    return json.dumps(conv, ensure_ascii=False)


def test_one_token_map_per_conversation_keeps_expectation_consistent():
    other = "Trần Thị Mẫu"  # invented; a third person after NAME in the answer means a
    third = "Lê Văn Phụ"  # per-field map would number NAME differently there
    conv = _conv(f"Chị {other} và anh {NAME} hỏi về phép năm?",
                 f"Chị nhắn {NAME} hoặc anh {third} theo số {PHONE}.")
    res = S.sanitise_conversation(conv)
    turn = res.conversation["turns"][0]
    q_tokens = S.TOKEN_RE.findall(turn["user"])
    assert [c for c, _ in q_tokens] == ["NAME", "NAME"]
    assert turn["user"].startswith("Chị «NAME_")  # lead-in honorific kept, only the name masked
    a_tokens = S.TOKEN_RE.findall(turn["expect"]["reference_answer"])
    assert a_tokens[0] == q_tokens[1]  # NAME in the answer is the same token as in the question
    assert a_tokens[1] not in q_tokens  # the third person gets a fresh token
    dumped = _dump(res.conversation)
    assert not any(v in dumped for v in (NAME, other, third, PHONE))


def test_places_and_brand_phrases_are_not_masked_as_people():
    text = "Nhân viên làm việc tại Hà Nội và Hồ Chí Minh của Long Châu, Khối Alpha."
    out = S.sanitise_conversation(_conv(text)).conversation["turns"][0]["user"]
    assert out == text


def test_hdld_is_not_mangled_by_the_invoice_recogniser():
    text = "Thời hạn HĐLĐ xác định thời hạn là bao lâu?"
    assert S.sanitise_conversation(_conv(text)).conversation["turns"][0]["user"] == text


@pytest.mark.parametrize(("value", "category"), [
    (PHONE, "PHONE"), ("+84 912 345 678", "PHONE"), (EMAIL, "EMAIL"), (CARD, "CARD"),
    ("123456789", "GOVID"), ("079123456789", "CCCD"), ("1234567890123456", "LONGID"),
])
def test_identifier_rules_mask(value: str, category: str):
    out = S.sanitise_conversation(_conv(f"Thông tin: {value} nhé")).conversation
    text = out["turns"][0]["user"]
    assert value not in text
    assert f"«{category}_1»" in text


def test_employee_code_and_street_address_are_masked():
    text = "Mã nhân viên: FS12345, nhà ở số 12 đường Lê Văn Sỹ quận 3."
    out = S.sanitise_conversation(_conv(text)).conversation["turns"][0]["user"]
    assert "FS12345" not in out and "«EMPID_1»" in out
    assert "Lê Văn Sỹ" not in out and "«ADDR_1»" in out


def test_role_mailbox_and_amounts_are_kept():
    text = "Gửi hồ sơ về hr@fpt.example, mức hỗ trợ 450.000 đồng/ngày, hotline 1800 6601."
    assert S.sanitise_conversation(_conv(text)).conversation["turns"][0]["user"] == text


def test_structural_fields_are_untouched():
    conv = _conv(f"{NAME} hỏi?")
    out = S.sanitise_conversation(conv).conversation
    for key in ("id", "kind", "tenant", "user", "category", "source"):
        assert out[key] == conv[key]
    assert out["turns"][0]["expect"]["verdict"] == "answered"


def test_turn_whose_key_fact_is_pii_drops_the_conversation_and_is_counted():
    keep = _conv("Phép năm bao nhiêu ngày?", "12 ngày", ["12 ngày"])
    pii = _conv("Số hotline trưởng phòng?", f"Gọi {PHONE}", [PHONE])
    kept, report = S.sanitise_rows([keep, pii])
    assert len(kept) == 1 and kept[0]["turns"][0]["expect"]["key_facts"] == ["12 ngày"]
    assert report["dropped_conversations"] == 1
    assert report["dropped_pii_key_fact_turns"] == 1
    assert report["dropped_by_kind"] == {"direct": 1}


def test_residual_identifier_fails_closed(monkeypatch):
    monkeypatch.setattr(S, "_apply_extra", lambda text, _map: text)  # extra rules off
    # The redactor's own phone rule (kb-learning-loop R-9b) would mask the number first,
    # leaving nothing residual; switch it off so the residual scan is what must catch it.
    monkeypatch.setattr("services.runtime.ai.redactor.find_pattern_identities",
                        lambda *a, **k: [])
    with pytest.raises(S.SanitiseError):
        S.sanitise_rows([_conv("Gọi +84 912 345 678")])


def test_output_is_deterministic():
    rows = [_conv(f"{NAME} gọi {PHONE}", f"{NAME} ở {EMAIL}")]
    assert S.sanitise_rows(rows)[0] == S.sanitise_rows(rows)[0]


def test_review_sample_is_stratified_and_deterministic():
    rows = [dict(_conv("q"), id=f"c{i}", kind=k, tenant=t)
            for i, (k, t) in enumerate(
                [(k, t) for k in ("direct", "paraphrase", "tone") for t in ("fptshop", "long_chau")]
                * 5)]
    a = S.review_sample(rows, 6, seed=1)
    assert {(r["kind"], r["tenant"]) for r in a} == {(r["kind"], r["tenant"]) for r in rows}
    assert [r["id"] for r in a] == [r["id"] for r in S.review_sample(rows, 6, seed=1)]


def test_cli_writes_manifest_and_prints_counts_only(tmp_path, capsys):
    src = tmp_path / "in.jsonl"
    src.write_text(_dump(_conv(f"{NAME} gọi {PHONE}")) + "\n", encoding="utf-8")
    out = tmp_path / "out.jsonl"
    sample = tmp_path / "sample.jsonl"
    assert S.main(["--in", str(src), "--out", str(out), "--sample", "1",
                   "--sample-out", str(sample)]) == 0
    printed = capsys.readouterr().out
    assert PHONE not in printed and NAME not in printed
    manifest = json.loads((tmp_path / "out.manifest.json").read_text(encoding="utf-8"))
    assert manifest["conversations_out"] == 1 and len(manifest["source_sha256"]) == 64
    assert manifest["review_sample"]["size"] == 1
    assert PHONE not in out.read_text(encoding="utf-8")
