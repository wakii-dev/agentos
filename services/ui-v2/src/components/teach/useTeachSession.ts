/**
 * Điều phối một phiên dạy việc (spec v3-teach-byot O-1 · O-2).
 *
 * Nó giữ **một** `teachReducer` làm writer duy nhất cho state phiên, và là chỗ
 * duy nhất gọi `teachApi`. Component chỉ nhận giá trị + callback — nên không có
 * state song song (rules §3.6) và luật hợp nhất không bị rải ra giao diện.
 *
 * Nguồn sự thật bền là **phiên trên server**: mỗi lần bản nháp đổi (một lượt hội
 * thoại, hoàn tác, hoặc đóng biểu mẫu wizard) ta làm mất hiệu lực query bản nháp
 * và nạp lại → `HYDRATE`. Đó là cơ chế làm cho hội thoại ↔ biểu mẫu luôn nói
 * cùng một chuyện (O-2), thay vì hai bản sao cạnh nhau.
 */
import { useCallback, useEffect, useReducer, useRef, type Dispatch } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { isDraftVersionStale, teachApi, teachErrorMessage } from "@/lib/teachApi";
import { heldActivationOf, teachActivationApi } from "@/lib/teachActivationApi";
import { formDraftSaveError, useTeachFormDraft } from "@/components/teach/useTeachFormDraft";
import { useTeachEvents } from "@/components/teach/useTeachEvents";
import { USE_TEACH_SESSION_MSG as MSG } from "@/components/teach/useTeachSession.messages";
import { t } from "@/lib/i18n";
import {
  useOwnerCandidates, type OwnerCandidates,
} from "@/components/wizard/ownerCandidates";
import {
  initialTeachState, teachReducer, type TeachAction, type TeachState,
} from "@/components/teach/teachReducer";

/**
 * Ứng viên làm chủ quy trình — **một hook duy nhất** cho cả hai bề mặt kích hoạt
 * (trang Dạy việc và biểu mẫu dự phòng ở wizard bước 4), re-export để chỗ gọi
 * không phải biết nó sống ở đâu.
 *
 * Trước lượt review này có HAI bản giống nhau (một bản riêng ở đây, một ở
 * `components/wizard/ownerCandidates.ts`): cùng `queryKey` nên không gọi API dư,
 * nhưng là hai định nghĩa của cùng một luật (danh sách lọc ai, câu lỗi nào) —
 * đúng kiểu đường thứ hai mà rules §13.1.3 cấm và §6.4 buộc gộp ngay khi lặp lần
 * thứ hai. Import ngược sang `components/wizard/*` là hướng đã có tiền lệ trong
 * chính thư mục này (`TeachActivatePanel` dùng `components/wizard/schedule`).
 */
export type { OwnerCandidates };

/** Tên gợi ý cho quy trình khi người dùng chưa đặt — cắt từ câu mô tả đầu tiên. */
export function nameFromFirstMessage(message: string): string {
  const firstLine = message.split("\n")[0]?.trim() ?? "";
  if (firstLine === "") return t(MSG.newWorkflow);
  return firstLine.length > 80 ? `${firstLine.slice(0, 77)}…` : firstLine;
}

/**
 * Slot (danh tính nguồn) của một file mẫu trong phiên = **chính tên file**.
 *
 * Vì sao KHÔNG đánh số `upload_1`, `upload_2…`: số thứ tự đó phải suy từ danh
 * sách file đang có Ở FE, tức danh tính của một nguồn bền lại phụ thuộc một
 * danh sách tạm. Mở lại phiên (`/workflows/new/:sessionId`, F5) là lần nạp tiếp
 * theo bắt đầu lại từ `upload_1` và **đè lên slot cùng tên đã có trên server**:
 * backend thấy slot cũ nên GỘP file mới vào đó
 * (`_source_sample_writer.persist_uploaded_sample` → append vào `files[]`, và
 * XOÁ object cũ nếu trùng tên file). Kết quả là một "nguồn" mang tên file A
 * nhưng cột là A ∪ B — đúng loại silent-wrong mà AD-5 sinh ra để diệt, và FE
 * vẫn hiện hai thẻ xem trước như thể không có gì.
 *
 * Tên file là danh tính ỔN ĐỊNH và không phụ thuộc state tạm: file khác nhau ⇒
 * slot khác nhau; nạp lại CHÍNH file đó ⇒ cùng slot ⇒ backend thay thế (đúng ý
 * "nạp lại thì thay"). Backend cũng coi tên file là khoá slot mặc định
 * (`_intake_routes_read.sample_columns`: `key = slot_id or input_name or filename`),
 * nên đây là đường có sẵn, không phải quy ước thứ hai. Binder của AD-5 so khớp
 * bằng `sample.filename`, KHÔNG bằng slot id, nên đổi cách đặt slot không động
 * tới quy tắc gắn nguồn.
 *
 * Từ O-5 (spec `v3-stage3-unblock.html`) bản nháp server trả thêm
 * `uploaded_samples`, nên `state.samples` được dựng lại khi mở lại phiên
 * (`teachReducer::hydratedSamples`). Hai nửa khớp nhau chính vì slot ổn định: thẻ
 * hydrate về mang đúng slot mà lần nạp sau sẽ dùng lại, nên "nạp lại" là THAY,
 * không phải gộp thêm.
 *
 * Cắt 200 ký tự: `_source_sample_writer._source_name` từ chối tên > 240.
 */
export function sampleSlotId(filename: string): string {
  const base = String(filename).split(/[\\/]/).pop() ?? "";
  // eslint-disable-next-line no-control-regex
  const clean = base.replace(/[\u0000-\u001f\u007f]/g, "").trim();
  return (clean || "upload").slice(0, 200);
}

export interface UseTeachSession {
  state: TeachState;
  /**
   * Writer DUY NHẤT của state phiên. Biểu mẫu dự phòng (wizard) ghi state của nó
   * qua đây thay vì giữ `useState` riêng (R-5 · INV-1 §3.4) — `dispatch` của
   * `useReducer` ổn định qua các lần render nên truyền xuống được an toàn.
   */
  dispatch: Dispatch<TeachAction>;
  /** Đang nạp bản nháp từ server (mở lại phiên). */
  loadingDraft: boolean;
  draftError: string | null;
  /** Mã HTTP của lần tải bản nháp lỗi (null: chưa lỗi hoặc không phải lỗi HTTP). */
  draftErrorStatus: number | null;
  owners: OwnerCandidates;
  sendMessage: (text: string) => void;
  undoLastTurn: () => void;
  uploadSamples: (files: File[]) => void;
  runTrial: () => void;
  activate: (input: ActivateInput) => void;
  /** Phát hành quy trình đang giữ ở `tested` sau khi gắn kết nối (#1585). */
  publishHeld: () => void;
  /** Gọi khi đóng biểu mẫu wizard → nạp lại bản nháp để hội thoại thấy thay đổi. */
  refreshDraft: () => void;
  /**
   * Ghi bản nháp KÈM `draft_version` đang giữ (D-13). Cửa kia đã ghi trước ⇒ 409 ⇒ reducer
   * nạp lại (`LIVE_DRAFT_STALE`) và trả `false` — chỗ gọi không coi là đã lưu.
   */
  patchDraft: (body: Record<string, unknown>) => Promise<boolean>;
}

export interface ActivateInput {
  worker_id: string;
  workflow_name: string;
  schedule_mode: "manual" | "auto";
  schedule?: string;
  /** Múi giờ IANA của lịch (R-12) — chỉ gửi khi chạy theo lịch. */
  timezone?: string;
}

export function useTeachSession(options: {
  sessionId: string | null;
  /** Điều hướng khi phiên vừa được tạo (đưa mã phiên lên URL để F5 không mất). */
  onSessionCreated: (sessionId: string) => void;
  /** Điều hướng sau khi kích hoạt xong. */
  onActivated: (workflowId: string) => void;
}): UseTeachSession {
  const { sessionId, onSessionCreated, onActivated } = options;
  const queryClient = useQueryClient();
  const [state, dispatch] = useReducer(teachReducer, initialTeachState);
  const owners = useOwnerCandidates();
  // Huỷ lượt đang stream khi rời trang. Ref vì nó là handle của một tác vụ đang
  // chạy, không phải dữ liệu hiển thị (không thuộc state phiên).
  const abortChat = useRef<(() => void) | null>(null);

  const draftQuery = useQuery({
    queryKey: ["teach", "draft", sessionId],
    queryFn: () => teachApi.getDraft(sessionId as string),
    enabled: sessionId !== null,
    // 401/403/404 là kết quả quyết định: thử lại không đổi được gì, chỉ làm người dùng chờ lâu hơn mới thấy lỗi.
    retry: (count, error) => !(error instanceof ApiError && [401, 403, 404].includes(error.status)) && count < 1,
  });

  // Bản nháp từ server → reducer (writer duy nhất). Chạy mỗi khi server trả bản mới.
  useEffect(() => {
    if (draftQuery.data) dispatch({ type: "HYDRATE", draft: draftQuery.data });
  }, [draftQuery.data]);

  // Sự kiện sống của phiên (cửa kia gõ chat / sửa bản nháp / chạy thử) ⇒ hành động reducer.
  useTeachEvents({
    sessionId: sessionId ?? state.sessionId,
    hydrated: state.draft !== null,
    sync: state.sync,
    dispatch,
  });

  // Rời trang giữa một lượt đang stream ⇒ huỷ sạch (không để stream mồ côi).
  useEffect(() => () => abortChat.current?.(), []);

  const refreshDraft = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["teach", "draft", sessionId] });
  }, [queryClient, sessionId]);

  const activeSessionId = sessionId ?? state.sessionId;

  const draftVersion = state.draft?.draft_version;
  // Version this door last WROTE (I/O handle, not display state): the activate door checks
  // the version the person saw, and a flush just before it moves the version on (UI-5).
  const writtenVersion = useRef<number | null>(null);
  const patchDraft = useCallback(async (body: Record<string, unknown>): Promise<boolean> => {
    if (!activeSessionId) return false;
    try {
      const version = await teachApi.patchDraft(activeSessionId, body, draftVersion);
      if (typeof version === "number") writtenVersion.current = version;
      refreshDraft();
      return true;
    } catch (error) {
      if (isDraftVersionStale(error)) {
        dispatch({ type: "LIVE_DRAFT_STALE" });
        return false;
      }
      throw error;
    }
  }, [activeSessionId, draftVersion, refreshDraft]);

  // Danh sách tham số / người nhận thêm / múi giờ gõ trước kích hoạt ⇒ `form_draft` (INV-1).
  const formDraft = useTeachFormDraft({ state, dispatch, patchDraft });

  /** Phiên hiện có, hoặc tạo mới từ chính câu người dùng vừa gõ. */
  const ensureSession = useCallback(async (seed: string): Promise<string> => {
    if (activeSessionId) return activeSessionId;
    const created = await teachApi.createSession({
      name: nameFromFirstMessage(seed),
      description: seed,
    });
    dispatch({ type: "SESSION_CREATED", sessionId: created });
    onSessionCreated(created);
    return created;
  }, [activeSessionId, onSessionCreated]);

  const sendMessage = useCallback((text: string) => {
    if (state.sending) return;
    dispatch({ type: "TURN_SENT", message: text });
    void (async () => {
      let session: string;
      try {
        session = await ensureSession(text);
      } catch (error) {
        dispatch({
          type: "TURN_FAILED",
          message: teachErrorMessage(error, t(MSG.createFailed)),
        });
        return;
      }
      abortChat.current = teachApi.streamChat(session, text, {
        onDelta: (chunk) => dispatch({ type: "DELTA", text: chunk }),
        onToolCall: (_name, summaryVi) =>
          dispatch({ type: "TOOL_CALL", summaryVi: summaryVi || t(MSG.readingData) }),
        onDraftUpdated: () => refreshDraft(),
        onAskUser: (payload) => dispatch({
          type: "ASK_USER",
          question: payload.question,
          options: payload.options,
          turnId: payload.turn_id,
        }),
        onDone: (payload) => {
          dispatch({
            type: "TURN_DONE",
            reply: payload.reply,
            suggestions: payload.suggested_replies.length
              ? payload.suggested_replies
              : payload.clarifying_questions,
            turnId: payload.turn_id,
          });
          if (payload.analysis_changed) {
            dispatch({ type: "DRAFT_CHANGED", turnId: payload.turn_id });
            refreshDraft();
          }
        },
        onError: (message) => dispatch({ type: "TURN_FAILED", message }),
      });
    })();
  }, [state.sending, ensureSession, refreshDraft]);

  const undoLastTurn = useCallback(() => {
    const target = state.undoTurnId;
    if (!target || !activeSessionId) return;
    void (async () => {
      try {
        await teachApi.undoTurn(activeSessionId, target);
        dispatch({ type: "UNDONE" });
        refreshDraft();
      } catch (error) {
        dispatch({
          type: "ERROR",
          message: teachErrorMessage(error, t(MSG.undoFailed)),
        });
      }
    })();
  }, [state.undoTurnId, activeSessionId, refreshDraft]);

  const uploadSamples = useCallback((files: File[]) => {
    if (files.length === 0 || state.uploading) return;
    dispatch({ type: "UPLOAD_STARTED" });
    void (async () => {
      try {
        const session = await ensureSession(files.map((file) => file.name).join(", "));
        for (const file of files) {
          const preview = await teachApi.uploadSample(session, file, sampleSlotId(file.name));
          dispatch({ type: "SAMPLE_ADDED", preview });
        }
        refreshDraft();
      } catch (error) {
        dispatch({
          type: "ERROR",
          message: teachErrorMessage(error, t(MSG.sampleFailed)),
        });
      } finally {
        dispatch({ type: "UPLOAD_ENDED" });
      }
    })();
  }, [state.uploading, ensureSession, refreshDraft]);

  const publishGate = Boolean(state.draft?.publish_gate_enabled);
  const runTrial = useCallback(() => {
    if (!activeSessionId || state.trialRunning) return;
    // Cổng xuất bản của tenant quyết định lane: bật ⇒ phải chạy THẬT mới đủ điều
    // kiện kích hoạt, nên chạy thử cũng chạy thật (không để người dùng xanh ở FE
    // rồi bị backend chặn — hai cổng phải nói một chuyện).
    const mode = publishGate ? "real" : "sample";
    dispatch({ type: "TRIAL_STARTED" });
    void (async () => {
      try {
        const verdict = await teachApi.runTrial(activeSessionId, mode);
        dispatch({ type: "TRIAL_DONE", verdict });
      } catch (error) {
        dispatch({
          type: "TRIAL_FAILED",
          message: teachErrorMessage(error, t(MSG.trialFailed)),
        });
      }
    })();
  }, [activeSessionId, state.trialRunning, publishGate]);

  const activate = useCallback((input: ActivateInput) => {
    if (!activeSessionId || state.activating) return;
    dispatch({ type: "ACTIVATE_STARTED" });
    void (async () => {
      // Cửa kích hoạt của SERVER lưu danh sách tham số + người nhận thêm từ `form_draft`
      // (một cửa, B-4) ⇒ ghi nốt phần đang chờ trước, để nó đọc đúng thứ người dùng thấy.
      try {
        if (!(await formDraft.flush(state))) {
          dispatch({
            type: "ACTIVATE_FAILED",
            message: t(MSG.draftStale),
          });
          return;
        }
      } catch (error) {
        dispatch({ type: "ACTIVATE_FAILED", message: formDraftSaveError(error) });
        return;
      }
      try {
        // 422 của cửa kích hoạt nêu đúng phần sai (`paramSets.<bước>` / `notifyExtras`) và
        // quy trình được trả về bản nháp — không có quy trình xuất bản thiếu danh sách.
        // UI-5: the version this person last saw/wrote — a write from the other door in
        // between ⇒ 409 `draft_version_stale` ⇒ reload, nothing is activated.
        const seen = Math.max(writtenVersion.current ?? -1, state.draft?.draft_version ?? -1);
        const activation = await teachApi.activate(activeSessionId, {
          ...input, ...(seen >= 0 ? { draft_version: seen } : {}),
        });
        refreshDraft();
        onActivated(String(activation.workflow_id));
      } catch (error) {
        if (isDraftVersionStale(error)) {
          dispatch({ type: "LIVE_DRAFT_STALE" });
          dispatch({
            type: "ACTIVATE_FAILED",
            message: t(MSG.draftStale),
          });
          return;
        }
        // #1585: quy trình đã được giữ ở `tested` (thiếu kết nối của chủ sở hữu) ⇒ gắn rồi phát hành.
        const held = heldActivationOf(error, input.schedule_mode);
        if (held) {
          dispatch({ type: "ACTIVATE_HELD", held });
          refreshDraft();
          return;
        }
        dispatch({
          type: "ACTIVATE_FAILED",
          message: teachErrorMessage(error, t(MSG.activateFailed)),
        });
      }
    })();
  }, [activeSessionId, state, formDraft, refreshDraft, onActivated]);

  /** Phát hành quy trình đang giữ (sau khi gắn kết nối) — cửa phát hành duy nhất của server. */
  const publishHeld = useCallback(() => {
    const held = state.held;
    if (!held || state.activating) return;
    dispatch({ type: "ACTIVATE_STARTED" });
    void (async () => {
      try {
        await teachActivationApi.publishHeld(held);
        refreshDraft();
        onActivated(held.workflowId);
      } catch (error) {
        dispatch({
          type: "ACTIVATE_FAILED",
          message: teachErrorMessage(error, t(MSG.publishFailed)),
        });
      }
    })();
  }, [state.held, state.activating, refreshDraft, onActivated]);

  return {
    state,
    dispatch,
    loadingDraft: draftQuery.isLoading,
    draftError: draftQuery.isError
      ? teachErrorMessage(draftQuery.error, t(MSG.openFailed))
      : null,
    draftErrorStatus: draftQuery.error instanceof ApiError ? draftQuery.error.status : null,
    owners,
    sendMessage,
    undoLastTurn,
    uploadSamples,
    runTrial,
    activate,
    publishHeld,
    refreshDraft,
    patchDraft,
  };
}
