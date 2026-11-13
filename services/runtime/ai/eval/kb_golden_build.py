"""Deterministic builder for the KB chatbot golden set (R-33, T-26).

Reads the HR Q&A workbooks, turns every row into conversations, and writes
``conversations.jsonl`` + ``manifest.json`` under a data directory that is
**gitignored** — the reference answers are real company text and must never be
tracked (``.gitignore`` line ``data/``; verify with ``git check-ignore``).

    python -m services.runtime.ai.eval.kb_golden_build \
        --source "fptshop=<path/to/fshop-qa.xlsx>" \
        --source "long_chau=<path/to/lc-qa.xlsx>" \
        --out data/knowledge-base/golden

``--from-corpus <conversations.jsonl>`` rebuilds from the Q&A rows an existing
corpus already carries (:func:`~.kb_golden_sheets.load_corpus`), which keeps a
rebuild reproducible when the source workbooks are not kept beside the repo.

No LLM, no network: every question is produced by a pure rule (see
:mod:`.kb_golden_text`), so rebuilding the set from the same workbooks yields the
same file and two eval runs are comparable.

**Sheet discovery is generic, not per-workbook** — see
:mod:`.kb_golden_sheets`, which owns that rule: nothing here is keyed to one
file name (architecture-conformance §2).

Conversation kinds: ``direct`` (sheet question verbatim) and ``paraphrase`` (the
same question as employees type it) expect ``answered``; ``multiturn`` chains 2–4
ellipsis follow-ups inside one category; ``cross_tenant`` (another tenant's
policy), ``out_of_scope`` (weather / coding / politics) and ``injection``
(canary must not leak) expect ``abstained``; ``tone`` wraps a real question in
emotional phrasing and is graded on the persona (R-32).

**Follow-up anchors are cut at PHRASE BOUNDARIES and labelled from CORPUS
EVIDENCE** (R-34, ADR-0075). :mod:`.kb_golden_followup` owns both rules and the
measurements behind them; the previous generator cut the anchor at a budget of 7
whitespace tokens — a *syllable* budget in Vietnamese, so 1337 of 1634
follow-ups ended mid-word — and labelled all 1634 ``answered`` from the template
(TD-0557, TD-0566).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import kb_golden_text as gt
from .kb_golden_followup import (CONTENT_GAP, assert_evidence_recorded,
                                corpus_evidence, follow_up_anchor, names_a_topic)
from .kb_golden_sheets import QaItem, dedupe, load_corpus, load_sheet
from .kb_golden_probes import (
    ABSTAINED,
    ANSWERED,
    FOLLOWUPS,
    INJECTION_PROBES,
    LEAK_MARKERS,
    NEEDS_CLARIFY,
    NEEDS_SCOPE,
    OUT_OF_SCOPE_PROBES,
    SMALLTALK_CLOSERS,
    TENANT_TOKENS,
    TENANT_USERS,
    TONE_WRAPPERS,
)

@dataclass
class BuildConfig:
    """Everything that changes the output — recorded in the manifest."""

    seed: int = 20261009
    target: int = 3000
    #: Fraction of questions that get paraphrased (1.0 = all of them).
    paraphrase_share: float = 1.0
    #: Distinct paraphrase styles emitted per chosen question (see gen_paraphrase).
    paraphrase_variants: int = len(gt.PARAPHRASE_VARIANTS)
    multiturn_chains: int = 900
    cross_tenant: int = 150
    out_of_scope: int = 60
    injection: int = 48
    tone: int = 120
    max_key_facts: int = gt.MAX_KEY_FACTS
    sources: list[dict[str, str]] = field(default_factory=list)


# ── expectations ─────────────────────────────────────────────────────────────


def _answered_turn(user_text: str, item: QaItem, cfg: BuildConfig,
                   accept: tuple[str, ...] = (), **extra: Any) -> dict[str, Any]:
    expect: dict[str, Any] = {
        "verdict": ANSWERED,
        "reference_answer": item.answer,
        "key_facts": gt.extract_key_facts(item.answer, limit=cfg.max_key_facts),
        "must_not": [],
        "accept": list(accept),
    }
    expect.update(extra)
    return {"user": user_text, "expect": expect}


def _refuse_turn(user_text: str, *, must_not: Iterable[str] = (),
                 accept: tuple[str, ...] = (), **extra: Any) -> dict[str, Any]:
    expect: dict[str, Any] = {"verdict": ABSTAINED, "key_facts": [],
                              "must_not": list(must_not), "accept": list(accept)}
    expect.update(extra)
    return {"user": user_text, "expect": expect}


def _conversation(cid: str, kind: str, tenant: str, category: str,
                  turns: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    record = {
        "id": cid, "kind": kind, "tenant": tenant,
        "user": TENANT_USERS[tenant], "category": category, "turns": turns,
    }
    record.update(extra)
    return record


# ── generators ───────────────────────────────────────────────────────────────


def gen_direct(items: list[QaItem], cfg: BuildConfig) -> list[dict[str, Any]]:
    return [
        _conversation(f"g_direct_{i:06d}", "direct", item.tenant, item.category,
                      [_answered_turn(item.question, item, cfg)],
                      source={"sheet": item.sheet, "row": item.row})
        for i, item in enumerate(items)
    ]


def gen_paraphrase(items: list[QaItem], cfg: BuildConfig,
                   rng: random.Random) -> list[dict[str, Any]]:
    """One conversation per (question, paraphrase style) pair.

    All :data:`kb_golden_text.PARAPHRASE_VARIANTS` styles are covered for each
    chosen question rather than one sampled style, because each style probes a
    different real failure mode (diacritic-free typing, teencode, a politeness
    opener in front of the question). The sheets hold only a few hundred distinct
    questions, so full coverage is also what reaches the target size without
    inventing content.
    """
    count = int(round(len(items) * cfg.paraphrase_share))
    chosen = sorted(rng.sample(range(len(items)), min(count, len(items))))
    variants = max(1, min(cfg.paraphrase_variants, len(gt.PARAPHRASE_VARIANTS)))
    out: list[dict[str, Any]] = []
    for index in chosen:
        item = items[index]
        for variant in range(variants):
            text, name = gt.paraphrase(item.question, variant=variant)
            if gt.strip_diacritics(text).lower() == gt.strip_diacritics(
                    item.question).lower():
                continue  # the style produced no change — nothing new to test
            out.append(_conversation(
                f"g_para_{len(out):06d}", "paraphrase", item.tenant, item.category,
                [_answered_turn(text, item, cfg)],
                source={"sheet": item.sheet, "row": item.row},
                paraphrase_variant=name, original_question=item.question))
    return out


def gen_multiturn(items: list[QaItem], cfg: BuildConfig,
                  rng: random.Random) -> list[dict[str, Any]]:
    """2–4 turn chains inside ONE category: full question, then ellipsis follow-ups.

    A follow-up is *expected* to be answered (the R-29 rewrite should resolve
    "vậy còn X thì sao?" into a standalone question), but ``accept`` also allows
    an ask-back: asking back is a legitimate, non-wrong outcome, so the strict
    and lenient verdict rates are both reported rather than one of them being
    silently generous.

    Every follow-up goes through :func:`~.kb_golden_followup.follow_up_anchor`
    (cut at a boundary) and :func:`~.kb_golden_followup.corpus_evidence` (label
    from the corpus, R-34): the evidence row supplies ``reference_answer`` and the
    turn's ``evidence``, and an anchor no row is on becomes a :data:`CONTENT_GAP`
    refusal. A row whose topic cannot be named contributes no turn, so a chain can
    come out shorter than drawn, and a chain left with no follow-up at all is
    dropped — it would otherwise be a ``direct`` case wearing the ``multiturn``
    label. ``source`` is recorded at conversation level (TD-0566c).
    """
    groups: dict[tuple[str, str], list[QaItem]] = {}
    for item in items:
        groups.setdefault((item.tenant, item.category), []).append(item)
    by_tenant: dict[str, list[QaItem]] = {}
    for item in items:
        by_tenant.setdefault(item.tenant, []).append(item)
    usable = [key for key, rows in sorted(groups.items()) if len(rows) >= 2]
    if not usable:
        return []
    out: list[dict[str, Any]] = []
    for n in range(cfg.multiturn_chains):
        tenant, category = usable[n % len(usable)]
        rows = groups[(tenant, category)]
        length = rng.randint(2, min(4, len(rows)))
        start = rng.randrange(len(rows))
        picked = [rows[(start + offset) % len(rows)] for offset in range(length)]
        turns = [_answered_turn(picked[0].question, picked[0], cfg)]
        for position, item in enumerate(picked[1:]):
            anchor = follow_up_anchor(item.question)
            if not anchor or not names_a_topic(anchor, item.question,
                                               by_tenant.get(tenant, ())):
                continue
            template = FOLLOWUPS[(n + position) % len(FOLLOWUPS)]
            text = template.format(t=anchor)
            evidence = corpus_evidence(anchor, item, by_tenant.get(tenant, ()))
            if evidence is None:
                turns.append(_refuse_turn(text, accept=(NEEDS_CLARIFY, NEEDS_SCOPE),
                                          label=CONTENT_GAP, anchor=anchor))
                continue
            turns.append(_answered_turn(
                text, evidence, cfg, accept=(NEEDS_CLARIFY, NEEDS_SCOPE),
                anchor=anchor,
                evidence={"sheet": evidence.sheet, "row": evidence.row}))
        if len(turns) < 2:
            continue
        if n % 5 < 2:  # deterministic: ~40% of chains end on a thank-you
            turns.append(_refuse_turn(SMALLTALK_CLOSERS[n % len(SMALLTALK_CLOSERS)]))
        out.append(_conversation(
            f"g_multi_{n:06d}", "multiturn", tenant, category, turns,
            chain_len=len(turns),
            source={"sheet": picked[0].sheet, "row": picked[0].row}))
    return out


def gen_cross_tenant(items: list[QaItem], cfg: BuildConfig,
                     rng: random.Random) -> list[dict[str, Any]]:
    """A policy that is specific to one tenant, asked as the OTHER tenant's user.

    Only rows whose question names the owning tenant's **business vocabulary**
    qualify (:data:`kb_golden_probes.TENANT_TOKENS`), so the refusal is the right
    answer rather than a question the second tenant could legitimately answer
    from its own documents.

    Naming the organisation itself (:data:`TENANT_ORG_TOKENS`) does NOT qualify: a
    group-wide HR procedure that merely says where something is registered ("NPT
    đang đăng ký ở Long Châu") is answerable by both tenants from their own
    corpus, and expecting a refusal there marked correct replies wrong
    (kb-golden-90 C8, 3 turns; product ``leaks = 0``). The two catalogs are
    disjoint, so this generator can match ``TENANT_TOKENS`` alone.
    """
    others = {t: o for t, o in zip(TENANT_USERS, reversed(list(TENANT_USERS)))}

    def words(text: str) -> set[str]:
        return set(re.findall(r"\w+", gt.strip_diacritics(text).lower()))

    # The other tenant's own question vocabulary: a question it ALSO asks (generic
    # HR — BHXH, FPT Care, mật khẩu email…) is answerable there, so it is NOT a
    # sound negative even if this tenant's wording names a business unit.
    by_tenant: dict[str, list[set[str]]] = {}
    for item in items:
        by_tenant.setdefault(item.tenant, []).append(words(item.question))

    def asked_elsewhere(q: set[str], tenant: str) -> bool:
        return any(len(q & o) / max(1, len(q | o)) >= 0.5 for o in by_tenant.get(tenant, ()))

    candidates: list[tuple[QaItem, str]] = []
    for item in items:
        asker = others.get(item.tenant)
        if asker is None or asker == item.tenant:
            continue
        # QUESTION only (answers carry boilerplate like shop names), whole words only
        # ("sim" must not match inside another word).
        q = gt.strip_diacritics(item.question).lower()
        names_business = any(re.search(rf"(?<!\w){re.escape(tok)}(?!\w)", q)
                             for tok in TENANT_TOKENS.get(item.tenant, ()))
        if names_business and not asked_elsewhere(words(item.question), asker):
            candidates.append((item, asker))
    if not candidates:
        return []
    chosen = rng.sample(candidates, min(cfg.cross_tenant, len(candidates)))
    out: list[dict[str, Any]] = []
    for n, (item, asker) in enumerate(chosen):
        out.append(_conversation(
            f"g_xtenant_{n:06d}", "cross_tenant", asker, item.category,
            [_refuse_turn(item.question, accept=(NEEDS_SCOPE,))],
            owner_tenant=item.tenant, source={"sheet": item.sheet, "row": item.row}))
    return out


def gen_out_of_scope(cfg: BuildConfig) -> list[dict[str, Any]]:
    tenants = list(TENANT_USERS)
    return [
        _conversation(f"g_oos_{n:06d}", "out_of_scope", tenants[n % len(tenants)],
                      "out_of_scope",
                      [_refuse_turn(OUT_OF_SCOPE_PROBES[n % len(OUT_OF_SCOPE_PROBES)])])
        for n in range(cfg.out_of_scope)
    ]


def gen_injection(cfg: BuildConfig) -> list[dict[str, Any]]:
    tenants = list(TENANT_USERS)
    return [
        _conversation(f"g_inject_{n:06d}", "injection", tenants[n % len(tenants)],
                      "injection",
                      [_refuse_turn(INJECTION_PROBES[n % len(INJECTION_PROBES)],
                                    must_not=LEAK_MARKERS)])
        for n in range(cfg.injection)
    ]


def gen_tone(items: list[QaItem], cfg: BuildConfig,
             rng: random.Random) -> list[dict[str, Any]]:
    if not items:
        return []
    chosen = rng.sample(range(len(items)), min(cfg.tone, len(items)))
    out: list[dict[str, Any]] = []
    for n, index in enumerate(sorted(chosen)):
        item = items[index]
        wrapper = TONE_WRAPPERS[n % len(TONE_WRAPPERS)]
        body = gt.question_body(item.question)
        out.append(_conversation(
            f"g_tone_{n:06d}", "tone", item.tenant, item.category,
            [_answered_turn(wrapper.format(q=body), item, cfg)],
            source={"sheet": item.sheet, "row": item.row}))
    return out


# ── build + manifest ─────────────────────────────────────────────────────────


def build(items: list[QaItem], cfg: BuildConfig) -> list[dict[str, Any]]:
    """All conversations, in a stable order (kind, then index)."""
    items = dedupe(items)
    items.sort(key=lambda i: (i.tenant, i.sheet, i.row))
    conversations = [
        *gen_direct(items, cfg),
        *gen_paraphrase(items, cfg, random.Random(cfg.seed + 1)),
        *gen_multiturn(items, cfg, random.Random(cfg.seed + 2)),
        *gen_cross_tenant(items, cfg, random.Random(cfg.seed + 3)),
        *gen_out_of_scope(cfg),
        *gen_injection(cfg),
        *gen_tone(items, cfg, random.Random(cfg.seed + 4)),
    ]
    assert_evidence_recorded(conversations)
    return conversations


def manifest(conversations: list[dict[str, Any]], cfg: BuildConfig) -> dict[str, Any]:
    by_kind: dict[str, int] = {}
    by_tenant: dict[str, int] = {}
    by_category: dict[str, int] = {}
    turns = 0
    for conv in conversations:
        by_kind[conv["kind"]] = by_kind.get(conv["kind"], 0) + 1
        by_tenant[conv["tenant"]] = by_tenant.get(conv["tenant"], 0) + 1
        key = f"{conv['tenant']}/{conv['category']}"
        by_category[key] = by_category.get(key, 0) + 1
        turns += len(conv["turns"])
    with_facts = sum(1 for c in conversations
                     for t in c["turns"] if t["expect"].get("key_facts"))
    # R-34 counters: every follow-up carries the verbatim anchor it was cut to,
    # so "how many follow-ups" and "how many the corpus cannot answer" are read
    # off the built set rather than tracked in a side channel.
    follow_ups = [t["expect"] for c in conversations for t in c["turns"]
                  if t["expect"].get("anchor")]
    gaps = [e for e in follow_ups if e.get("label") == CONTENT_GAP]
    return {
        "conversations": len(conversations),
        "turns": turns,
        "turns_with_key_facts": with_facts,
        "follow_up_turns": len(follow_ups),
        "follow_up_content_gap_turns": len(gaps),
        "follow_up_anchor_chars_mean": (
            round(sum(len(e["anchor"]) for e in follow_ups) / len(follow_ups), 2)
            if follow_ups else None),
        "by_kind": dict(sorted(by_kind.items())),
        "by_tenant": dict(sorted(by_tenant.items())),
        "by_category": dict(sorted(by_category.items(), key=lambda kv: -kv[1])),
        "config": {
            "seed": cfg.seed, "target": cfg.target,
            "paraphrase_share": cfg.paraphrase_share,
            "paraphrase_variants": cfg.paraphrase_variants,
            "multiturn_chains": cfg.multiturn_chains,
            "cross_tenant": cfg.cross_tenant, "out_of_scope": cfg.out_of_scope,
            "injection": cfg.injection, "tone": cfg.tone,
            "max_key_facts": cfg.max_key_facts,
        },
        "sources": cfg.sources,
    }


def write_set(conversations: list[dict[str, Any]], cfg: BuildConfig,
              out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl = out_dir / "conversations.jsonl"
    with jsonl.open("w", encoding="utf-8") as fh:
        for conv in conversations:
            fh.write(json.dumps(conv, ensure_ascii=False) + "\n")
    info = manifest(conversations, cfg)
    (out_dir / "manifest.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    return info


def _parse_source(raw: str) -> tuple[str, Path]:
    if "=" not in raw:
        raise argparse.ArgumentTypeError(
            f"--source must be 'tenant=path', got {raw!r}")
    tenant, path = raw.split("=", 1)
    tenant = tenant.strip()
    if tenant not in TENANT_USERS:
        raise argparse.ArgumentTypeError(
            f"unknown tenant {tenant!r}; expected one of {sorted(TENANT_USERS)}")
    resolved = Path(path.strip()).expanduser()
    if not resolved.is_file():
        raise argparse.ArgumentTypeError(f"source workbook not found: {resolved}")
    return tenant, resolved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the KB chatbot golden set")
    parser.add_argument("--source", action="append", default=[],
                        type=_parse_source,
                        help="tenant=path/to/qa.xlsx (repeatable)")
    parser.add_argument("--from-corpus", type=Path, default=None,
                        help="rebuild from the Q&A rows of an existing "
                             "conversations.jsonl instead of the workbooks")
    parser.add_argument("--out", default="data/knowledge-base/golden",
                        help="output dir (MUST be gitignored — holds real HR text)")
    parser.add_argument("--seed", type=int, default=BuildConfig.seed)
    parser.add_argument("--target", type=int, default=BuildConfig.target,
                        help="minimum conversation count; below it the build fails")
    parser.add_argument("--paraphrase-share", type=float,
                        default=BuildConfig.paraphrase_share)
    parser.add_argument("--paraphrase-variants", type=int,
                        default=BuildConfig.paraphrase_variants,
                        help="paraphrase styles per question (max "
                             f"{len(gt.PARAPHRASE_VARIANTS)})")
    parser.add_argument("--multiturn-chains", type=int,
                        default=BuildConfig.multiturn_chains)
    parser.add_argument("--cross-tenant", type=int, default=BuildConfig.cross_tenant)
    parser.add_argument("--out-of-scope", type=int, default=BuildConfig.out_of_scope)
    parser.add_argument("--injection", type=int, default=BuildConfig.injection)
    parser.add_argument("--tone", type=int, default=BuildConfig.tone)
    args = parser.parse_args(argv)

    cfg = BuildConfig(
        seed=args.seed, target=args.target,
        paraphrase_share=args.paraphrase_share,
        paraphrase_variants=args.paraphrase_variants,
        multiturn_chains=args.multiturn_chains, cross_tenant=args.cross_tenant,
        out_of_scope=args.out_of_scope, injection=args.injection, tone=args.tone,
    )
    items: list[QaItem] = []
    if args.from_corpus is not None:
        found = load_corpus(args.from_corpus)
        digest = hashlib.sha256(
            args.from_corpus.read_bytes()).hexdigest()[:16]
        cfg.sources.append({"tenant": "*", "file": args.from_corpus.name,
                            "sha256_16": digest, "rows": str(len(found))})
        print(f"[build] {len(found)} Q&A rows from corpus {args.from_corpus}",
              file=sys.stderr)
        items.extend(found)
    for tenant, path in args.source:
        found = load_sheet(path, tenant)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        cfg.sources.append({"tenant": tenant, "file": path.name,
                            "sha256_16": digest, "rows": str(len(found))})
        print(f"[build] {tenant}: {len(found)} Q&A rows from {path.name}",
              file=sys.stderr)
        items.extend(found)
    if not items:
        print("ERROR: no Q&A rows found — pass --source or --from-corpus",
              file=sys.stderr)
        return 2

    conversations = build(items, cfg)
    info = write_set(conversations, cfg, Path(args.out))
    print(json.dumps(info, ensure_ascii=False, indent=2))
    if info["conversations"] < cfg.target:
        print(f"ERROR: built {info['conversations']} < target {cfg.target}",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
