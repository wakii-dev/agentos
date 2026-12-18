"""Open questions a design asks its reader, answered ON the spec page (spec
agentos-process-design-skill R-10, R-11).

Questions come from three places, each with an id that stays the same from one round to
the next (so an answer pasted back always lands on the question it answers):

* ``brief.questions`` — written by the agent while investigating (``Q-1`` …);
* derived from the design itself: specs that already talk about the workflow
  (``AUTO-SPEC``), a redesign that changes how the workflow starts (``AUTO-TRIGGER``), a
  changed rule without rule cases (``AUTO-RULE-<step>``), a tool field whose values nobody
  explained (``AUTO-FIELD-<n>``), a conclusion no step of the draft produces
  (``AUTO-OUTCOME-<code>``), a new approval step while no conclusion says what a "no" of
  the approver gives (``AUTO-REJECT-<step>``), an approval step whose role no workflow read
  from the tenant uses (``AUTO-ROLE-<step>``);
* every gap still ``unknown`` after the live catalog was applied (``GAP-<8 hex>`` of its
  layer + subject).

A question with an answer in ``brief.answers`` is DECIDED: shown with its answer, no longer
asked. The page lets the reader pick a proposal or type an answer; a block at the bottom
collects the answers as text to paste back in chat, ending with ONE machine line
``AGENTOS-ANSWERS {json}`` that ``apply_answers.py`` reads. Nothing is stored server-side
and nothing here approves anything (rule G1: approval stays ``approve spec <slug>``).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from _spec_common import E

MARKER = "AGENTOS-ANSWERS"
SOURCE_LABEL = {"brief": "cần chọn", "design": "từ thiết kế", "gap": "khoảng thiếu"}
DATA_ID = "agentos-questions"


def gap_id(gap: dict) -> str:
    digest = hashlib.sha1(f"{gap['layer']}|{gap['subject']}".encode()).hexdigest()[:8]
    return f"GAP-{digest}"


REJECTED = "rejected"  # ``outcomes[].ends``: the conclusion is an approver saying no
#: an answer to ``AUTO-TEST-<code>``: the agent then sets ``ends: rejected`` on the outcome
REJECT_OPTION = (
    "Kết luận này là người duyệt từ chối ở bước duyệt: lượt chạy thử dừng ở đó, không có "
    "trường kết luận (vẫn cần ghi đầu vào của lượt chạy)"
)


def tested(outcome: dict) -> bool:
    """The outcome has its test case: inputs, and where the run shows the conclusion (an
    outcome that ``ends`` rejected shows it in the run's own outcome)."""
    return "test_inputs" in outcome and bool(
        outcome.get("expect") or outcome.get("ends") == REJECTED
    )


def _is_approval(step: dict) -> bool:
    return step.get("type") == "approval" or bool(step.get("approver_role"))


def unproduced(outcome: dict, draft_steps: list[dict]) -> str | None:
    """Why no step of the draft can produce this conclusion, or ``None`` (review #3320
    P1-4): it ``ends`` rejected but the draft has no approval, or ``expect`` names a step
    the draft does not have. An outcome without ``expect`` yet is asked by ``AUTO-TEST``."""
    if outcome.get("ends") == REJECTED:
        if any(_is_approval(s) for s in draft_steps):
            return None
        return "kết luận này là người duyệt từ chối, nhưng bản nháp không có bước duyệt nào"
    if outcome.get("expect"):
        step = outcome["expect"].split(".")[0]
        if any(s.get("id") == step for s in draft_steps):
            return None
        return f"chỗ đọc kết luận trỏ tới bước {step}, bản nháp không có bước này"
    return None


def collect(
    brief: dict,
    *,
    unknown: list[dict],
    related: list[str] | None,
    shipped_triggers: list[str] | None,
    ask_tests: bool = False,
    rule_steps: list[str] | None = None,
    draft_steps: list[dict] | None = None,
    known_roles: set[str] | None = None,
) -> list[dict]:
    """Every question of this round, in order: the agent's, then derived ones, then gaps.
    ``ask_tests`` (the plan page, R-18): one ``AUTO-TEST-<code>`` per outcome without its
    test case (``test_inputs`` + ``expect``) — the draft is published only after a test run
    of each conclusion passes, and the inputs are the user's choice. ``rule_steps`` (R-20): the
    steps whose rule changed and that no ``rule_cases`` entry covers. ``draft_steps`` (the
    plan page): the steps of the draft, to ask about a conclusion none of them produces.
    ``known_roles`` (the plan page): the approver roles the workflows read from the tenant
    use; an approval step of the brief with another role is asked about, because AgentOS
    enforces only its own roles — any other label lets everyone who may decide approvals
    decide this one, and the dry run does not say so (review #3320 P1-5)."""
    out = [
        {
            "id": q["id"],
            "text": q["text"],
            "why": q.get("why") or "",
            "options": list(q.get("options") or []),
            "default": q.get("default"),
            "source": "brief",
        }
        for q in brief.get("questions") or []
    ]
    if related:
        own = f"docs/specs/{brief['slug']}.html"
        out.append(
            {
                "id": "AUTO-SPEC",
                "source": "design",
                "text": f"{brief['wf_id']} đã được nhắc trong spec {related[0]}"
                f"{' (và ' + str(len(related) - 1) + ' spec khác)' if len(related) > 1 else ''}."
                " Thiết kế này mở rộng spec đó hay dùng spec riêng?",
                "why": "Một workflow nên có một spec sở hữu; spec mới cho workflow đã có "
                "dễ làm hai nguồn sự thật.",
                "options": [f"Mở rộng {related[0]}", f"Dùng spec riêng {own}"],
                "default": f"Mở rộng {related[0]}",
            }
        )
    kind = (brief.get("trigger") or {}).get("kind")
    if brief.get("base") == "keep" and shipped_triggers and kind not in shipped_triggers:
        out.append(
            {
                "id": "AUTO-TRIGGER",
                "source": "design",
                "text": f"Bản đang chạy kích hoạt bằng {', '.join(shipped_triggers)}; brief "
                f"ghi {kind}. Đổi cách kích hoạt?",
                "why": "Bản nháp đang giữ cách kích hoạt của bản đang chạy.",
                "options": [f"Giữ {', '.join(shipped_triggers)}", f"Đổi sang {kind}"],
                "default": f"Giữ {', '.join(shipped_triggers)}",
            }
        )
    has_approval = any(_is_approval(s) for s in draft_steps or [])
    for o in brief.get("outcomes") or [] if draft_steps is not None else []:
        why = unproduced(o, draft_steps)
        if not why:
            continue
        out.append(
            {
                "id": f"AUTO-OUTCOME-{o['code']}",
                "source": "design",
                "text": f"Kết luận {o['code']} ({o['text']}): {why}. Bước nào tạo ra kết luận này?",
                "why": "Mỗi kết luận phải có một bước hoặc một nhánh tạo ra nó, nếu không "
                "quy trình không bao giờ trả lời được như vậy và ca chạy thử không thể đạt.",
                "options": ["Bỏ kết luận này khỏi thiết kế"],
                "default": None,
            }
        )
    no_reject = not any(o.get("ends") == REJECTED for o in brief.get("outcomes") or [])
    for s in brief.get("steps") or [] if draft_steps is not None and no_reject else []:
        if s.get("kind") != "approval":
            continue
        out.append(
            {
                "id": f"AUTO-REJECT-{s['id']}",
                "source": "design",
                "text": f"Bước duyệt {s['id']} ({s.get('title') or ''}): khi người duyệt "
                "KHÔNG đồng ý thì quy trình kết thúc thế nào?",
                "why": "Khi người duyệt từ chối, lượt chạy dừng ngay tại bước duyệt: không "
                "bước nào sau đó chạy. Chưa kết luận nào của thiết kế ứng với trường hợp "
                "này, nên chưa có ca chạy thử cho nó.",
                "options": [
                    "Dừng tại đó: thêm một kết luận «bị từ chối» (người yêu cầu thấy phiếu "
                    "bị từ chối kèm lý do)",
                    "Không cần kết luận riêng cho trường hợp từ chối",
                ],
                "default": None,
            }
        )
    for s in brief.get("steps") or [] if known_roles is not None else []:
        role = s.get("approver_role")
        if s.get("kind") != "approval" or not role or role in known_roles:
            continue
        out.append(
            {
                "id": f"AUTO-ROLE-{s['id']}",
                "source": "design",
                "text": f"Bước duyệt {s['id']} ({s.get('title') or ''}) ghi vai trò «{role}». "
                "Chưa quy trình nào đã đọc của chuỗi dùng vai trò này. Ai duyệt bước này?",
                "why": "AgentOS chỉ bắt buộc vai trò có trong danh sách vai trò của nền tảng. "
                "Một tên tự đặt không bị từ chối khi kiểm, nhưng lúc chạy thì ai có quyền "
                "duyệt cũng duyệt được bước này.",
                "options": [
                    *sorted(known_roles),
                    f"Giữ {role}: admin tenant đã xác nhận vai trò này có trên AgentOS",
                ],
                "default": None,
            }
        )
    for o in brief.get("outcomes") or [] if ask_tests else []:
        if tested(o):
            continue
        if o.get("ends") == REJECTED:
            out.append(
                {
                    "id": f"AUTO-TEST-{o['code']}",
                    "source": "design",
                    "text": f"Ca thử cho kết luận {o['code']} ({o['text']}): đầu vào của "
                    "lượt chạy sẽ bị người duyệt từ chối?",
                    "why": "Lượt chạy thử dừng ở bước duyệt; người dùng từ chối phiếu đó, và "
                    "ca đạt khi lượt chạy kết thúc là bị từ chối. Không bước nào sau bước "
                    "duyệt chạy, nên không ghi gì lên hệ thống thật.",
                    "options": [],
                    "default": None,
                }
            )
            continue
        out.append(
            {
                "id": f"AUTO-TEST-{o['code']}",
                "source": "design",
                "text": f"Ca thử cho kết luận {o['code']} ({o['text']}): đầu vào? "
                "Và kết quả chạy ghi kết luận ở đâu (bước.trường)?",
                "why": "Bản nháp chỉ được đưa lên chạy thật khi mỗi kết luận có một lượt chạy "
                "thử đạt trên CI. Ghi đầu vào của lượt chạy (theo ô nhập của quy trình, ví "
                "dụ lấy từ một lượt chạy trước của quy trình mẫu) và chỗ đọc kết luận, ví dụ "
                "s05_decide.conclusion.",
                "options": [REJECT_OPTION] if has_approval else [],
                "default": None,
            }
        )
    for f in brief.get("fields") or []:
        if f.get("values"):
            continue
        digest = hashlib.sha1(f"{f['tool']}|{f['field']}".encode()).hexdigest()[:8]
        out.append(
            {
                "id": f"AUTO-FIELD-{digest}",
                "source": "design",
                "text": f"Trường {f['field']} ({f['tool']}) có những giá trị nào, mỗi giá trị "
                "nghĩa là gì?",
                "why": "Luật dựa vào trường này. Nói rõ cả ba trường hợp: không có giá trị "
                "(null), để trống và false, vì mỗi trường hợp có thể cho kết quả khác nhau.",
                "options": [],
                "default": None,
            }
        )
    for step in rule_steps or []:
        out.append(
            {
                "id": f"AUTO-RULE-{step}",
                "source": "design",
                "text": f"Luật ở bước {step} đổi. Với từng trường hợp (kể cả trống, false và "
                "mã lạ), dòng có giá trị gì thì phải ra kết quả gì?",
                "why": "Lượt chạy có thể kết thúc đúng trong khi một nhánh của luật sai. Các "
                "trường hợp này được so với từng dòng thật của lượt chạy thử.",
                "options": ["Không cần: thay đổi này không làm đổi kết quả của dòng nào"],
                "default": None,
            }
        )
    for g in unknown:
        out.append(
            {
                "id": gap_id(g),
                "source": "gap",
                "text": f"Chưa xác định được {g['subject']} ({g['layer']}): đã có chưa?",
                "why": str(g.get("evidence") or ""),
                "options": ["Đã có, chạy được trên CI", "Chưa có — đặt hàng"],
                "default": None,
            }
        )
    answers = brief.get("answers") or {}
    for q in out:
        q["answer"] = answers.get(q["id"])
    return out


def open_count(questions: list[dict]) -> int:
    return sum(1 for q in questions if q.get("answer") in (None, ""))


def _decided_rows(questions: list[dict]) -> str:
    rows = "".join(
        f"<tr><td><code>{E(q['id'])}</code></td><td>{E(q['text'])}</td>"
        f"<td><b>{E(q['answer'])}</b></td></tr>"
        for q in questions
        if q.get("answer") not in (None, "")
    )
    return (
        (
            "<h3>Đã trả lời</h3><table><tr><th>ID</th><th>Câu hỏi</th><th>Quyết định</th></tr>"
            f"{rows}</table>"
        )
        if rows
        else ""
    )


def _card(q: dict) -> str:
    name = f"q-{E(q['id'])}"
    opts = "".join(
        f'<label class="opt"><input type="radio" name="{name}" value="{E(o)}"'
        f"{' checked' if o == q.get('default') else ''}> {E(o)}"
        f"{' <span class=muted>(đề xuất)</span>' if o == q.get('default') else ''}</label>"
        for o in q["options"]
    )
    return (
        f'<div class="q" data-qid="{E(q["id"])}"><div class="qh"><code>{E(q["id"])}</code> '
        f'<span class="tag">{E(SOURCE_LABEL[q["source"]])}'
        f'</span></div><p class="qt">{E(q["text"])}</p>'
        + (f'<p class="muted qw">{E(q["why"])}</p>' if q.get("why") else "")
        + opts
        + f'<label class="opt"><input type="radio" name="{name}" value="__other__"> Khác:</label>'
        '<textarea class="other" rows="2" '
        'placeholder="Chỉ dùng khi chọn «Khác»: gõ câu trả lời…"></textarea></div>'
    )


def section(questions: list[dict]) -> str:
    """§Open Questions body: the questions still open as answerable cards, then the
    decided ones."""
    open_qs = [q for q in questions if q.get("answer") in (None, "")]
    cards = "".join(_card(q) for q in open_qs)
    head = (
        f"<p>Còn <b>{len(open_qs)}</b> câu hỏi. Chọn đề xuất hoặc gõ câu trả lời; khối "
        '<a href="#answers">Gửi câu trả lời</a> ở cuối trang tự cập nhật.</p>'
        if open_qs
        else '<p class="ok">Không còn câu hỏi mở.</p>'
    )
    return head + cards + _decided_rows(questions)


def answers_block(slug: str, round_no: int, questions: list[dict]) -> str:
    """The bottom block + the questions as data + the script that fills the block."""
    data = json.dumps(
        [{"id": q["id"], "text": q["text"]} for q in questions if q.get("answer") in (None, "")],
        ensure_ascii=False,
    )
    data = data.replace("<", "\\u003c")  # never closes the script element
    meta = json.dumps({"slug": slug, "round": round_no}).replace("<", "\\u003c")
    return f"""
  <div class="card answers" id="answers">
    <h3>Gửi câu trả lời</h3>
    <p class="muted">Đã trả lời <b id="ans-count">0</b> câu. Copy khối dưới rồi gửi lại cho
      người (hoặc AI) đang lập kế hoạch này để làm lượt tiếp theo. Trang không gửi gì đi đâu.</p>
    <textarea id="ans-text" rows="8" readonly></textarea>
    <button type="button" id="ans-copy">Copy</button> <span id="ans-done" class="muted"></span>
  </div>
  <script type="application/json" id="{DATA_ID}">{data}</script>
  <script type="application/json" id="{DATA_ID}-meta">{meta}</script>
  <script>{_SCRIPT}</script>"""


_SCRIPT = """
(function () {
  var qs = JSON.parse(document.getElementById('agentos-questions').textContent);
  var meta = JSON.parse(document.getElementById('agentos-questions-meta').textContent);
  function answerOf(id) {
    var box = document.querySelector('.q[data-qid="' + id + '"]');
    if (!box) return null;
    var picked = box.querySelector('input[type=radio]:checked');
    if (!picked) return null;
    if (picked.value === '__other__') {
      var t = box.querySelector('textarea.other').value.trim();
      return t || null;
    }
    return picked.value;
  }
  function render() {
    var answers = {}, lines = ['Trả lời cho spec ' + meta.slug + ' (lượt ' + meta.round + '):'];
    qs.forEach(function (q) {
      var a = answerOf(q.id);
      if (a) { answers[q.id] = a; lines.push('- ' + q.id + ': ' + a.replace(/\\s+/g, ' ')); }
    });
    lines.push('AGENTOS-ANSWERS ' + JSON.stringify({slug: meta.slug, round: meta.round,
                                                    answers: answers}));
    document.getElementById('ans-text').value = lines.join('\\n');
    document.getElementById('ans-count').textContent =
      Object.keys(answers).length + '/' + qs.length;
  }
  document.addEventListener('change', render);
  document.addEventListener('input', function (e) {
    if (e.target.classList.contains('other')) {
      var r = e.target.closest('.q').querySelector('input[value="__other__"]');
      if (r) r.checked = true;
      render();
    }
  });
  document.getElementById('ans-copy').addEventListener('click', function () {
    var box = document.getElementById('ans-text'), done = document.getElementById('ans-done');
    var ok = function () { done.textContent = 'Đã copy.'; };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(box.value).then(ok, function () {
        box.select(); document.execCommand('copy'); ok();
      });
    } else { box.select(); document.execCommand('copy'); ok(); }
  });
  render();
})();
"""


def parse(text: str) -> dict[str, Any]:
    """The ``AGENTOS-ANSWERS {json}`` line of a pasted block (the last one wins)."""
    found = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(MARKER + " "):
            found = line[len(MARKER) + 1 :]
    if found is None:
        raise ValueError(f"no '{MARKER} {{…}}' line in the pasted text")
    doc = json.loads(found)
    if not isinstance(doc, dict) or not isinstance(doc.get("answers"), dict):
        raise ValueError(f"{MARKER}: expected {{slug, round, answers: {{id: text}}}}")
    return doc


def page_questions(html: str) -> list[dict]:
    """The open questions a generated spec asked (its embedded data)."""
    start = html.find(f'<script type="application/json" id="{DATA_ID}">')
    if start < 0:
        raise ValueError("the spec has no question data (not a brief-mode spec?)")
    body = html[html.index(">", start) + 1 : html.index("</script>", start)]
    return json.loads(body)


__all__ = [
    "MARKER",
    "answers_block",
    "REJECTED",
    "collect",
    "gap_id",
    "open_count",
    "page_questions",
    "parse",
    "section",
    "tested",
    "unproduced",
]
