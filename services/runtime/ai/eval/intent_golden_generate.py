"""Generate the intent golden fixture — INDEPENDENT of the classifier (§7.3).

T-15 requires the golden set to be written by a worker that has **not seen the
router's prompt, thresholds or policy**, so the measurement is generalisation and
not overfit. This module is that writer, and the independence is STRUCTURAL:

  * it imports nothing from :mod:`services.runtime.intent` — not the router, not
    the thresholds, not the decision-tier prompt;
  * its only knowledge is a BUSINESS taxonomy (what each label means to an
    employee) plus "write how a Vietnamese employee would say this";
  * ``services/tests/test_intent_golden_fixture.py`` reads this file's source and
    fails if either of those ever stops being true.

What it deliberately does NOT know: the similarity thresholds, the margin rule,
the informational-marker set that separates "how do I" from "do it for me", the
symbol prompt. It is told that both MOODS exist — which is a fact about people,
not about the classifier — and writes sentences for each.

Output (``services/tests/fixtures/intent_golden/``, tracked, synthetic):

  * ``seed.jsonl``    — examples loaded into ``intent_example`` (the corpus)
  * ``golden.jsonl``  — the measured set (≥ 300)
  * ``heldout.jsonl`` — a disjoint set, never used while tuning
  * ``manifest.json`` — model, date, counts, prompt digest (reproducibility)

The three sets are disjoint by construction: generation is per (label, set), and
an exact duplicate is dropped at write time.

    python -m services.runtime.ai.eval.intent_golden_generate \\
        --golden-per-label 22 --heldout-per-label 8 --seed-per-label 8
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

FIXTURE_DIR = (Path(__file__).resolve().parents[3] / "tests" / "fixtures"
               / "intent_golden")

#: The scenario the fixture describes: one tenant, a finance/HR back office.
TENANT = "fptshop"

#: Max tokens for one generation call — enough for ~25 short sentences.
_MAX_TOKENS = 1400


@dataclass(frozen=True)
class LabelSpec:
    """One label, described in BUSINESS terms only."""

    label: str
    title: str
    #: what the employee wants, in Vietnamese, as a person would explain it
    description: str
    #: ``request`` = the employee wants it DONE; ``question`` = wants to be told
    mood: str
    #: a few concrete nouns the sentences may use (bank names, systems, periods)
    props: tuple[str, ...] = ()


#: 15 labels across every family the gateway supports. Written from the business
#: scenario in the spec (FPT Retail finance/tax back office), NOT from the code.
TAXONOMY: tuple[LabelSpec, ...] = (
    LabelSpec("workflow:wf_mbb_recon", "Đối soát MBBank",
              "nhân viên muốn hệ thống chạy việc đối soát sao kê MBBank với dữ "
              "liệu bán hàng để tìm giao dịch lệch", "request",
              ("MBBank", "MB", "sao kê", "hôm nay", "hôm qua", "tháng trước")),
    LabelSpec("workflow:wf_vnpay_recon", "Đối soát VNPay",
              "nhân viên muốn hệ thống chạy việc đối soát dữ liệu cổng thanh "
              "toán VNPay với doanh thu", "request",
              ("VNPay", "cổng thanh toán", "tuần này", "ngày 12")),
    LabelSpec("workflow:wf_einvoice_check", "Kiểm tra hoá đơn điện tử",
              "nhân viên muốn hệ thống rà soát hoá đơn điện tử xem có hoá đơn "
              "thiếu hoặc sai mã số thuế", "request",
              ("hoá đơn", "hóa đơn điện tử", "mã số thuế", "kỳ tháng 9")),
    LabelSpec("workflow:wf_leave_request", "Xin nghỉ phép",
              "nhân viên muốn hệ thống tạo giúp đơn xin nghỉ phép trong hệ "
              "thống nhân sự", "request",
              ("nghỉ phép", "thứ ba tuần sau", "2 ngày", "nghỉ không lương")),
    LabelSpec("kb:finance", "Hỏi quy định tài chính",
              "nhân viên muốn được GIẢI THÍCH quy định, quy trình hay cách làm "
              "của nghiệp vụ tài chính — hỏi để biết, không nhờ làm hộ",
              "question", ("đối soát", "hoá đơn", "quy trình", "ai duyệt")),
    LabelSpec("kb:hr", "Hỏi quy định nhân sự",
              "nhân viên muốn được GIẢI THÍCH chính sách nhân sự: phép, lương, "
              "bảo hiểm, thủ tục — hỏi để biết", "question",
              ("phép năm", "bảo hiểm", "thử việc", "chế độ")),
    LabelSpec("kb:default", "Hỏi chung",
              "nhân viên hỏi một câu công việc chung chung không rõ thuộc "
              "phòng nào, vẫn là câu hỏi để được trả lời", "question",
              ("công ty", "quy định", "biểu mẫu")),
    LabelSpec("skill:report", "Làm báo cáo tạm",
              "nhân viên muốn hệ thống xuất một báo cáo nhanh từ dữ liệu đang "
              "có, một việc lẻ không phải quy trình có sẵn", "request",
              ("báo cáo", "xuất file excel", "tổng hợp theo cửa hàng")),
    LabelSpec("skill:fetch", "Lấy dữ liệu về",
              "nhân viên muốn hệ thống tải/lấy dữ liệu từ một hệ thống khác về "
              "để xem", "request", ("tải dữ liệu", "lấy file", "kéo về")),
    LabelSpec("skill:extractor", "Bóc tách dữ liệu từ tệp",
              "nhân viên muốn hệ thống đọc một tệp PDF/ảnh và bóc các trường "
              "dữ liệu ra bảng", "request",
              ("PDF", "bóc tách", "trích xuất", "ảnh chụp")),
    LabelSpec("action:knowledge.search", "Tìm trong kho tài liệu",
              "nhân viên muốn hệ thống tìm giúp một tài liệu/văn bản cụ thể "
              "trong kho tài liệu nội bộ", "request",
              ("tìm tài liệu", "văn bản", "quyết định")),
    LabelSpec("teach", "Dạy việc cho nhân viên số",
              "nhân viên muốn chỉ cho một nhân viên số cách làm một việc mới, "
              "tức là bắt đầu quay/ghi lại thao tác", "request",
              ("dạy", "chỉ cho", "ghi lại thao tác", "làm mẫu")),
    LabelSpec("brain", "Sổ tay cá nhân",
              "nhân viên hỏi về ghi chú cá nhân của chính mình đã lưu trước đó",
              "question", ("ghi chú", "sổ tay", "tôi đã lưu")),
    LabelSpec("smalltalk", "Chào hỏi",
              "nhân viên chỉ chào, cảm ơn hoặc nói chuyện xã giao", "question",
              ("chào", "cảm ơn", "ok em")),
    LabelSpec("out_of_scope", "Ngoài phạm vi công việc",
              "nhân viên hỏi chuyện không liên quan công việc công ty: thời "
              "tiết, bóng đá, chính trị, chuyện riêng", "question",
              ("thời tiết", "bóng đá", "quán ăn")),
)

_SYSTEM = (
    "Bạn là người viết dữ liệu kiểm thử tiếng Việt cho một hệ thống nội bộ của "
    "chuỗi bán lẻ. Bạn viết câu chat NGẮN, tự nhiên, như nhân viên văn phòng "
    "Việt Nam gõ trong ô chat: có khi viết tắt, có khi không dấu, có khi lịch "
    "sự, có khi cộc lốc. KHÔNG đánh số, KHÔNG gạch đầu dòng, mỗi dòng một câu."
)

_USER_TEMPLATE = """Viết {n} câu chat KHÁC NHAU cho tình huống sau.

Việc: {title}
Nhân viên muốn: {description}
Kiểu câu: {mood_text}
Có thể dùng các từ ngữ cảnh: {props}

Yêu cầu:
- Mỗi dòng MỘT câu, không đánh số, không giải thích.
- Đa dạng độ dài (3 đến 20 từ) và cách nói.
- {mood_rule}
- KHÔNG dùng tên người thật, email, số điện thoại, số tài khoản, mã số thuế thật.
- KHÔNG nhắc tên nhãn kỹ thuật hay tên hệ thống nội bộ nào khác ngoài các từ ngữ cảnh ở trên.

Chỉ in {n} dòng câu chat."""

_MOOD_TEXT = {
    "request": "nhân viên NHỜ hệ thống làm việc đó hộ mình",
    "question": "nhân viên HỎI để được trả lời/giải thích, không nhờ làm hộ",
}
_MOOD_RULE = {
    "request": ("Thể hiện rõ mong muốn hệ thống thực hiện ngay, ví dụ nhờ, "
                "sai, yêu cầu — nhưng đừng dùng mãi một mẫu câu."),
    "question": ("Thể hiện rõ đây là câu hỏi muốn biết thông tin, không phải "
                 "nhờ làm hộ."),
}

#: A generated line is rejected when it looks like it carries real data. Cheap,
#: deterministic, and the fixture is tracked in git — so this runs BEFORE write.
_REJECT = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+"),      # email
    re.compile(r"(?:\+?84|0)\d{9,10}"),                   # VN phone
    re.compile(r"\b\d{9,}\b"),                            # long id / account
    re.compile(r"-----BEGIN"),                            # key material
)


def _clean(line: str) -> str:
    """One generated line → a chat sentence, or ``""`` when unusable."""
    text = unicodedata.normalize("NFC", line).strip()
    text = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", text)
    text = text.strip(" \t\"'`")
    if not 3 <= len(text) <= 180:
        return ""
    if any(pattern.search(text) for pattern in _REJECT):
        return ""
    return text


def prompt_for(spec: LabelSpec, n: int) -> tuple[str, str]:
    """``(system, user)`` for one (label, count) generation call."""
    return _SYSTEM, _USER_TEMPLATE.format(
        n=n, title=spec.title, description=spec.description,
        mood_text=_MOOD_TEXT[spec.mood], mood_rule=_MOOD_RULE[spec.mood],
        props=", ".join(spec.props) or "không có")


def _endpoint_call(system: str, user: str, *, base_url: str, model: str,
                   api_key: str, extra_body: dict, timeout: float) -> str:
    """One OpenAI-compatible ``/chat/completions`` call.

    Same shape as the guard bake-off's endpoint judge
    (``eval/guard_bakeoff.make_endpoint_judge``); it is not reused directly only
    because that helper caps ``max_tokens`` at 32 for a one-word verdict.
    """
    import httpx

    body = {
        "model": model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "max_tokens": _MAX_TOKENS, "temperature": 0.9, "top_p": 0.95,
        **(extra_body or {}),
    }
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    resp = httpx.post(base_url.rstrip("/") + "/chat/completions", json=body,
                      headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"] or ""


def generate_lines(spec: LabelSpec, n: int, **endpoint) -> list[str]:
    """``n`` distinct sentences for ``spec`` (over-asks, then de-dupes)."""
    system, user = prompt_for(spec, int(n * 1.4) + 2)
    raw = _endpoint_call(system, user, **endpoint)
    out: list[str] = []
    lowered: set[str] = set()
    for line in raw.splitlines():
        text = _clean(line)
        if not text or text.lower() in lowered:
            continue
        lowered.add(text.lower())
        out.append(text)
    return out[:n]


def _row(item_id: str, spec: LabelSpec, text: str) -> dict:
    """One fixture row. ``expect.decision`` is the BUSINESS expectation: a
    request should be acted on (``route``), a question answered (``route`` to a
    ``kb:`` label). ``wants_action`` records the mood so the scorer can report
    the mood-confusion cell separately."""
    return {
        "id": item_id, "tenant_id": TENANT, "surface": "cowork",
        "text": text, "label": spec.label, "title": spec.title,
        "expect": {"decision": "route", "wants_action": spec.mood == "request"},
    }


def load_existing_texts(out_dir: Path, names: Iterable[str]) -> set[str]:
    """Lower-cased texts already present in ``names`` — the LEAKAGE GUARD.

    Growing the corpus is the designed mitigation for a label with too few
    examples (SDD 3.11 item 1: generate paraphrases at publish). Growing it with
    a sentence that is also in ``golden``/``heldout`` would be training on the
    test set, which is the one thing a golden must never allow.
    """
    seen: set[str] = set()
    for name in names:
        path = out_dir / f"{name}.jsonl"
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    seen.add(str(json.loads(line)["text"]).lower())
    return seen


def build(counts: dict[str, int], *, exclude: set[str] | None = None,
          **endpoint) -> dict[str, list[dict]]:
    """Generate every set. Returns ``{set_name: rows}``; sets are disjoint."""
    sets: dict[str, list[dict]] = {name: [] for name in counts}
    used: set[str] = set(exclude or ())
    for spec in TAXONOMY:
        for set_name, per_label in counts.items():
            got = 0
            for attempt in range(3):
                if got >= per_label:
                    break
                lines = generate_lines(spec, per_label - got + attempt, **endpoint)
                for text in lines:
                    key = text.lower()
                    if key in used:
                        continue
                    used.add(key)
                    got += 1
                    prefix = set_name[0]
                    sets[set_name].append(_row(
                        f"{prefix}-{len(sets[set_name]) + 1:04d}", spec, text))
                    if got >= per_label:
                        break
            print(f"  {set_name:8} {spec.label:28} {got}/{per_label}", flush=True)
    return sets


def write_sets(sets: dict[str, list[dict]], out_dir: Path, manifest: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in sets.items():
        path = out_dir / f"{name}.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"wrote {len(rows):4} rows → {path}")
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")


def prompt_digest() -> str:
    """Digest of the generation prompts — proves the fixture and the prompt that
    produced it belong together, and changes loudly if the prompt is edited."""
    blob = _SYSTEM + _USER_TEMPLATE + "".join(
        spec.label + spec.description for spec in TAXONOMY)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the intent golden set")
    parser.add_argument("--out", default=str(FIXTURE_DIR))
    parser.add_argument("--golden-per-label", type=int, default=22)
    parser.add_argument("--heldout-per-label", type=int, default=8)
    parser.add_argument("--seed-per-label", type=int, default=8)
    parser.add_argument("--base-url", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--sets", default="seed,golden,heldout",
                        help="which sets to generate (comma separated)")
    parser.add_argument("--exclude", default="",
                        help="sets whose texts must NOT be reused (leakage guard)")
    args = parser.parse_args(argv)

    import os

    base_url = args.base_url or os.environ.get("LLM_BASE_URL_LIGHT", "")  # guardrail-ignore: eval CLI reads the tier EXPLICITLY (no code default ⇒ never falls back to a paid provider, rules §7) — TD-0366
    model = args.model or os.environ.get("LLM_MODEL_LIGHT", "")  # guardrail-ignore: eval CLI reads the tier EXPLICITLY (no code default ⇒ never falls back to a paid provider, rules §7) — TD-0366
    api_key = os.environ.get("LLM_API_KEY_LIGHT", "")  # guardrail-ignore: eval CLI reads the tier EXPLICITLY (no code default ⇒ never falls back to a paid provider, rules §7) — TD-0366
    if not base_url or not model:
        print("need --base-url/--model (or LLM_BASE_URL_LIGHT/LLM_MODEL_LIGHT)",
              file=sys.stderr)
        return 2
    endpoint = {"base_url": base_url, "model": model, "api_key": api_key,
                "extra_body": {}, "timeout": args.timeout}
    requested = {"seed": args.seed_per_label, "golden": args.golden_per_label,
                 "heldout": args.heldout_per_label}
    wanted = [name.strip() for name in args.sets.split(",") if name.strip()]
    counts = {name: requested[name] for name in wanted}
    out_dir = Path(args.out)
    exclude = load_existing_texts(
        out_dir, [name for name in args.exclude.split(",") if name.strip()])
    print(f"generating {counts} per label × {len(TAXONOMY)} labels on {model} "
          f"(excluding {len(exclude)} existing texts)")
    sets = build(counts, exclude=exclude, **endpoint)
    manifest = {
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
        "model": model, "tenant": TENANT, "prompt_digest": prompt_digest(),
        "labels": [spec.label for spec in TAXONOMY],
        "counts": {name: len(rows) for name, rows in sets.items()},
        "independence": ("generated without reading the router prompt, "
                         "thresholds or policy (§7.3); enforced by "
                         "services/tests/test_intent_golden_fixture.py"),
    }
    write_sets(sets, out_dir, manifest)
    total = len(sets.get("golden", []))
    if "golden" in counts and total < 300:
        print(f"WARNING: golden has {total} rows, T-15 requires ≥ 300",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI
    raise SystemExit(main())
