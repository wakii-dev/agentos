/**
 * Bước "làm trên máy" của bản nháp — chiếu **thuần** (không I/O) từ bản nháp + danh
 * sách bản ghi của phiên sang thứ khung "Bước làm trên máy" hiển thị.
 *
 * Bước máy = thẻ kỹ năng có thao tác `fetch` (tải file) hoặc `tool_call` (điền và gửi
 * biểu mẫu, đọc lại kết quả — spec mcp-enablement R-8) với `source: "recording"` và
 * `access_method: "device_recording"` (cùng vị từ với
 * `services/runtime/ai/device_step.py::is_device_recording_op`). Khoá bước
 * (`step_key`) = `config_draft.step_key`, không có thì là `id` của thẻ — đúng luật
 * backend dùng để gắn bản ghi (`_provisional_recording_binding`).
 */
import type { TeachDraft, TeachMapFoldProposal, TeachSkillCard, TeachSpecOperation } from "@/lib/teachApi";
import type { RecordingEffect, TeachStepRecording } from "@/lib/deviceStepApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  recording: { id: "teach.device-model.recording", defaultMessage: "Bản ghi", description: "Tên thay thế khi bản ghi thao tác chưa có tên" },
  reusable: { id: "teach.device-model.reusable", defaultMessage: "{name} — {count} bước (từ “{owner}”)", description: "Lựa chọn dùng lại bản ghi: tên, số bước, bước đang sở hữu" },
});

export const DEVICE_ACCESS_METHOD = "device_recording";

export interface DeviceStepView {
  stepKey: string;
  /** Id kỹ năng cho cổng sửa đặc tả. */
  skillId: string;
  opId: string;
  name: string;
  /** Tham số cố định đã lưu trên server (`dynamic_params`). */
  fixedParams: Record<string, string>;
  targetUrl: string;
  /** Bản ghi đang gắn vào bước (null = chưa ghi). */
  recording: TeachStepRecording | null;
  /** `true` = bước gửi biểu mẫu và đọc lại kết quả (R-8); `false` = bước tải file. */
  submitsForm: boolean;
  /**
   * Id node lặp (map) bọc bước này — `null` = bước chạy MỘT lần (hồ sơ Chrome mặc định,
   * R-20a). Có ⇒ bước chạy một lần cho mỗi dòng của danh sách tham số (R-7).
   */
  mapStepId: string | null;
  /** "Loại thao tác" composer đề xuất (`config_draft.proposed_effect`, S2-H) — chỉ là gợi ý. */
  proposedEffect: RecordingEffect | null;
}

export function isDeviceOp(op: TeachSpecOperation | undefined | null): boolean {
  if (!op || (op.kind !== "fetch" && op.kind !== "tool_call")) return false;
  const params = op.params ?? {};
  return params.source === "recording" && params.access_method === DEVICE_ACCESS_METHOD;
}

function stringMap(value: unknown): Record<string, string> {
  if (!value || typeof value !== "object" || Array.isArray(value)) return {};
  const out: Record<string, string> = {};
  for (const [key, raw] of Object.entries(value as Record<string, unknown>)) {
    if (typeof raw === "string") out[key] = raw;
  }
  return out;
}

/** Node map bọc một thẻ: `data.body` trỏ id thẻ (hoặc id đặc tả / khoá bước). */
export function mapStepOf(draft: TeachDraft | null, ids: string[]): string | null {
  const nodes = draft?.current_graph?.nodes ?? [];
  const map = nodes.find((node) => node.type === "map" && ids.includes(String(node.data?.body ?? "")));
  return map ? map.id : null;
}

function stepFromCard(
  card: TeachSkillCard, recordings: TeachStepRecording[], draft: TeachDraft | null,
): DeviceStepView | null {
  const op = (card.skill_spec?.operations ?? []).find(isDeviceOp);
  if (!op) return null;
  const stepKey = card.config_draft?.step_key || card.id;
  const params = op.params ?? {};
  return {
    stepKey,
    skillId: card.skill_spec?.skill_id || card.id,
    opId: op.id,
    name: (card.name ?? "").trim(),
    fixedParams: stringMap(params.dynamic_params),
    targetUrl: typeof params.target_url === "string" ? params.target_url : "",
    recording: recordings.find((row) => row.step_key === stepKey) ?? null,
    submitsForm: op.kind === "tool_call",
    mapStepId: mapStepOf(draft, [card.id, card.skill_spec?.skill_id ?? "", stepKey].filter(Boolean)),
    proposedEffect: card.config_draft?.proposed_effect === "read" || card.config_draft?.proposed_effect === "write"
      ? card.config_draft.proposed_effect : null,
  };
}

/** Các bước máy của bản nháp, theo thứ tự thẻ. */
export function deviceSteps(draft: TeachDraft | null, recordings: TeachStepRecording[]): DeviceStepView[] {
  const cards = draft?.team_proposal?.skills ?? [];
  return cards
    .map((card) => stepFromCard(card, recordings, draft))
    .filter((step): step is DeviceStepView => step !== null);
}

/** Đề xuất gộp bước lặp của bản nháp (server tính khi đọc; rỗng khi không có). */
export function foldProposals(draft: TeachDraft | null): TeachMapFoldProposal[] {
  const items = draft?.team_proposal?.fold_proposals;
  return Array.isArray(items)
    ? items.filter((item) => item?.kind === "map_fold" && typeof item.recording_id === "string" && item.recording_id !== "")
    : [];
}

/** Khoá "đang bận" của một đề xuất gộp trong `device.busyStep` (không trùng khoá bước). */
export function foldBusyKey(recordingId: string): string {
  return `map-fold:${recordingId}`;
}

export interface ReusableRecording {
  recordingId: string;
  label: string;
}

/**
 * Bản ghi có thể dùng lại cho `stepKey`: mọi bản ghi đã gắn vào bước KHÁC của phiên,
 * mỗi bản ghi một lần, trừ bản đang gắn vào chính bước này.
 */
export function reusableRecordings(
  recordings: TeachStepRecording[],
  stepKey: string,
  stepNames: Record<string, string> = {},
): ReusableRecording[] {
  const current = recordings.find((row) => row.step_key === stepKey)?.recording_id;
  const seen = new Set<string>();
  const out: ReusableRecording[] = [];
  for (const row of recordings) {
    if (row.step_key === stepKey || row.recording_id === current || seen.has(row.recording_id)) continue;
    seen.add(row.recording_id);
    const owner = stepNames[row.step_key] || row.step_key;
    out.push({
      recordingId: row.recording_id,
      label: t(MSG.reusable, { name: row.name || t(MSG.recording), count: row.step_count, owner }),
    });
  }
  return out;
}

/** Tham số đang hiển thị = bản server, đè bằng phần người dùng đang sửa (nếu có). */
export function effectiveParams(
  step: DeviceStepView,
  edits: Record<string, string> | undefined,
): Record<string, string> {
  return { ...step.fixedParams, ...(edits ?? {}) };
}

/**
 * Loại thao tác hiệu lực của bản ghi (TD-0674): chỉ đúng `"read"` mới là đọc; `null`,
 * thiếu hay giá trị lạ đều là `"write"` (fail-closed — máy hỏi trước khi gửi).
 */
export function effectiveEffect(recording: TeachStepRecording | null): RecordingEffect {
  return recording?.effect === "read" ? "read" : "write";
}
