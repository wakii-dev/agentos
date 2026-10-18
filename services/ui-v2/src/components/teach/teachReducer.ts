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
 */
import type {
  TeachDraft,
  TeachMessage,
  TeachSamplePreview,
  TeachTrialVerdict,
} from "@/lib/teachApi";

/** Một lượt hiển thị trong cột hội thoại. `streaming` = đang nhận chữ. */
export interface TeachTurn extends TeachMessage {
  streaming?: boolean;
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
}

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
  | { type: "ERROR"; message: string }
  | { type: "ERROR_CLEARED" };

function hydratedTurns(draft: TeachDraft): TeachTurn[] {
  const history = draft.chat_history ?? [];
  return history.map((message) => ({ ...message, streaming: false }));
}

/**
 * Khung "File mẫu" dựng lại từ bản nháp server (O-5).
 *
 * Luật (một chỗ duy nhất, đúng INV-1 — không component nào tự ghép):
 *
 * 1. **Server quyết định phiên đang giữ file NÀO.** `uploaded_samples` là kho mẫu thật
 *    (slot · tên · cột), nên mở lại phiên / F5 là thấy lại y nguyên — trước đây
 *    `state.samples` chỉ sống trong RAM nên khung trắng dù phiên đã có file.
 * 2. **Vài dòng xem trước của phiên này được GIỮ.** Bản nháp không mang `rows` (xem
 *    `TeachUploadedSample`), nên lượt nạp vừa rồi vẫn còn dòng thật để soi; các slot
 *    hydrate từ server hiện header (không bày dòng rỗng như thể đọc được mà trống).
 * 3. **Không bao giờ làm biến mất một thẻ người dùng vừa tạo.** Slot có ở FE mà server
 *    chưa kể (vừa nạp xong, hoặc slot chưa đọc được header nên BE bỏ qua) được giữ lại
 *    ở cuối — degrade-to-resolvable, thay vì để thẻ nhấp nháy rồi mất.
 * 4. **Khoá `uploaded_samples` vắng mặt ⇒ không đổi gì** (backend cũ): hydrate không
 *    được phép xoá trắng thứ FE đang hiển thị dựa trên một khoá không tồn tại.
 *
 * Tên file rỗng thì lùi về `slot`: slot của Portal CHÍNH LÀ tên file
 * (`useTeachSession.sampleSlotId`), nên thẻ luôn có nhan đề đọc được.
 */
function hydratedSamples(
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

/** Gắn thêm chữ vào lượt trợ giúp đang stream; tạo lượt mới nếu chưa có. */
function appendDelta(turns: TeachTurn[], text: string): TeachTurn[] {
  const last = turns[turns.length - 1];
  if (last && last.role === "assistant" && last.streaming) {
    return [...turns.slice(0, -1), { ...last, content: last.content + text }];
  }
  return [...turns, { role: "assistant", content: text, streaming: true }];
}

/** Đóng lượt đang stream bằng câu trả lời cuối do server chốt. */
function settleAssistantTurn(turns: TeachTurn[], reply: string, turnId: string): TeachTurn[] {
  const last = turns[turns.length - 1];
  if (last && last.role === "assistant" && last.streaming) {
    return [...turns.slice(0, -1), { ...last, content: reply || last.content, streaming: false, turn_id: turnId }];
  }
  if (!reply) return turns;
  return [...turns, { role: "assistant", content: reply, streaming: false, turn_id: turnId }];
}

/**
 * Writer DUY NHẤT của state phiên dạy. Thuần: cùng (state, action) ⇒ cùng kết quả.
 */
export function teachReducer(state: TeachState, action: TeachAction): TeachState {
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
      const trial = draft.trial_results?.length
        ? state.trial ?? { results: draft.trial_results }
        : state.trial;
      return {
        ...state,
        sessionId: draft.session_id ?? state.sessionId,
        draft,
        turns,
        trial,
        samples: hydratedSamples(draft, state.samples),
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
      };

    case "TURN_DONE":
      return {
        ...state,
        sending: false,
        suggestions: action.suggestions,
        turns: settleAssistantTurn(state.turns, action.reply, action.turnId),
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

    case "ERROR":
      return { ...state, error: action.message, sending: false, uploading: false };

    case "ERROR_CLEARED":
      return { ...state, error: null };

    default:
      return state;
  }
}
