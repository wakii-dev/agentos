/**
 * Sub-tab Cấu hình → "Chuỗi duyệt" (spec kb-doc-faq-lifecycle v2 **R-27**; trước v2:
 * kb-harness-wave-3 R-13).
 *
 * v2: chuỗi duyệt **cố định 2 cấp cho mọi phòng ban** — không thêm / bớt bước, không đổi vai,
 * không đổi `sod_mode` (server từ chối 409 `CHAIN_FIXED`). Thứ sửa được duy nhất là **nhãn
 * hiển thị** của Cấp 1 / Cấp 2 theo phòng ban (`ApprovalStagesLabels`, chỉ `kb.config`).
 * Thành viên và vai đến từ SSO / Keycloak (ADR-0097, BR-20), không quản trị trên Portal.
 *
 * Bên dưới vẫn liệt kê các bước đang lưu (`GET /kb/approval/stages?include_archived`) ở chế
 * độ CHỈ XEM — gồm bước cũ đã lưu trữ — và cảnh báo của server khi một bước không ai quyết
 * được: hàng chờ không được im lặng tắc.
 */
import { useQuery } from "@tanstack/react-query";
import { faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import { Badge, ErrorNote, Spinner } from "@/components/ui";
import { ApprovalStagesLabels } from "@/components/kb/ApprovalStagesLabels";
import { ConfigReadOnlyNote, useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { translatedTable } from "@/lib/kbI18n";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  granPerQuestion: { id: "kb.approval-stages-tab.gran-per-question", defaultMessage: "Duyệt từng câu", description: "Mức duyệt `per_question`" },
  granPerDocument: { id: "kb.approval-stages-tab.gran-per-document", defaultMessage: "Duyệt theo văn bản", description: "Mức duyệt `per_document`" },
  fixed: { id: "kb.approval-stages-tab.fixed", defaultMessage: "Chuỗi duyệt cố định 2 cấp cho mọi phòng ban.", description: "Tiêu đề ghi chú" },
  fixedDesc: { id: "kb.approval-stages-tab.fixed-desc", defaultMessage: "Không thêm / bớt bước, không đổi vai — chỉ đổi được nhãn hiển thị theo phòng ban. Thành viên và vai lấy từ SSO / Keycloak: vai kb.author = Cấp 1, kb.lead = Cấp 2; phòng ban theo thuộc tính phòng ban trên tài khoản SSO.", description: "Giải thích chuỗi duyệt cố định" },
  warn: { id: "kb.approval-stages-tab.warn", defaultMessage: "{n} bước hiện KHÔNG AI quyết được.", description: "Cảnh báo bước không ai quyết; {n} = số bước" },
  stored: { id: "kb.approval-stages-tab.stored", defaultMessage: "Các bước đang lưu (chỉ xem)", description: "Tiêu đề mục" },
  loading: { id: "kb.approval-stages-tab.loading", defaultMessage: "Đang tải chuỗi duyệt…", description: "Spinner" },
  loadError: { id: "kb.approval-stages-tab.load-error", defaultMessage: "Không tải được chuỗi phê duyệt.", description: "Lỗi tải" },
  caption: { id: "kb.approval-stages-tab.caption", defaultMessage: "Các bước duyệt đang lưu", description: "Caption" },
  colStep: { id: "kb.approval-stages-tab.col-step", defaultMessage: "Bước", description: "Tiêu đề cột" },
  colCategory: { id: "kb.approval-stages-tab.col-category", defaultMessage: "Danh mục", description: "Tiêu đề cột" },
  colRole: { id: "kb.approval-stages-tab.col-role", defaultMessage: "Vai quyết", description: "Tiêu đề cột" },
  colMode: { id: "kb.approval-stages-tab.col-mode", defaultMessage: "Mức duyệt", description: "Tiêu đề cột" },
  colStatus: { id: "kb.approval-stages-tab.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột" },
  ord: { id: "kb.approval-stages-tab.ord", defaultMessage: "{key} · thứ tự {ord}", description: "Mã bước + thứ tự" },
  shared: { id: "kb.approval-stages-tab.shared", defaultMessage: " · dùng chung", description: "Hậu tố bước dùng chung (giữ dấu cách đầu)" },
  anyCategory: { id: "kb.approval-stages-tab.any-category", defaultMessage: "Mọi danh mục", description: "Bước áp mọi danh mục" },
  active: { id: "kb.approval-stages-tab.active", defaultMessage: "Đang dùng", description: "Trạng thái" },
  archived: { id: "kb.approval-stages-tab.archived", defaultMessage: "Đã lưu trữ", description: "Trạng thái" },
});

const GRANULARITY_LABELS: Record<string, string> = translatedTable({ per_question: MSG.granPerQuestion, per_document: MSG.granPerDocument });

export function ApprovalStagesTab() {
  const canConfigure = useCanConfigure();
  const list = useQuery({
    queryKey: ["kb", "approval", "stages", "all"],
    queryFn: () => kbFaqApi.listApprovalStages(true),
  });
  const rows = list.data?.stages ?? [];
  const warnings = list.data?.warnings ?? [];

  return (
    <div className="flex flex-col gap-5">
      {!canConfigure && <ConfigReadOnlyNote />}
      <div className="rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="note">
        <p className="font-semibold">{t(MSG.fixed)}</p>
        <p className="mt-1 text-xs leading-5">
          {t(MSG.fixedDesc)}
        </p>
      </div>

      {warnings.length > 0 && (
        <div className="flex flex-col gap-1 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="alert">
          <p className="font-semibold">{t(MSG.warn, { n: warnings.length })}</p>
          {warnings.map((w) => <p key={w.stage_id} className="text-xs leading-5">{w.message_vi}</p>)}
        </div>
      )}

      <ApprovalStagesLabels />

      <section aria-labelledby="kb-stages-stored" className="flex flex-col gap-3">
        <h3 id="kb-stages-stored" className="text-base font-semibold text-ink">{t(MSG.stored)}</h3>
        {list.isLoading && <Spinner label={t(MSG.loading)} />}
        {list.isError && <ErrorNote message={faqErrorMessage(list.error, t(MSG.loadError))} />}
        {rows.length > 0 && (
          <div className="scrollbar-ui overflow-x-auto rounded-2xl border border-line">
            <table className="w-full min-w-[48rem] text-left text-sm">
              <caption className="sr-only">{t(MSG.caption)}</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  {[MSG.colStep, MSG.colCategory, MSG.colRole, MSG.colMode, MSG.colStatus].map((h) => (
                    <th key={h.id} scope="col" className="px-4 py-3">{t(h)}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} className="border-t border-line-soft align-top">
                    <td className="px-4 py-3">
                      <p className="font-medium text-ink">{row.label}</p>
                      <p className="text-xs text-muted">{t(MSG.ord, { key: row.stage_key, ord: row.ord })}{row.shared ? t(MSG.shared) : ""}</p>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{row.category_label || row.category_slug || t(MSG.anyCategory)}</td>
                    <td className="px-4 py-3 text-xs"><code className="text-muted">{row.role}</code></td>
                    <td className="px-4 py-3 text-xs text-muted">{GRANULARITY_LABELS[row.granularity] ?? row.granularity}</td>
                    <td className="px-4 py-3">
                      <Badge className={row.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                        {row.status === "active" ? t(MSG.active) : t(MSG.archived)}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
