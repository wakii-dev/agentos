/**
 * Bộ chọn "Tách người duyệt" của MỘT bước (`kb_approval_stage.sod_mode`) — tab "Chuỗi
 * duyệt" (spec kb-faq-admin-restore **R-9**, OQ-1 (b)).
 *
 * Quy tắc "4 mắt" là DỮ LIỆU của bước, mặc định TẮT (= v2): bước nào cần tách người
 * thì quản trị chọn ở đây, không cần release. Ba giá trị do backend gửi kèm danh sách
 * (`sod_modes`) — FE chỉ đặt nhãn, không tự đánh lại từ vựng. Mỗi lần đổi được backend
 * ghi nhật ký quản trị (`audit_events` · `kb.approval_stage.write`).
 *
 * Hàng **dùng chung** chỉ đọc (PATCH trả 409 `STAGE_IS_SHARED`) ⇒ hiện nhãn, không hiện
 * bộ chọn. Lưu xong luôn refetch, kể cả khi lỗi: 422 của D-A2 là "ĐÃ LƯU kèm cảnh báo".
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { faqErrorMessage, kbFaqApi } from "@/lib/kbFaqApi";
import type { KbApprovalSodMode, KbApprovalStageRow } from "@/lib/kbFaqTypes";

export const SOD_LABELS: Record<string, string> = {
  off: "Không yêu cầu",
  no_prev_actor: "Phải khác người bước trước",
  no_self_edit: "Người soạn/sửa không tự gửi tiếp",
};

const SELECT_CLS =
  "rounded-xl border border-line bg-card-2 px-2 py-1 text-xs text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent " +
  "disabled:opacity-50";

export function StageSodSelect({ row, sodModes, readOnly = false }: {
  row: KbApprovalStageRow; sodModes: KbApprovalSodMode[];
  /** Không có `kb.config` ⇒ chỉ hiện nhãn (như hàng dùng chung). */
  readOnly?: boolean;
}) {
  const qc = useQueryClient();
  const [error, setError] = useState("");

  const patch = useMutation({
    mutationFn: (sod_mode: KbApprovalSodMode) =>
      kbFaqApi.patchApprovalStage(row.id, { sod_mode }),
    onMutate: () => setError(""),
    onSettled: () => qc.invalidateQueries({ queryKey: ["kb", "approval"] }),
    onError: (err) => setError(faqErrorMessage(err, "Không cập nhật được quy tắc tách người.")),
  });

  if (row.shared || readOnly) {
    return <span>{SOD_LABELS[row.sod_mode] ?? row.sod_mode}</span>;
  }
  // Giá trị đang lưu luôn có trong danh sách, kể cả khi danh sách chưa tải.
  const options = sodModes.includes(row.sod_mode) ? sodModes : [row.sod_mode, ...sodModes];
  const id = `kb-stage-sod-${row.id}`;

  return (
    <div className="flex flex-col gap-1">
      <select
        id={id} className={SELECT_CLS} value={row.sod_mode} disabled={patch.isPending}
        aria-label={`Quy tắc tách người duyệt ở bước ${row.label}`}
        onChange={(e) => patch.mutate(e.target.value as KbApprovalSodMode)}
      >
        {options.map((mode) => (
          <option key={mode} value={mode}>{SOD_LABELS[mode] ?? mode}</option>
        ))}
      </select>
      {error && <p className="max-w-xs text-xs text-status-err">{error}</p>}
    </div>
  );
}
