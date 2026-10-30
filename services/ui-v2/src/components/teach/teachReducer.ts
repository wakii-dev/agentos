/**
 * Phiên dạy việc — **state container DUY NHẤT** (rules §3.4 INV-1).
 *
 * Luật: mọi thứ bền của một phiên dạy (hiểu việc → các bước → chạy thử → kích
 * hoạt) có MỘT nguồn sự thật là **phiên trên server** (`GET /v2/setup/teach/{id}`),
 * và trong FE chỉ có MỘT writer là reducer thuần dưới đây. Hội thoại và biểu mẫu
 * ("Xem chi tiết" → wizard) là hai bề mặt của CÙNG phiên đó: cả hai ghi vào
 * server, rồi `HYDRATE` nạp lại — nên sửa ở biểu mẫu thì hội thoại thấy, và hoàn
 * tác một lượt hội thoại thì biểu mẫu trả về (O-2).
 *
 * Vì sao là reducer chứ không phải nhiều `useState`: §3.6 cấm "state field song
 * song nhân bản thứ state container đã sở hữu". Mọi luật hợp nhất (gộp mảnh chữ
 * đang stream vào lượt cuối, đánh dấu bản nháp cũ sau khi sửa ở bước sớm, xoá
 * phán quyết chạy thử khi bản nháp đổi) sống ở ĐÂY, không rải ra component.
 *
 * Phần KHÔNG bền (câu đang stream, cờ đang gửi, thông báo lỗi của lượt) cũng đi
 * qua reducer để component không cần `useState` riêng — nhưng nó được đánh dấu rõ
 * là tạm thời và không bao giờ được coi là nguồn sự thật.
 *
 * Từ R-5 (spec `v3-overnight-fe-device`) **biểu mẫu dự phòng (wizard bước 2→5) cũng
 * ở trong state container này**: trước đó `WizardFlow` giữ `step/name/mode/freq/
 * time/workerId` bằng `useState`, `Step3BuildTrial` giữ thêm `cols/outputConfig/
 * built/fvStatus`, và việc mở lại phiên đi qua một đường suy bước riêng
 * (`wizardResume.resumeWizardStep`) — tức là N màn độc lập cạnh một SoT, đúng thứ
 * INV-1 cấm. Nay cả hai bề mặt đọc/ghi CÙNG state này, hydrate từ CÙNG một lần đọc
 * `GET /v2/setup/teach/{id}`, nên "sửa ở biểu mẫu thì hội thoại thấy" là tính chất
 * của cấu trúc, không phải của một effect đồng bộ nào.
 */
import { type ScheduleFreq } from "@/components/wizard/schedule";
import { DEFAULT_SCHEDULE, type ScheduleValue } from "@/components/wizard/schedule/scheduleModel";
import type { DescribeColumn, DeriveResponse, FullValidateStatus, OutputConfig } from "@/lib/types";
import { heldActivationFromDraft, type HeldActivation } from "@/lib/teachActivationApi";
import type {
  TeachActivation,
  TeachDraft,
  TeachMessage,
  TeachSamplePreview,
  TeachTrialVerdict,
} from "@/lib/teachApi";
import {
  appendDelta, hydratedBuild, hydratedForm, hydratedSamples, hydratedTrial, hydratedTurns,
  settleAssistantTurn,
} from "@/components/teach/teachReducerHydrate";
import { isFormAction, reduceForm, type TeachFormAction } from "@/components/teach/teachFormReducer";
import {
  initialTeachDeviceState, isDeviceAction, reduceDevice,
  type TeachDeviceAction, type TeachDeviceState,
} from "@/components/teach/teachDeviceReducer";
import {
  hydratedSync, initialTeachSyncState, isLiveAction, reduceLive,
  type TeachLiveAction, type TeachSyncState,
} from "@/components/teach/teachLiveReducer";
import type { TeachParamSetDraft } from "@/components/teach/teachParamSetModel";
import {
  initialTeachLessonState, isLessonAction, lessonOnDraftHydrated, lessonReload, reduceLesson,
  type TeachLessonAction, type TeachLessonState,
} from "@/components/teach/teachLessonReducer";

/** Một lượt hiển thị trong cột hội thoại. `streaming` = đang nhận chữ. */
export interface TeachTurn extends TeachMessage {
  streaming?: boolean;
}

/** Bước của biểu mẫu dự phòng. Bước 1 ("Cung cấp thông tin") là cửa Dạy việc. */
export type WizardStep = 2 | 3 | 4 | 5;

/**
 * Bản nháp đang sửa trên BIỂU MẪU (wizard) — trước đây là 6 `useState` trong
 * `WizardFlow`. Nó ở trong state container này vì biểu mẫu và hội thoại là hai bề
 * mặt của CÙNG phiên: mọi thứ bền ghi về server rồi `HYDRATE` nạp lại (O-2), nên
 * một bản sao thứ hai trong component chỉ tạo ra hai sự thật lệch nhau (§3.6 cấm).
 */
export interface TeachFormState {
  step: WizardStep;
  name: string;
  scheduleMode: "manual" | "auto";
  scheduleFreq: ScheduleFreq;
  scheduleTime: string;
  /** Lịch là dữ liệu (R-12): cron 5 trường + múi giờ — giữ khớp `scheduleFreq/Time` khi được. */
  schedule: ScheduleValue;
  /**
   * Nhân viên số phụ trách — BẮT BUỘC để kích hoạt (ADR-0058 · O-7) nhưng KHÔNG
   * bền: `form_draft` không nhận khoá này và cửa Dạy việc cũng không nhớ lựa chọn,
   * nên hai bề mặt giống nhau. `HYDRATE` vì thế không bao giờ chạm vào nó.
   */
  workerId: string;
  /**
   * Danh sách tham số của từng bước lặp (theo id node map). Bền TRƯỚC khi kích hoạt qua
   * `form_draft.paramSets` (INV-1, `useTeachFormDraft`); cửa kích hoạt của server lưu thành
   * `workflow_param_sets` (R-7) — client không PUT sau kích hoạt nữa.
   */
  paramSets: Record<string, TeachParamSetDraft>;
  /** Người nhận tin FPT Chat THÊM (ngoài người dạy) — bền qua `form_draft.notifyExtras` (R-15). */
  notifyExtras: string[];
}

/**
 * Một lần sửa biểu mẫu — dùng CHUNG bởi biểu mẫu dự phòng (wizard bước 4) và bảng
 * "Kích hoạt" của trang Dạy việc (TD-0583): cả hai ghi qua `FORM_CHANGED`, nên tên,
 * lịch và nhân viên số phụ trách chọn ở bề mặt này thì bề mặt kia thấy.
 */
export type TeachFormPatch = Partial<Omit<TeachFormState, "step">>;

/**
 * Field mà NGƯỜI DÙNG (hoặc một hành động của chính biểu mẫu) đang giữ bản địa
 * phương ⇒ `HYDRATE` không ghi đè bằng bản server.
 *
 * Vì sao cần: bản nháp được nạp lại nhiều lần (sau mỗi lượt hội thoại, khi mở bước
 * 4, khi đóng biểu mẫu). Không có dấu này thì một lần nạp lại sẽ xoá đúng chữ người
 * dùng đang gõ — nhưng nếu khoá cứng "chỉ nạp một lần" thì sửa ở hội thoại lại không
 * về được biểu mẫu (mất O-2). Đánh dấu theo từng field là cách giữ cả hai.
 */
export interface TeachFormEdits {
  name?: boolean;
  /** Một trong `scheduleMode`/`scheduleFreq`/`scheduleTime` đã bị sửa tay. */
  schedule?: boolean;
  columns?: boolean;
  outputConfig?: boolean;
  /**
   * Người dùng vừa bấm "Sửa lại cách tính" (đội đã dựng bị bỏ ở FE + `clear_built`
   * gửi lên server). Giữ dấu để một lần `HYDRATE` chen vào trước khi PATCH kịp
   * commit không mang đội cũ trở lại. `BUILD_DONE` xoá dấu (server lại là chủ).
   */
  built?: boolean;
  /** Danh sách tham số của bước lặp đã sửa tay (chưa chắc đã ghi lên server). */
  paramSets?: boolean;
  /** Người nhận thêm đã sửa tay. */
  notifyExtras?: boolean;
}

/** Bước 3 — cách tính + đội đã dựng + phán quyết trên dữ liệu thật. */
export interface TeachBuildState {
  columns: DescribeColumn[] | null;
  outputConfig: OutputConfig | null;
  built: DeriveResponse | null;
  /**
   * Tăng mỗi lần đội được dựng lại/bị bỏ ⇒ `FullValidatePanel` remount sạch. Kết
   * quả chạy trên dữ liệu thật của cách tính CŨ không được hiện như thể còn hiệu
   * lực (§k · §0 không silent-wrong).
   */
  nonce: number;
  /** Trạng thái "kiểm chứng trên dữ liệu thật" — cổng để qua bước 4. */
  fullValidate: FullValidateStatus | undefined;
}

export interface TeachState {
  /** Mã phiên (null = chưa tạo phiên, người dùng mới chỉ mô tả việc). */
  sessionId: string | null;
  /** Bản nháp durable lấy từ server — KHÔNG sửa tại chỗ ở FE. */
  draft: TeachDraft | null;
  /** Bản ghi hội thoại (hydrate từ server + lượt đang diễn ra). */
  turns: TeachTurn[];
  /** Đang có một lượt hội thoại chạy. */
  sending: boolean;
  /** Câu hỏi lại đang chờ trả lời (frame `ask_user`). */
  pendingQuestion: { question: string; options: string[]; turnId: string } | null;
  /** Gợi ý trả lời nhanh của lượt vừa xong. */
  suggestions: string[];
  /** Công cụ hệ thống vừa dùng (dòng chữ mờ dưới hội thoại). */
  toolNote: string;
  /** `turn_id` của lượt cuối làm đổi bản nháp → bật được "Hoàn tác". */
  undoTurnId: string | null;
  /** Lỗi của lượt/hành động gần nhất (chữ tiếng Việt). */
  error: string | null;
  /** File mẫu đã nạp trong phiên này (xem trước dữ liệu thật). */
  samples: TeachSamplePreview[];
  /** Đang nạp file mẫu lên server. */
  uploading: boolean;
  /** Đang chạy thử. */
  trialRunning: boolean;
  /** Lỗi của lần chạy thử gần nhất. */
  trialError: string | null;
  /** Đang kích hoạt. */
  activating: boolean;
  /** Lỗi của lần kích hoạt gần nhất. */
  activateError: string | null;
  /** Phán quyết chạy thử gần nhất — xoá khi bản nháp đổi (không để xanh cũ). */
  trial: TeachTrialVerdict | null;
  /** Bản nháp đã đổi sau lần chạy thử gần nhất ⇒ cần chạy lại. */
  trialStale: boolean;
  /** Bản nháp đang sửa trên biểu mẫu dự phòng (wizard bước 2→5). */
  form: TeachFormState;
  /** Field biểu mẫu đang do FE giữ ⇒ `HYDRATE` không ghi đè. */
  formEdits: TeachFormEdits;
  /** Lần ghi `form_draft` gần nhất bị từ chối (chữ tiếng Việt) — `null` = đã lưu / chưa ghi. */
  formSaveError: string | null;
  /**
   * Người dùng (hoặc lần kích hoạt) đã CHỐT bước ở biểu mẫu. Trước đó bước luôn suy lại
   * từ bản nháp server MỚI NHẤT ở mỗi `HYDRATE`: trang Dạy việc hydrate ngay khi mở
   * phiên, rồi hội thoại dựng đội — khoá ở lần nạp đầu thì "Xem chi tiết" mở ở bước cũ
   * và `WizardFlow` ghi `phase` lùi về server (review P1, Stage 4).
   */
  stepPinned: boolean;
  /** Bước 3 — cách tính, đội đã dựng, kiểm chứng dữ liệu thật. */
  build: TeachBuildState;
  /** Kết quả kích hoạt (bước 5) — từ phiên đã kích hoạt hoặc lần vừa bấm. */
  activation: TeachActivation | null;
  /** Quy trình đã lưu ở `tested`, chờ gắn kết nối rồi phát hành (#1585) — từ 409 hoặc bản nháp. */
  held: HeldActivation | null;
  /** Bước làm trên máy: bản ghi đã gắn + phần đang sửa (`teachDeviceReducer`). */
  device: TeachDeviceState;
  /** Đồng bộ sống với cửa kia (`teachLiveReducer`, D-13). */
  sync: TeachSyncState;
  /** Bài dạy theo vòng thầy–trò (phiên v3, `teachLessonReducer`, D-32). */
  lesson: TeachLessonState;
}

const initialFormState: TeachFormState = {
  step: 2,
  name: "",
  scheduleMode: "manual",
  scheduleFreq: "daily",
  scheduleTime: "07:00",
  schedule: DEFAULT_SCHEDULE,
  workerId: "",
  paramSets: {},
  notifyExtras: [],
};

const initialBuildState: TeachBuildState = {
  columns: null,
  outputConfig: null,
  built: null,
  nonce: 0,
  fullValidate: undefined,
};

export const initialTeachState: TeachState = {
  sessionId: null,
  draft: null,
  turns: [],
  sending: false,
  pendingQuestion: null,
  suggestions: [],
  toolNote: "",
  undoTurnId: null,
  error: null,
  samples: [],
  uploading: false,
  trialRunning: false,
  trialError: null,
  activating: false,
  activateError: null,
  trial: null,
  trialStale: false,
  form: initialFormState,
  formEdits: {},
  formSaveError: null,
  stepPinned: false,
  build: initialBuildState,
  activation: null,
  held: null,
  device: initialTeachDeviceState,
  sync: initialTeachSyncState,
  lesson: initialTeachLessonState,
};

export type TeachAction =
  | { type: "SESSION_CREATED"; sessionId: string }
  /** Nạp lại bản nháp durable từ server (mở lại phiên, sau mỗi lượt đổi, đóng biểu mẫu). */
  | { type: "HYDRATE"; draft: TeachDraft }
  | { type: "TURN_SENT"; message: string }
  | { type: "DELTA"; text: string }
  | { type: "TOOL_CALL"; summaryVi: string }
  | { type: "DRAFT_CHANGED"; turnId: string }
  | { type: "ASK_USER"; question: string; options: string[]; turnId: string }
  | { type: "TURN_DONE"; reply: string; suggestions: string[]; turnId: string }
  | { type: "TURN_FAILED"; message: string }
  | { type: "UNDONE" }
  | { type: "UPLOAD_STARTED" }
  | { type: "UPLOAD_ENDED" }
  | { type: "SAMPLE_ADDED"; preview: TeachSamplePreview }
  | { type: "TRIAL_STARTED" }
  | { type: "TRIAL_DONE"; verdict: TeachTrialVerdict }
  | { type: "TRIAL_FAILED"; message: string }
  | { type: "ACTIVATE_STARTED" }
  | { type: "ACTIVATE_FAILED"; message: string }
  /** 409 có `workflow_id`: quy trình được giữ ở `tested` — hiện khung gắn kết nối (#1585). */
  | { type: "ACTIVATE_HELD"; held: HeldActivation }
  | { type: "ERROR"; message: string }
  | { type: "ERROR_CLEARED" }
  // ── Biểu mẫu (wizard + bảng kích hoạt) — cùng một writer, hàm thuần ở `teachFormReducer` ──
  | TeachFormAction
  | { type: "ACTIVATED"; activation: TeachActivation }
  // ── Bước làm trên máy — vẫn cùng một writer, chỉ tách hàm thuần ra file riêng ──
  | TeachDeviceAction
  // ── Sự kiện sống của phiên (Portal ↔ Cowork) — `teachLiveReducer` ──
  | TeachLiveAction
  // ── Bài dạy theo vòng (LoopView) — `teachLessonReducer` ──
  | TeachLessonAction;


/**
 * Một lượt hội thoại vừa xong trên phiên dạy theo vòng: lời sửa đi qua chat ⇒ IrEdit ở server
 * (R-21, D-25), định tuyến chủ đề ghi `loop` (D-36) ⇒ LoopView đang thấy có thể đã cũ ⇒ đọc lại.
 */
function lessonAfterTurn(lesson: TeachLessonState): TeachLessonState {
  return lesson.available ? lessonReload(lesson) : lesson;
}

/**
 * Writer DUY NHẤT của state phiên dạy. Thuần: cùng (state, action) ⇒ cùng kết quả.
 */
export function teachReducer(state: TeachState, action: TeachAction): TeachState {
  if (isDeviceAction(action)) {
    const { device, draftChanged } = reduceDevice(state.device, action);
    // Gắn bản ghi / sửa tham số là bản nháp đổi ⇒ chạy thử cũ hết hiệu lực (như DRAFT_CHANGED).
    return { ...state, device, trialStale: draftChanged ? state.trial !== null : state.trialStale };
  }
  if (isLessonAction(action)) return { ...state, lesson: reduceLesson(state.lesson, action) };
  if (isLiveAction(action)) {
    const next = reduceLive(state, action);
    // Cửa kia đã ghi trước ⇒ LoopView đang thấy cũng cũ (cùng `draft_version`, D-32).
    return action.type === "LIVE_DRAFT_STALE" ? { ...next, lesson: lessonReload(next.lesson) } : next;
  }
  if (isFormAction(action)) return reduceForm(state, action);
  switch (action.type) {
    case "SESSION_CREATED":
      return { ...state, sessionId: action.sessionId, error: null };

    case "HYDRATE": {
      const draft = action.draft;
      // Bản ghi hội thoại trên server là nguồn sự thật, NHƯNG không được xoá lượt
      // đang stream của chính người dùng (server chỉ ghi khi lượt kết thúc).
      const streaming = state.sending && state.turns.some((t) => t.streaming);
      const serverTurns = hydratedTurns(draft);
      const turns = streaming
        ? [...serverTurns, ...state.turns.filter((t) => t.streaming)]
        : serverTurns.length > 0 || state.turns.length === 0
          ? serverTurns
          : state.turns;
      const trial = hydratedTrial(draft, state.trial);
      return {
        ...state,
        sessionId: draft.session_id ?? state.sessionId,
        draft,
        turns,
        trial,
        samples: hydratedSamples(draft, state.samples),
        form: hydratedForm(draft, state),
        // KHÔNG chốt bước ở đây: chỉ hành động của người dùng (`STEP_CHANGED`) hoặc
        // `ACTIVATED` mới chốt — nạp lại bản nháp thì bước vẫn theo server.
        build: hydratedBuild(draft, state),
        // Phiên đã kích hoạt thì server là chủ; nhưng một bản nháp chưa kịp mang
        // `activation` về KHÔNG được xoá kết quả vừa kích hoạt xong (bước 5 đang mở).
        activation: draft.activation ?? state.activation,
        held: draft.activation ? null : heldActivationFromDraft(draft) ?? state.held,
        sync: hydratedSync(state.sync, draft.last_event_seq),
        lesson: lessonOnDraftHydrated(state.lesson, draft.draft_version),
      };
    }

    case "TURN_SENT":
      return {
        ...state,
        sending: true,
        error: null,
        suggestions: [],
        toolNote: "",
        pendingQuestion: null,
        turns: [...state.turns, { role: "user", content: action.message, streaming: false }],
      };

    case "DELTA":
      return { ...state, turns: appendDelta(state.turns, action.text) };

    case "TOOL_CALL":
      return { ...state, toolNote: action.summaryVi };

    case "DRAFT_CHANGED":
      // Bản nháp đổi ⇒ phán quyết chạy thử cũ KHÔNG còn chứng minh được gì
      // (không giữ "xanh cũ" — rules §0 fail-loud / không silent-wrong).
      return { ...state, undoTurnId: action.turnId, trialStale: state.trial !== null };

    case "ASK_USER":
      return {
        ...state,
        sending: false,
        pendingQuestion: { question: action.question, options: action.options, turnId: action.turnId },
        turns: settleAssistantTurn(state.turns, "", action.turnId),
        lesson: lessonAfterTurn(state.lesson),
      };

    case "TURN_DONE":
      return {
        ...state,
        sending: false,
        suggestions: action.suggestions,
        turns: settleAssistantTurn(state.turns, action.reply, action.turnId),
        lesson: lessonAfterTurn(state.lesson),
      };

    case "TURN_FAILED":
      // Bỏ lượt đang stream (một nửa câu không phải câu trả lời) + báo lỗi.
      return {
        ...state,
        sending: false,
        error: action.message,
        turns: state.turns.filter((turn) => !turn.streaming),
      };

    case "UNDONE":
      return { ...state, undoTurnId: null, trialStale: state.trial !== null };

    case "UPLOAD_STARTED":
      return { ...state, uploading: true, error: null };

    case "UPLOAD_ENDED":
      return { ...state, uploading: false };

    case "SAMPLE_ADDED": {
      // Nạp lại cùng một slot ⇒ THAY THẾ (không nhân đôi thẻ xem trước).
      const kept = state.samples.filter((sample) => sample.slot !== action.preview.slot);
      return { ...state, samples: [...kept, action.preview], trialStale: state.trial !== null };
    }

    case "TRIAL_STARTED":
      return { ...state, trialRunning: true, trialError: null };

    case "TRIAL_DONE":
      return { ...state, trial: action.verdict, trialStale: false, trialRunning: false, trialError: null };

    case "TRIAL_FAILED":
      return { ...state, trialRunning: false, trialError: action.message };

    case "ACTIVATE_STARTED":
      return { ...state, activating: true, activateError: null };

    case "ACTIVATE_FAILED":
      return { ...state, activating: false, activateError: action.message };

    case "ACTIVATE_HELD":
      return { ...state, activating: false, activateError: null, held: action.held };

    case "ERROR":
      return { ...state, error: action.message, sending: false, uploading: false };

    case "ERROR_CLEARED":
      return { ...state, error: null };

    case "ACTIVATED":
      return {
        ...state,
        activation: action.activation,
        held: null,
        form: { ...state.form, step: 5 },
        stepPinned: true,
      };

    default:
      return state;
  }
}
