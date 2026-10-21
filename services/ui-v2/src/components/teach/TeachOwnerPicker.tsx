/**
 * Bộ chọn nhân viên số phụ trách — tách khỏi `TeachActivatePanel` (ngân sách 300 LOC,
 * §6.2); `TeachActivatePanel` re-export nên chỗ import cũ (wizard bước 4) không đổi.
 */
import { Search, UserCheck } from "lucide-react";
import { ErrorNote, Spinner } from "@/components/ui";
import { groupOwnerCandidates, ownerSubtitle } from "@/components/teach/teachOwners";
import type { OwnerCandidates } from "@/components/wizard/ownerCandidates";

export interface TeachOwnerPickerProps {
  /** Ứng viên + trạng thái tải + ô tìm — từ `useOwnerCandidates` (một hook cho cả hai bề mặt). */
  owners: OwnerCandidates;
  /** `""` = chưa chọn ai (kích hoạt phải bị khoá). */
  value: string;
  onChange: (workerId: string) => void;
  /** Tiền tố `id`/`name` của radio — hai bề mặt trên cùng một trang không được trùng. */
  idPrefix?: string;
}

/**
 * Bộ chọn nhân viên số phụ trách — **một bề mặt chọn chủ duy nhất**.
 *
 * Dùng bởi `TeachActivatePanel` (trang Dạy việc) VÀ bước 4 của biểu mẫu dự phòng
 * (`components/wizard/steps/Step4ReviewSchedule`). Hai chỗ cùng một component nên
 * danh sách, cách xếp gợi ý, cách loại nhân viên số đã lưu trữ và chữ hiển thị
 * không thể lệch nhau (rules §3.5 — không dựng bề mặt sửa thứ hai).
 *
 * PRESENTATIONAL: dữ liệu + lựa chọn do chỗ gọi sở hữu (không state song song).
 */
export function TeachOwnerPicker({
  owners, value, onChange, idPrefix = "teach-owner",
}: TeachOwnerPickerProps) {
  const { candidates, viewerGroups, loading, error, truncated, query, setQuery } = owners;
  const groups = groupOwnerCandidates(candidates, viewerGroups);
  const searching = query.trim() !== "";
  return (
    <div className="flex flex-col gap-2">
      <p className="flex items-center gap-1.5 text-sm font-medium text-ink">
        <UserCheck className="h-4 w-4 text-accent" aria-hidden="true" />
        Ai phụ trách quy trình này?
      </p>
      <p className="text-xs leading-5 text-muted">
        Bắt buộc chọn. Người phụ trách quyết định ai được chạy và ai duyệt các bước cần duyệt.
      </p>
      {(truncated || searching) && (
        <div className="flex flex-col gap-1">
          <label htmlFor={`${idPrefix}-search`} className="sr-only">Tìm nhân viên số theo tên</label>
          <div className="flex items-center gap-2 rounded-xl border border-line bg-card-2 px-3 py-2 focus-within:ring-2 focus-within:ring-accent">
            <Search className="h-4 w-4 text-muted" aria-hidden="true" />
            <input
              id={`${idPrefix}-search`}
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Tìm nhân viên số theo tên"
              className="min-w-0 flex-1 bg-transparent text-sm text-ink placeholder:text-muted focus:outline-none"
            />
          </div>
          {truncated && (
            <p className="text-xs leading-5 text-status-warn" role="status" data-testid={`${idPrefix}-truncated`}>
              Danh sách chưa hiện hết nhân viên số. Gõ tên để tìm người không có ở dưới.
            </p>
          )}
        </div>
      )}
      {loading && <Spinner label="Đang tải danh sách nhân viên số…" />}
      {error && <ErrorNote message={error} />}
      {!loading && !error && candidates.length === 0 && searching && (
        <p className="rounded-xl border border-dashed border-line bg-card-2 px-3 py-2 text-sm leading-6 text-muted">
          Không tìm thấy nhân viên số nào khớp “{query.trim()}”.
        </p>
      )}
      {!loading && !error && candidates.length === 0 && !searching && (
        <p className="rounded-xl border border-dashed border-line bg-card-2 px-3 py-2 text-sm leading-6 text-muted">
          Chưa có nhân viên số nào để giao. Hãy tạo một nhân viên số ở mục “Nhân viên số” trước.
        </p>
      )}
      {groups.map((group) => (
        <fieldset key={group.kind} className="flex flex-col gap-1.5">
          <legend className="text-xs font-semibold uppercase tracking-wide text-muted">
            {group.label}
          </legend>
          {group.workers.map((worker) => {
            const inputId = `${idPrefix}-${worker.worker_id}`;
            const subtitle = ownerSubtitle(worker);
            return (
              <label
                key={worker.worker_id}
                htmlFor={inputId}
                className={`flex cursor-pointer items-start gap-2.5 rounded-xl border px-3 py-2 transition ${
                  value === worker.worker_id
                    ? "border-accent bg-card-2"
                    : "border-line bg-card hover:border-accent/40"
                }`}
              >
                <input
                  id={inputId}
                  type="radio"
                  name={idPrefix}
                  value={worker.worker_id}
                  checked={value === worker.worker_id}
                  onChange={() => onChange(worker.worker_id)}
                  className="mt-1 accent-accent"
                />
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium text-ink">{worker.display_name}</span>
                  {subtitle && <span className="block truncate text-xs text-muted">{subtitle}</span>}
                </span>
              </label>
            );
          })}
        </fieldset>
      ))}
    </div>
  );
}
