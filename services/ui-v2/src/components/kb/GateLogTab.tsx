/**
 * Tab "Nhật ký cổng" — mọi quyết định tự động của cổng xuất bản + mâu thuẫn đang mở
 * (spec R-24, R-25, R-27 · T-17, T-20).
 *
 * Vì KHÔNG có người duyệt từng FAQ (B 2026-10-07), đây là bề mặt giám sát duy nhất:
 * cổng xuất bản/từ chối/gỡ cái gì, vì lý do gì, phiên bản cổng nào. Mâu thuẫn hiện
 * ngay bên dưới vì đó là việc cần người xử lý — hệ thống cố tình KHÔNG tự chọn bên
 * nào (không có quy tắc ưu tiên ngầm, ADR-0054).
 *
 * v2 R-52: tab con Tất cả · Duyệt cấp 1 · Duyệt cấp 2 · Huỷ · Gỡ · Cổng chặn · Vượt cổng là
 * DỮ LIỆU (`GATE_LOG_TABS` → `decision` + `origin` của `GET /kb/gate-log`); "Duyệt cấp 2" chỉ
 * lấy lần người duyệt (`origin=human`), "Huỷ" / "Cổng chặn" tách theo `origin`. v2 R-37:
 * server lọc theo phòng ban của người xem; cột Phòng ban (null = chưa phân loại).
 * kb-learning-loop R-4: thẻ "Xét lại cờ mâu thuẫn theo luật mới" đứng trên danh sách mâu thuẫn.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { faqErrorMessage, gateDecisionLabel, gateReasonLabel, kbFaqApi } from "@/lib/kbFaqApi";
import { fmtDateTime } from "@/lib/format";
import { departmentLabel } from "@/lib/kbQualityLabels";
import { GATE_LOG_TABS, gateLogRowLabel, type GateLogTabId } from "@/lib/kbFaqLabels";
import { Badge, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { ConflictsPanel } from "@/components/kb/GateLogConflicts";
import { ConflictReconcilePanel } from "@/components/kb/ConflictReconcilePanel";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  subjectFaq: { id: "kb.gate-log-tab.subject-faq", defaultMessage: "FAQ", description: "Loại đối tượng nhật ký `faq`" },
  subjectFact: { id: "kb.gate-log-tab.subject-fact", defaultMessage: "Dữ kiện", description: "Loại đối tượng nhật ký `fact`" },
  subjectDocument: { id: "kb.gate-log-tab.subject-document", defaultMessage: "Văn bản", description: "Loại đối tượng nhật ký `document`" },
  decisionCreated: { id: "kb.gate-log-tab.decision-created", defaultMessage: "Tạo mới", description: "Quyết định vòng đời văn bản `created`" },
  decisionReingested: { id: "kb.gate-log-tab.decision-reingested", defaultMessage: "Nạp lại", description: "Quyết định vòng đời văn bản `reingested`" },
  decisionRecategorized: { id: "kb.gate-log-tab.decision-recategorized", defaultMessage: "Đổi danh mục", description: "Quyết định vòng đời văn bản `recategorized`" },
  reasonDocumentCreated: { id: "kb.gate-log-tab.reason-document-created", defaultMessage: "Văn bản được tạo", description: "Lý do vòng đời văn bản `document_created`" },
  reasonDocumentReingested: { id: "kb.gate-log-tab.reason-document-reingested", defaultMessage: "Nạp lại nội dung văn bản", description: "Lý do vòng đời văn bản `document_reingested`" },
  reasonDocumentRecategorized: { id: "kb.gate-log-tab.reason-document-recategorized", defaultMessage: "Đổi danh mục văn bản", description: "Lý do vòng đời văn bản `document_recategorized`" },
  reasonDocumentArchived: { id: "kb.gate-log-tab.reason-document-archived", defaultMessage: "Gỡ văn bản", description: "Lý do vòng đời văn bản `document_archived`" },
  reasonDocumentRestored: { id: "kb.gate-log-tab.reason-document-restored", defaultMessage: "Khôi phục văn bản", description: "Lý do vòng đời văn bản `document_restored`" },
  reasonDocumentSuperseded: { id: "kb.gate-log-tab.reason-document-superseded", defaultMessage: "Văn bản bị thay thế", description: "Lý do vòng đời văn bản `document_superseded`" },
  reasonDocumentOcrApproved: { id: "kb.gate-log-tab.reason-document-ocr-approved", defaultMessage: "Duyệt bản OCR", description: "Lý do vòng đời văn bản `document_ocr_approved`" },
  reasonDocumentOcrRejected: { id: "kb.gate-log-tab.reason-document-ocr-rejected", defaultMessage: "Từ chối bản OCR", description: "Lý do vòng đời văn bản `document_ocr_rejected`" },
  filter: { id: "kb.gate-log-tab.filter", defaultMessage: "Lọc theo quyết định", description: "aria-label tablist" },
  loading: { id: "kb.gate-log-tab.loading", defaultMessage: "Đang tải nhật ký cổng…", description: "Spinner" },
  loadError: { id: "kb.gate-log-tab.load-error", defaultMessage: "Không tải được nhật ký cổng — có thể bạn thiếu quyền kb.admin.", description: "Lỗi tải" },
  emptyTitle: { id: "kb.gate-log-tab.empty-title", defaultMessage: "Chưa có quyết định nào", description: "Rỗng" },
  emptyHint: { id: "kb.gate-log-tab.empty-hint", defaultMessage: "Nhật ký ghi lại mọi lần cổng xuất bản, từ chối, gỡ hoặc khôi phục một FAQ/dữ kiện.", description: "Rỗng" },
  caption: { id: "kb.gate-log-tab.caption", defaultMessage: "Nhật ký cổng xuất bản", description: "Caption" },
  colDecision: { id: "kb.gate-log-tab.col-decision", defaultMessage: "Quyết định", description: "Tiêu đề cột" },
  colSubject: { id: "kb.gate-log-tab.col-subject", defaultMessage: "Đối tượng", description: "Tiêu đề cột" },
  colDept: { id: "kb.gate-log-tab.col-dept", defaultMessage: "Phòng ban", description: "Tiêu đề cột" },
  colReason: { id: "kb.gate-log-tab.col-reason", defaultMessage: "Lý do", description: "Tiêu đề cột" },
  colGate: { id: "kb.gate-log-tab.col-gate", defaultMessage: "Cổng / người", description: "Tiêu đề cột" },
  colAt: { id: "kb.gate-log-tab.col-at", defaultMessage: "Thời điểm", description: "Tiêu đề cột" },
  docN: { id: "kb.gate-log-tab.doc-n", defaultMessage: "văn bản #{id}", description: "Tham chiếu văn bản; {id} = số" },
  gate: { id: "kb.gate-log-tab.gate", defaultMessage: "cổng {v}", description: "Phiên bản cổng; {v} = phiên bản" },
  conflicts: { id: "kb.gate-log-tab.conflicts", defaultMessage: "Mâu thuẫn cần xử lý", description: "Tiêu đề mục" },
});

const DECISION_TONE: Record<string, string> = {
  published: "bg-status-ok-bg text-status-ok",
  rejected: "bg-status-err-bg text-status-err",
  retracted: "bg-status-warn-bg text-status-warn",
  restored: "bg-status-ok-bg text-status-ok",
  superseded: "bg-card-2 text-muted",
  // R-22 — vòng đời văn bản: thông tin (info), không phải cổng duyệt/từ chối.
  created: "bg-status-info-bg text-status-info",
  reingested: "bg-status-info-bg text-status-info",
  recategorized: "bg-status-info-bg text-status-info",
};

/**
 * `kb_gate_log.subject_kind` → tiếng Việt. Bảng TRA thay cho ternary nhị phân
 * `fact ? … : FAQ`: nhật ký nay ghi cả vòng đời VĂN BẢN (R-22,
 * `subject_kind='document'`), nên một ternary hai nhánh sẽ dán nhãn "FAQ" cho mọi
 * dòng văn bản. Một loại lạ hiện nguyên trạng, không bịa nhãn.
 */
const SUBJECT_KIND_LABELS: Record<string, string> = translatedTable({ faq: MSG.subjectFaq, fact: MSG.subjectFact, document: MSG.subjectDocument });

const subjectKindLabel = (v: string): string => SUBJECT_KIND_LABELS[v] ?? v;

/**
 * R-22 — nhãn cho verdict/reason_code của NHẬT KÝ VÒNG ĐỜI VĂN BẢN. Từ vựng này
 * sống ở migration `kb_governance_wave4` + `doc_lifecycle_journal` (BE), nhưng nhãn
 * tiếng Việt thuộc bề mặt này (tab Nhật ký cổng), nên để MỘT chỗ ở đây rồi fall
 * back về nhãn FAQ dùng chung (`gateDecisionLabel`/`gateReasonLabel`) cho năm
 * verdict văn bản tái dùng tên của FAQ. Một bảng tra, không ternary.
 */
const DOC_DECISION_LABELS: Record<string, string> = translatedTable({ created: MSG.decisionCreated, reingested: MSG.decisionReingested, recategorized: MSG.decisionRecategorized });

const DOC_REASON_LABELS: Record<string, string> = translatedTable({ document_created: MSG.reasonDocumentCreated, document_reingested: MSG.reasonDocumentReingested, document_recategorized: MSG.reasonDocumentRecategorized, document_archived: MSG.reasonDocumentArchived, document_restored: MSG.reasonDocumentRestored, document_superseded: MSG.reasonDocumentSuperseded, document_ocr_approved: MSG.reasonDocumentOcrApproved, document_ocr_rejected: MSG.reasonDocumentOcrRejected });

const decisionLabel = (v: string): string => DOC_DECISION_LABELS[v] ?? gateDecisionLabel(v);
const reasonLabel = (v: string): string => DOC_REASON_LABELS[v] ?? gateReasonLabel(v);


export function GateLogTab() {
  const [tabId, setTabId] = useState<GateLogTabId>("all");
  const tab = GATE_LOG_TABS.find((t) => t.id === tabId) ?? GATE_LOG_TABS[0];
  const log = useQuery({
    queryKey: ["kb", "gate-log", tab.decision ?? "", tab.origin ?? ""],
    queryFn: () => kbFaqApi.listGateLog({ decision: tab.decision, origin: tab.origin }),
  });

  return (
    <div className="flex flex-col gap-5">
      <section className="flex flex-col gap-3">
        <div role="tablist" aria-label={t(MSG.filter)} className="flex flex-wrap gap-1">
          {GATE_LOG_TABS.map((f) => (
            <button
              key={f.id}
              type="button"
              role="tab"
              aria-selected={tabId === f.id}
              onClick={() => setTabId(f.id)}
              className={
                "rounded-xl px-3 py-1.5 text-xs font-semibold transition focus:outline-none " +
                "focus-visible:ring-2 focus-visible:ring-accent " +
                (tabId === f.id ? "bg-gradient-ai text-on-ai" : "bg-card text-muted hover:text-ink")
              }
            >
              {f.label}
            </button>
          ))}
        </div>

        {log.isLoading && <Spinner label={t(MSG.loading)} />}
        {log.isError && (
          <ErrorNote message={faqErrorMessage(log.error, t(MSG.loadError))} />
        )}
        {!log.isLoading && !log.isError && (log.data ?? []).length === 0 && (
          <EmptyState
            title={t(MSG.emptyTitle)}
            hint={t(MSG.emptyHint)}
          />
        )}
        {(log.data ?? []).length > 0 && (
          <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
            <table className="w-full min-w-[60rem] text-left text-sm">
              <caption className="sr-only">{t(MSG.caption)}</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3">{t(MSG.colDecision)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colSubject)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colDept)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colReason)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colGate)}</th>
                  <th scope="col" className="px-4 py-3">{t(MSG.colAt)}</th>
                </tr>
              </thead>
              <tbody>
                {(log.data ?? []).map((row) => (
                  <tr key={row.id} className="border-t border-line-soft align-top">
                    <td className="px-4 py-3">
                      <Badge className={DECISION_TONE[row.decision] ?? "bg-card-2 text-muted"}>
                        {gateLogRowLabel(row.decision, row.origin) ?? decisionLabel(row.decision)}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      <p>
                        {subjectKindLabel(row.subject_kind)}
                        {row.subject_id != null && ` #${row.subject_id}`}
                      </p>
                      <p data-i18n="user-content">{row.section_path || (row.document_id ? t(MSG.docN, { id: row.document_id }) : "—")}</p>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{departmentLabel(row.department_slug)}</td>
                    <td className="px-4 py-3 text-xs text-ink">
                      <p>{reasonLabel(row.reason_code)}</p>
                      {row.detail && <p className="text-muted" data-i18n="user-content">{row.detail}</p>}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      {row.gate_version ? t(MSG.gate, { v: row.gate_version }) : "—"}
                      {row.actor && ` · ${row.actor}`}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{fmtDateTime(row.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="flex flex-col gap-3">
        <h3 className="text-sm font-semibold text-ink">{t(MSG.conflicts)}</h3>
        {/* kb-learning-loop R-4: xét lại cờ khi luật cổng đổi (dry-run → người duyệt áp dụng). */}
        <ConflictReconcilePanel />
        <ConflictsPanel />
      </section>
    </div>
  );
}
