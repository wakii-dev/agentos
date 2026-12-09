/**
 * Mô hình 4 bước của cột phải trang Dạy việc (spec `ui-ux-polish-wave-2` R-A1) — chiếu THUẦN
 * (không I/O) từ bản nháp + kết quả chạy thử + biểu mẫu kích hoạt sang: mỗi bước xong/còn thiếu/
 * chưa tới, và bước nên mở khi mở trang. Không có luật mới: chỉ ghép các hàm đã có của
 * `teachDraftModel` / `teachPendingModel` / `teachRulesModel`.
 *
 * Bước đang MỞ là trạng thái hiển thị tạm của trang (không phải dữ liệu bền) nên không nằm trong
 * `teachReducer` (INV-1 chỉ nói dữ liệu bền).
 */
import {
  ACTIVATABLE_TRIAL_STATUS, draftSteps, draftUnderstanding, openRuleQuestions, trialStatus,
} from "@/components/teach/teachDraftModel";
import { isDeviceOp } from "@/components/teach/teachDeviceModel";
import { draftRuleGaps } from "@/components/teach/teachRulesModel";
import type { TeachFormState } from "@/components/teach/teachReducer";
import type { HeldActivation } from "@/lib/teachActivationApi";
import type { TeachDraft, TeachTrialVerdict } from "@/lib/teachApi";

export type TeachStepId = "understand" | "steps" | "trial" | "activate";

/** Thứ tự cố định của 4 bước. */
export const TEACH_STEP_IDS: readonly TeachStepId[] = ["understand", "steps", "trial", "activate"];

/** `done` = xong (✓) · `warn` = còn thiếu (hiện `count`) · `todo` = chưa tới. */
export type TeachStepState = "done" | "warn" | "todo";

export interface TeachStepStatus {
  id: TeachStepId;
  state: TeachStepState;
  /** Số việc còn thiếu của bước (0 = không có gì để báo). */
  count: number;
}

export interface TeachStepsInput {
  draft: TeachDraft | null;
  trial: TeachTrialVerdict | null;
  trialStale: boolean;
  form: Pick<TeachFormState, "name" | "workerId">;
  held: HeldActivation | null;
}

function status(id: TeachStepId, done: boolean, count: number): TeachStepStatus {
  return { id, count, state: count > 0 ? "warn" : done ? "done" : "todo" };
}

/**
 * Thẻ kỹ năng có thao tác máy (`fetch`/`tool_call` ghi từ bản ghi) — cùng vị từ với
 * `teachDeviceModel.deviceSteps`; trả id THẺ (khớp `TeachStepView.id`) để gắn nhãn "Trên máy".
 */
export function deviceCardIds(draft: TeachDraft | null): Set<string> {
  const cards = draft?.team_proposal?.skills ?? [];
  return new Set(cards.filter((card) => (card.skill_spec?.operations ?? []).some(isDeviceOp)).map((card) => card.id));
}

/** Trạng thái 4 bước, theo đúng thứ tự `TEACH_STEP_IDS`. */
export function teachSteps(input: TeachStepsInput): TeachStepStatus[] {
  const { draft, trial, trialStale, form } = input;
  const understanding = draftUnderstanding(draft);
  // `openRuleQuestions` đã gồm node CHỜ (D-6) ⇒ không cộng riêng, tránh đếm đôi một bước chờ.
  const stepsMissing = openRuleQuestions(draft).length + draftRuleGaps(draft).length;
  const trialBlocks = trial !== null && !trialStale && !ACTIVATABLE_TRIAL_STATUS.has(trialStatus(trial));
  const trialDone = trial !== null && !trialStale && !trialBlocks;
  return [
    status("understand", understanding.summary !== "", understanding.openQuestions.length),
    status("steps", draftSteps(draft).length > 0, draftSteps(draft).length > 0 ? stepsMissing : 0),
    status("trial", trialDone, trialBlocks ? 1 : 0),
    status("activate", false, (form.name.trim() === "" ? 1 : 0) + (form.workerId === "" ? 1 : 0)),
  ];
}

/** Bước nên mở khi mở trang: bước đầu tiên chưa xong (④ khi ①–③ xong; đang giữ kích hoạt ⇒ ④). */
export function defaultTeachStep(input: TeachStepsInput): TeachStepId {
  if (input.held) return "activate";
  return teachSteps(input).find((item) => item.state !== "done")?.id ?? "activate";
}