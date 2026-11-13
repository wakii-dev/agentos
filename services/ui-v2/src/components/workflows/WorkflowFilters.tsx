/**
 * Hàng bộ lọc + sắp xếp của `/workflows` (#1678): Phòng ban · Cách chạy · Tạo trong · Sắp xếp, chip các bộ lọc
 * đang bật (mỗi chip có nút bỏ) và nút "Xoá bộ lọc". Presentational: giá trị ra ngoài qua `onChange`, nguồn
 * sự thật là URL (`useWorkflowList`). Ô tìm `q` dùng `SearchBox` ở trang.
 */
import { useId, useRef } from "react";
import { X } from "lucide-react";
import type { Department } from "@/lib/adminApi";
import { Button, ErrorNote } from "@/components/ui";
import { SelectInput } from "@/components/admin/adminUi";
import { WF_DAYS, type WfFilterKey, type WorkflowFilterState } from "@/lib/workflowFilters";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  groupLabel: { id: "work.workflows.list.filters-label", defaultMessage: "Bộ lọc và sắp xếp quy trình", description: "aria-label nhóm bộ lọc danh sách quy trình" },
  dept: { id: "work.workflows.list.filter-dept", defaultMessage: "Phòng ban", description: "Nhãn ô lọc theo phòng ban" },
  anyDept: { id: "work.workflows.list.filter-any-dept", defaultMessage: "Mọi phòng ban", description: "Lựa chọn không lọc theo phòng ban" },
  trigger: { id: "work.workflows.list.filter-trigger", defaultMessage: "Cách chạy", description: "Nhãn ô lọc theo cách chạy" },
  anyTrigger: { id: "work.workflows.list.filter-any-trigger", defaultMessage: "Mọi cách chạy", description: "Lựa chọn không lọc theo cách chạy" },
  manual: { id: "work.workflows.list.filter-manual", defaultMessage: "Thủ công", description: "Lọc quy trình chạy thủ công" },
  scheduled: { id: "work.workflows.list.filter-scheduled", defaultMessage: "Theo lịch", description: "Lọc quy trình chạy theo lịch" },
  created: { id: "work.workflows.list.filter-created", defaultMessage: "Tạo trong", description: "Nhãn ô lọc theo thời điểm tạo" },
  anyTime: { id: "work.workflows.list.filter-any-time", defaultMessage: "Mọi lúc", description: "Lựa chọn không lọc theo thời điểm tạo" },
  lastDays: { id: "work.workflows.list.filter-last-days", defaultMessage: "{n} ngày qua", description: "Lọc quy trình tạo trong n ngày gần đây; {n} = 7, 30 hoặc 90" },
  sort: { id: "work.workflows.list.sort", defaultMessage: "Sắp xếp", description: "Nhãn ô sắp xếp danh sách quy trình" },
  sortRecent: { id: "work.workflows.list.sort-recent", defaultMessage: "Gần nhất", description: "Sắp xếp theo cập nhật gần nhất" },
  sortNameAsc: { id: "work.workflows.list.sort-name-asc", defaultMessage: "Tên A → Z", description: "Sắp xếp theo tên tăng dần" },
  sortNameDesc: { id: "work.workflows.list.sort-name-desc", defaultMessage: "Tên Z → A", description: "Sắp xếp theo tên giảm dần" },
  chips: { id: "work.workflows.list.active-filters", defaultMessage: "Bộ lọc đang bật", description: "aria-label danh sách chip bộ lọc đang bật" },
  chipDept: { id: "work.workflows.list.chip-dept", defaultMessage: "Phòng ban: {name}", description: "Chip bộ lọc phòng ban; {name} = tên phòng ban" },
  chipTrigger: { id: "work.workflows.list.chip-trigger", defaultMessage: "Cách chạy: {value}", description: "Chip bộ lọc cách chạy; {value} = Thủ công hoặc Theo lịch" },
  chipCreated: { id: "work.workflows.list.chip-created", defaultMessage: "Tạo trong: {value}", description: "Chip bộ lọc thời điểm tạo; {value} = ví dụ 7 ngày qua" },
  removeChip: { id: "work.workflows.list.remove-chip", defaultMessage: "Bỏ bộ lọc {chip}", description: "aria-label nút bỏ một chip; {chip} = nội dung chip" },
  deptLoadError: { id: "work.workflows.list.dept-load-error", defaultMessage: "Không tải được danh sách phòng ban.", description: "Lỗi tải danh mục phòng ban khi chưa chọn phòng ban nào" },
  deptLoadErrorFiltered: { id: "work.workflows.list.dept-load-error-filtered", defaultMessage: "Không tải được danh sách phòng ban nên chưa lọc được theo “{slug}”. Danh sách quy trình tạm ẩn để không bị nhìn nhầm là đã lọc.", description: "Lỗi tải danh mục phòng ban khi địa chỉ trang đã có phòng ban; {slug} = mã phòng ban trên địa chỉ" },
  deptUnknown: { id: "work.workflows.list.dept-unknown", defaultMessage: "Phòng ban “{slug}” không có trong danh mục (đã tắt hoặc đường dẫn sai) nên chưa lọc được. Danh sách quy trình tạm ẩn để không bị nhìn nhầm là đã lọc.", description: "Phòng ban trên địa chỉ trang không có trong danh mục; {slug} = mã phòng ban" },
  deptRetry: { id: "work.workflows.list.dept-retry", defaultMessage: "Thử lại", description: "Nút tải lại danh mục phòng ban" },
  deptDrop: { id: "work.workflows.list.dept-drop", defaultMessage: "Bỏ lọc phòng ban", description: "Nút bỏ bộ lọc phòng ban không áp được" },
  clear: { id: "work.workflows.list.clear-filters", defaultMessage: "Xoá bộ lọc", description: "Nút xoá mọi bộ lọc đang bật" },
});

const LABEL_CLS = "text-xs font-medium text-ink";

export function WorkflowFilters({
  filters, departments, department, activeKeys, deptProblem, catalogFailed, onRetryDepartments, onDropDept, onChange, onClear,
}: {
  filters: WorkflowFilterState;
  departments: readonly Department[];
  department: Department | null;
  activeKeys: readonly WfFilterKey[];
  /** Phòng ban trên URL không áp được (#1776): danh mục lỗi / slug lạ. */
  deptProblem: "load-error" | "unknown" | null;
  /** Danh mục phòng ban không tải được (kể cả khi URL chưa có `dept`). */
  catalogFailed: boolean;
  onRetryDepartments: () => void;
  onDropDept: () => void;
  onChange: (key: keyof WorkflowFilterState, value: string | number) => void;
  onClear: () => void;
}) {
  const ids = useId();
  // Nút đang focus (chip ✕, "Xoá bộ lọc", "Bỏ lọc phòng ban", "Thử lại") có thể biến khỏi DOM sau khi bấm ⇒ focus rơi về
  // body (#1777, #1780). Mọi đích focus (chip kế, ô chọn) đã nằm sẵn trong DOM và giữ nguyên node qua lần render sau
  // (chip có key ổn định) ⇒ chuyển focus NGAY trong lúc bấm, trước khi nút bị gỡ — không cần effect theo dõi danh sách chip.
  const rootRef = useRef<HTMLDivElement>(null);
  const focusTo = (selector: string) => rootRef.current?.querySelector<HTMLElement>(selector)?.focus();
  const triggerText = (v: "manual" | "scheduled") => t(v === "manual" ? MSG.manual : MSG.scheduled);
  const chips = activeKeys.map((key) => {
    if (key === "dept") return { key, text: t(MSG.chipDept, { name: department?.name ?? filters.dept }) };
    if (key === "trigger") return { key, text: t(MSG.chipTrigger, { value: triggerText(filters.trigger as "manual" | "scheduled") }) };
    return { key, text: t(MSG.chipCreated, { value: t(MSG.lastDays, { n: filters.days }) }) };
  });
  const removeChip = (key: WfFilterKey, index: number) => {
    const neighbour = chips[index + 1] ?? chips[index - 1];
    focusTo(neighbour ? `[data-chip-remove="${neighbour.key}"]` : `[data-filter="${key}"]`);
    onChange(key, "");
  };
  const clearAll = () => { focusTo('[data-filter="dept"]'); onClear(); };
  const dropDept = () => { focusTo('[data-filter="dept"]'); onDropDept(); };
  const retryDepartments = () => { focusTo('[data-filter="dept"]'); onRetryDepartments(); };
  return (
    <div ref={rootRef} className="mb-4" role="group" aria-label={t(MSG.groupLabel)}>
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <label htmlFor={`${ids}-dept`} className={LABEL_CLS}>{t(MSG.dept)}</label>
          <SelectInput id={`${ids}-dept`} data-filter="dept" value={department ? department.slug : filters.dept} onChange={(e) => onChange("dept", e.target.value)}>
            <option value="">{t(MSG.anyDept)}</option>
            {filters.dept && !department && <option value={filters.dept}>{filters.dept}</option>}
            {departments.map((d) => <option key={d.slug} value={d.slug}>{d.name}</option>)}
          </SelectInput>
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor={`${ids}-trigger`} className={LABEL_CLS}>{t(MSG.trigger)}</label>
          <SelectInput id={`${ids}-trigger`} data-filter="trigger" value={filters.trigger} onChange={(e) => onChange("trigger", e.target.value)}>
            <option value="">{t(MSG.anyTrigger)}</option>
            <option value="manual">{t(MSG.manual)}</option>
            <option value="scheduled">{t(MSG.scheduled)}</option>
          </SelectInput>
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor={`${ids}-days`} className={LABEL_CLS}>{t(MSG.created)}</label>
          <SelectInput id={`${ids}-days`} data-filter="days" value={filters.days ? String(filters.days) : ""} onChange={(e) => onChange("days", Number(e.target.value))}>
            <option value="">{t(MSG.anyTime)}</option>
            {WF_DAYS.map((n) => <option key={n} value={n}>{t(MSG.lastDays, { n })}</option>)}
          </SelectInput>
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor={`${ids}-sort`} className={LABEL_CLS}>{t(MSG.sort)}</label>
          <SelectInput id={`${ids}-sort`} value={filters.sort} onChange={(e) => onChange("sort", e.target.value)}>
            <option value="">{t(MSG.sortRecent)}</option>
            <option value="name_asc">{t(MSG.sortNameAsc)}</option>
            <option value="name_desc">{t(MSG.sortNameDesc)}</option>
          </SelectInput>
        </div>
      </div>
      {(deptProblem || catalogFailed) && (
        <div className="mt-3 flex flex-col items-start gap-2">
          <ErrorNote message={deptProblem === "unknown" ? t(MSG.deptUnknown, { slug: filters.dept })
            : deptProblem === "load-error" ? t(MSG.deptLoadErrorFiltered, { slug: filters.dept }) : t(MSG.deptLoadError)} />
          <div className="flex gap-2">
            {deptProblem !== "unknown" && <Button variant="ghost" className="px-3 py-1 text-xs" onClick={retryDepartments}>{t(MSG.deptRetry)}</Button>}
            {deptProblem && <Button variant="ghost" className="px-3 py-1 text-xs" onClick={dropDept}>{t(MSG.deptDrop)}</Button>}
          </div>
        </div>
      )}
      {chips.length > 0 && (
        <ul className="mt-3 flex flex-wrap items-center gap-2" aria-label={t(MSG.chips)}>
          {chips.map((chip, index) => (
            <li key={chip.key} className="inline-flex items-center gap-1 rounded-full bg-line-soft py-1 pl-3 pr-1 text-xs font-medium text-ink">
              <span>{chip.text}</span>
              <button
                type="button"
                data-chip-remove={chip.key}
                onClick={() => removeChip(chip.key, index)}
                aria-label={t(MSG.removeChip, { chip: chip.text })}
                className="grid h-5 w-5 place-items-center rounded-full text-muted transition hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </li>
          ))}
          <li><Button variant="ghost" className="px-3 py-1 text-xs" onClick={clearAll}>{t(MSG.clear)}</Button></li>
        </ul>
      )}
    </div>
  );
}
