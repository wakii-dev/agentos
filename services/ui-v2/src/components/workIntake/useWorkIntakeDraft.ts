/**
 * I/O của bản nháp "Đăng ký Oshin số" (spec work-intake T-16, R-19): đọc phiếu, lưu nháp, các nút của 3 bước.
 * Không giữ dữ liệu: mọi thứ nằm trong `workIntakeReducer` (writer duy nhất, INV-1); hook chỉ gửi/nhận.
 *
 * Lưu nháp (mẫu `useTeachFormDraft.ts:20,49`): gõ xong 500 ms thì gửi phần đang chưa lưu, MỘT request một lúc
 * (revision nối tiếp), theo thứ tự lời kể → câu trả lời → 6 RÕ, mỗi lần kèm `expected_revision`. 409
 * `WORK_INTAKE_STALE_REVISION` ⇒ đọc lại phiếu, `HYDRATE` (giữ phần chưa lưu) rồi gửi lại trên revision mới.
 * Lỗi khác ⇒ `SAVE_FAILED` (câu nhìn thấy), không thử lại ngầm.
 *
 * Phiếu chưa có trên server: lần lưu đầu tạo nháp (`POST /work-intake`, cần tên việc — hợp đồng
 * `WorkIntakeCreate.title` minLength 1) rồi báo `onCreated(id)` để trang `navigate(replace)` sang `/:id/story`.
 * Đổi chế độ khi đã có phiếu (D4): chế độ mới đi cùng lời kể đã xoá trong cùng `PUT /story`.
 */
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { fileProblemMessage, isAllowedFile, type FileProblem } from "@/components/feedback/feedbackFiles";
import {
  initialWorkIntakeState, isDirty, storyToWire, workIntakeReducer, type WorkIntakeAction, type WorkIntakeDraftState,
} from "@/components/workIntake/workIntakeReducer";
import { formatApiError } from "@/lib/teachErrors";
import { defineMessages, t } from "@/lib/i18n";
import { WORK_INTAKE_KEYS, buildAttachmentForm, workIntakeApi, workIntakeErrorCode } from "@/lib/workIntakeApi";
import type {
  WorkIntake, WorkIntakeAttachmentRole, WorkIntakeDuplicateAckPost, WorkIntakeSettings, WorkIntakeWorkplaceMode,
} from "@/lib/workIntakeTypes";

/** Nhịp gom các lần gõ trước khi ghi (cùng nhịp `useTeachFormDraft`). */
export const WORK_INTAKE_SAVE_DEBOUNCE_MS = 500;
/** Số lần đọc lại + gửi lại liên tiếp sau 409 trước khi báo lỗi (hai tab cùng gõ không quay vòng mãi). */
const MAX_STALE_RETRIES = 3;

const MSG = defineMessages({
  saveFailed: { id: "work.intake.draft.save-failed", defaultMessage: "Chưa lưu được bản nháp — thử lại sau ít phút.", description: "Lỗi lưu nháp phiếu đăng ký chung" },
  needTitle: { id: "work.intake.draft.need-title", defaultMessage: "Điền \"Việc anh/chị muốn giao là gì?\" trước để lưu phiếu và gửi file.", description: "Chưa có tên việc nên chưa tạo được phiếu nháp (tên là bắt buộc khi tạo)" },
  stale: { id: "work.intake.draft.stale", defaultMessage: "Phiếu vừa được sửa ở nơi khác. Đã tải lại bản mới nhất — anh/chị kiểm tra rồi thử lại.", description: "Lỗi khi phiếu đổi ở tab khác nhiều lần liên tiếp" },
  needAttest: { id: "work.intake.draft.need-attest", defaultMessage: "Anh/chị cần xác nhận đã che dữ liệu khách hàng trong file mẫu trước khi gửi phiếu.", description: "Chặn gửi phiếu khi người gửi chưa tự xác nhận đã che dữ liệu khách hàng (R-12)" },
  refreshFailed: { id: "work.intake.draft.refresh-failed", defaultMessage: "Chưa tải lại được phiếu — phiếu đang hiện có thể chưa mới nhất.", description: "Lỗi đọc lại phiếu (phiếu 6 RÕ có thể cũ)" },
  fileTooBig: { id: "work.intake.draft.file-too-big", defaultMessage: "File {name} lớn quá mức cho phép.", description: "Một tệp vượt trần dung lượng mỗi tệp; {name} = tên tệp" },
});

export interface UseWorkIntakeDraftOptions {
  /** Phiếu đang mở; `null` = phiếu mới (`/work-intake/new`). */
  intakeId: string | null;
  /** Chế độ ban đầu của phiếu mới. */
  initialMode?: WorkIntakeWorkplaceMode;
  /** Vừa tạo nháp trên server (trang chuyển URL sang `/:id/story`). */
  onCreated?: (intakeId: string) => void;
}

export interface WorkIntakeDraft {
  state: WorkIntakeDraftState;
  dispatch: (action: WorkIntakeAction) => void;
  settings: WorkIntakeSettings | undefined;
  /** Đang đọc phiếu / settings lần đầu. */
  loading: boolean;
  /** Lỗi đọc phiếu (404, 403…) — trang hiện trạng thái Portal tương ứng. */
  loadError: unknown;
  /** Lỗi của nút vừa bấm (câu cho người dùng). */
  actionError: string | null;
  busy: boolean;
  /** Ghi ngay mọi phần chưa lưu; `false` = còn phần chưa lưu được (lỗi đã ở `state.saveError`). */
  flush: () => Promise<boolean>;
  /** Lưu rồi đọc lại phiếu (phiếu 6 RÕ server chiếu lại theo lời kể + câu trả lời mới nhất, D8). */
  refresh: () => Promise<void>;
  /** "Gửi cho Oshin số": lưu → `POST /ask` ⇒ id phiếu (`null` khi chưa gửi được, lỗi ở `actionError`). */
  ask: () => Promise<string | null>;
  /**
   * "Tôi xác nhận phiếu 6 RÕ": lưu → `POST /submit` ⇒ phiếu đã cấp mã. `"attest"` = server (hoặc state lấy từ
   * server) nói chưa xác nhận che dữ liệu (D31: thêm tệp xoá xác nhận) ⇒ form hỏi lại hộp xác nhận.
   */
  submit: () => Promise<WorkIntake | "attest" | null>;
  /**
   * Tải tệp cho một bước. `replace` (ô tệp của bước, prototype P:460 thay danh sách mỗi lần chọn): tải xong mới
   * gỡ các tệp cũ cùng bước + vai trò, nên tải lỗi không làm mất tệp cũ.
   */
  uploadFiles: (stepKey: string | null, role: WorkIntakeAttachmentRole, files: File[], replace?: boolean) => Promise<boolean>;
  removeFile: (attachmentId: string) => Promise<void>;
  /** Bỏ một bước (khi còn ≥2, P:413) kèm gỡ mọi tệp của bước đó (tệp đi theo bước như prototype P:464). */
  removeStep: (stepKey: string) => Promise<void>;
  ackDuplicate: (body: WorkIntakeDuplicateAckPost) => Promise<boolean>;
}

export function useWorkIntakeDraft(options: UseWorkIntakeDraftOptions): WorkIntakeDraft {
  const { intakeId, initialMode = "office", onCreated } = options;
  const queryClient = useQueryClient();
  const [state, dispatchRaw] = useReducer(workIntakeReducer, initialMode, initialWorkIntakeState);
  // Handle I/O (không phải dữ liệu hiển thị): bản state mới nhất cho vòng lưu async, hẹn giờ, vòng đang chạy.
  const stateRef = useRef(state);
  stateRef.current = state;
  const timer = useRef<number | null>(null);
  const running = useRef<Promise<boolean> | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const dispatch = useCallback((action: WorkIntakeAction) => {
    stateRef.current = workIntakeReducer(stateRef.current, action);
    dispatchRaw(action);
  }, []);

  const settingsQ = useQuery({ queryKey: WORK_INTAKE_KEYS.settings, queryFn: () => workIntakeApi.settings(), staleTime: 5 * 60 * 1000 });
  const settingsRef = useRef(settingsQ.data);
  settingsRef.current = settingsQ.data;
  const id = intakeId ?? state.intakeId;
  const detailQ = useQuery({
    queryKey: WORK_INTAKE_KEYS.detail(id ?? ""), queryFn: () => workIntakeApi.get(id!), enabled: id !== null, retry: false,
  });
  useEffect(() => {
    if (detailQ.data) dispatch({ type: "HYDRATE", detail: detailQ.data });
  }, [detailQ.data, dispatch]);
  // Đọc lại thất bại khi ĐÃ có phiếu (refresh, sau 409, refetch nền) ⇒ câu nhìn thấy, giữ phiếu đang sửa; chỉ lỗi
  // của lần đọc ĐẦU mới là `loadError` (trang trạng thái Portal).
  const refetchError = detailQ.data ? detailQ.error : null;
  useEffect(() => {
    if (refetchError) dispatch({ type: "SAVE_FAILED", message: formatApiError(refetchError, t(MSG.refreshFailed)) });
  }, [refetchError, dispatch]);

  const reload = useCallback(async (target: string) => {
    const detail = await queryClient.fetchQuery({ queryKey: WORK_INTAKE_KEYS.detail(target), queryFn: () => workIntakeApi.get(target), staleTime: 0 });
    dispatch({ type: "HYDRATE", detail });
  }, [queryClient, dispatch]);

  /** Gửi MỘT phần chưa lưu. `"done"` = không còn gì / không gửi được lúc này; `"more"` = gửi tiếp. */
  const saveOne = useCallback(async (): Promise<"done" | "more" | "stale" | "failed"> => {
    const s = stateRef.current;
    try {
      if (isDirty(s, "story")) {
        let current = s.intakeId;
        if (current === null) {
          if (!s.title.trim()) return "done";
          // Chuỗi chưa chọn ⇒ chip đầu của chế độ (chip đang sáng); hub `frt` có 2 khối văn phòng nên server đòi chuỗi.
          const chain = s.chain ?? settingsRef.current?.workplace_options.find((o) => o.mode === s.mode)?.chain;
          const created = await workIntakeApi.createDraft({
            title: s.title.trim(), workplace_mode: s.mode, ...(chain ? { workplace_chain: chain } : {}),
          });
          dispatch({ type: "CREATED", intake: created });
          current = created.intake_id;
          onCreated?.(current);
        }
        const upTo = stateRef.current.edits.story;
        const latest = stateRef.current;
        const intake = await workIntakeApi.putStory(current, {
          story: storyToWire(latest.story),
          ...(latest.title.trim() ? { title: latest.title.trim() } : {}),
          ...(latest.modeDirty ? { workplace_mode: latest.mode, ...(latest.chain !== null ? { workplace_chain: latest.chain } : {}) } : {}),
        }, latest.revision!);
        dispatch({ type: "SAVED", part: "story", upTo, intake });
        return "more";
      }
      if (s.intakeId === null || s.revision === null) return "done";
      if (isDirty(s, "answers")) {
        const upTo = s.edits.answers;
        const ids = new Set(s.questions.map((q) => q.question_id));
        const intake = await workIntakeApi.putAnswers(s.intakeId, {
          answers: Object.values(s.answers).filter((a) => ids.has(a.question_id)),
          missing_file_notes: s.missingFiles,
          expected_revision: s.revision,
        });
        dispatch({ type: "SAVED", part: "answers", upTo, intake });
        return "more";
      }
      if (isDirty(s, "sixClear")) {
        const upTo = s.edits.sixClear;
        const res = await workIntakeApi.putSixRo(s.intakeId, s.sixClearEdits, s.revision);
        dispatch({ type: "SAVED", part: "sixClear", upTo, revision: res.revision, sixRo: res.six_ro });
        return "more";
      }
      return "done";
    } catch (error) {
      if (workIntakeErrorCode(error) === "WORK_INTAKE_STALE_REVISION") return "stale";
      dispatch({ type: "SAVE_FAILED", message: formatApiError(error, t(MSG.saveFailed)) });
      return "failed";
    }
  }, [dispatch, onCreated]);

  /** Vòng lưu: gửi lần lượt tới khi sạch; 409 ⇒ đọc lại rồi gửi lại (tối đa `MAX_STALE_RETRIES`). */
  const pump = useCallback((): Promise<boolean> => {
    if (running.current) return running.current;
    const loop = (async () => {
      let stale = 0;
      for (;;) {
        const step = await saveOne();
        if (step === "more") { stale = 0; continue; }
        if (step === "failed") return false;
        if (step === "stale") {
          stale += 1;
          const target = stateRef.current.intakeId;
          if (stale > MAX_STALE_RETRIES || target === null) {
            dispatch({ type: "SAVE_FAILED", message: t(MSG.stale) });
            return false;
          }
          try { await reload(target); } catch (error) {
            dispatch({ type: "SAVE_FAILED", message: formatApiError(error, t(MSG.saveFailed)) });
            return false;
          }
          continue;
        }
        const s = stateRef.current;
        return !isDirty(s, "story") && !isDirty(s, "answers") && !isDirty(s, "sixClear");
      }
    })();
    running.current = loop;
    void loop.finally(() => { running.current = null; });
    return loop;
  }, [saveOne, reload, dispatch]);

  // Gõ xong 500 ms ⇒ lưu (mỗi lần sửa dời hẹn giờ).
  const { edits } = state;
  useEffect(() => {
    const s = stateRef.current;
    if (!isDirty(s, "story") && !isDirty(s, "answers") && !isDirty(s, "sixClear")) return undefined;
    timer.current = window.setTimeout(() => { timer.current = null; void pump(); }, WORK_INTAKE_SAVE_DEBOUNCE_MS);
    return () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
      timer.current = null;
    };
  }, [edits, pump]);

  const flush = useCallback(async (): Promise<boolean> => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    if (running.current) await running.current;
    return pump();
  }, [pump]);

  const refresh = useCallback(async () => {
    await flush();
    const target = stateRef.current.intakeId;
    if (target === null) return;
    // Lỗi đọc lại không nuốt: query giữ lỗi ⇒ effect `refetchError` hiện câu (một chỗ cho mọi lần đọc lại).
    await reload(target).catch((error: unknown) => {
      dispatch({ type: "SAVE_FAILED", message: formatApiError(error, t(MSG.refreshFailed)) });
    });
  }, [flush, reload, dispatch]);

  /** Có phiếu trên server (tạo nếu cần); `null` + câu lỗi khi chưa có tên việc. */
  const ensureDraft = useCallback(async (): Promise<string | null> => {
    if (stateRef.current.intakeId === null) await flush();
    const current = stateRef.current.intakeId;
    if (current === null) setActionError(t(MSG.needTitle));
    return current;
  }, [flush]);

  const run = useCallback(async <T,>(fn: () => Promise<T>, fallback: T): Promise<T> => {
    setBusy(true);
    setActionError(null);
    try {
      return await fn();
    } catch (error) {
      if (workIntakeErrorCode(error) === "WORK_INTAKE_STALE_REVISION" && stateRef.current.intakeId) {
        const reloaded = await reload(stateRef.current.intakeId).then(() => true, (reloadError: unknown) => {
          setActionError(formatApiError(reloadError, t(MSG.refreshFailed)));
          return false;
        });
        if (reloaded) setActionError(t(MSG.stale));
      } else {
        setActionError(formatApiError(error));
      }
      return fallback;
    } finally {
      setBusy(false);
    }
  }, [reload]);

  const ask = useCallback(() => run<string | null>(async () => {
    if (!(await flush())) return null;
    const s = stateRef.current;
    if (s.intakeId === null || s.revision === null) { setActionError(t(MSG.needTitle)); return null; }
    const result = await workIntakeApi.ask(s.intakeId, s.revision);
    dispatch({ type: "ASKED", result });
    await reload(s.intakeId);
    return s.intakeId;
  }, null), [run, flush, dispatch, reload]);

  const submit = useCallback(() => run<WorkIntake | "attest" | null>(async () => {
    // R-12 cổng (2): người gửi phải TỰ xác nhận "đã che dữ liệu khách hàng" (hộp xác nhận của bước 3 đặt
    // `pii_attested`); hook không bao giờ đặt hộ. Kiểm lại sau khi lưu: lần lưu có thể đã đọc lại phiếu (409) và
    // server nói chưa xác nhận (D31).
    const unattested = () => { setActionError(t(MSG.needAttest)); return "attest" as const; };
    if (!stateRef.current.story.pii_attested) return unattested();
    if (!(await flush())) return null;
    const s = stateRef.current;
    if (s.intakeId === null || s.revision === null) return null;
    if (!s.story.pii_attested) return unattested();
    try {
      const intake = await workIntakeApi.submit(s.intakeId, s.revision);
      await queryClient.invalidateQueries({ queryKey: WORK_INTAKE_KEYS.all });
      return intake;
    } catch (error) {
      // 422 cổng gửi: đọc lại phiếu — server nói chưa xác nhận ⇒ hỏi lại; thiếu thứ khác ⇒ câu lỗi của server.
      if (workIntakeErrorCode(error) !== "WORK_INTAKE_INCOMPLETE") throw error;
      await reload(s.intakeId).catch(() => undefined);
      if (!stateRef.current.story.pii_attested) return unattested();
      throw error;
    }
  }, null), [run, flush, queryClient, reload]);

  /** `DELETE /attachments/{id}` lần lượt; mỗi tệp gỡ xong mới bỏ khỏi state (lỗi giữa chừng ⇒ tệp còn lại vẫn hiện). */
  const removeAll = useCallback(async (target: string, ids: readonly string[]) => {
    for (const attachmentId of ids) {
      const { revision } = await workIntakeApi.removeFile(target, attachmentId);
      dispatch({ type: "FILE_REMOVED", attachmentId, revision });
    }
  }, [dispatch]);

  const settings = settingsQ.data;
  const uploadFiles = useCallback((stepKey: string | null, role: WorkIntakeAttachmentRole, files: File[], replace = false) => run(async () => {
    if (files.length === 0) return false;
    const replaced = replace ? stateRef.current.attachments.filter((a) => a.step_key === stepKey && a.role === role) : [];
    if (settings) {
      const s = stateRef.current;
      const kept = s.attachments.filter((a) => !replaced.includes(a));
      const onStep = kept.filter((a) => a.step_key === stepKey).length;
      const used = kept.reduce((sum, a) => sum + a.size_bytes, 0);
      // Kiểm trước khi gửi (server kiểm lại đuôi + content-type + magic bytes): số tệp theo bước / cả phiếu,
      // loại tệp, trần mỗi tệp, trần cả phiếu — câu lỗi dùng chung bộ chữ của feedbackFiles.
      const room = Math.min(settings.limits.max_files_per_step - onStep, settings.limits.max_files - kept.length);
      const badType = files.find((f) => !isAllowedFile(f, settings.allowed_types));
      const total = files.reduce((sum, f) => sum + f.size, 0);
      const problem: FileProblem | null = files.length > room ? { kind: "too_many", max: Math.max(0, room) }
        : badType ? { kind: "type", name: badType.name }
        : used + total > settings.limits.max_ticket_bytes ? { kind: "too_large", max: settings.limits.max_ticket_bytes }
        : null;
      if (problem) { setActionError(fileProblemMessage(problem)); return false; }
      const big = files.find((f) => f.size > settings.limits.max_file_bytes);
      if (big) { setActionError(t(MSG.fileTooBig, { name: big.name })); return false; }
    }
    const target = await ensureDraft();
    if (target === null) return false;
    const saved = await workIntakeApi.uploadFiles(target, buildAttachmentForm({ files, role, ...(stepKey ? { step_key: stepKey } : {}) }));
    dispatch({ type: "FILES_ADDED", attachments: saved.attachments, revision: saved.revision });
    await removeAll(target, replaced.map((a) => a.attachment_id));
    return true;
  }, false), [run, settings, ensureDraft, dispatch, removeAll]);

  const removeFile = useCallback((attachmentId: string) => run(async () => {
    const target = stateRef.current.intakeId;
    if (target !== null) await removeAll(target, [attachmentId]);
  }, undefined), [run, removeAll]);

  const removeStep = useCallback((stepKey: string) => run(async () => {
    const before = stateRef.current;
    if (before.story.steps.length < 2 || !before.story.steps.some((s) => s.key === stepKey)) return;
    const ids = before.attachments.filter((a) => a.step_key === stepKey).map((a) => a.attachment_id);
    dispatch({ type: "REMOVE_STEP", key: stepKey });
    if (before.intakeId !== null) await removeAll(before.intakeId, ids);
  }, undefined), [run, dispatch, removeAll]);

  const ackDuplicate = useCallback((body: WorkIntakeDuplicateAckPost) => run(async () => {
    const target = stateRef.current.intakeId;
    if (target === null) return false;
    const intake = await workIntakeApi.duplicateAck(target, body);
    dispatch({
      type: "DUPLICATE_ACKED", intake,
      ack: { check_id: body.check_id, choice: body.choice, note: body.note ?? null, target_ref: body.target_ref ?? null, at: intake.updated_at },
    });
    return true;
  }, false), [run, dispatch]);

  const loading = settingsQ.isLoading || (id !== null && detailQ.isLoading && !detailQ.data);
  return useMemo(() => ({
    state, dispatch, settings, loading, loadError: (detailQ.data ? null : detailQ.error) ?? settingsQ.error ?? null, actionError, busy,
    flush, refresh, ask, submit, uploadFiles, removeFile, removeStep, ackDuplicate,
  }), [state, dispatch, settings, loading, detailQ.data, detailQ.error, settingsQ.error, actionError, busy, flush, refresh, ask, submit, uploadFiles, removeFile, removeStep, ackDuplicate]);
}
