/**
 * So sánh bản gốc ↔ bản bị huỷ của một FAQ (spec kb-doc-faq-lifecycle R-20 "tab lịch sử
 * có so sánh bản huỷ", BR-14). Tô từ bớt (bản gốc) / từ thêm (bản bị huỷ) bằng diff theo
 * từ (LCS) — thuần hiển thị, không suy luận gì về chất lượng AI (số đó ở `cancel_edited_before`).
 */
import type { ReactNode } from "react";
import type { KbFaqRevision } from "@/lib/kbFaqTypes";

type Part = { text: string; kind: "same" | "del" | "ins" };

/** Diff theo từ (giữ khoảng trắng) — trả hai dãy cho hai cột. */
export function wordDiff(a: string, b: string): [Part[], Part[]] {
  const A = a.split(/(\s+)/);
  const B = b.split(/(\s+)/);
  const L: number[][] = Array.from({ length: A.length + 1 }, () => new Array<number>(B.length + 1).fill(0));
  for (let i = A.length - 1; i >= 0; i--) {
    for (let j = B.length - 1; j >= 0; j--) {
      L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    }
  }
  const left: Part[] = [];
  const right: Part[] = [];
  let i = 0;
  let j = 0;
  while (i < A.length && j < B.length) {
    if (A[i] === B[j]) {
      left.push({ text: A[i], kind: "same" });
      right.push({ text: B[j], kind: "same" });
      i++; j++;
    } else if (L[i + 1][j] >= L[i][j + 1]) {
      left.push({ text: A[i++], kind: "del" });
    } else {
      right.push({ text: B[j++], kind: "ins" });
    }
  }
  while (i < A.length) left.push({ text: A[i++], kind: "del" });
  while (j < B.length) right.push({ text: B[j++], kind: "ins" });
  return [left, right];
}

function render(parts: Part[]): ReactNode {
  return parts.map((p, k) => (p.kind === "same" ? <span key={k}>{p.text}</span>
    : p.kind === "del"
      ? <del key={k} className="rounded bg-status-err-bg text-status-err">{p.text}</del>
      : <ins key={k} className="rounded bg-status-ok-bg text-status-ok no-underline">{p.text}</ins>));
}

function Column({ title, q, a, tone }: { title: string; q: Part[]; a: Part[]; tone: string }) {
  return (
    <div className={`rounded-xl border p-3 text-sm ${tone}`}>
      <p className="text-xs text-muted">{title}</p>
      <p className="mt-2 text-xs font-semibold uppercase text-muted">Câu hỏi</p>
      <p className="text-ink">{render(q)}</p>
      <p className="mt-2 text-xs font-semibold uppercase text-muted">Câu trả lời</p>
      <p className="whitespace-pre-wrap text-ink">{render(a)}</p>
    </div>
  );
}

/** Đủ để so: chi tiết FAQ (`KbFaqRevision`) hay lịch sử (`KbFaqHistoryRevision`) đều khớp. */
export type FaqVersionLike = Pick<KbFaqRevision, "revision" | "question" | "answer"> & {
  edited_by: string | null;
};

export function FaqCompareView({ original, cancelled, editedBefore }: {
  original: FaqVersionLike;
  cancelled: FaqVersionLike;
  editedBefore: boolean | null | undefined;
}) {
  const [ql, qr] = wordDiff(original.question, cancelled.question);
  const [al, ar] = wordDiff(original.answer, cancelled.answer);
  return (
    <section aria-label="So sánh bản gốc và bản bị huỷ" className="flex flex-col gap-2">
      <h4 className="text-sm font-semibold text-ink">So sánh bản gốc và bản bị huỷ</h4>
      <div className="grid gap-2 md:grid-cols-2">
        <Column title={`Bản gốc ${original.revision} · ${original.edited_by || "—"}`} q={ql} a={al}
          tone="border-line" />
        <Column title={`Bản bị huỷ ${cancelled.revision} · ${cancelled.edited_by || "—"}`} q={qr} a={ar}
          tone="border-status-err" />
      </div>
      <p className="text-xs text-muted">
        {editedBefore == null ? "FAQ thêm lẻ — không so với bản AI."
          : editedBefore ? "Nội dung bị huỷ đã được người sửa so với bản AI sinh."
            : "Bản bị huỷ là nguyên bản AI sinh."}
      </p>
    </section>
  );
}
