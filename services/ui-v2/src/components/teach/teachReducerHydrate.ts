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
import { STEP_PHASE } from "@/components/wizard/wizardResume";
import type { TeachDraft, TeachSamplePreview } from "@/lib/teachApi";
import type {
  TeachBuildState, TeachFormState, TeachState, TeachTurn, WizardStep,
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
  return { ...form, step, name, scheduleMode, scheduleFreq, scheduleTime };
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
