/**
 * Hàm hydrate thuần cho `teachReducer` — tách ra để file reducer nằm dưới budget
 * 500 LOC (code-health §6.2). KHÔNG phải một state container thứ hai: đây chỉ là
 * các hàm thuần `(draft, state) => mảnh state`, reducer vẫn là WRITER DUY NHẤT
 * (INV-1 §3.4). Import type từ `teachReducer` là `import type` nên bị erase lúc
 * biên dịch — không tạo vòng import runtime (chiều runtime chỉ reducer → hydrate).
 */
import {
  FREQ_LABELS, scheduleFieldsFromCron, type ScheduleFreq,
} from "@/components/wizard/schedule";
import { cronFromFields, fieldsFromCron, isValidCron } from "@/components/wizard/schedule/scheduleModel";
import { STEP_PHASE } from "@/components/wizard/wizardResume";
import { hydratedFormExtras } from "@/components/teach/teachFormDraft";
import type { TeachDraft, TeachSamplePreview, TeachTrialVerdict } from "@/lib/teachApi";
import type {
  TeachBuildState, TeachFormPatch, TeachFormState, TeachState, TeachTurn, WizardStep,
} from "@/components/teach/teachReducer";

/** `phase` server ghi → bước biểu mẫu. Nghịch đảo của `STEP_PHASE` (không gõ lại). */
export const PHASE_STEP: Record<string, WizardStep> = Object.fromEntries(
  Object.entries(STEP_PHASE).map(([step, phase]) => [phase, Number(step) as WizardStep]),
);

export function isWizardStep(value: unknown): value is WizardStep {
  return value === 2 || value === 3 || value === 4 || value === 5;
}

export function hydratedTurns(draft: TeachDraft): TeachTurn[] {
  const history = draft.chat_history ?? [];
  return history.map((message) => ({ ...message, streaming: false }));
}

/**
 * Khung "File mẫu" dựng lại từ bản nháp server (O-5). Luật (một chỗ duy nhất):
 * 1. Server quyết định phiên giữ file NÀO (`uploaded_samples` là kho mẫu thật).
 * 2. Vài dòng xem trước của phiên này được GIỮ (bản nháp không mang `rows`).
 * 3. Không làm biến mất thẻ người dùng vừa tạo — slot FE chưa có ở server giữ ở cuối.
 * 4. Khoá `uploaded_samples` vắng mặt ⇒ không đổi gì (backend cũ).
 * Tên file rỗng thì lùi về `slot` (slot Portal chính là tên file).
 */
export function hydratedSamples(
  draft: TeachDraft, current: TeachSamplePreview[],
): TeachSamplePreview[] {
  const persisted = draft.uploaded_samples;
  if (!Array.isArray(persisted)) return current;
  const localBySlot = new Map(current.map((sample) => [sample.slot, sample]));
  const merged = persisted.map((sample) => {
    const local = localBySlot.get(sample.slot);
    localBySlot.delete(sample.slot);
    return {
      slot: sample.slot,
      filename: sample.filename || local?.filename || sample.slot,
      columns: sample.columns?.length ? sample.columns : local?.columns ?? [],
      rows: local?.rows ?? [],
    };
  });
  return [...merged, ...localBySlot.values()];
}

/**
 * Bước đang dở của phiên, suy từ CHÍNH bản nháp server (không tin một field duy nhất):
 * đã kích hoạt ⇒ 5; `phase` durable nhưng bản nháp cũ có thể kẹt ở `recruit` nên
 * không tin một mình; `v2_setup.step` là bước xa nhất biểu mẫu từng tới; có
 * `current_graph`/`team_proposal` ⇒ bước 3 đã chạy xong. Lấy `max` để field cũ/thiếu
 * không kéo người dùng về đầu.
 */
export function resumedStep(draft: TeachDraft): WizardStep {
  if (draft.activation) return 5;
  const setup = draft.v2_setup ?? {};
  const fromPhase = PHASE_STEP[String(draft.phase ?? "")] ?? 2;
  const fromSetup = isWizardStep(setup.step) ? setup.step : 2;
  const fromData = draft.current_graph || draft.team_proposal ? 3 : 2;
  const furthest = Math.max(fromPhase, fromSetup, fromData);
  return isWizardStep(furthest) ? furthest : 2;
}

/**
 * Biểu mẫu dựng lại từ bản nháp server. Field người dùng đang sửa thì GIỮ
 * (`formEdits`), còn lại theo server. `scheduleMode` và cặp `freq`/`time` nạp độc
 * lập: mode là enum luôn có mặt, freq/time chỉ có nghĩa khi đã lưu chuỗi lịch.
 */
export function hydratedForm(draft: TeachDraft, state: TeachState): TeachFormState {
  // Danh sách tham số / người nhận thêm / múi giờ: bền trước kích hoạt qua `form_draft` (INV-1).
  const base = hydratedSchedule(draft, state);
  const extras = hydratedFormExtras(draft, state);
  return { ...base, ...extras, schedule: { ...base.schedule, timezone: extras.schedule.timezone } };
}

function hydratedSchedule(draft: TeachDraft, state: TeachState): TeachFormState {
  const form = state.form;
  // Chưa ai chốt bước ⇒ suy lại từ bản nháp MỚI NHẤT (không phải lần nạp đầu).
  const step = state.stepPinned ? form.step : resumedStep(draft);
  const name = state.formEdits.name ? form.name : draft.name || form.name;
  if (state.formEdits.schedule) return { ...form, step, name };
  const saved = draft.form_draft ?? {};
  const scheduleMode = saved.scheduleMode === "auto" || saved.scheduleMode === "manual"
    ? saved.scheduleMode
    : form.scheduleMode;
  const schedule = typeof saved.schedule === "string" ? saved.schedule : "";
  if (schedule === "") return { ...form, step, name, scheduleMode };
  const fromCron = scheduleFieldsFromCron(schedule);
  const scheduleFreq = typeof saved.scheduleFreq === "string" && saved.scheduleFreq in FREQ_LABELS
    ? (saved.scheduleFreq as ScheduleFreq)
    : fromCron.freq;
  const scheduleTime = typeof saved.scheduleTime === "string" && /^\d{2}:\d{2}$/.test(saved.scheduleTime)
    ? saved.scheduleTime
    : fromCron.time;
  // Lịch đã lưu là cron 5 trường (R-12) ⇒ dùng nguyên; câu lời (wizard cũ) ⇒ dựng cron từ ô.
  const cron = isValidCron(schedule) ? schedule.trim() : syncedScheduleForm(
    { ...form, scheduleFreq, scheduleTime }, { scheduleFreq, scheduleTime },
  ).schedule.cron;
  return { ...form, step, name, scheduleMode, scheduleFreq, scheduleTime, schedule: { ...form.schedule, cron } };
}

/**
 * Một lần sửa lịch giữ HAI cách nhìn của CÙNG lịch khớp nhau (một luật, ở reducer): biểu mẫu
 * dự phòng sửa `scheduleFreq/Time` ⇒ cron dựng lại; bảng kích hoạt sửa `schedule` (cron) ⇒
 * `scheduleFreq/Time` đọc ngược lại khi cron là dạng đơn giản (ngày/tuần/tháng). Lũy kế
 * (`mtd`/`wtd`) chạy mỗi ngày ⇒ cron mỗi ngày.
 */
export function syncedScheduleForm(form: TeachFormState, patch: TeachFormPatch): TeachFormState {
  const next = { ...form, ...patch };
  if (patch.schedule) {
    const fields = fieldsFromCron(patch.schedule.cron);
    if (fields.kind === "custom") return next;
    return { ...next, scheduleFreq: fields.kind, scheduleTime: fields.time };
  }
  if (!("scheduleFreq" in patch) && !("scheduleTime" in patch)) return next;
  const kind = next.scheduleFreq === "weekly" || next.scheduleFreq === "monthly" ? next.scheduleFreq : "daily";
  const current = fieldsFromCron(form.schedule.cron);
  const cron = cronFromFields({ kind, time: next.scheduleTime, weekday: current.weekday, day: current.day });
  return { ...next, schedule: { ...form.schedule, cron } };
}

/**
 * Bước 3 dựng lại từ `v2_setup` (nguồn bền của cách tính + đội đã dựng). Fail-safe:
 * 1. Khoá `v2_setup` vắng mặt ⇒ không đổi gì (không xoá trắng theo khoá không tồn tại).
 * 2. Field FE đang giữ thì giữ (`formEdits`) — cột đang sửa chưa persist / đội vừa bỏ.
 * `nonce`/`fullValidate` không đụng ở đây (query riêng của `FullValidatePanel` nắm).
 */
export function hydratedBuild(draft: TeachDraft, state: TeachState): TeachBuildState {
  const build = state.build;
  const setup = draft.v2_setup;
  if (!setup) return build;
  const edits = state.formEdits;
  return {
    ...build,
    columns: edits.columns ? build.columns : setup.columns ?? setup.built?.columns ?? build.columns,
    outputConfig: edits.outputConfig ? build.outputConfig : setup.output_config ?? build.outputConfig,
    built: edits.built ? build.built : setup.built ?? null,
  };
}

/**
 * Phán quyết chạy thử bền mà server lưu (`trial_status.latest` — BE
 * `teams_trial_state.py`: `{overall_status, mode, real_pass, any_simulated,
 * not_ready, …}`) → `TeachTrialVerdict`. Allow-list theo KIỂU: chỉ field đã biết,
 * đúng kiểu, mới được chép; field lạ/sai kiểu bị bỏ. Thiếu `overall_status` hợp lệ
 * thì cổng kích hoạt (`teachDraftModel.activationReadiness`, cũng allow-list) nói
 * "chưa đọc được" — KHÔNG bao giờ tự suy thành đạt (fail-closed, TD-0534).
 */
export function trialVerdictFromStatus(status: unknown): TeachTrialVerdict | null {
  if (!status || typeof status !== "object") return null;
  const latest = (status as { latest?: unknown }).latest;
  if (!latest || typeof latest !== "object" || Array.isArray(latest)) return null;
  const raw = latest as Record<string, unknown>;
  const verdict: TeachTrialVerdict = {};
  for (const key of ["overall_status", "mode"] as const) {
    if (typeof raw[key] === "string") verdict[key] = raw[key] as string;
  }
  for (const key of ["real_pass", "any_simulated", "not_ready"] as const) {
    if (typeof raw[key] === "boolean") verdict[key] = raw[key] as boolean;
  }
  if (Object.keys(verdict).length === 0) return null;
  // R-4 (teach-unpivot-honest-build, OQ-4): kết quả so + xem trước lưu cùng phán quyết.
  // Chỉ chép khi là object; `trialView` đọc phòng thủ từng field bên trong.
  for (const key of ["output_check", "output_preview"] as const) {
    const value = raw[key];
    if (value && typeof value === "object" && !Array.isArray(value)) {
      (verdict as Record<string, unknown>)[key] = value;
    }
  }
  return verdict;
}

/**
 * Chạy thử khi mở lại phiên. Kết quả của CHÍNH phiên này (vừa bấm chạy) thắng bản
 * nháp; còn không thì dựng từ `trial_status.latest` (phán quyết) + `trial_results`
 * (các dòng). Trước TD-0534 chỉ có các dòng ⇒ verdict không có `overall_status` ⇒
 * mở lại một phiên đã chạy thử xanh vẫn bị khoá kích hoạt, và một phiên `not_ready`
 * (BE xoá sạch `trial_results`) hiện như "chưa chạy thử lần nào".
 */
export function hydratedTrial(draft: TeachDraft, current: TeachTrialVerdict | null): TeachTrialVerdict | null {
  if (current) return current;
  const verdict = trialVerdictFromStatus(draft.trial_status);
  const rows = draft.trial_results ?? [];
  if (!verdict && rows.length === 0) return null;
  return { ...verdict, ...(rows.length > 0 ? { results: rows } : {}) };
}

/** Gắn thêm chữ vào lượt trợ giúp đang stream; tạo lượt mới nếu chưa có. */
export function appendDelta(turns: TeachTurn[], text: string): TeachTurn[] {
  const last = turns[turns.length - 1];
  if (last && last.role === "assistant" && last.streaming) {
    return [...turns.slice(0, -1), { ...last, content: last.content + text }];
  }
  return [...turns, { role: "assistant", content: text, streaming: true }];
}

/** Đóng lượt đang stream bằng câu trả lời cuối do server chốt. */
export function settleAssistantTurn(turns: TeachTurn[], reply: string, turnId: string): TeachTurn[] {
  const last = turns[turns.length - 1];
  if (last && last.role === "assistant" && last.streaming) {
    return [...turns.slice(0, -1), { ...last, content: reply || last.content, streaming: false, turn_id: turnId }];
  }
  if (!reply) return turns;
  return [...turns, { role: "assistant", content: reply, streaming: false, turn_id: turnId }];
}
