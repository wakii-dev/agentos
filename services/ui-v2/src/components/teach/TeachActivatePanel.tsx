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
 */
import { useState } from "react";
import { Rocket, UserCheck } from "lucide-react";
import { Button, ErrorNote, Field, Spinner, TextInput } from "@/components/ui";
import { buildScheduleNL, FREQ_LABELS, type ScheduleFreq } from "@/components/wizard/schedule";
import { groupOwnerCandidates, ownerSubtitle } from "@/components/teach/teachOwners";
import type { Worker } from "@/lib/workforceApi";

export interface TeachOwnerPickerProps {
  candidates: Worker[];
  /** Nhóm của người đang đăng nhập — chỉ dùng để xếp gợi ý. */
  viewerGroups: string[] | undefined;
  loading: boolean;
  error: string | null;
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
  candidates, viewerGroups, loading, error, value, onChange, idPrefix = "teach-owner",
}: TeachOwnerPickerProps) {
  const groups = groupOwnerCandidates(candidates, viewerGroups);
  return (
    <div className="flex flex-col gap-2">
      <p className="flex items-center gap-1.5 text-sm font-medium text-ink">
        <UserCheck className="h-4 w-4 text-accent" aria-hidden="true" />
        Ai phụ trách quy trình này?
      </p>
      <p className="text-xs leading-5 text-muted">
        Bắt buộc chọn. Người phụ trách quyết định ai được chạy và ai duyệt các bước cần duyệt.
      </p>
      {loading && <Spinner label="Đang tải danh sách nhân viên số…" />}
      {error && <ErrorNote message={error} />}
      {!loading && !error && candidates.length === 0 && (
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

export interface TeachActivatePanelProps {
  /** Tên quy trình gợi ý (từ bản nháp) — người dùng sửa được. */
  defaultName: string;
  candidates: Worker[];
  /** Nhóm của người đang đăng nhập — chỉ dùng để xếp gợi ý. */
  viewerGroups: string[] | undefined;
  loadingCandidates: boolean;
  candidatesError: string | null;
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

export function TeachActivatePanel({
  defaultName, candidates, viewerGroups, loadingCandidates, candidatesError,
  blockedReason, activating, activateError, onActivate,
}: TeachActivatePanelProps) {
  const [name, setName] = useState(defaultName);
  /**
   * `defaultName` đến **sau** khi component mount: bản nháp được nạp bất đồng bộ,
   * nên lần render đầu nó luôn là `""` và `useState` (chỉ dùng giá trị khởi tạo
   * MỘT lần) sẽ làm mất gợi ý tên vĩnh viễn — người dùng phải tự nghĩ tên dù hệ
   * thống đã có một cái sẵn. Đồng bộ lại khi gợi ý đổi, nhưng KHÔNG ghi đè chữ
   * người dùng đã gõ: chỉ nhận gợi ý mới khi ô còn trống hoặc đang giữ đúng gợi
   * ý trước đó. Điều chỉnh state ngay trong render (thay vì `useEffect`) là cách
   * React khuyến nghị cho "đổi prop ⇒ đặt lại state", và tránh một nhịp render
   * hiện giá trị cũ.
   */
  const [suggestedName, setSuggestedName] = useState(defaultName);
  if (defaultName !== suggestedName) {
    setSuggestedName(defaultName);
    if (name.trim() === "" || name === suggestedName) setName(defaultName);
  }
  const [workerId, setWorkerId] = useState("");
  const [mode, setMode] = useState<"manual" | "auto">("manual");
  const [freq, setFreq] = useState<ScheduleFreq>("daily");
  const [time, setTime] = useState("07:00");

  const nameReady = name.trim() !== "";
  const ownerReady = workerId !== "";
  const canActivate = nameReady && ownerReady && blockedReason === "" && !activating;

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
            onChange={(event) => setName(event.target.value)}
            placeholder="VD: Đối soát sổ phụ MB hằng ngày"
          />
        </Field>

        <TeachOwnerPicker
          candidates={candidates}
          viewerGroups={viewerGroups}
          loading={loadingCandidates}
          error={candidatesError}
          value={workerId}
          onChange={setWorkerId}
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
                onChange={() => setMode(option.value)}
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
                onChange={(event) => setFreq(event.target.value as ScheduleFreq)}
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
                onChange={(event) => setTime(event.target.value)}
              />
            </Field>
          </div>
        )}

        {activateError && <ErrorNote message={activateError} />}

        <div className="flex flex-wrap items-center gap-3">
          <Button
            disabled={!canActivate}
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
        {!canActivate && !activating && (
          <p className="text-xs leading-5 text-muted" data-testid="teach-activate-blocked">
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
