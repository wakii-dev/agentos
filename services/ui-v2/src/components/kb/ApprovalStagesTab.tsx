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

const GRANULARITY_LABELS: Record<string, string> = {
  per_question: "Duyệt từng câu",
  per_document: "Duyệt theo văn bản",
};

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
        <p className="font-semibold">Chuỗi duyệt cố định 2 cấp cho mọi phòng ban.</p>
        <p className="mt-1 text-xs leading-5">
          Không thêm / bớt bước, không đổi vai — chỉ đổi được nhãn hiển thị theo phòng ban. Thành viên và
          vai lấy từ SSO / Keycloak: vai kb.author = Cấp 1, kb.lead = Cấp 2; phòng ban theo thuộc tính
          phòng ban trên tài khoản SSO.
        </p>
      </div>

      {warnings.length > 0 && (
        <div className="flex flex-col gap-1 rounded-xl bg-status-warn-bg px-4 py-3 text-sm text-status-warn" role="alert">
          <p className="font-semibold">{warnings.length} bước hiện KHÔNG AI quyết được.</p>
          {warnings.map((w) => <p key={w.stage_id} className="text-xs leading-5">{w.message_vi}</p>)}
        </div>
      )}

      <ApprovalStagesLabels />

      <section aria-labelledby="kb-stages-stored" className="flex flex-col gap-3">
        <h3 id="kb-stages-stored" className="text-base font-semibold text-ink">Các bước đang lưu (chỉ xem)</h3>
        {list.isLoading && <Spinner label="Đang tải chuỗi duyệt…" />}
        {list.isError && <ErrorNote message={faqErrorMessage(list.error, "Không tải được chuỗi phê duyệt.")} />}
        {rows.length > 0 && (
          <div className="overflow-x-auto rounded-2xl border border-line">
            <table className="w-full min-w-[48rem] text-left text-sm">
              <caption className="sr-only">Các bước duyệt đang lưu</caption>
              <thead className="bg-card-2 text-xs uppercase text-muted">
                <tr>
                  {["Bước", "Danh mục", "Vai quyết", "Mức duyệt", "Trạng thái"].map((h) => (
                    <th key={h} scope="col" className="px-4 py-3">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id} className="border-t border-line-soft align-top">
                    <td className="px-4 py-3">
                      <p className="font-medium text-ink">{row.label}</p>
                      <p className="text-xs text-muted">{row.stage_key} · thứ tự {row.ord}{row.shared ? " · dùng chung" : ""}</p>
                    </td>
                    <td className="px-4 py-3 text-xs text-muted">{row.category_label || row.category_slug || "Mọi danh mục"}</td>
                    <td className="px-4 py-3 text-xs"><code className="text-muted">{row.role}</code></td>
                    <td className="px-4 py-3 text-xs text-muted">{GRANULARITY_LABELS[row.granularity] ?? row.granularity}</td>
                    <td className="px-4 py-3">
                      <Badge className={row.status === "active" ? "bg-status-ok-bg text-status-ok" : "bg-line-soft text-muted"}>
                        {row.status === "active" ? "Đang dùng" : "Đã lưu trữ"}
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
