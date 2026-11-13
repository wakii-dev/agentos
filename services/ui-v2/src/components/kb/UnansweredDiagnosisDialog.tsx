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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  yes: { id: "kb.unanswered-diagnosis-dialog.yes", defaultMessage: "có", description: "Giá trị có" },
  no: { id: "kb.unanswered-diagnosis-dialog.no", defaultMessage: "không", description: "Giá trị không" },
  stages: { id: "kb.unanswered-diagnosis-dialog.stages", defaultMessage: "Các bước đã chạy", description: "Tiêu đề mục" },
  retrieval: { id: "kb.unanswered-diagnosis-dialog.retrieval", defaultMessage: "Kết quả truy xuất ({n})", description: "Tiêu đề mục" },
  noHits: { id: "kb.unanswered-diagnosis-dialog.no-hits", defaultMessage: "Không có kết quả nào.", description: "Rỗng" },
  caption: { id: "kb.unanswered-diagnosis-dialog.caption", defaultMessage: "Các đoạn truy xuất được", description: "Caption" },
  colChunk: { id: "kb.unanswered-diagnosis-dialog.col-chunk", defaultMessage: "Đoạn", description: "Tiêu đề cột" },
  colDoc: { id: "kb.unanswered-diagnosis-dialog.col-doc", defaultMessage: "Văn bản", description: "Tiêu đề cột" },
  colScore: { id: "kb.unanswered-diagnosis-dialog.col-score", defaultMessage: "Điểm", description: "Tiêu đề cột" },
  colVector: { id: "kb.unanswered-diagnosis-dialog.col-vector", defaultMessage: "Vector", description: "Tiêu đề cột" },
  colKeyword: { id: "kb.unanswered-diagnosis-dialog.col-keyword", defaultMessage: "Từ khoá", description: "Tiêu đề cột" },
  colRerank: { id: "kb.unanswered-diagnosis-dialog.col-rerank", defaultMessage: "Xếp hạng lại", description: "Tiêu đề cột" },
  evidence: { id: "kb.unanswered-diagnosis-dialog.evidence", defaultMessage: "Bằng chứng và cổng", description: "Tiêu đề mục" },
  factAdmitted: { id: "kb.unanswered-diagnosis-dialog.fact-admitted", defaultMessage: "Đoạn được nhận", description: "Nhãn dòng chẩn đoán" },
  factEvidenceGate: { id: "kb.unanswered-diagnosis-dialog.fact-evidence-gate", defaultMessage: "Cổng bằng chứng", description: "Nhãn dòng chẩn đoán" },
  factCompose: { id: "kb.unanswered-diagnosis-dialog.fact-compose", defaultMessage: "Soạn câu trả lời", description: "Nhãn dòng chẩn đoán" },
  factClarify: { id: "kb.unanswered-diagnosis-dialog.fact-clarify", defaultMessage: "Hỏi lại", description: "Nhãn dòng chẩn đoán" },
  factConflicts: { id: "kb.unanswered-diagnosis-dialog.fact-conflicts", defaultMessage: "Mâu thuẫn chặn", description: "Nhãn dòng chẩn đoán" },
  factNearestFaq: { id: "kb.unanswered-diagnosis-dialog.fact-nearest-faq", defaultMessage: "FAQ gần nhất", description: "Nhãn dòng chẩn đoán" },
  factRerank: { id: "kb.unanswered-diagnosis-dialog.fact-rerank", defaultMessage: "Xếp hạng lại", description: "Nhãn dòng chẩn đoán" },
  factEmbedding: { id: "kb.unanswered-diagnosis-dialog.fact-embedding", defaultMessage: "Embedding", description: "Nhãn dòng chẩn đoán" },
  factUnaccented: { id: "kb.unanswered-diagnosis-dialog.fact-unaccented", defaultMessage: "Câu hỏi không dấu", description: "Nhãn dòng chẩn đoán" },
  factRedaction: { id: "kb.unanswered-diagnosis-dialog.fact-redaction", defaultMessage: "Che dữ liệu", description: "Nhãn dòng chẩn đoán" },
  factGroup: { id: "kb.unanswered-diagnosis-dialog.fact-group", defaultMessage: "Nhóm nguyên nhân", description: "Nhãn dòng chẩn đoán" },
  factReason: { id: "kb.unanswered-diagnosis-dialog.fact-reason", defaultMessage: "Lý do", description: "Nhãn dòng chẩn đoán" },
  factStopStage: { id: "kb.unanswered-diagnosis-dialog.fact-stop-stage", defaultMessage: "Dừng ở bước", description: "Nhãn dòng chẩn đoán" },
  factTierVerdict: { id: "kb.unanswered-diagnosis-dialog.fact-tier-verdict", defaultMessage: "Tầng · kết luận", description: "Nhãn dòng chẩn đoán" },
  factAt: { id: "kb.unanswered-diagnosis-dialog.fact-at", defaultMessage: "Thời điểm", description: "Nhãn dòng chẩn đoán" },
  factVersion: { id: "kb.unanswered-diagnosis-dialog.fact-version", defaultMessage: "Phiên bản", description: "Nhãn dòng chẩn đoán" },
  gateValue: { id: "kb.unanswered-diagnosis-dialog.gate-value", defaultMessage: "điểm {score} / ngưỡng {threshold} · yếu: {weak}", description: "Giá trị cổng bằng chứng" },
  clarifyValue: { id: "kb.unanswered-diagnosis-dialog.clarify-value", defaultMessage: "{kind} · {n} lựa chọn", description: "Giá trị hỏi lại" },
  conflictValue: { id: "kb.unanswered-diagnosis-dialog.conflict-value", defaultMessage: "{ids} · văn bản {docs}", description: "Giá trị mâu thuẫn" },
  coverage: { id: "kb.unanswered-diagnosis-dialog.coverage", defaultMessage: "Độ phủ từ chủ đề", description: "Tiêu đề mục" },
  components: { id: "kb.unanswered-diagnosis-dialog.components", defaultMessage: "Thành phần và che dữ liệu", description: "Tiêu đề mục" },
  redactionValue: { id: "kb.unanswered-diagnosis-dialog.redaction-value", defaultMessage: "{n} chỗ · {kinds}", description: "Giá trị che dữ liệu" },
  title: { id: "kb.unanswered-diagnosis-dialog.title", defaultMessage: "Chẩn đoán câu #{id}", description: "Tiêu đề hộp thoại" },
  close: { id: "kb.unanswered-diagnosis-dialog.close", defaultMessage: "Đóng", description: "Nút" },
  markCase: { id: "kb.unanswered-diagnosis-dialog.mark-case", defaultMessage: "Đánh dấu ca kiểm", description: "Nút" },
  loading: { id: "kb.unanswered-diagnosis-dialog.loading", defaultMessage: "Đang tải chẩn đoán…", description: "Spinner" },
  loadError: { id: "kb.unanswered-diagnosis-dialog.load-error", defaultMessage: "Không tải được chẩn đoán.", description: "Lỗi" },
  privacy: { id: "kb.unanswered-diagnosis-dialog.privacy", defaultMessage: "Chẩn đoán chỉ chứa mã, số hiệu và điểm — không lưu chữ của câu hỏi hay đoạn văn bản.", description: "Ghi chú riêng tư" },
  noDiag: { id: "kb.unanswered-diagnosis-dialog.no-diag", defaultMessage: "Câu này được ghi trước khi có chẩn đoán — chưa có dữ liệu.", description: "Không có chẩn đoán" },
});

const num = (v: number | null | undefined, digits = 3) =>
  (v === null || v === undefined ? "—" : Number(v).toFixed(digits));
const ids = (v: number[] | null | undefined) => (v && v.length ? v.map((n) => `#${n}`).join(", ") : "—");
const yes = (v: boolean | null | undefined) => (v ? t(MSG.yes) : t(MSG.no));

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
      <Section title={t(MSG.stages)}>
        <p className="font-mono text-xs text-ink">{(d.stages ?? []).join(" → ") || "—"}</p>
      </Section>
      <Section title={t(MSG.retrieval, { n: d.retrieval?.count ?? 0 })}>
        {hits.length === 0 ? <p className="text-xs text-muted">{t(MSG.noHits)}</p> : (
          <div className="scrollbar-ui overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-left text-xs">
              <caption className="sr-only">{t(MSG.caption)}</caption>
              <thead className="bg-card-2 text-muted">
                <tr>
                  {[MSG.colChunk, MSG.colDoc, MSG.colScore, MSG.colVector, MSG.colKeyword, MSG.colRerank].map((h) => (
                    <th key={h.id} scope="col" className="px-3 py-2 font-medium">{t(h)}</th>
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
      <Section title={t(MSG.evidence)}>
        <Facts items={[
          [t(MSG.factAdmitted), `${d.admission?.admitted ?? "—"} (${d.admission?.reason ?? "—"})`],
          [t(MSG.factEvidenceGate), d.evidence_gate
            ? t(MSG.gateValue, { score: num(d.evidence_gate.top_score), threshold: num(d.evidence_gate.threshold), weak: yes(d.evidence_gate.weak) })
            : "—"],
          [t(MSG.factCompose), d.compose ? `${d.compose.outcome ?? "—"}${d.compose.reason ? ` · ${d.compose.reason}` : ""}` : "—"],
          [t(MSG.factClarify), d.clarify ? t(MSG.clarifyValue, { kind: d.clarify.kind ?? "—", n: d.clarify.options ?? 0 }) : "—"],
          [t(MSG.factConflicts), t(MSG.conflictValue, { ids: ids(d.conflicts), docs: ids(d.conflict_documents) })],
          [t(MSG.factNearestFaq), (d.faq?.nearest ?? []).map((f) => `#${f.id} (${num(f.sim, 2)})`).join(", ") || "—"],
        ]} />
      </Section>
      {d.coverage && (
        <Section title={t(MSG.coverage)}>
          <Facts items={Object.entries(d.coverage).map(([k, v]) => [k, v === null ? "—" : String(v)])} />
        </Section>
      )}
      <Section title={t(MSG.components)}>
        <Facts items={[
          [t(MSG.factRerank), traceRerankLabel(d.backends?.rerank_status ?? d.backends?.rerank)],
          [t(MSG.factEmbedding), d.backends?.embedding ?? "—"],
          [t(MSG.factUnaccented), yes(d.query?.unaccented)],
          [t(MSG.factRedaction), d.redaction ? t(MSG.redactionValue, { n: d.redaction.placeholders ?? 0, kinds: (d.redaction.kinds ?? []).join(", ") || "—" }) : "—"],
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
      open size="lg" onClose={onClose} title={t(MSG.title, { id: rowId })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>{t(MSG.close)}</Button>
          <Button onClick={onMarkCase}>{t(MSG.markCase)}</Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {diag.isLoading && <Spinner label={t(MSG.loading)} />}
        {diag.isError && <ErrorNote message={learningErrorMessage(diag.error, t(MSG.loadError))} />}
        {row && (
          <>
            <Facts items={[
              [t(MSG.factGroup), groupLabel(row.diagnosis_group, groups)],
              [t(MSG.factReason), unansweredReasonLabel(row.reason)],
              [t(MSG.factStopStage), row.diagnosis?.stop?.stage ?? "—"],
              [t(MSG.factTierVerdict), `${row.stopped_at_tier ?? "—"} · ${row.diagnosis?.stop?.verdict ?? "—"}`],
              [t(MSG.factAt), fmtDateTime(row.created_at)],
              [t(MSG.factVersion), row.diagnosis_version ?? "—"],
            ]} />
            <p className="rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
              {t(MSG.privacy)}
            </p>
            {row.diagnosis ? <TraceBody d={row.diagnosis} /> : (
              <p className="text-sm text-muted">{t(MSG.noDiag)}</p>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
