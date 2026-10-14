"""Deterministic relational / multi-hop labeler for the KB golden set (R-8, T-8).

No LLM, no network: every label is a pure rule over the question text, so two
runs over the same ``conversations.jsonl`` are identical and the published share
is reproducible. The share answers **OQ-5** — whether the entity layer warrants
Apache AGE or stays on plain Postgres recursive CTEs (``kb-entity-layer`` spec).

    python -m services.runtime.ai.eval.kb_golden_relational \
        --golden data/knowledge-base/golden/conversations.jsonl \
        --sample 30 --seed 20261011

A turn is **relational** when the question asks about a relation *between
entities* — one of the closed predicates the entity layer models
(``kb-entity-layer`` §Design): ``belongs_to`` (thuộc), ``applies_to`` (áp dụng
cho ai / đơn vị nào), ``supersedes``/substitute (thay thế), ``amends`` (sửa
đổi), ``issued_by`` (ban hành), ``effective_from`` (hiệu lực), ``has_title``, or
a cross-entity ``comparison`` (so sánh / khác với). It is **multi_hop** when one
question chains ≥2 such relations ("… đơn vị đó áp dụng quy định nào") — exactly
the shape a 1–3 hop recursive CTE / graph walk serves (R-7).

**Precision over recall.** Rules are phrase-level on diacritic-folded text and
deliberately exclude the Vietnamese false friends a naive substring would catch:
``người phụ thuộc`` (a *tax dependent*, not belongs_to), a lone ``nếu … thì``
conditional (ordinary how-to phrasing, not a chained condition), ``áp dụng …
bao nhiêu lần`` (a *quantity*, not applies_to). The published share is therefore
a sound **lower bound** — the safe side for a gate that only green-lights more
infrastructure *above* a threshold.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from .kb_golden_text import strip_diacritics

#: OQ-5 lower bound: Apache AGE is only *considered* when the relational share
#: reaches 15–20% AND recursive CTEs prove insufficient. Below it ⇒ stay on
#: plain Postgres. One constant, documented, owned here (rules.md §6.3/§13).
AGE_SHARE_THRESHOLD = 0.15

DEFAULT_GOLDEN = "data/knowledge-base/golden/conversations.jsonl"
DEFAULT_SEED = 20261011
DEFAULT_SAMPLE = 30


def _fold(text: str) -> str:
    """ASCII-fold + lowercase, so a rule matches no-diacritic paraphrases too."""
    return strip_diacritics(text or "").lower()


# ── predicate detectors (all operate on folded text) ─────────────────────────
# Organisation nouns that make ``thuộc`` an entity-belongs question rather than
# ``thuộc diện`` / ``thuộc trường hợp`` (falls-under-a-category, not an entity).
_ORG = (
    r"(?:don vi|bo phan|phong ban|khoi|trung tam|chi nhanh|cua hang|nha thuoc|tttc)"
)

#: belongs_to — "thuộc đơn vị nào", "trực thuộc trung tâm". The two lookbehinds
#: drop "phụ thuộc" (dependent) and "lệ thuộc" (reliant); "trực thuộc" is kept
#: (it IS belongs_to).
_BELONGS = re.compile(rf"(?<!phu )(?<!le )thuoc (?:ve )?{_ORG}")

#: applies_to — requires the target preposition, which is what separates a real
#: "applies to whom/which unit" from "được áp dụng ưu đãi … bao nhiêu lần".
_APPLIES = re.compile(r"ap dung (?:cho|voi|doi voi|tai|o)\b")

#: supersede / substitute — "thay thế" is noisy, so it only counts next to a
#: document/paper noun and never as "tuyển (mới) thay thế nhân sự".
_SUPERSEDE = re.compile(r"thay the\b")
_SUPERSEDE_DOC = re.compile(
    r"giay to|ho so|bang cap|van ban|quy dinh|quyet dinh|chung tu|hop dong"
    r"|so ho khau|\bthe\b|\bso\b"
)
_SUPERSEDE_HIRE = re.compile(r"tuyen (?:moi[^.]*)?thay the|tuyen thay the")

#: amends — "sửa đổi/bổ sung" a document. (0 in the current golden; kept generic.)
_AMEND = re.compile(r"sua doi\b")

#: issued_by — only the interrogative forms ("do ai ban hành", "ban hành bởi"),
#: not a statement that merely contains "ban hành".
_ISSUED = re.compile(r"do ai ban hanh|ai ban hanh|ban hanh boi|do .{0,40} ban hanh")

#: effective_from — "có hiệu lực từ", "hiệu lực từ ngày nào", "khi nào có hiệu lực".
_EFFECTIVE = re.compile(
    r"co hieu luc tu|hieu luc tu (?:ngay |khi )?nao|khi nao .{0,30}hieu luc"
)

#: has_title — "đơn vị có những chức danh nào", "gồm chức danh gì".
_HAS_TITLE = re.compile(
    r"co (?:nhung |bao nhieu )?chuc danh (?:nao|gi)|gom (?:nhung )?chuc danh"
)

#: comparison across entities — "so sánh", "khác nhau", "khác với" (A vs B).
#: Bare "giữa" is excluded on purpose ("giữa năm" = mid-year, not "between").
_COMPARE = re.compile(r"so sanh|khac nhau|khac gi\b|khac biet|khac so voi|\bkhac voi\b")

#: Anaphora to an already-named entity, the hinge of a chained question
#: ("… đơn vị đó áp dụng quy định nào", "… văn bản đó thay thế …").
_ANAPHORA = re.compile(
    r"(?:don vi|bo phan|phong ban|khoi|van ban|quy dinh|quyet dinh|truong hop"
    r"|che do|chuc danh) (?:do|nay|ay)\b"
)


def relational_predicates(text: str) -> tuple[str, ...]:
    """Closed-predicate families the question touches, in a stable order.

    Empty ⇒ not relational. Each family is reported at most once, so the length
    is the number of *distinct* relations the question asks about — the signal
    multi_hop keys off.
    """
    f = _fold(text)
    hits: list[str] = []
    if _BELONGS.search(f):
        hits.append("belongs_to")
    if _APPLIES.search(f):
        hits.append("applies_to")
    if _SUPERSEDE.search(f) and _SUPERSEDE_DOC.search(f) and not _SUPERSEDE_HIRE.search(f):
        hits.append("supersedes")
    if _AMEND.search(f):
        hits.append("amends")
    if _ISSUED.search(f):
        hits.append("issued_by")
    if _EFFECTIVE.search(f):
        hits.append("effective_from")
    if _HAS_TITLE.search(f):
        hits.append("has_title")
    if _COMPARE.search(f):
        hits.append("comparison")
    return tuple(hits)


@dataclass(frozen=True)
class TurnLabel:
    """Label of one golden turn's question."""

    relational: bool
    multi_hop: bool
    predicates: tuple[str, ...]


def label_question(text: str) -> TurnLabel:
    """Deterministic relational / multi_hop label for one question.

    multi_hop ⊆ relational: a question is multi-hop when it names ≥2 distinct
    relations, OR one relation plus an anaphoric reference to another entity (the
    second hop is implicit — "… đơn vị *đó* áp dụng …").
    """
    predicates = relational_predicates(text)
    relational = bool(predicates)
    multi_hop = relational and (
        len(predicates) >= 2 or bool(_ANAPHORA.search(_fold(text)))
    )
    return TurnLabel(relational=relational, multi_hop=multi_hop, predicates=predicates)


# ── corpus iteration + summary ───────────────────────────────────────────────


@dataclass(frozen=True)
class LabeledTurn:
    conversation_id: str
    kind: str
    turn_index: int
    question: str
    label: TurnLabel


def iter_labeled(path: Path) -> Iterator[LabeledTurn]:
    """Every turn of ``conversations.jsonl`` with its deterministic label."""
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            conv = json.loads(line)
            kind = str(conv.get("kind", "?"))
            cid = str(conv.get("id", "?"))
            for index, turn in enumerate(conv.get("turns", [])):
                question = str(turn.get("user", ""))
                yield LabeledTurn(cid, kind, index, question, label_question(question))


def _share(part: int, whole: int) -> float:
    return (part / whole) if whole else 0.0


def summarize(turns: list[LabeledTurn]) -> dict[str, Any]:
    """Overall + by-kind relational / multi_hop shares (turn-level)."""
    total = len(turns)
    relational = sum(1 for t in turns if t.label.relational)
    multi_hop = sum(1 for t in turns if t.label.multi_hop)
    predicate_counts: dict[str, int] = {}
    by_kind: dict[str, dict[str, Any]] = {}
    for t in turns:
        bucket = by_kind.setdefault(
            t.kind, {"total": 0, "relational": 0, "multi_hop": 0})
        bucket["total"] += 1
        if t.label.relational:
            bucket["relational"] += 1
            for pred in t.label.predicates:
                predicate_counts[pred] = predicate_counts.get(pred, 0) + 1
        if t.label.multi_hop:
            bucket["multi_hop"] += 1
    for bucket in by_kind.values():
        bucket["relational_share"] = round(_share(bucket["relational"], bucket["total"]), 4)
        bucket["multi_hop_share"] = round(_share(bucket["multi_hop"], bucket["total"]), 4)
    return {
        "turns": total,
        "relational": relational,
        "multi_hop": multi_hop,
        "relational_share": round(_share(relational, total), 4),
        "multi_hop_share": round(_share(multi_hop, total), 4),
        "by_kind": dict(sorted(by_kind.items())),
        "by_predicate": dict(sorted(predicate_counts.items(), key=lambda kv: -kv[1])),
    }


def age_decision(relational_share: float, multi_hop_share: float) -> dict[str, Any]:
    """OQ-5 gate: ``stay_pg`` below the threshold, else ``consider`` (and the
    CTE-sufficiency check still has to fail before AGE is adopted)."""
    consider = relational_share >= AGE_SHARE_THRESHOLD
    if consider:
        reason = (
            f"relational share {relational_share:.1%} ≥ {AGE_SHARE_THRESHOLD:.0%} — "
            "consider AGE ONLY if recursive CTE depth/latency also proves "
            "insufficient AND AGE 1.7 is verified on PG 16.4."
        )
    else:
        reason = (
            f"relational share {relational_share:.1%} < {AGE_SHARE_THRESHOLD:.0%} "
            f"(multi_hop {multi_hop_share:.1%}) — stay on plain Postgres recursive "
            "CTEs; AGE's operational cost is not warranted."
        )
    return {
        "decision": "consider" if consider else "stay_pg",
        "threshold": AGE_SHARE_THRESHOLD,
        "reason": reason,
    }


def sample_examples(turns: list[LabeledTurn], n: int, seed: int) -> list[dict[str, Any]]:
    """Up to ``n`` distinct relational questions for a human precision review.

    Deduped by folded question so the reviewer sees distinct questions rather
    than N paraphrases of the same one; sampled with a fixed seed so the review
    set is reproducible. Sorted output keeps the report stable.
    """
    positives = [t for t in turns if t.label.relational]
    distinct: dict[str, LabeledTurn] = {}
    for t in sorted(positives, key=lambda x: x.conversation_id):
        distinct.setdefault(_fold(t.question), t)
    pool = list(distinct.values())
    picked = pool if len(pool) <= n else random.Random(seed).sample(pool, n)
    picked.sort(key=lambda t: (not t.label.multi_hop, t.label.predicates, t.conversation_id))
    return [
        {
            "conversation_id": t.conversation_id,
            "kind": t.kind,
            "predicates": list(t.label.predicates),
            "multi_hop": t.label.multi_hop,
            "question": t.question,
        }
        for t in picked
    ]


def build_report(turns: list[LabeledTurn], *, sample: int, seed: int) -> dict[str, Any]:
    summary = summarize(turns)
    return {
        "summary": summary,
        "age_gate": age_decision(summary["relational_share"], summary["multi_hop_share"]),
        "sample": sample_examples(turns, sample, seed),
    }


# ── CLI ──────────────────────────────────────────────────────────────────────


def _print_report(report: dict[str, Any]) -> None:
    s = report["summary"]
    print("── KB golden relational / multi_hop labels (deterministic) ──")
    print(f"turns              : {s['turns']}")
    print(f"relational         : {s['relational']}  ({s['relational_share']:.2%})")
    print(f"multi_hop          : {s['multi_hop']}  ({s['multi_hop_share']:.2%})")
    print(f"by predicate       : {s['by_predicate'] or '—'}")
    print("\nby kind            :  rel / total (share)   | multi_hop")
    for kind, b in s["by_kind"].items():
        print(f"  {kind:<13}: {b['relational']:>4} / {b['total']:<5} "
              f"({b['relational_share']:.2%})   | {b['multi_hop']}")
    gate = report["age_gate"]
    print(f"\nAGE gate (OQ-5)    : {gate['decision'].upper()}")
    print(f"  {gate['reason']}")
    print(f"\nsample for review  : {len(report['sample'])} distinct relational question(s)")
    for ex in report["sample"]:
        flag = " [multi_hop]" if ex["multi_hop"] else ""
        preds = ",".join(ex["predicates"])
        print(f"  · ({ex['kind']}/{preds}){flag} {ex['question'][:120]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Label KB golden turns relational/multi_hop (deterministic, R-8/T-8)")
    parser.add_argument("--golden", default=DEFAULT_GOLDEN,
                        help=f"path to conversations.jsonl (default: {DEFAULT_GOLDEN})")
    parser.add_argument("--sample", type=int, default=DEFAULT_SAMPLE,
                        help="distinct relational examples to print for review")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--json", default=None,
                        help="also write the full report (incl. shares) to this path")
    args = parser.parse_args(argv)

    path = Path(args.golden).expanduser()
    if not path.is_file():
        print(f"ERROR: golden file not found: {path}", file=sys.stderr)
        return 2
    turns = list(iter_labeled(path))
    if not turns:
        print(f"ERROR: no turns in {path}", file=sys.stderr)
        return 1
    report = build_report(turns, sample=args.sample, seed=args.seed)
    _print_report(report)
    if args.json:
        Path(args.json).expanduser().write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n[wrote] {args.json}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
