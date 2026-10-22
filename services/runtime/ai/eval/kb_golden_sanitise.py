"""Deterministic PII sanitiser for the KB golden conversations (kb-v2-port R-30, T-10).

The v2 golden (``conversations.jsonl``: 3,074 conversations / 5,050 turns, plus the
900-chain multiturn file and ``baseline_v1``) was built from real HR Q&A workbooks.
Before any of it can become a tracked fixture, every free-text field is redacted
here — Security component (rules §0 #4), fail-closed:

* **Platform redactor first-class.** Names, CCCD, tax ids and invoice numbers go
  through :class:`services.runtime.ai.redactor.Redactor` (identity masking, the one
  canonical redaction path). Presidio NER is OFF on purpose: whether it is installed
  varies per machine, and a fixture must be byte-identical on every rebuild.
* **Extra rules** for what the redactor does not cover (VN mobile phone, email,
  Luhn-valid card, 9-digit CMND, keyword-anchored employee code, street address).
* **One token map per conversation.** The question, the reference answer, the key
  facts, ``must_not``, ``accept`` and the follow-up anchor of a conversation share
  one map, so ``«NAME_1»`` in the question is the same person as ``«NAME_1»`` in
  the expected answer — the expectation stays consistent after redaction. Tokens
  are sequential per conversation (never a hash of the value: a short hash of a
  Vietnamese name is reversible by dictionary).
* **Precision guard on NAME.** The redactor's regex tags every Title-Case run as a
  name ("Long Châu", "Khối Alpha"). In this corpus a NAME is kept masked only when
  it starts with a Vietnamese family name (the redactor's own ``_vn_lexicon``) and
  is not an allow-listed place/faith; other hits are restored. Names without a
  family name are a residual risk the A sample review covers.
* **Drop, never fudge.** A turn whose key facts still contain a token after
  redaction cannot be graded (the model can never say ``«PHONE_1»``); the WHOLE
  conversation is dropped (a multiturn chain with a hole is a different dialogue)
  and counted in the manifest — not silent.
* **Fail-loud residual check.** The output is re-scanned with the same detectors;
  any hit raises :class:`SanitiseError` (exit 2). Nothing is printed except counts.

    python -m services.runtime.ai.eval.kb_golden_sanitise \\
        --in <v2>/data/knowledge-base/golden/conversations.jsonl \\
        --out tmp/kb-golden-sanitised/conversations.jsonl \\
        --sample 30 --sample-out tmp/kb-golden-sanitised/review-sample.jsonl
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import pathlib
import random
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from services.runtime.ai._vn_lexicon import VN_SURNAMES
from services.runtime.ai.redactor import (
    RedactionPolicy,
    Redactor,
    TokenMap,
    _find_identities,
    _fold_ascii,
    _is_place_or_religion,
)

#: Bump when a rule changes — recorded in the manifest so two fixtures are comparable.
RULE_VERSION = "1"

#: Identity masking only; no sample-value masking (amounts/dates ARE the answer) and
#: no Presidio (non-deterministic across machines, see module docstring).
POLICY = RedactionPolicy(
    domain="kb", feature="golden_sanitise", mask_identity=True,
    mask_sample_values=False, use_presidio_ner=False,
)

#: Top-level keys that are structure, not text (never redacted). ``user`` at the top
#: level is the eval login handle; ``turns[].user`` is the question and IS redacted.
STRUCTURAL_TOP = frozenset({
    "id", "kind", "tenant", "owner_tenant", "category", "user",
    "paraphrase_variant", "chain_len", "source",
})
STRUCTURAL_EXPECT = frozenset({"verdict", "evidence"})

TOKEN_RE = re.compile(r"«([A-Z]+)_(\d+)»")

# ── extra recognisers (applied before the platform redactor) ─────────────────
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
#: Shared role mailboxes are company contact points, not a person's address.
ROLE_MAILBOX_LOCALS = frozenset({
    "hr", "hcns", "nhansu", "tuyendung", "recruitment", "cskh", "support", "helpdesk",
    "it", "admin", "info", "contact", "ketoan", "accounting", "noreply", "no-reply",
})
_PHONE_RE = re.compile(r"(?<![\d«])(?:\+?84|0)[ .-]?[35789]\d(?:[ .-]?\d){7}(?!\d)")
_CARD_RE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
#: Any other standalone 13-19 digit run (bank account, record / document id). Not a
#: card when Luhn fails, but still an opaque identifier, and the repo's secret scanner
#: would read a VN-phone shape inside it.
_LONGID_RE = re.compile(r"(?<!\d)\d{13,19}(?!\d)")
_CMND_RE = re.compile(r"(?<![\d.,])\d{9}(?![\d.,])")
_EMPCODE_RE = re.compile(
    r"(?i)\b(?:m[ãa]\s+(?:s[ốo]\s+)?(?:nh[âa]n\s+vi[êe]n|nv)|msnv|mnv|employee\s+(?:id|code))"
    r"\s*[:#]?\s*([A-Z0-9][A-Z0-9-]{3,14})\b"
)
_ADDRESS_RE = re.compile(
    r"(?i)\b(?:s[ốo]\s*)?\d+[A-Za-z]?(?:/\d+[A-Za-z]?)*\s*,?\s*"
    r"(?:đường|phố|ngõ|ngách|hẻm|kiệt)\s+[^\n,.;:()]{2,40}"
)


class SanitiseError(RuntimeError):
    """Raised when the output still carries a detectable identifier (fail-closed)."""


def luhn_valid(digits: str) -> bool:
    """Standard Luhn check on a digit string (separators already stripped)."""
    if not digits.isdigit() or len(set(digits)) == 1:
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def _personal_email(value: str) -> bool:
    return value.split("@", 1)[0].lower() not in ROLE_MAILBOX_LOCALS


#: Vietnamese provinces / centrally-run cities (folded). Several start with a family
#: name ("Hà Nội", "Hồ Chí Minh", "Cao Bằng", "Lâm Đồng") and would otherwise be
#: masked as people; HR policy text cites them constantly (work location, region).
VN_PROVINCES = frozenset("""
ha noi|ho chi minh|hai phong|da nang|can tho|ha giang|cao bang|bac kan|tuyen quang|lao cai
|dien bien|lai chau|son la|yen bai|hoa binh|thai nguyen|lang son|quang ninh|bac giang|phu tho
|vinh phuc|bac ninh|hai duong|hung yen|thai binh|ha nam|nam dinh|ninh binh|thanh hoa|nghe an
|ha tinh|quang binh|quang tri|thua thien hue|quang nam|quang ngai|binh dinh|phu yen|khanh hoa
|ninh thuan|binh thuan|kon tum|gia lai|dak lak|dak nong|lam dong|binh phuoc|tay ninh|binh duong
|dong nai|ba ria vung tau|long an|tien giang|ben tre|tra vinh|vinh long|dong thap|an giang
|kien giang|hau giang|soc trang|bac lieu|ca mau
""".replace("\n", "").split("|"))


def person_subspan(value: str) -> tuple[int, int] | None:
    """Offsets of the Vietnamese full name inside a redactor NAME hit, or None.

    The redactor's regex takes every Title-Case run, so a hit often carries a lead-in
    word ("Anh Nguyễn Văn A", "Liên Hệ Trần Thị B"). The name starts at the first
    word that is a family name (the redactor's own ``_vn_lexicon``) and needs at
    least one given name after it; a place/faith or province is never a person.
    """
    words = list(re.finditer(r"\S+", value))
    for i, w in enumerate(words[:-1]):
        if _fold_ascii(w.group(0)) not in VN_SURNAMES:
            continue
        span = value[w.start():words[-1].end()]
        if not all(x.group(0)[:1].isupper() for x in words[i:]):
            return None
        if _is_place_or_religion(span) or _fold_ascii(span) in VN_PROVINCES:
            return None
        return w.start(), words[-1].end()
    return None


def is_person_name(value: str) -> bool:
    """A redactor NAME hit is masked only when it contains a Vietnamese full name."""
    return person_subspan(value) is not None


def keep_identity(category: str, original: str) -> bool:
    """Precision guard on the redactor's identity hits for this corpus.

    NAME: only a Vietnamese full name (see :func:`is_person_name`). INV: only a value
    carrying a digit — the invoice regex also fires on ``HĐLĐ`` (hợp đồng lao động)
    and captures the bare letter after ``HĐ``, which is not an identifier.
    """
    if category == "NAME":
        return is_person_name(original)
    if category == "INV":
        return any(ch.isdigit() for ch in original)
    return True


def _extra_findings(text: str) -> list[tuple[str, int, int]]:
    """(category, start, end) for the rules the platform redactor does not cover."""
    hits: list[tuple[str, int, int]] = []
    hits += [("EMAIL", m.start(), m.end()) for m in _EMAIL_RE.finditer(text)
             if _personal_email(m.group(0))]
    hits += [("PHONE", m.start(), m.end()) for m in _PHONE_RE.finditer(text)]
    for m in _CARD_RE.finditer(text):
        if luhn_valid(re.sub(r"[ -]", "", m.group(0))):
            hits.append(("CARD", m.start(), m.end()))
    hits += [("LONGID", m.start(), m.end()) for m in _LONGID_RE.finditer(text)]
    hits += [("GOVID", m.start(), m.end()) for m in _CMND_RE.finditer(text)]
    hits += [("EMPID", m.start(1), m.end(1)) for m in _EMPCODE_RE.finditer(text)]
    hits += [("ADDR", m.start(), m.end()) for m in _ADDRESS_RE.finditer(text)]
    for cat, value, s, _e in _find_identities(text):
        sub = person_subspan(value) if cat == "NAME" else None
        if sub:
            hits.append(("NAME", s + sub[0], s + sub[1]))
    # Longest-first, then left-most: an overlapping shorter hit inside a longer one
    # (a 9-digit run inside a card) is discarded rather than producing nested tokens.
    hits.sort(key=lambda h: (h[1], -(h[2] - h[1])))
    kept: list[tuple[str, int, int]] = []
    end = -1
    for cat, s, e in hits:
        if s >= end:
            kept.append((cat, s, e))
            end = e
    return kept


def _apply_extra(text: str, token_map: TokenMap) -> str:
    for cat, s, e in reversed(_extra_findings(text)):
        text = text[:s] + token_map.get_or_create(cat, text[s:e]) + text[e:]
    return text


# ── conversation walk ────────────────────────────────────────────────────────
def _map_strings(obj: Any, fn) -> Any:
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list):
        return [_map_strings(v, fn) for v in obj]
    if isinstance(obj, dict):
        return {k: _map_strings(v, fn) for k, v in obj.items()}
    return obj


def _free_text(conv: dict) -> dict:
    """The redactable part of a conversation (structure keys removed)."""
    out: dict[str, Any] = {k: v for k, v in conv.items() if k not in STRUCTURAL_TOP and k != "turns"}
    out["turns"] = [
        {"user": t.get("user", ""),
         "expect": {k: v for k, v in (t.get("expect") or {}).items() if k not in STRUCTURAL_EXPECT}}
        for t in conv.get("turns", [])
    ]
    return out


def _merge_back(conv: dict, red: dict) -> dict:
    out = dict(conv)
    for k, v in red.items():
        if k != "turns":
            out[k] = v
    turns = []
    for orig, rt in zip(conv.get("turns", []), red["turns"], strict=True):
        t = dict(orig)
        t["user"] = rt["user"]
        exp = dict(orig.get("expect") or {})
        exp.update(rt["expect"])
        t["expect"] = exp
        turns.append(t)
    out["turns"] = turns
    return out


def _texts(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for v in obj:
            yield from _texts(v)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _texts(v)


@dataclass
class ConvResult:
    conversation: dict
    tokens: collections.Counter = field(default_factory=collections.Counter)
    names_restored: int = 0
    pii_key_fact_turns: int = 0

    @property
    def dropped(self) -> bool:
        return self.pii_key_fact_turns > 0


_KEEP_RE = re.compile(r"«KEEP_(\d+)»")


def _protect(text: str, kept: list[str]) -> str:
    """Shield the redactor's false-positive identity spans before it runs.

    The redactor replaces the WHOLE regex match but keys the token on the capture
    group (``HĐL`` → token for ``L``), so a false positive cannot be restored from
    the token map afterwards without losing text. Instead each span that
    :func:`keep_identity` rejects is swapped for a ``«KEEP_n»`` sentinel the
    redactor's recognisers do not match, and put back verbatim afterwards.
    """
    claimed: list[tuple[int, int]] = []
    findings = _find_identities(text)  # sorted right-to-left
    for cat, value, s, e in findings:
        if keep_identity(cat, value):
            claimed.append((s, e))
    for cat, value, s, e in findings:
        if keep_identity(cat, value) or any(s < ce and cs < e for cs, ce in claimed):
            continue  # a real identifier overlaps: it wins and gets masked
        kept.append(text[s:e])
        text = text[:s] + f"«KEEP_{len(kept)}»" + text[e:]
        claimed.append((s, s))
    return text


def sanitise_conversation(conv: dict, redactor: Redactor | None = None) -> ConvResult:
    """Redact one conversation with ONE token map shared by every free-text field."""
    redactor = redactor or Redactor()
    extra_map = TokenMap()
    kept: list[str] = []
    staged = _map_strings(
        _free_text(conv), lambda s: _protect(_apply_extra(s, extra_map), kept))
    red, id_map = redactor.redact(staged, POLICY)  # raises on failure: fail-closed
    red = _map_strings(red, lambda s: _KEEP_RE.sub(lambda m: kept[int(m.group(1)) - 1], s))
    out = _merge_back(conv, red)
    res = ConvResult(conversation=out, names_restored=len(kept))
    if {t for t, _ in extra_map.items()} & {t for t, _ in id_map.items()}:
        raise SanitiseError("token collision between rule stages")  # fail-closed
    for tok, _ in list(extra_map.items()) + id_map.items():
        res.tokens[TOKEN_RE.match(tok).group(1)] += 1
    for t in out["turns"]:
        if any(TOKEN_RE.search(k) for k in t["expect"].get("key_facts") or []):
            res.pii_key_fact_turns += 1
    return res


def residual_findings(conv: dict) -> collections.Counter:
    """Re-scan sanitised free text with the same detectors; categories only, no values."""
    found: collections.Counter = collections.Counter()
    for text in _texts(_free_text(conv)):
        for cat, _s, _e in _extra_findings(text):
            found[cat] += 1
        for cat, value, _s, _e in _find_identities(text):
            if keep_identity(cat, value):
                found[cat] += 1
    return found


# ── file level ───────────────────────────────────────────────────────────────
def sanitise_rows(rows: list[dict]) -> tuple[list[dict], dict]:
    """Sanitise every conversation; return (kept rows, report with counts only)."""
    redactor = Redactor()
    kept: list[dict] = []
    tokens: collections.Counter = collections.Counter()
    residual: collections.Counter = collections.Counter()
    dropped_by_kind: collections.Counter = collections.Counter()
    dropped_turns = restored = 0
    for conv in rows:
        res = sanitise_conversation(conv, redactor)
        tokens.update(res.tokens)
        restored += res.names_restored
        if res.dropped:
            dropped_by_kind[conv.get("kind", "?")] += 1
            dropped_turns += res.pii_key_fact_turns
            continue
        residual.update(residual_findings(res.conversation))
        kept.append(res.conversation)
    if residual:
        raise SanitiseError(f"residual identifiers after sanitising: {dict(residual)}")
    report = {
        "rule_version": RULE_VERSION,
        "conversations_in": len(rows),
        "conversations_out": len(kept),
        "turns_out": sum(len(c["turns"]) for c in kept),
        "dropped_conversations": sum(dropped_by_kind.values()),
        "dropped_by_kind": dict(sorted(dropped_by_kind.items())),
        "dropped_pii_key_fact_turns": dropped_turns,
        "tokens_by_category": dict(sorted(tokens.items())),
        "identity_hits_restored": restored,
        "by_kind": dict(sorted(collections.Counter(c.get("kind") for c in kept).items())),
        "by_tenant": dict(sorted(collections.Counter(c.get("tenant") for c in kept).items())),
    }
    return kept, report


def review_sample(rows: list[dict], n: int, seed: int) -> list[dict]:
    """Deterministic sample stratified by (kind, tenant): round-robin over strata."""
    strata: dict[tuple, list[dict]] = collections.defaultdict(list)
    for r in rows:
        strata[(r.get("kind", ""), r.get("tenant", ""))].append(r)
    rng = random.Random(seed)
    for key in sorted(strata):
        rng.shuffle(strata[key])
    picked: list[dict] = []
    keys = sorted(strata)
    while len(picked) < n and any(strata[k] for k in keys):
        for k in keys:
            if strata[k] and len(picked) < n:
                picked.append(strata[k].pop())
    return picked


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_jsonl(path: pathlib.Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sanitise the KB golden conversations (R-30)")
    ap.add_argument("--in", dest="src", required=True, type=pathlib.Path)
    ap.add_argument("--out", required=True, type=pathlib.Path)
    ap.add_argument("--manifest", type=pathlib.Path, help="default: <out>.manifest.json")
    ap.add_argument("--sample", type=int, default=0, help="review-sample size (0 = none)")
    ap.add_argument("--sample-out", type=pathlib.Path)
    ap.add_argument("--seed", type=int, default=20261021)
    args = ap.parse_args(argv)
    if args.sample and not args.sample_out:
        ap.error("--sample needs --sample-out")
    rows = [json.loads(line) for line in args.src.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    try:
        kept, report = sanitise_rows(rows)
    except SanitiseError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 2
    _write_jsonl(args.out, kept)
    report.update({
        "source_name": args.src.name,
        "source_sha256": _sha256(args.src),
        "output_sha256": _sha256(args.out),
    })
    if args.sample:
        sample = review_sample(kept, args.sample, args.seed)
        _write_jsonl(args.sample_out, sample)
        report["review_sample"] = {"size": len(sample), "seed": args.seed,
                                   "file": args.sample_out.name}
    manifest = args.manifest or args.out.with_suffix(".manifest.json")
    manifest.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in (
        "conversations_in", "conversations_out", "dropped_conversations",
        "dropped_pii_key_fact_turns", "tokens_by_category")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
