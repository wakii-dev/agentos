/**
 * Chẩn đoán của MỘT câu chưa trả lời (spec kb-learning-loop R-1) — `GET
 * /kb/unanswered/{id}/diagnosis`. Trace không chứa chữ (chỉ id, điểm, mã — redaction-safe
 * theo thiết kế) nên màn hiện mã/kết quả như dữ liệu, nhãn nhóm lấy từ từ vựng API trả.
 * Overlay dùng `Modal` chung (focus trap, Esc đóng — rules.md §3.7).
 */
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { kbLearningApi } from "@/lib/kbLearningApi";
import type { KbTurnDiagnosis, KbUnansweredGroupDef } from "@/lib/kbLearningTypes";
import { fmtDateTime } from "@/lib/format";
import { unansweredReasonLabel } from "@/lib/kbLabels";
import { groupLabel, learningErrorMessage, traceRerankLabel } from "@/lib/kbLearningLabels";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";

const num = (v: number | null | undefined, digits = 3) =>
  (v === null || v === undefined ? "—" : Number(v).toFixed(digits));
const ids = (v: number[] | null | undefined) => (v && v.length ? v.map((n) => `#${n}`).join(", ") : "—");
const yes = (v: boolean | null | undefined) => (v ? "có" : "không");

function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-xs">
      {items.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="font-mono text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      {children}
    </section>
  );
}

function TraceBody({ d }: { d: KbTurnDiagnosis }) {
  const hits = d.retrieval?.hits ?? [];
  return (
    <>
      <Section title="Các bước đã chạy">
        <p className="font-mono text-xs text-ink">{(d.stages ?? []).join(" → ") || "—"}</p>
      </Section>
      <Section title={`Kết quả truy xuất (${d.retrieval?.count ?? 0})`}>
        {hits.length === 0 ? <p className="text-xs text-muted">Không có kết quả nào.</p> : (
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-left text-xs">
              <caption className="sr-only">Các đoạn truy xuất được</caption>
              <thead className="bg-card-2 text-muted">
                <tr>
                  {["Đoạn", "Văn bản", "Điểm", "Vector", "Từ khoá", "Xếp hạng lại"].map((h) => (
                    <th key={h} scope="col" className="px-3 py-2 font-medium">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody className="font-mono">
                {hits.map((h, i) => (
                  <tr key={`${h.chunk_id ?? i}`} className="border-t border-line-soft">
                    <td className="px-3 py-1.5">#{h.chunk_id ?? "—"}</td>
                    <td className="px-3 py-1.5">#{h.document_id ?? "—"}</td>
                    <td className="px-3 py-1.5">{num(h.score)}</td>
                    <td className="px-3 py-1.5">{num(h.vector_score)}</td>
                    <td className="px-3 py-1.5">{yes(h.lexical)}</td>
                    <td className="px-3 py-1.5">{h.reranked ? num(h.rerank_score) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
      <Section title="Bằng chứng và cổng">
        <Facts items={[
          ["Đoạn được nhận", `${d.admission?.admitted ?? "—"} (${d.admission?.reason ?? "—"})`],
          ["Cổng bằng chứng", d.evidence_gate
            ? `điểm ${num(d.evidence_gate.top_score)} / ngưỡng ${num(d.evidence_gate.threshold)} · yếu: ${yes(d.evidence_gate.weak)}`
            : "—"],
          ["Soạn câu trả lời", d.compose ? `${d.compose.outcome ?? "—"}${d.compose.reason ? ` · ${d.compose.reason}` : ""}` : "—"],
          ["Hỏi lại", d.clarify ? `${d.clarify.kind ?? "—"} · ${d.clarify.options ?? 0} lựa chọn` : "—"],
          ["Mâu thuẫn chặn", `${ids(d.conflicts)} · văn bản ${ids(d.conflict_documents)}`],
          ["FAQ gần nhất", (d.faq?.nearest ?? []).map((f) => `#${f.id} (${num(f.sim, 2)})`).join(", ") || "—"],
        ]} />
      </Section>
      {d.coverage && (
        <Section title="Độ phủ từ chủ đề">
          <Facts items={Object.entries(d.coverage).map(([k, v]) => [k, v === null ? "—" : String(v)])} />
        </Section>
      )}
      <Section title="Thành phần và che dữ liệu">
        <Facts items={[
          ["Xếp hạng lại", traceRerankLabel(d.backends?.rerank_status ?? d.backends?.rerank)],
          ["Embedding", d.backends?.embedding ?? "—"],
          ["Câu hỏi không dấu", yes(d.query?.unaccented)],
          ["Che dữ liệu", d.redaction ? `${d.redaction.placeholders ?? 0} chỗ · ${(d.redaction.kinds ?? []).join(", ") || "—"}` : "—"],
        ]} />
      </Section>
    </>
  );
}

export function UnansweredDiagnosisDialog({ rowId, groups, onClose, onMarkCase }: {
  rowId: number;
  groups: readonly KbUnansweredGroupDef[];
  onClose: () => void;
  onMarkCase: () => void;
}) {
  const diag = useQuery({
    queryKey: ["kb", "unanswered", "diagnosis", rowId],
    queryFn: () => kbLearningApi.unansweredDiagnosis(rowId),
  });
  const row = diag.data;

  return (
    <Modal
      open size="lg" onClose={onClose} title={`Chẩn đoán câu #${rowId}`}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>Đóng</Button>
          <Button onClick={onMarkCase}>Đánh dấu ca kiểm</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {diag.isLoading && <Spinner label="Đang tải chẩn đoán…" />}
        {diag.isError && <ErrorNote message={learningErrorMessage(diag.error, "Không tải được chẩn đoán.")} />}
        {row && (
          <>
            <Facts items={[
              ["Nhóm nguyên nhân", groupLabel(row.diagnosis_group, groups)],
              ["Lý do", unansweredReasonLabel(row.reason)],
              ["Dừng ở bước", row.diagnosis?.stop?.stage ?? "—"],
              ["Tầng · kết luận", `${row.stopped_at_tier ?? "—"} · ${row.diagnosis?.stop?.verdict ?? "—"}`],
              ["Thời điểm", fmtDateTime(row.created_at)],
              ["Phiên bản", row.diagnosis_version ?? "—"],
            ]} />
            <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
              Chẩn đoán chỉ chứa mã, số hiệu và điểm — không lưu chữ của câu hỏi hay đoạn văn bản.
            </p>
            {row.diagnosis ? <TraceBody d={row.diagnosis} /> : (
              <p className="text-sm text-muted">Câu này được ghi trước khi có chẩn đoán — chưa có dữ liệu.</p>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
