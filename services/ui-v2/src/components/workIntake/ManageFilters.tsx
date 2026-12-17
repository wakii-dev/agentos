/**
 * Bộ lọc màn "Quản lý đăng ký Oshin số" (spec work-intake T-19, §Design "Màn Quản lý"; mẫu
 * `components/feedback/FeedbackFilters.tsx`): đúng bộ lọc BE (`status, lane, tenant_id, workplace_mode, assignee,
 * dup, q`), giữ trên URL search params — `filtersFromParams` / `filtersToParams` là MỘT chỗ đọc/ghi URL. Cùng bộ
 * lọc cho danh sách lẫn xuất tệp. Ô chữ ghi lên URL khi Enter / rời ô (không gọi server mỗi phím).
 */
import { useId } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  WORK_INTAKE_DUP_FILTERS, WORK_INTAKE_STATUSES, WORK_INTAKE_WORKPLACE_MODES, type WorkIntakeLane,
  type WorkIntakeManageFilters,
} from "@/lib/workIntakeTypes";
import { workplaceLabel } from "@/components/workIntake/workIntakeCopy";
import { dupLabel, INPUT_CLS, laneLabel, statusLabel } from "@/components/workIntake/workIntakePortal";

const MSG = defineMessages({
  status: { id: "work.intake.manage.filter.status", defaultMessage: "Trạng thái", description: "Nhãn ô lọc trạng thái" },
  lane: { id: "work.intake.manage.filter.lane", defaultMessage: "Làn xử lý", description: "Nhãn ô lọc làn" },
  chain: { id: "work.intake.manage.filter.chain", defaultMessage: "Mã chuỗi", description: "Nhãn ô lọc theo chuỗi của nơi làm (workplace_chain)" },
  tenant: { id: "work.intake.manage.filter.tenant", defaultMessage: "Mã đơn vị", description: "Nhãn ô lọc theo tenant_id" },
  mode: { id: "work.intake.manage.filter.mode", defaultMessage: "Nơi làm", description: "Nhãn ô lọc chế độ nơi làm" },
  assignee: { id: "work.intake.manage.filter.assignee", defaultMessage: "Người phụ trách", description: "Nhãn ô lọc theo tài khoản người phụ trách" },
  dup: { id: "work.intake.manage.filter.dup", defaultMessage: "Mức trùng", description: "Nhãn ô lọc mức trùng" },
  q: { id: "work.intake.manage.filter.q", defaultMessage: "Tìm theo mã hoặc tiêu đề", description: "Nhãn ô tìm kiếm" },
  group: { id: "work.intake.manage.filter.group", defaultMessage: "Bộ lọc phiếu", description: "aria-label nhóm bộ lọc màn quản lý" },
  any: { id: "work.intake.manage.filter.any", defaultMessage: "Tất cả", description: "Lựa chọn: không lọc" },
});

const KEYS = ["status", "lane", "tenant_id", "workplace_mode", "workplace_chain", "assignee", "dup", "q"] as const;

/** URL ⇒ bộ lọc (bỏ giá trị lạ của các ô enum: URL sửa tay không thành bộ lọc sai). */
export function filtersFromParams(sp: URLSearchParams, lanes: readonly string[] = []): WorkIntakeManageFilters {
  const pick = <T extends string>(key: string, allowed: readonly T[]): T | undefined => {
    const v = sp.get(key);
    return v && (allowed as readonly string[]).includes(v) ? (v as T) : undefined;
  };
  const text = (key: string): string | undefined => sp.get(key)?.trim() || undefined;
  const lane = sp.get("lane") || undefined;
  return {
    status: pick("status", WORK_INTAKE_STATUSES),
    lane: lane && (lanes.length === 0 || lanes.includes(lane)) ? (lane as WorkIntakeLane) : undefined,
    tenant_id: text("tenant_id"),
    workplace_mode: pick("workplace_mode", WORK_INTAKE_WORKPLACE_MODES),
    workplace_chain: text("workplace_chain"),
    assignee: text("assignee"),
    dup: pick("dup", WORK_INTAKE_DUP_FILTERS),
    q: text("q"),
  };
}

/** Bộ lọc ⇒ URL (bỏ ô trống). */
export function filtersToParams(filters: WorkIntakeManageFilters): URLSearchParams {
  const sp = new URLSearchParams();
  for (const key of KEYS) {
    const v = filters[key];
    if (v) sp.set(key, v);
  }
  return sp;
}

function Select<T extends string>({ id, label, value, options, labelOf, onChange }: {
  id: string; label: string; value: T | undefined; options: readonly T[]; labelOf: (v: T) => string;
  onChange: (v: T | undefined) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-ink">{label}</label>
      <select id={id} className={INPUT_CLS} value={value ?? ""} onChange={(e) => onChange((e.target.value || undefined) as T | undefined)}>
        <option value="">{t(MSG.any)}</option>
        {options.map((o) => <option key={o} value={o}>{labelOf(o)}</option>)}
      </select>
    </div>
  );
}

function TextFilter({ id, label, value, onCommit }: { id: string; label: string; value: string | undefined; onCommit: (v: string | undefined) => void }) {
  const commit = (raw: string) => {
    const next = raw.trim() || undefined;
    if (next !== value) onCommit(next);
  };
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-ink">{label}</label>
      <input
        id={id} key={value ?? ""} defaultValue={value ?? ""} className={INPUT_CLS}
        onBlur={(e) => commit(e.currentTarget.value)}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); commit(e.currentTarget.value); } }}
      />
    </div>
  );
}

export function ManageFilters({ value, lanes, onChange }: {
  value: WorkIntakeManageFilters;
  /** Làn từ `GET /settings` (server là một nguồn). */
  lanes: readonly WorkIntakeLane[];
  onChange: (next: WorkIntakeManageFilters) => void;
}) {
  const ids = useId();
  const set = <K extends keyof WorkIntakeManageFilters>(key: K) => (v: WorkIntakeManageFilters[K]) => onChange({ ...value, [key]: v });
  return (
    <div className="flex flex-wrap items-end gap-3" role="group" aria-label={t(MSG.group)}>
      <Select id={`${ids}-status`} label={t(MSG.status)} value={value.status} options={WORK_INTAKE_STATUSES} labelOf={statusLabel} onChange={set("status")} />
      <Select id={`${ids}-lane`} label={t(MSG.lane)} value={value.lane} options={lanes} labelOf={laneLabel} onChange={set("lane")} />
      <Select id={`${ids}-mode`} label={t(MSG.mode)} value={value.workplace_mode} options={WORK_INTAKE_WORKPLACE_MODES} labelOf={(m) => workplaceLabel({ mode: m })} onChange={set("workplace_mode")} />
      <Select id={`${ids}-dup`} label={t(MSG.dup)} value={value.dup} options={WORK_INTAKE_DUP_FILTERS} labelOf={dupLabel} onChange={set("dup")} />
      <TextFilter id={`${ids}-tenant`} label={t(MSG.tenant)} value={value.tenant_id} onCommit={set("tenant_id")} />
      <TextFilter id={`${ids}-chain`} label={t(MSG.chain)} value={value.workplace_chain} onCommit={set("workplace_chain")} />
      <TextFilter id={`${ids}-assignee`} label={t(MSG.assignee)} value={value.assignee} onCommit={set("assignee")} />
      <TextFilter id={`${ids}-q`} label={t(MSG.q)} value={value.q} onCommit={set("q")} />
    </div>
  );
}
