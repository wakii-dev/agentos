/**
 * Ghi phần bền-trước-kích-hoạt của biểu mẫu dạy việc (danh sách tham số của bước lặp, người
 * nhận thêm, múi giờ lịch) vào `form_draft` của phiên — spec `teach-recorded-workflow-e2e`
 * R-7 · R-12 · R-15, INV-1 (§3.4).
 *
 * Không giữ state: giá trị nằm trong `teachReducer.state.form` (writer duy nhất); hook chỉ
 * làm I/O — gõ xong 500 ms thì `PATCH` (kèm `draft_version`, qua `useTeachSession.patchDraft`;
 * 409 ⇒ reducer nạp lại rồi hook gửi lại trên bản mới), và `flush` trước khi kích hoạt để cửa
 * kích hoạt của server đọc đúng thứ người dùng đang thấy. Phần cần gửi do hàm thuần
 * `formDraftPatch` quyết (chỉ khoá đã sửa tay và khác server ⇒ không có vòng ghi lặp).
 */
import { useCallback, useEffect, useRef, type Dispatch } from "react";
import { ApiError } from "@/lib/http";
import { teachErrorMessage } from "@/lib/teachApi";
import { formDraftPatch } from "@/components/teach/teachFormDraft";
import type { TeachAction, TeachState } from "@/components/teach/teachReducer";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";

/** Nhịp gom các lần gõ trước khi ghi (cùng nhịp với tên/lịch ở biểu mẫu dự phòng). */
export const FORM_DRAFT_DEBOUNCE_MS = 500;

const KEY_LABELS: Record<string, MessageDescriptor> = defineMessages({
  paramSets: { id: "teach.use-teach-form-draft.key.param-sets", defaultMessage: "danh sách tham số của bước lặp", description: "Tên phần biểu mẫu sai (chèn vào câu lỗi): tham số bước lặp" },
  notifyExtras: { id: "teach.use-teach-form-draft.key.notify-extras", defaultMessage: "người nhận thêm", description: "Tên phần biểu mẫu sai: người nhận thêm" },
  timezone: { id: "teach.use-teach-form-draft.key.timezone", defaultMessage: "múi giờ", description: "Tên phần biểu mẫu sai: múi giờ" },
});

const MSG = defineMessages({
  invalid: { id: "teach.use-teach-form-draft.invalid", defaultMessage: "Chưa lưu được bản nháp: {fields} không hợp lệ.", description: "Lỗi lưu bản nháp biểu mẫu; {fields} = các phần sai" },
  failed: { id: "teach.use-teach-form-draft.failed", defaultMessage: "Chưa lưu được bản nháp — thử lại sau ít phút.", description: "Lỗi lưu bản nháp biểu mẫu chung" },
});

/** 422 `{error: VALIDATION_ERROR, fields: {khoá: lý do}}` của PATCH ⇒ câu nêu đúng phần sai. */
export function formDraftSaveError(error: unknown): string {
  if (error instanceof ApiError && error.status === 422) {
    try {
      const body = JSON.parse(error.body) as { detail?: { fields?: Record<string, unknown> }; fields?: Record<string, unknown> };
      const fields = Object.keys(body.detail?.fields ?? body.fields ?? {});
      if (fields.length > 0) {
        return t(MSG.invalid, { fields: fields.map((key) => (key in KEY_LABELS ? t(KEY_LABELS[key]) : key)).join(", ") });
      }
    } catch {
      // không phải body có `fields` — dùng định dạng chung bên dưới
    }
  }
  return teachErrorMessage(error, t(MSG.failed));
}

export function useTeachFormDraft(input: {
  state: TeachState;
  dispatch: Dispatch<TeachAction>;
  /** `useTeachSession.patchDraft` — `false` = 409 (đã yêu cầu nạp lại). */
  patchDraft: (body: Record<string, unknown>) => Promise<boolean>;
}): { flush: (state: TeachState) => Promise<boolean> } {
  const { state, dispatch, patchDraft } = input;
  const { draft, form, formEdits } = state;
  // Handle I/O (không phải dữ liệu hiển thị): hẹn giờ ghi + phần vừa gửi (chặn gửi trùng).
  const timer = useRef<number | null>(null);
  const lastSent = useRef<string | null>(null);

  const save = useCallback(async (patch: Record<string, unknown>) => {
    const key = JSON.stringify(patch);
    lastSent.current = key;
    try {
      if (await patchDraft({ form_draft: patch })) dispatch({ type: "FORM_SAVED" });
      else lastSent.current = null; // 409: bản mới về thì gửi lại
    } catch (error) {
      dispatch({ type: "FORM_SAVE_FAILED", message: formDraftSaveError(error) });
    }
  }, [patchDraft, dispatch]);

  useEffect(() => {
    if (!draft) return undefined;
    const patch = formDraftPatch({
      form: { paramSets: form.paramSets, notifyExtras: form.notifyExtras, schedule: form.schedule, scheduleMode: form.scheduleMode },
      edits: formEdits,
      saved: draft.form_draft,
    });
    if (!patch || JSON.stringify(patch) === lastSent.current) return undefined;
    timer.current = window.setTimeout(() => { timer.current = null; void save(patch); }, FORM_DRAFT_DEBOUNCE_MS);
    return () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
      timer.current = null;
    };
  }, [draft, form.paramSets, form.notifyExtras, form.schedule, form.scheduleMode, formEdits, save]);

  /**
   * Ghi NGAY phần còn chờ (kể cả danh sách đề xuất người dùng giữ nguyên) trước khi kích hoạt.
   * `false` = bản nháp vừa đổi ở cửa khác (409). Lỗi khác ném ra cho chỗ gọi nói rõ.
   */
  const flush = useCallback(async (current: TeachState): Promise<boolean> => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    const patch = formDraftPatch({
      form: current.form, edits: current.formEdits, saved: current.draft?.form_draft, includeUnsaved: true,
    });
    if (!patch) return true;
    lastSent.current = JSON.stringify(patch);
    const ok = await patchDraft({ form_draft: patch });
    if (!ok) lastSent.current = null;
    return ok;
  }, [patchDraft]);

  return { flush };
}
