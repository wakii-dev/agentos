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
const SUBJECT_KIND_LABELS: Record<string, string> = {
  faq: "FAQ",
  fact: "Dữ kiện",
  document: "Văn bản",
};

const subjectKindLabel = (v: string): string => SUBJECT_KIND_LABELS[v] ?? v;

/**
 * R-22 — nhãn cho verdict/reason_code của NHẬT KÝ VÒNG ĐỜI VĂN BẢN. Từ vựng này
 * sống ở migration `kb_governance_wave4` + `doc_lifecycle_journal` (BE), nhưng nhãn
 * tiếng Việt thuộc bề mặt này (tab Nhật ký cổng), nên để MỘT chỗ ở đây rồi fall
 * back về nhãn FAQ dùng chung (`gateDecisionLabel`/`gateReasonLabel`) cho năm
 * verdict văn bản tái dùng tên của FAQ. Một bảng tra, không ternary.
 */
const DOC_DECISION_LABELS: Record<string, string> = {
  created: "Tạo mới",
  reingested: "Nạp lại",
  recategorized: "Đổi danh mục",
};

const DOC_REASON_LABELS: Record<string, string> = {
  document_created: "Văn bản được tạo",
  document_reingested: "Nạp lại nội dung văn bản",
  document_recategorized: "Đổi danh mục văn bản",
  document_archived: "Gỡ văn bản",
  document_restored: "Khôi phục văn bản",
  document_superseded: "Văn bản bị thay thế",
  document_ocr_approved: "Duyệt bản OCR",
  document_ocr_rejected: "Từ chối bản OCR",
};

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
        <div role="tablist" aria-label="Lọc theo quyết định" className="flex flex-wrap gap-1">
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

        {log.isLoading && <Spinner label="Đang tải nhật ký cổng…" />}
        {log.isError && (
          <ErrorNote message={faqErrorMessage(log.error, "Không tải được nhật ký cổng — có thể bạn thiếu quyền kb.admin.")} />
        )}
        {!log.isLoading && !log.isError && (log.data ?? []).length === 0 && (
          <EmptyState
            title="Chưa có quyết định nào"
            hint="Nhật ký ghi lại mọi lần cổng xuất bản, từ chối, gỡ hoặc khôi phục một FAQ/dữ kiện."
          />
        )}
        {(log.data ?? []).length > 0 && (
          <div className="overflow-x-auto rounded-2xl border border-line">
            <table className="w-full min-w-[60rem] text-left text-sm">
              <caption className="sr-only">Nhật ký cổng xuất bản</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3">Quyết định</th>
                  <th scope="col" className="px-4 py-3">Đối tượng</th>
                  <th scope="col" className="px-4 py-3">Phòng ban</th>
                  <th scope="col" className="px-4 py-3">Lý do</th>
                  <th scope="col" className="px-4 py-3">Cổng / người</th>
                  <th scope="col" className="px-4 py-3">Thời điểm</th>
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
                      <p>{row.section_path || (row.document_id ? `văn bản #${row.document_id}` : "—")}</p>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{departmentLabel(row.department_slug)}</td>
                    <td className="px-4 py-3 text-xs text-ink">
                      <p>{reasonLabel(row.reason_code)}</p>
                      {row.detail && <p className="text-muted">{row.detail}</p>}
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">
                      {row.gate_version ? `cổng ${row.gate_version}` : "—"}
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
        <h3 className="text-sm font-semibold text-ink">Mâu thuẫn cần xử lý</h3>
        {/* kb-learning-loop R-4: xét lại cờ khi luật cổng đổi (dry-run → người duyệt áp dụng). */}
        <ConflictReconcilePanel />
        <ConflictsPanel />
      </section>
    </div>
  );
}
