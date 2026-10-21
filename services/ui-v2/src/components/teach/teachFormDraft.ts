/**
 * Phần BỀN TRƯỚC KÍCH HOẠT của biểu mẫu dạy việc ↔ `form_draft` của phiên — hàm THUẦN
 * (spec `teach-recorded-workflow-e2e` R-7 · R-12 · R-15; INV-1 §3.4; hợp đồng
 * `TeachSessionPatch.form_draft`, handoff S2-L §B-4).
 *
 * Trước đây danh sách tham số của bước lặp và người nhận thêm chỉ sống trong
 * `teachReducer.state.form` tới lúc kích hoạt rồi client mới PUT — F5 trước khi kích hoạt
 * là mất (nợ D-1 của S2-I1), và một quy trình có thể được xuất bản thiếu danh sách. Nay:
 *   • ghi: `formDraftPatch` dựng phần `form_draft` cần gửi (`PATCH /teach/{id}`, server GỘP
 *     NÔNG — khoá gửi thay khoá cũ, khoá không gửi giữ nguyên) — chỉ khoá đã sửa tay và
 *     khác bản server (không vòng ghi lặp);
 *   • đọc: `hydratedFormExtras` nạp lại từ `form_draft` (khoá đang sửa tay thì GIỮ);
 *   • cửa kích hoạt của SERVER lưu danh sách / người nhận / múi giờ (một cửa, R-10).
 * Đề xuất danh sách của composer (`config_draft.param_set_proposal`, S2-H) chỉ là điểm
 * khởi đầu khi người dùng chưa có dòng nào — vẫn sửa được, và chỉ lên server khi kích hoạt.
 */
import { normaliseEmails } from "@/lib/notifyRecipientsApi";
import type { TeachDraft, TeachFormDraft } from "@/lib/teachApi";
import type { ParamScalar } from "@/lib/teachParamSetApi";
import type { TeachParamSetDraft } from "@/components/teach/teachParamSetModel";
import type { TeachFormEdits, TeachFormState, TeachState } from "@/components/teach/teachReducer";

/** Giới hạn server (`routes_teams_drafts` · B-4): ≤ 20 bước lặp, 1..50 dòng, nhãn 1..120 ký tự, ≤ 50 email. */
export const MAX_PARAM_SETS = 20;
export const MAX_ROWS = 50;
export const MAX_ROW_LABEL = 120;
export const MAX_NOTIFY_EXTRAS = 50;

/** Một danh sách như server lưu trong `form_draft.paramSets` (= `WorkflowParamSetPut`). */
export interface StoredParamSet {
  login_policy: "fresh" | "shared";
  rows: { label: string; values: Record<string, ParamScalar> }[];
}

/**
 * Bản nháp → dạng lưu. Dòng chưa có nhãn (đang gõ dở) và ô trống bị bỏ để PATCH không bị
 * 422 giữa chừng; giá trị gửi NGUYÊN chữ người gõ (server ép kiểu bằng validator duy nhất
 * lúc kích hoạt — `param_invalid` có tên khoá). Không còn dòng nào ⇒ `null` (bỏ khoá).
 */
export function storedParamSet(set: TeachParamSetDraft): StoredParamSet | null {
  const rows = set.rows
    .map((row) => ({
      label: row.label.trim().slice(0, MAX_ROW_LABEL),
      values: Object.fromEntries(
        Object.entries(row.values).map(([key, value]) => [key, value.trim()]).filter(([, value]) => value !== ""),
      ),
    }))
    .filter((row) => row.label !== "")
    .slice(0, MAX_ROWS);
  return rows.length > 0 ? { login_policy: set.loginPolicy, rows } : null;
}

export function storedParamSets(sets: Record<string, TeachParamSetDraft>): Record<string, StoredParamSet> {
  const out: Record<string, StoredParamSet> = {};
  for (const [stepId, set] of Object.entries(sets)) {
    const stored = storedParamSet(set);
    if (stored && Object.keys(out).length < MAX_PARAM_SETS) out[stepId] = stored;
  }
  return out;
}

/** Dạng lưu (server / đề xuất composer) → bản nháp có ô chữ. Hình dạng lạ ⇒ `null`. */
export function paramSetFromStored(raw: unknown): TeachParamSetDraft | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const value = raw as { login_policy?: unknown; rows?: unknown };
  if (!Array.isArray(value.rows)) return null;
  const rows = value.rows
    .filter((row): row is { label?: unknown; values?: unknown } => !!row && typeof row === "object")
    .map((row) => {
      const values = row.values && typeof row.values === "object" && !Array.isArray(row.values)
        ? (row.values as Record<string, unknown>) : {};
      return {
        label: typeof row.label === "string" ? row.label : "",
        values: Object.fromEntries(
          Object.entries(values)
            .filter(([, v]) => typeof v === "string" || typeof v === "number" || typeof v === "boolean")
            .map(([k, v]) => [k, String(v)]),
        ),
      };
    });
  return { loginPolicy: value.login_policy === "shared" ? "shared" : "fresh", rows };
}

function savedParamSets(saved: TeachFormDraft | undefined): Record<string, TeachParamSetDraft> {
  const raw = saved?.paramSets;
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: Record<string, TeachParamSetDraft> = {};
  for (const [stepId, set] of Object.entries(raw)) {
    const draft = paramSetFromStored(set);
    if (draft) out[stepId] = draft;
  }
  return out;
}

/** Người nhận thêm như server lưu: email hợp lệ, chữ thường, không trùng, ≤ 50. */
export function storedNotifyExtras(emails: string[]): string[] {
  return normaliseEmails(emails).filter((email) => /^[^@\s]+@[^@\s]+$/.test(email)).slice(0, MAX_NOTIFY_EXTRAS);
}

function savedNotifyExtras(saved: TeachFormDraft | undefined): string[] {
  const raw = saved?.notifyExtras;
  return Array.isArray(raw) ? raw.filter((email): email is string => typeof email === "string") : [];
}

/** Đề xuất danh sách của composer theo id node map (thẻ thân bước lặp, S2-H). */
export function proposedParamSets(draft: TeachDraft): Record<string, TeachParamSetDraft> {
  const out: Record<string, TeachParamSetDraft> = {};
  for (const card of draft.team_proposal?.skills ?? []) {
    const proposal = card.config_draft?.param_set_proposal;
    const mapId = proposal?.map_step_id ?? card.config_draft?.map_step_id;
    const set = paramSetFromStored(proposal);
    if (mapId && set && set.rows.length > 0) out[mapId] = set;
  }
  return out;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Phần `form_draft` cần ghi, hoặc `null` khi server đã khớp. Chỉ khoá NGƯỜI DÙNG đã sửa
 * (`edits`) — mở trang không tự ghi gì. `includeUnsaved` (lúc bấm kích hoạt) gửi cả danh
 * sách đang hiện mà server chưa có (vd đề xuất của composer người dùng giữ nguyên).
 */
export function formDraftPatch(input: {
  form: Pick<TeachFormState, "paramSets" | "notifyExtras" | "schedule"> & Partial<Pick<TeachFormState, "scheduleMode">>;
  edits: TeachFormEdits;
  saved: TeachFormDraft | undefined;
  includeUnsaved?: boolean;
}): Record<string, unknown> | null {
  const { form, edits, saved, includeUnsaved = false } = input;
  const patch: Record<string, unknown> = {};
  if (edits.paramSets || includeUnsaved) {
    const next = storedParamSets(form.paramSets);
    if (!same(next, storedParamSets(savedParamSets(saved)))) patch.paramSets = next;
  }
  if (edits.notifyExtras || includeUnsaved) {
    const next = storedNotifyExtras(form.notifyExtras);
    if (!same(next, savedNotifyExtras(saved))) patch.notifyExtras = next;
  }
  if (edits.schedule && form.schedule.timezone && form.schedule.timezone !== saved?.timezone) {
    patch.timezone = form.schedule.timezone;
  }
  // Lịch chọn ở bảng kích hoạt (cron 5 trường) cũng bền trước kích hoạt — `hydratedForm` đọc lại cron.
  const cron = form.schedule.cron.trim();
  if (edits.schedule && form.scheduleMode === "auto" && cron !== "" && cron !== saved?.schedule) {
    patch.schedule = cron;
    patch.scheduleMode = "auto";
  }
  return Object.keys(patch).length > 0 ? patch : null;
}

/**
 * `paramSets` / `notifyExtras` / múi giờ của biểu mẫu dựng lại từ bản nháp server. Khoá
 * đang sửa tay thì GIỮ (HYDRATE không xoá chữ đang gõ); còn lại theo server, và bước lặp
 * server chưa có danh sách thì lấy đề xuất của composer.
 */
export function hydratedFormExtras(
  draft: TeachDraft, state: Pick<TeachState, "form" | "formEdits">,
): Pick<TeachFormState, "paramSets" | "notifyExtras" | "schedule"> {
  const { form, formEdits } = state;
  const saved = draft.form_draft;
  const paramSets = formEdits.paramSets ? form.paramSets : { ...proposedParamSets(draft), ...savedParamSets(saved) };
  const notifyExtras = formEdits.notifyExtras ? form.notifyExtras : savedNotifyExtras(saved);
  const timezone = !formEdits.schedule && typeof saved?.timezone === "string" && saved.timezone.trim()
    ? saved.timezone.trim() : form.schedule.timezone;
  return { paramSets, notifyExtras, schedule: { ...form.schedule, timezone } };
}
