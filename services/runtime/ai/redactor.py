"""
D0.2 — Redactor + per-domain×per-feature RedactionPolicy registry.

Privacy-first redaction layer: redact-before-send to LLM.
Identity (tên KH/công ty, MST/CCCD, số HĐ) MUST be masked.
Amounts: per-policy (finance R4/R5/R6 preserve; R2 mask sample values).
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any
from .redactor_entities import blank_links, in_declared_link, link_spans

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Token format: «TYPE_N» — rare sentinel, hard to paraphrase
# ---------------------------------------------------------------------------
# A category may itself contain "_" (NER's EMAIL_ADDRESS / PHONE_NUMBER / CREDIT_CARD):
# without that, such sentinels were neither restored nor caught as leftovers.
_TOKEN_PATTERN = re.compile(r"«([A-Z]+(?:_[A-Z]+)*)_(\d+)»")


# ---------------------------------------------------------------------------
# RedactionPolicy dataclass (per-domain × per-feature)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RedactionPolicy:
    domain: str
    feature: str
    mask_identity: bool = True
    mask_sample_values: bool = False
    preserve_deidentified_amounts: bool = False
    use_presidio_ner: bool = True
    #: T-12 / §4 fail-closed: when the declared NER layer (``use_presidio_ner``) is
    #: unavailable, RAISE instead of silently redacting with the regex layer only.
    #: Default ``False`` = today's behaviour for every existing caller; turned on for
    #: the END-USER turn by :func:`conversational_policy`, or per (domain, feature) as
    #: DATA via the store's ``extra.ner_required`` (no redeploy).
    ner_required: bool = False
    #: T-16: caller-declared hosts whose link digit ids stay (``redactor_entities`` Links).
    link_hosts: frozenset[str] = frozenset()


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class UnknownPolicyError(Exception):
    pass


# ---------------------------------------------------------------------------
# PolicyRegistry — singleton, fail-closed
# ---------------------------------------------------------------------------
class PolicyRegistry:
    _instance: PolicyRegistry | None = None

    def __init__(self) -> None:
        self._policies: dict[tuple[str, str], RedactionPolicy] = {}

    @classmethod
    def get_instance(cls) -> PolicyRegistry:
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reset(cls) -> None:
        """For testing only."""
        cls._instance = None

    def register(self, policy: RedactionPolicy) -> None:
        self._policies[(policy.domain, policy.feature)] = policy

    def get(self, domain: str, feature: str) -> RedactionPolicy:
        """Resolve the redaction policy for (domain, feature).

        Source of truth is the ``domain_redaction_policies`` store (config-sot P1)
        so an admin edit takes effect without a redeploy. FAIL-SAFE / PII-CRITICAL:
        the store itself falls back to the in-code seed on a DB error (SAME policy,
        never weaker); if the store has no row AND the in-code registry has none,
        we keep the ORIGINAL fail-CLOSED behaviour (raise ``UnknownPolicyError``) so
        an unknown surface is never sent un-redacted.
        """
        db_policy = _load_policy_from_store(domain, feature)
        if db_policy is not None:
            return db_policy
        key = (domain, feature)
        if key not in self._policies:
            raise UnknownPolicyError(
                f"No policy registered for domain={domain!r}, feature={feature!r}. "
                "Fail-closed: refusing to proceed without explicit policy."
            )
        return self._policies[key]


def _load_policy_from_store(domain: str, feature: str) -> "RedactionPolicy | None":
    """Read a (domain, feature) policy from the SoT store and adapt it to a
    ``RedactionPolicy``. Returns None when the store (and its seed fallback) has no
    such policy → the caller keeps the in-code registry / fail-closed path. Any
    error is swallowed (None) so a store hiccup never sends raw PII; the in-code
    registry (auto-registered on import, same data) then serves the policy."""
    try:
        from ..domain_redaction_store import get_policy
        row = get_policy(domain, feature)
    except Exception:  # noqa: BLE001 - fail-safe: store error → in-code registry path
        return None
    if row is None:
        return None
    return RedactionPolicy(
        domain=domain,
        feature=feature,
        mask_identity=bool(row.get("mask_identity", True)),
        mask_sample_values=bool(row.get("mask_sample_values", False)),
        preserve_deidentified_amounts=bool(row.get("preserve_deidentified_amounts", False)),
        # Policy-as-data: an admin can make the NER layer mandatory for a surface
        # without a redeploy. Absent key ⇒ False ⇒ unchanged behaviour.
        ner_required=bool((row.get("extra") or {}).get("ner_required", False)),
    )


#: ``conversational_policy`` is re-exported from ``redactor_ner`` at the bottom of
#: this module (it is part of the NER availability contract, and callers import it
#: from here).


# ---------------------------------------------------------------------------
# TokenMap — in-memory, TTL 30 min, tenant-scoped
# ---------------------------------------------------------------------------
class TokenMap:
    """A token↔original map bound to a single ``tenant_id``.

    G6 (pii-redaction-coverage-backlog): the map is tenant-scoped so a
    multi-turn / cross-request restore can never mix tenants. A map created for
    tenant A refuses to resolve a token whose original was registered under
    tenant B (``resolve`` returns ``None``, ``token in map`` is ``False``). The
    in-memory 30-min TTL is unchanged; ``tenant_id`` namespaces the contents.
    Default ``tenant_id=""`` keeps existing single-tenant callers working.
    """

    def __init__(self, ttl_seconds: float = 1800.0, tenant_id: str = "") -> None:
        self.tenant_id = tenant_id or ""
        self._map: dict[str, str] = {}
        self._reverse: dict[str, str] = {}
        self._created_at = time.time()
        self._ttl = ttl_seconds
        self.id = str(uuid.uuid4())

    @property
    def expired(self) -> bool:
        return (time.time() - self._created_at) > self._ttl

    def get_or_create(self, category: str, original: str) -> str:
        if original in self._reverse:
            return self._reverse[original]
        idx = sum(1 for k in self._map if k.startswith(f"«{category}_")) + 1
        token = f"«{category}_{idx}»"
        self._map[token] = original
        self._reverse[original] = token
        return token

    def resolve(self, token: str) -> str | None:
        return self._map.get(token)

    def items(self) -> list[tuple[str, str]]:
        return list(self._map.items())

    def __contains__(self, token: str) -> bool:
        return token in self._map


# ---------------------------------------------------------------------------
# TokenMapStore — tenant-scoped registry of TokenMaps (G6)
# ---------------------------------------------------------------------------
class TokenMapStore:
    """In-memory, tenant-namespaced store of :class:`TokenMap` instances.

    Backs multi-turn / cross-request unredact: a flow stores the map produced by
    one request under ``(tenant_id, token_map.id)`` and retrieves it on a later
    turn. Because every lookup is keyed by ``tenant_id`` FIRST, tenant A can
    never retrieve (and therefore never unredact through) a map registered by
    tenant B — even if it guesses the map id. Expired maps are pruned on access,
    preserving the existing 30-min TTL semantics.
    """

    def __init__(self) -> None:
        self._by_tenant: dict[str, dict[str, TokenMap]] = {}

    def put(self, token_map: TokenMap) -> str:
        tenant = token_map.tenant_id or ""
        self._by_tenant.setdefault(tenant, {})[token_map.id] = token_map
        return token_map.id

    def get(self, tenant_id: str, map_id: str) -> TokenMap | None:
        tenant = tenant_id or ""
        bucket = self._by_tenant.get(tenant)
        if bucket is None:
            return None
        token_map = bucket.get(map_id)
        if token_map is None:
            return None
        if token_map.expired:
            del bucket[map_id]
            return None
        return token_map

    def reset(self) -> None:
        self._by_tenant.clear()


# ---------------------------------------------------------------------------
# Identity recognizers (rule-based, finance-tuned)
# ---------------------------------------------------------------------------
_RE_MST = re.compile(r"\b(\d{10}(?:-\d{3})?)\b")
_RE_CCCD = re.compile(r"\b(\d{12})\b")
_RE_INVOICE = re.compile(
    r"(?:HĐ|INV|Số HĐ|Số hóa đơn)\s*[:\s]*([A-Z0-9/\-]+)"
    r"|([A-Z]{2,3}/\d{2,4}[A-Z]?\d*)"
)
_RE_VN_NAME = re.compile(r"\b([A-ZÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬĐÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴ]"
                         r"[a-zàáảãạăắằẳẵặâấầẩẫậđèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵ]+"
                         r"(?:\s+[A-ZÀÁẢÃẠĂẮẰẲẴẶÂẤẦẨẪẬĐÈÉẺẼẸÊẾỀỂỄỆÌÍỈĨỊÒÓỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÙÚỦŨỤƯỨỪỬỮỰỲÝỶỸỴ]"
                         r"[a-zàáảãạăắằẳẵặâấầẩẫậđèéẻẽẹêếềểễệìíỉĩịòóỏõọôốồổỗộơớờởỡợùúủũụưứừửữựỳýỷỹỵ]+)+)\b")


def _fold_ascii(text: str) -> str:
    """Diacritic-free, lower-cased form of ``text`` (``Hoàng Sa`` → ``hoang sa``).

    ``đ``/``Đ`` fold to ``d`` first (NFD does not decompose them), then combining
    marks are stripped. Used to match the place/religion allowlist and the
    Vietnamese-surname set regardless of how the text was accented/cased."""
    import unicodedata as _ud

    s = (text or "").replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in _ud.normalize("NFD", s) if not _ud.combining(c))
    return s.lower().strip()


#: Common place / sovereignty / religion names that are Title-Case multi-word and
#: therefore look like a Vietnamese person name to the regex AND to the English
#: PERSON NER — but are NOT people (T-10 / R-13). Matched on the WHOLE recognised
#: span (folded), so a real name that merely CONTAINS one of these ("Nguyễn Hoàng
#: Sa") still masks. Keep this a tight, reviewable set, not a gazetteer.
_PLACE_RELIGION_ALLOW = frozenset({
    # Sovereignty / geography that recurs in HR & policy prose.
    "hoang sa", "truong sa", "bien dong", "viet nam", "truong son",
    # Religions / faiths.
    "dao phat", "phat giao", "thien chua", "thien chua giao", "cong giao",
    "tin lanh", "hoi giao", "dao hoi", "cao dai", "hoa hao", "an do giao",
    "do thai giao", "nho giao",
})


def _is_place_or_religion(value: str) -> bool:
    """True when ``value`` (a recognised NAME/PERSON span) is an allowlisted place,
    religion, brand, program or tenant name rather than a person — so it must NOT be
    masked. The in-code set above stays tight; the data-driven non-PII gazetteer
    (``redactor_entities``: data file + tenant registry, whole-span only) is consulted
    here so the regex AND the NER layer share one rule."""
    if _fold_ascii(value) in _PLACE_RELIGION_ALLOW:
        return True
    from .redactor_entities import is_non_pii_entity

    return is_non_pii_entity(value)


def _gazetteer_for(tenant_id: str) -> Any:
    """This tenant's administrative-unit gazetteer, or ``None`` (R-4 / T-12).

    The allowlist of place names is **DATA** (``kb_entity`` type ``pham_vi``, owned by
    BU AF) looked up per tenant — NOT a widened :data:`_PLACE_RELIGION_ALLOW`, which
    stays the tight in-code set its comment asks for. See
    ``knowledge/entity_seed_admin_area`` for the rule and its fail-closed guarantees.

    ``tenant_id`` comes from the ``TokenMap`` the caller already binds (G6), so no call
    site changes: redacting WITHOUT a tenant (finance batch, intake, memory, dataset
    builder) yields ``None`` and behaves exactly as before. A lookup failure also
    yields ``None`` ⇒ nothing allowlisted ⇒ MORE masking (fail-closed).
    """
    tenant = (tenant_id or "").strip()
    if not tenant:
        return None
    try:
        from ..knowledge.entity_seed_admin_area import gazetteer_for

        return gazetteer_for(tenant)
    except Exception:  # noqa: BLE001 - fail-CLOSED: no gazetteer ⇒ mask everything
        logger.warning("gazetteer lookup failed for tenant %r; masking place names", tenant)
        return None


def _find_identities(text: str, gazetteer: Any = None,
                     link_hosts: frozenset[str] = frozenset()) -> list[tuple[str, str, int, int]]:
    """Return list of (category, value, start, end); links: ``redactor_entities``."""
    findings: list[tuple[str, str, int, int]] = []
    links = link_spans(text)
    for m in _RE_VN_NAME.finditer(blank_links(text, links)):
        # A name never crosses a line break: on a form the next line's label ("Ngày sinh")
        # was swallowed into the token, so the value restored from it was
        # "Con Mẫu Một\n\nNgày" (E2E-4b HR-10). The pattern applies per line: each
        # line's part is a name only when it is one by the SAME definition (two or more
        # capitalised words) — a lone capitalised word ("Ngày", a system name "Bravo") is
        # not, exactly as it is not when it stands alone on a line.
        for part in re.finditer(r"[^\r\n]+", m.group(0)):
            value = part.group(0).strip()
            if not value or not _RE_VN_NAME.fullmatch(value):
                continue
            start = m.start() + part.start() + (len(part.group(0)) - len(part.group(0).lstrip()))
            if _is_place_or_religion(value):
                continue  # T-10: Hoàng Sa / Đạo Phật / … are places/faiths, not names
            if gazetteer is not None and gazetteer.allows(value):
                continue  # R-4: an administrative unit of THIS tenant, not a person
            findings.append(("NAME", value, start, start + len(value)))

    for m in _RE_CCCD.finditer(text):
        val = m.group(1)
        if len(val) == 12 and not in_declared_link("CCCD", *m.span(), links, link_hosts):
            findings.append(("CCCD", val, m.start(), m.end()))

    for m in _RE_MST.finditer(text):
        val = m.group(1)
        if (len(val.replace("-", "")) in (10, 13)
                and not in_declared_link("TAXID", *m.span(), links, link_hosts)):
            findings.append(("TAXID", val, m.start(), m.end()))

    for m in _RE_INVOICE.finditer(text):
        val = m.group(1) or m.group(2)
        if val:
            findings.append(("INV", val, m.start(), m.end()))

    findings.sort(key=lambda x: x[2], reverse=True)
    return findings


# ---------------------------------------------------------------------------
# Redactor
# ---------------------------------------------------------------------------
class Redactor:
    def redact(
        self, payload: dict | str, policy: RedactionPolicy, *, tenant_id: str = ""
    ) -> tuple[Any, TokenMap]:
        """Redact a payload, returning ``(redacted, token_map)``.

        The returned :class:`TokenMap` is bound to ``tenant_id`` (G6) so a later
        cross-request unredact cannot mix tenants. Default ``""`` keeps existing
        single-tenant callers unchanged.
        """
        token_map = TokenMap(tenant_id=tenant_id)
        if isinstance(payload, str):
            result = self._redact_text(payload, policy, token_map)
            return result, token_map
        result = self._redact_dict(payload, policy, token_map)
        return result, token_map

    def unredact(self, text: str, token_map: TokenMap) -> str:
        def _replace(m: re.Match) -> str:
            token = m.group(0)
            original = token_map.resolve(token)
            return original if original is not None else token
        return _TOKEN_PATTERN.sub(_replace, text)

    def unredact_obj(self, obj: Any, token_map: TokenMap) -> Any:
        """Restore tokenised identity text inside an arbitrary JSON-like object.

        Walks dicts/lists/strings (mirroring ``_redact_dict``/``_redact_list``)
        and runs :meth:`unredact` on every string. Non-string scalars are
        returned unchanged. Used to restore model output that echoed redacted
        tokens back, so masked sentinels (``«NAME_1»``) never reach the user.
        """
        if isinstance(obj, str):
            return self.unredact(obj, token_map)
        if isinstance(obj, dict):
            return {k: self.unredact_obj(v, token_map) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self.unredact_obj(v, token_map) for v in obj]
        return obj

    def validate_no_leftover_tokens(self, text: str) -> list[str]:
        return [m.group(0) for m in _TOKEN_PATTERN.finditer(text)]

    def assert_no_leak(self, payload: dict | str, original: dict,
                       policy: RedactionPolicy, *, tenant_id: str = "") -> None:
        """Raise when a value that SHOULD have been masked survived into ``payload``.

        ``tenant_id`` MUST be the one the matching :meth:`redact` call used (R-4) —
        the gazetteer decides what counts as an identity, so a check that skipped it
        would report a deliberately-preserved administrative unit as a leak.
        """
        payload_str = json.dumps(payload) if isinstance(payload, dict) else payload
        original_str = json.dumps(original) if isinstance(original, dict) else str(original)
        identities = _find_identities(original_str, _gazetteer_for(tenant_id), policy.link_hosts)
        for _cat, value, _s, _e in identities:
            if policy.mask_identity and value in payload_str:
                raise AssertionError(f"Identity leak detected: {value!r} found in redacted payload")

    def _redact_text(self, text: str, policy: RedactionPolicy, token_map: TokenMap) -> str:
        # R-4: the gazetteer rides on the TokenMap the caller already bound (G6), so
        # no signature change — HRRedactor overrides this and calls super(), so it
        # inherits the behaviour unchanged.
        gazetteer = _gazetteer_for(token_map.tenant_id)
        if policy.mask_identity:
            text = self._mask_identities(text, token_map, gazetteer, policy.link_hosts)
        if policy.mask_sample_values:
            text = self._mask_values(text, token_map)
        if policy.use_presidio_ner:
            # §4 fail-closed: ``ner_required`` ⇒ an unavailable NER layer raises.
            text = run_ner(text, token_map, required=policy.ner_required,
                           gazetteer=gazetteer, link_hosts=policy.link_hosts)
        return text

    def _redact_dict(self, data: dict, policy: RedactionPolicy, token_map: TokenMap) -> dict:
        result = {}
        for key, value in data.items():
            if isinstance(value, str):
                result[key] = self._redact_text(value, policy, token_map)
            elif isinstance(value, dict):
                result[key] = self._redact_dict(value, policy, token_map)
            elif isinstance(value, list):
                result[key] = self._redact_list(value, policy, token_map)
            elif isinstance(value, (int, float)):
                if policy.mask_sample_values and not policy.preserve_deidentified_amounts:
                    token = token_map.get_or_create("VAL", str(value))
                    result[key] = token
                else:
                    result[key] = value
            else:
                result[key] = value
        return result

    def _redact_list(self, data: list, policy: RedactionPolicy, token_map: TokenMap) -> list:
        result = []
        for item in data:
            if isinstance(item, str):
                result.append(self._redact_text(item, policy, token_map))
            elif isinstance(item, dict):
                result.append(self._redact_dict(item, policy, token_map))
            elif isinstance(item, (int, float)):
                if policy.mask_sample_values and not policy.preserve_deidentified_amounts:
                    token = token_map.get_or_create("VAL", str(item))
                    result.append(token)
                else:
                    result.append(item)
            else:
                result.append(item)
        return result

    def _mask_identities(self, text: str, token_map: TokenMap, gazetteer: Any = None,
                         link_hosts: frozenset[str] = frozenset()) -> str:
        findings = _find_identities(text, gazetteer, link_hosts)
        for cat, value, start, end in findings:
            token = token_map.get_or_create(cat, value)
            text = text[:start] + token + text[end:]
        return text

    def _mask_values(self, text: str, token_map: TokenMap) -> str:
        def _replace_number(m: re.Match) -> str:
            return token_map.get_or_create("VAL", m.group(0))
        text = re.sub(r"\b\d[\d,.]*\b", _replace_number, text)
        return text


# ---------------------------------------------------------------------------
# Pre-register finance policies (M1 domain pack)
# ---------------------------------------------------------------------------
def register_finance_policies(registry: PolicyRegistry | None = None) -> None:
    reg = registry or PolicyRegistry.get_instance()
    reg.register(RedactionPolicy(domain="finance", feature="r1_nl_to_dsl", mask_identity=True))
    reg.register(RedactionPolicy(domain="finance", feature="r2_sample", mask_identity=True, mask_sample_values=True))
    reg.register(RedactionPolicy(domain="finance", feature="r3_explain_validation", mask_identity=True))
    reg.register(RedactionPolicy(domain="finance", feature="r4_anomaly", mask_identity=True, preserve_deidentified_amounts=True))
    reg.register(RedactionPolicy(domain="finance", feature="r5_summary", mask_identity=True, preserve_deidentified_amounts=True))
    reg.register(RedactionPolicy(domain="finance", feature="r6_approval", mask_identity=True, preserve_deidentified_amounts=True))


# Auto-register on import
register_finance_policies()

# The NER layer lives in its own module (500-LOC guardrail, same as redactor_hr) and
# imports helpers from THIS module, so it is imported at the bottom — by then
# ``_fold_ascii`` / ``_is_place_or_religion`` / ``TokenMap`` are defined.
# ``_looks_vietnamese`` / ``_starts_with_vn_surname`` are re-exported because
# ``test_kb_persona.py`` imports them from here.
from .redactor_ner import (  # noqa: E402, F401
    CONVERSATIONAL_SURFACE_POLICIES,
    NerUnavailableError,
    _looks_vietnamese,
    _starts_with_vn_surname,
    conversational_policy,
    run_ner,
)

# Import HR policies to maintain backward compat (they auto-register)
from .redactor_hr import HRRedactor, register_hr_policies  # noqa: E402, F401
register_hr_policies()
