/**
 * Kích hoạt quy trình vừa dạy (spec v3-teach-byot O-1 · O-7).
 *
 * Luật cứng: **không kích hoạt được khi chưa chọn nhân viên số phụ trách.** Một
 * quy trình vô chủ là quy trình không ai kiểm soát được quyền chạy và không có
 * người duyệt (O-3/O-4) — nên nút bị khoá và nói rõ lý do, chứ không kích hoạt
 * rồi gán chủ sau. Backend `POST /teach/{id}/activate` chặn lần hai (fail-loud ở
 * cả hai phía — rules §8.5).
 *
 * PRESENTATIONAL: danh sách ứng viên + trạng thái đến từ prop; bấm kích hoạt gọi
 * callback của trang. Lịch chạy dùng lại `components/wizard/schedule` (một nguồn
 * duy nhất cho câu lịch bằng tiếng Việt → backend tự phân tích).
 *
 * KHÔNG `useState` (TD-0583, rules §3.4 INV-1): tên, lịch và nhân viên số phụ trách
 * là `state.form` của `teachReducer` — CÙNG field mà bước 4 của biểu mẫu dự phòng
 * sửa — nên chọn ở bề mặt này thì bề mặt kia thấy, và tên gợi ý từ bản nháp tới
 * qua `HYDRATE` (`hydratedForm`) chứ không qua một bản sao đồng bộ tay ở đây.
 */
import { Rocket, Search, UserCheck } from "lucide-react";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { buildScheduleNL, FREQ_LABELS, type ScheduleFreq } from "@/components/wizard/schedule";
import { groupOwnerCandidates, ownerSubtitle } from "@/components/teach/teachOwners";
import type { TeachFormPatch, TeachFormState } from "@/components/teach/teachReducer";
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

/** Field của `state.form` mà bảng kích hoạt đọc — chỉ đọc, ghi qua `onFormChange`. */
export type TeachActivateForm = Pick<
  TeachFormState, "name" | "scheduleMode" | "scheduleFreq" | "scheduleTime" | "workerId"
>;

export interface TeachActivatePanelProps {
  /** `state.form` của `teachReducer` — tên gợi ý từ bản nháp đã nằm sẵn trong đó. */
  form: TeachActivateForm;
  /** Ghi một lần sửa về reducer (`FORM_CHANGED`) — writer duy nhất. */
  onFormChange: (patch: TeachFormPatch) => void;
  owners: OwnerCandidates;
  /** Chưa đủ điều kiện kích hoạt (chưa chạy thử, bản nháp đổi…). */
  blockedReason: string;
  activating: boolean;
  activateError: string | null;
  onActivate: (input: {
    worker_id: string;
    workflow_name: string;
    schedule_mode: "manual" | "auto";
    schedule?: string;
  }) => void;
}

/** `id` của dòng "vì sao chưa kích hoạt được" — nút trỏ tới nó (`aria-describedby`). */
const BLOCKED_REASON_ID = "teach-activate-blocked-reason";

export function TeachActivatePanel({
  form, onFormChange, owners, blockedReason, activating, activateError, onActivate,
}: TeachActivatePanelProps) {
  const { name, scheduleMode: mode, scheduleFreq: freq, scheduleTime: time, workerId } = form;

  const nameReady = name.trim() !== "";
  const ownerReady = workerId !== "";
  const canActivate = nameReady && ownerReady && blockedReason === "" && !activating;
  const showBlocked = !canActivate && !activating;

  return (
    <section className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]" aria-label="Kích hoạt quy trình">
      <header className="flex items-center gap-2">
        <Rocket className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">Kích hoạt</h2>
      </header>

      <div className="mt-4 flex flex-col gap-4">
        <Field id="teach-wf-name" label="Tên quy trình">
          <TextInput
            id="teach-wf-name"
            value={name}
            onChange={(event) => onFormChange({ name: event.target.value })}
            placeholder="VD: Đối soát sổ phụ MB hằng ngày"
          />
        </Field>

        <TeachOwnerPicker
          owners={owners}
          value={workerId}
          onChange={(next) => onFormChange({ workerId: next })}
        />

        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm font-medium text-ink">Khi nào chạy?</legend>
          {([
            { value: "manual", label: "Tôi tự bấm chạy khi cần" },
            { value: "auto", label: "Tự chạy theo lịch" },
          ] as const).map((option) => (
            <label key={option.value} className="flex cursor-pointer items-center gap-2 text-sm text-ink">
              <input
                type="radio"
                name="teach-schedule-mode"
                checked={mode === option.value}
                onChange={() => onFormChange({ scheduleMode: option.value })}
                className="accent-accent"
              />
              {option.label}
            </label>
          ))}
        </fieldset>

        {mode === "auto" && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field id="teach-freq" label="Tần suất">
              <select
                id="teach-freq"
                value={freq}
                onChange={(event) => onFormChange({ scheduleFreq: event.target.value as ScheduleFreq })}
                className="rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                {Object.entries(FREQ_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>{label}</option>
                ))}
              </select>
            </Field>
            <Field id="teach-time" label="Giờ chạy">
              <TextInput
                id="teach-time"
                type="time"
                value={time}
                onChange={(event) => onFormChange({ scheduleTime: event.target.value })}
              />
            </Field>
          </div>
        )}

        {activateError && <ErrorNote message={activateError} />}

        <div className="flex flex-wrap items-center gap-3">
          <Button
            disabled={!canActivate}
            aria-describedby={showBlocked ? BLOCKED_REASON_ID : undefined}
            onClick={() =>
              onActivate({
                worker_id: workerId,
                workflow_name: name.trim(),
                schedule_mode: mode,
                ...(mode === "auto" ? { schedule: buildScheduleNL(freq, time) } : {}),
              })
            }
          >
            <Rocket className="h-4 w-4" aria-hidden="true" /> Kích hoạt quy trình
          </Button>
          {activating && <Spinner label="Đang kích hoạt…" />}
        </div>
        {showBlocked && (
          <p id={BLOCKED_REASON_ID} className="text-xs leading-5 text-muted" data-testid="teach-activate-blocked">
            {!nameReady
              ? "Hãy đặt tên cho quy trình."
              : !ownerReady
                ? "Hãy chọn nhân viên số phụ trách quy trình này."
                : blockedReason}
          </p>
        )}
      </div>
    </section>
  );
}
