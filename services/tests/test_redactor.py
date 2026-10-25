"""Tests for D0.2 — Redactor + per-domain×per-feature RedactionPolicy registry."""

import pytest

from services.runtime.ai.redactor import (
    PolicyRegistry,
    RedactionPolicy,
    Redactor,
    TokenMap,
    TokenMapStore,
    UnknownPolicyError,
    register_finance_policies,
    register_hr_policies,
)


@pytest.fixture(autouse=True)
def _reset_registry():
    """Reset singleton between tests."""
    PolicyRegistry.reset()
    register_finance_policies()
    register_hr_policies()
    yield
    PolicyRegistry.reset()
    register_finance_policies()
    register_hr_policies()


@pytest.fixture
def redactor():
    return Redactor()


@pytest.fixture
def registry():
    return PolicyRegistry.get_instance()


# ---------------------------------------------------------------------------
# 1. Finance identity fixture — R5 summary (preserve amounts)
# ---------------------------------------------------------------------------
class TestFinanceIdentityR5:
    def test_masks_name_mst_invoice(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        # SYNTHETIC TEST DATA — verifies redactor masks identity-shaped values.
        # Values are obviously fake (Mẫu = "Sample", repeating digits) to avoid
        # any resemblance to real customer data.
        payload = {
            "customer": "Khách Hàng Mẫu Alpha",
            "tax_id": "MST: 9999900001",
            "invoice": "HĐ: MAU/2024A001",
            "amount": 150_000_000,
            "summary": "Công Ty Mẫu Beta có MST 9999900001 nợ 150000000 VND theo HĐ: MAU/2024A001",
        }
        result, token_map = redactor.redact(payload, policy)

        # Identity must NOT appear
        assert "Khách Hàng Mẫu Alpha" not in str(result)
        assert "9999900001" not in str(result)
        assert "MAU/2024A001" not in str(result)
        assert "Công Ty Mẫu Beta" not in str(result)

        # Amounts MUST be preserved (preserve_deidentified_amounts=True)
        assert result["amount"] == 150_000_000

    def test_amounts_preserved_in_narrative(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        # SYNTHETIC TEST DATA — see note above.
        text = "Khách Hàng Mẫu Gamma nợ 500000000 VND"
        result, _ = redactor.redact(text, policy)
        assert "Khách Hàng Mẫu Gamma" not in result
        assert "500000000" in result


# ---------------------------------------------------------------------------
# 2. R2 sample — mask sample values
# ---------------------------------------------------------------------------
class TestR2SampleMasking:
    def test_masks_values_keeps_keys(self, redactor, registry):
        policy = registry.get("finance", "r2_sample")
        payload = {
            "header": "Báo cáo tháng 5",
            "rows": [
                # SYNTHETIC — Test User Delta is obviously not a real name
                {"account": "Người Dùng Mẫu Delta", "debit": 1000000, "credit": 500000}
            ],
        }
        result, token_map = redactor.redact(payload, policy)

        # Keys preserved
        assert "header" in result
        assert "rows" in result
        assert "account" in result["rows"][0]
        assert "debit" in result["rows"][0]

        # Identity masked
        assert "Người Dùng Mẫu Delta" not in str(result)

        # Values masked (mask_sample_values=True)
        assert result["rows"][0]["debit"] != 1000000
        assert "«VAL_" in str(result["rows"][0]["debit"])


# ---------------------------------------------------------------------------
# 3. R4/R5/R6 — numeric amounts preserved
# ---------------------------------------------------------------------------
class TestAmountsPreserved:
    @pytest.mark.parametrize("feature", ["r4_anomaly", "r5_summary", "r6_approval"])
    def test_amounts_in_fact_pack(self, redactor, registry, feature):
        policy = registry.get("finance", feature)
        payload = {
            # SYNTHETIC — Mẫu = "Sample"
            "entity": "Công Ty Mẫu Epsilon",
            "total_debit": 999_888_777,
            "items": [{"desc": "Thanh toán HĐ: XY/2024Z1", "amount": 123456}],
        }
        result, _ = redactor.redact(payload, policy)

        # Amounts preserved
        assert result["total_debit"] == 999_888_777
        assert result["items"][0]["amount"] == 123456

        # Identity masked
        assert "Mẫu Epsilon" not in str(result)


# ---------------------------------------------------------------------------
# 4. Round-trip test
# ---------------------------------------------------------------------------
class TestRoundTrip:
    def test_redact_then_unredact(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        # SYNTHETIC — fake name + repeating-digit MST
        original = "Khách hàng Người Dùng Mẫu Zeta (MST 9999988888) nợ 100000000 VND"
        redacted, token_map = redactor.redact(original, policy)

        # Simulate LLM response with tokens
        assert "Người Dùng Mẫu Zeta" not in redacted
        assert "9999988888" not in redacted

        # Unredact
        restored = redactor.unredact(redacted, token_map)
        assert "Người Dùng Mẫu Zeta" in restored
        assert "9999988888" in restored


# ---------------------------------------------------------------------------
# 5. Leftover token validation
# ---------------------------------------------------------------------------
class TestLeftoverTokens:
    def test_detects_unknown_tokens(self, redactor):
        text = "Result: «NAME_99» owes «TAXID_42» money"
        leftovers = redactor.validate_no_leftover_tokens(text)
        assert "«NAME_99»" in leftovers
        assert "«TAXID_42»" in leftovers

    def test_no_leftovers_in_clean_text(self, redactor):
        text = "This is clean text with no tokens"
        assert redactor.validate_no_leftover_tokens(text) == []


# ---------------------------------------------------------------------------
# 6. Unknown domain — fail closed
# ---------------------------------------------------------------------------
class TestFailClosed:
    def test_unknown_policy_raises(self, registry):
        with pytest.raises(UnknownPolicyError, match="plumbing"):
            registry.get("plumbing", "unknown")


# ---------------------------------------------------------------------------
# 7. Stable token mapping
# ---------------------------------------------------------------------------
class TestStableTokens:
    def test_same_identity_same_token(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        # SYNTHETIC — same fake name twice, verify stable mapping
        text = "Khách Hàng Mẫu Alpha gửi cho Khách Hàng Mẫu Alpha"
        result, token_map = redactor.redact(text, policy)

        # Same name → same token (appears twice)
        tokens = [t for t, _ in token_map.items() if "Khách Hàng Mẫu Alpha" == _]
        # Should only have 1 unique token for this name
        assert len(tokens) == 1
        # Token appears twice in result
        assert result.count(tokens[0]) == 2


# ---------------------------------------------------------------------------
# 8. Presidio test (skip if not installed)
# ---------------------------------------------------------------------------
def _presidio_available() -> bool:
    try:
        import presidio_analyzer  # noqa: F401
        return True
    except ImportError:
        return False


class TestPresidio:
    def test_presidio_skips_gracefully(self, redactor, registry):
        """If presidio not installed, redaction still works (rule-based only)."""
        policy = registry.get("finance", "r5_summary")
        # SYNTHETIC — fake name + repeating-digit MST
        text = "Khách Hàng Mẫu Beta có MST 9999900001"
        result, _ = redactor.redact(text, policy)
        # Rule-based still catches these
        assert "Khách Hàng Mẫu Beta" not in result
        assert "9999900001" not in result

    @pytest.mark.skipif(
        not _presidio_available(),
        reason="presidio-analyzer not installed",
    )
    def test_presidio_catches_names(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        # Name that might not match Vietnamese regex but Presidio NER catches
        text = "Contact John Smith for details"
        result, _ = redactor.redact(text, policy)
        assert "John Smith" not in result


# ---------------------------------------------------------------------------
# 9. HR Policies r7-r12
# ---------------------------------------------------------------------------
class TestHRPolicies:
    """test_hr_policies — HR redaction policies r7-r12."""

    @pytest.fixture
    def hr_redactor(self):
        from services.runtime.ai.redactor import HRRedactor
        return HRRedactor()

    def test_r7_salary_numeric(self, hr_redactor, registry):
        """r7: Mask salary/compensation numeric values."""
        policy = registry.get("hr", "r7_salary_numeric")
        text = "Lương gross tháng 5: 35,000,000 VND, phụ cấp 5 triệu"
        result, token_map = hr_redactor.redact(text, policy)
        assert "35,000,000 VND" not in result
        assert "5 triệu" not in result
        assert "«SALARY_" in result

    def test_r8_health_medical(self, hr_redactor, registry):
        """r8: Mask health/medical information."""
        policy = registry.get("hr", "r8_health_medical")
        text = "Nhân viên được chẩn đoán bệnh tiểu đường type 2. Cần nghỉ phép."
        result, token_map = hr_redactor.redact(text, policy)
        assert "tiểu đường" not in result
        assert "«HEALTH_" in result

    def test_r9_contract_clauses(self, hr_redactor, registry):
        """r9: Mask specific contract clause content."""
        policy = registry.get("hr", "r9_contract_clauses")
        text = "Theo điều 5 hợp đồng lao động, thời gian thử việc là 60 ngày."
        result, token_map = hr_redactor.redact(text, policy)
        assert "điều 5" not in result
        assert "«CONTRACT_" in result

    def test_r10_national_id(self, hr_redactor, registry):
        """r10: Mask SSN/national ID (CCCD 12 digits)."""
        policy = registry.get("hr", "r10_national_id")
        text = "CCCD: 079099001234, cấp ngày 01/01/2020"
        result, token_map = hr_redactor.redact(text, policy)
        assert "079099001234" not in result
        # Base redactor catches 12-digit as CCCD; HR r10 catches 9-digit as NATID
        assert "«CCCD_" in result or "«NATID_" in result

    def test_r11_home_address(self, hr_redactor, registry):
        """r11: Mask home address information."""
        policy = registry.get("hr", "r11_home_address")
        text = "Địa chỉ: số 123 đường Nguyễn Huệ, phường Bến Nghé, quận 1"
        result, token_map = hr_redactor.redact(text, policy)
        assert "số 123 đường" not in result or "phường Bến" not in result
        assert "«ADDR_" in result

    def test_r12_family_info(self, hr_redactor, registry):
        """r12: Mask family/dependent information."""
        policy = registry.get("hr", "r12_family_info")
        text = "Nhân viên có 2 con nhỏ dưới 18 tuổi là người phụ thuộc."
        result, token_map = hr_redactor.redact(text, policy)
        assert "con nhỏ" not in result or "người phụ thuộc" not in result
        assert "«FAMILY_" in result

    def test_hr_full_applies_all(self, hr_redactor, registry):
        """hr_full: All HR policies applied together."""
        policy = registry.get("hr", "hr_full")
        text = (
            "NV có CCCD 079099005678, lương 40,000,000 VND, "
            "địa chỉ số 45 đường Lê Lợi, có vợ và 1 con."
        )
        result, token_map = hr_redactor.redact(text, policy)
        assert "079099005678" not in result
        assert "40,000,000 VND" not in result


# ---------------------------------------------------------------------------
# 10. G6 — tenant-scoped token maps (cross-tenant restore must NOT mix)
# ---------------------------------------------------------------------------
class TestTenantScopedTokenMap:
    def test_token_map_carries_tenant_id(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        _, token_map = redactor.redact("Khách Hàng Mẫu Alpha", policy, tenant_id="tenantA")
        assert token_map.tenant_id == "tenantA"

    def test_default_tenant_is_empty(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        _, token_map = redactor.redact("Khách Hàng Mẫu Alpha", policy)
        assert token_map.tenant_id == ""

    def test_store_isolates_tenants(self, redactor, registry):
        """Tenant A cannot retrieve (→ cannot unredact) tenant B's map."""
        policy = registry.get("finance", "r5_summary")
        store = TokenMapStore()

        redacted_a, map_a = redactor.redact(
            "Khách Hàng Mẫu Alpha (MST 9999900001)", policy, tenant_id="tenantA"
        )
        redacted_b, map_b = redactor.redact(
            "Công Ty Mẫu Beta (MST 9999911111)", policy, tenant_id="tenantB"
        )
        store.put(map_a)
        store.put(map_b)

        # Tenant A looking up tenant B's map id → nothing (isolation).
        assert store.get("tenantA", map_b.id) is None
        # Tenant B looking up tenant A's map id → nothing.
        assert store.get("tenantB", map_a.id) is None
        # Each tenant retrieves its own map.
        assert store.get("tenantA", map_a.id) is map_a
        assert store.get("tenantB", map_b.id) is map_b

    def test_cross_tenant_unredact_via_store_cannot_restore(self, redactor, registry):
        """The supported multi-turn path is store-mediated by (tenant_id, map_id).

        Tenant A, given tenant B's map id, gets nothing back from the store, so
        it cannot obtain B's map and therefore cannot unredact B's text — even
        though both maps independently mint the same `«NAME_1»` sentinel.
        """
        policy = registry.get("finance", "r5_summary")
        store = TokenMapStore()
        redacted_a, map_a = redactor.redact(
            "Khách Hàng Mẫu Alpha", policy, tenant_id="tenantA"
        )
        redacted_b, map_b = redactor.redact(
            "Công Ty Mẫu Beta", policy, tenant_id="tenantB"
        )
        store.put(map_a)
        store.put(map_b)

        # Tenant A tries to resolve using tenant B's map id → store refuses.
        fetched = store.get("tenantA", map_b.id)
        assert fetched is None
        # With no map, A cannot restore B's redacted text at all.
        # (Falling back to A's own map would only restore A's own originals.)
        own = store.get("tenantA", map_a.id)
        wrong = redactor.unredact(redacted_b, own)
        assert "Công Ty Mẫu Beta" not in wrong

    def test_store_prunes_expired(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        store = TokenMapStore()
        # Build a map with an already-expired TTL.
        expired = TokenMap(ttl_seconds=-1.0, tenant_id="tenantA")
        expired.get_or_create("NAME", "Khách Hàng Mẫu Alpha")
        store.put(expired)
        assert store.get("tenantA", expired.id) is None

    def test_colliding_token_resolves_to_own_tenant_value_only(self, redactor, registry):
        """Both tenants mint «NAME_1»; each map resolves ONLY its own original.

        This is the core isolation invariant: a token minted under tenant A,
        resolved against tenant B's map, must NEVER return A's value. Because each
        TokenMap is tenant-private, B's «NAME_1» yields B's value, not A's.
        """
        policy = registry.get("finance", "r5_summary")
        _, map_a = redactor.redact("Khách Hàng Mẫu Alpha", policy, tenant_id="tenantA")
        _, map_b = redactor.redact("Công Ty Mẫu Beta", policy, tenant_id="tenantB")
        assert map_a.resolve("«NAME_1»") == "Khách Hàng Mẫu Alpha"
        assert map_b.resolve("«NAME_1»") == "Công Ty Mẫu Beta"
        # B's map never surfaces A's value for the colliding sentinel.
        assert map_b.resolve("«NAME_1»") != "Khách Hàng Mẫu Alpha"

    def test_store_get_empty_tenant_does_not_match_named_tenant(self, redactor, registry):
        """A map stored under tenant '' is not retrievable under a named tenant."""
        policy = registry.get("finance", "r5_summary")
        store = TokenMapStore()
        _, map_default = redactor.redact("Khách Hàng Mẫu Alpha", policy)  # tenant ""
        store.put(map_default)
        assert store.get("tenantA", map_default.id) is None
        assert store.get("", map_default.id) is map_default


# ---------------------------------------------------------------------------
# 11. assert_no_leak — catches a genuine partial-mask leak
# ---------------------------------------------------------------------------
class TestAssertNoLeak:
    def test_raises_when_identity_present(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        original = "Khách Hàng Mẫu Alpha (MST 9999900001)"
        # A "redacted" payload that still leaks the MST.
        leaky = "«NAME_1» (MST 9999900001)"
        with pytest.raises(AssertionError, match="leak"):
            redactor.assert_no_leak(leaky, original, policy)

    def test_passes_when_fully_masked(self, redactor, registry):
        policy = registry.get("finance", "r5_summary")
        original = "Khách Hàng Mẫu Alpha (MST 9999900001)"
        redacted, _ = redactor.redact(original, policy)
        # Properly redacted output passes (no raise).
        redactor.assert_no_leak(redacted, original, policy)


# ---------------------------------------------------------------------------
# 12. T-10 / R-13 — place & religion names are NOT masked as person names
# ---------------------------------------------------------------------------
class TestPlaceReligionAllowlist:
    @pytest.mark.parametrize("term", [
        "Hoàng Sa", "Trường Sa", "Biển Đông",
        "Đạo Phật", "Thiên Chúa", "Công Giáo", "Tin Lành", "Hồi Giáo",
    ])
    def test_place_or_religion_is_not_masked(self, redactor, registry, term):
        """These Title-Case multi-word terms look like VN names to the regex, but
        they are places/faiths — the allowlist keeps them in the clear."""
        policy = registry.get("finance", "r1_nl_to_dsl")
        text = f"Chính sách áp dụng cho khu vực {term} theo quy định hiện hành."
        result, _ = redactor.redact(text, policy)
        assert term in result            # not masked
        assert "«NAME_" not in result

    def test_real_name_next_to_an_allowlisted_place_still_masks(self, redactor, registry):
        """The exemption is for the WHOLE span: a genuine person name near a
        place is still redacted; the place is still preserved."""
        policy = registry.get("finance", "r1_nl_to_dsl")
        text = "Nguyễn Văn An công tác tại Hoàng Sa"
        result, _ = redactor.redact(text, policy)
        assert "Nguyễn Văn An" not in result   # real name masked
        assert "«NAME_" in result
        assert "Hoàng Sa" in result            # place preserved

    def test_name_containing_place_token_still_masks(self, redactor, registry):
        """A real full name that merely CONTAINS a place token is not allowlisted
        (match is on the full recognised span, folded)."""
        policy = registry.get("finance", "r1_nl_to_dsl")
        text = "Trần Hoàng Sa là nhân viên mới."
        result, _ = redactor.redact(text, policy)
        assert "Trần Hoàng Sa" not in result


# ---------------------------------------------------------------------------
# Unaccented Vietnamese follows the Vietnamese NER rule (intent golden 2026-10-20)
# ---------------------------------------------------------------------------
class _StubPersonAnalyzer:
    """English NER double: tags every lowercase word pair it is given as PERSON —
    what ``en_core_web_sm`` did to "xong chua" / "quy trinh" on the cluster."""

    def __init__(self, spans):
        self._spans = spans

    def analyze(self, *, text, language, entities):
        class _R:
            def __init__(self, start, end):
                self.start, self.end, self.entity_type = start, end, "PERSON"
        return [_R(text.index(s), text.index(s) + len(s)) for s in self._spans if s in text]


def test_unaccented_vietnamese_is_not_masked_by_the_english_ner(monkeypatch):
    """RED when ``_looks_vietnamese`` counts diacritics only: an unaccented turn then
    takes the English path and "xong chua" becomes «NAME_1», so the intent router
    sees "doi soat thue «NAME_1»" and runs the workflow instead of showing status."""
    from services.runtime.ai import redactor_ner as mod  # kb-v2-port T-11: NER split

    monkeypatch.setattr(mod, "_disabled", False)
    monkeypatch.setattr(mod, "_analyzer",
                        _StubPersonAnalyzer(["xong chua", "Nguyen Van An"]))
    out = mod.run_ner("doi soat thue xong chua", TokenMap())
    assert out == "doi soat thue xong chua"
    # A real (Title Case, Vietnamese surname) name is still masked.
    named = mod.run_ner("nho Nguyen Van An chay doi soat giup", TokenMap())
    assert "Nguyen Van An" not in named and "«NAME_" in named
    # English text keeps the English path.
    assert not mod._looks_vietnamese("please call the vendor tomorrow")


def test_short_vietnamese_greeting_is_not_masked_by_the_english_ner(monkeypatch):
    """TD-0439 — RED when the language gate is an absolute ``>= 2 Vietnamese-only
    diacritics``: "Xin chào" has one shared accent, took the English path and the NER
    masked "Xin" as «NAME_1». Real Vietnamese names are still masked."""
    from services.runtime.ai import redactor_ner as mod  # kb-v2-port T-11: NER split

    monkeypatch.setattr(mod, "_disabled", False)
    monkeypatch.setattr(mod, "_analyzer",
                        _StubPersonAnalyzer(["Xin", "Nguyen Van An"]))
    assert mod.run_ner("Xin chào", TokenMap()) == "Xin chào"
    assert mod.run_ner("Xin chào em", TokenMap()) == "Xin chào em"
    named = mod.run_ner("Xin chào, mình là Nguyen Van An", TokenMap())
    assert "Nguyen Van An" not in named and "«NAME_" in named
    # An English sentence with one accented loanword stays English.
    assert not mod._looks_vietnamese("Please book the café for the vendor meeting tomorrow")


def test_rare_vietnamese_surnames_keep_a_person_hit():
    """TD-0284 — the surname set was the 43 most common names, so a rare surname's
    PERSON hit on Vietnamese text was dropped as a policy term (name leaked)."""
    from services.runtime.ai.redactor import _starts_with_vn_surname

    for name in ("Phùng Văn Lộc", "Nghiêm Thị Hoa", "Khúc Thừa Dụ", "Thạch Minh Tuấn"):
        assert _starts_with_vn_surname(name), name
    # Policy phrases that fold onto a surname-like word stay excluded.
    for phrase in ("Bảo Hiểm", "Hóa Đơn", "Tổng Hợp", "Phí Dịch Vụ"):
        assert not _starts_with_vn_surname(phrase), phrase
    # A one-word span is never treated as a full name.
    assert not _starts_with_vn_surname("Phùng")


def test_a_name_never_swallows_the_next_lines_label():
    """E2E-4b (kind, HR-10): on a form the VN-name pattern crossed the paragraph break, so
    "Con Mẫu Một\\n\\nNgày sinh" became «NAME_1» sinh and the extracted name restored to
    "Con Mẫu Một\\n\\nNgày". The pattern applies per line: the name restores to exactly its
    line, and a lone capitalised word on the next line ("Ngày", a system name) stays."""
    from services.runtime.ai.redactor import TokenMap

    text = "Họ và tên người được khai sinh: Con Mẫu Một\n\nNgày sinh: 01/05/2020"
    tm = TokenMap()
    masked = Redactor()._mask_identities(text, tm)
    assert "Con Mẫu Một" not in masked and "\n\n" in masked
    tokens = {tok: original for tok, original in tm.items()}
    assert "Con Mẫu Một" in tokens.values()
    assert not any("\n" in original for original in tokens.values())
    assert Redactor().unredact(masked, tm) == text
    assert "Ngày sinh" in masked  # a lone capitalised word is not a name (E2E-4b W1-01)


def test_strict_leak_check_passes_when_a_lone_word_follows_a_name_on_the_next_line():
    """E2E-4b (kind, W1-01): with the first per-line split a lone next-line word ("Bravo",
    a system name) became its own NAME, and the strict leak check then found the same word
    elsewhere in the ticket ⇒ every W1-01 run refused. Per line, the name pattern decides."""
    policy = RedactionPolicy(domain="platform", feature="t", mask_identity=True,
                             use_presidio_ner=False)
    text = "Người báo: Trần Thị Mai\nBravo không đồng bộ đơn, lỗi trên màn hình Bravo"
    redactor = Redactor()
    redacted, tm = redactor.redact(text, policy)
    redactor.assert_no_leak(redacted, text, policy)
    assert "Trần Thị Mai" not in redacted and redacted.count("Bravo") == 2
