/**
 * Phần "bước làm trên máy" của state phiên dạy (spec `tax-reconciliation-onboarding`
 * R-3 · R-4).
 *
 * KHÔNG phải state container thứ hai: `teachReducer` (writer DUY NHẤT, rules §3.4) ủy
 * các hành động `DEVICE_*` cho hàm thuần dưới đây và giữ kết quả trong `state.device`
 * — tách file chỉ vì ngân sách dòng (§6.2). Bản ghi đã gắn là dữ liệu SERVER (nạp lại
 * sau mỗi lần ghi/gắn); phần FE giữ chỉ là thứ tạm: bước nào đang mở hộp "ghi trên
 * Cowork", tham số người dùng đang gõ dở, bước nào đang chờ phản hồi.
 */
import type { TeachStepRecording } from "@/lib/deviceStepApi";

export interface TeachDeviceState {
  /** `GET /devices/recordings/sessions/{id}` — nguồn của "Đã ghi: N bước". */
  recordings: TeachStepRecording[];
  /** Bước đang mở hướng dẫn ghi trên Cowork (đang chờ bản ghi về). */
  recordingStep: string | null;
  /**
   * Bản ghi đang gắn vào `recordingStep` LÚC mở hộp (null = chưa ghi). Hộp chỉ đóng
   * khi bước có bản ghi KHÁC bản này — "Ghi lại" không bị đóng ngay bởi bản cũ.
   */
  recordingBaseline: string | null;
  /** Tham số cố định đang sửa, chưa lưu — theo `stepKey`. */
  paramEdits: Record<string, Record<string, string>>;
  /** Bước đang chờ server (gắn bản ghi / lưu tham số). */
  busyStep: string | null;
  error: string | null;
  /**
   * Lần "Chạy thử bước này" MỚI NHẤT của mỗi bước (R-6) — chỉ là CON TRỎ (`test_replay_id`
   * + phán quyết đã biết); chi tiết đọc từ server. Nguồn: danh sách server khi mở phiên
   * (`GET /devices/test-replays?teach_session_id=`), lần bấm ở cửa này, hoặc sự kiện
   * `test_replay.*` của phiên (cửa kia bấm). `seq` = thứ tự sự kiện, chỉ cái mới hơn thắng.
   */
  tests: Record<string, TeachDeviceTestRef>;
  /** Bước đang gửi yêu cầu chạy thử (chưa có mã). */
  testingStep: string | null;
  testError: { stepKey: string; message: string } | null;
}

export interface TeachDeviceTestRef {
  testReplayId: string;
  verdict: string;
  seq: number;
}

export const initialTeachDeviceState: TeachDeviceState = {
  recordings: [],
  recordingStep: null,
  recordingBaseline: null,
  paramEdits: {},
  busyStep: null,
  error: null,
  tests: {},
  testingStep: null,
  testError: null,
};

export type TeachDeviceAction =
  | { type: "DEVICE_RECORDINGS_LOADED"; recordings: TeachStepRecording[] }
  | { type: "DEVICE_RECORD_OPENED"; stepKey: string }
  | { type: "DEVICE_RECORD_CLOSED" }
  | { type: "DEVICE_PARAM_EDITED"; stepKey: string; name: string; value: string }
  | { type: "DEVICE_PARAMS_DISCARDED"; stepKey: string }
  | { type: "DEVICE_ACTION_STARTED"; stepKey: string }
  /** Gắn bản ghi / lưu tham số xong ⇒ bản nháp đã đổi trên server. */
  | { type: "DEVICE_ACTION_DONE"; stepKey: string }
  | { type: "DEVICE_ACTION_FAILED"; message: string }
  | { type: "DEVICE_TEST_STARTED"; stepKey: string }
  /** Một lần chạy thử được biết tới (vừa xếp ở cửa này, hoặc sự kiện `test_replay.*`). */
  /** `live` = mới xảy ra (không phải sự kiện cũ phát lại khi mở trang). */
  | { type: "DEVICE_TEST_SEEN"; stepKey: string; testReplayId: string; verdict: string; seq: number; live: boolean }
  | { type: "DEVICE_TEST_FAILED"; stepKey: string; message: string }
  /**
   * Lần mới nhất của mỗi bước theo server (mở phiên). `seq` = seq sự kiện đã áp LÚC HỎI:
   * một con trỏ khác do sự kiện mới hơn đặt (seq lớn hơn) thì giữ — danh sách đã cũ.
   */
  | { type: "DEVICE_TESTS_LOADED"; items: { stepKey: string; testReplayId: string; verdict: string }[]; seq: number };

const DEVICE_ACTIONS: ReadonlySet<string> = new Set([
  "DEVICE_RECORDINGS_LOADED", "DEVICE_RECORD_OPENED", "DEVICE_RECORD_CLOSED",
  "DEVICE_PARAM_EDITED", "DEVICE_PARAMS_DISCARDED", "DEVICE_ACTION_STARTED",
  "DEVICE_ACTION_DONE", "DEVICE_ACTION_FAILED", "DEVICE_TEST_STARTED", "DEVICE_TEST_SEEN",
  "DEVICE_TEST_FAILED", "DEVICE_TESTS_LOADED",
]);

export function isDeviceAction(action: { type: string }): action is TeachDeviceAction {
  return DEVICE_ACTIONS.has(action.type);
}

function withoutStep<T>(map: Record<string, T>, stepKey: string): Record<string, T> {
  const next = { ...map };
  delete next[stepKey];
  return next;
}

/** Thuần: cùng (state, action) ⇒ cùng kết quả. `draftChanged` báo cho teachReducer. */
export function reduceDevice(
  state: TeachDeviceState,
  action: TeachDeviceAction,
): { device: TeachDeviceState; draftChanged: boolean } {
  switch (action.type) {
    case "DEVICE_RECORDINGS_LOADED": {
      // Bước đang chờ ghi đã có bản ghi MỚI (khác bản lúc mở hộp) ⇒ đóng hộp hướng
      // dẫn (đã xong việc). Bản ghi mới là bản nháp đổi ⇒ chạy thử cũ hết hiệu lực.
      const done = state.recordingStep !== null
        && action.recordings.some((row) => row.step_key === state.recordingStep
          && row.recording_id !== state.recordingBaseline);
      return {
        device: {
          ...state, recordings: action.recordings,
          recordingStep: done ? null : state.recordingStep,
          recordingBaseline: done ? null : state.recordingBaseline,
        },
        draftChanged: done,
      };
    }
    case "DEVICE_RECORD_OPENED": {
      const current = state.recordings.find((row) => row.step_key === action.stepKey);
      return {
        device: {
          ...state, recordingStep: action.stepKey, error: null,
          recordingBaseline: current?.recording_id ?? null,
        },
        draftChanged: false,
      };
    }
    case "DEVICE_RECORD_CLOSED":
      return { device: { ...state, recordingStep: null, recordingBaseline: null }, draftChanged: false };
    case "DEVICE_PARAM_EDITED":
      return {
        device: {
          ...state,
          paramEdits: {
            ...state.paramEdits,
            [action.stepKey]: { ...(state.paramEdits[action.stepKey] ?? {}), [action.name]: action.value },
          },
        },
        draftChanged: false,
      };
    case "DEVICE_PARAMS_DISCARDED":
      return { device: { ...state, paramEdits: withoutStep(state.paramEdits, action.stepKey) }, draftChanged: false };
    case "DEVICE_ACTION_STARTED":
      return { device: { ...state, busyStep: action.stepKey, error: null }, draftChanged: false };
    case "DEVICE_ACTION_DONE":
      return {
        device: { ...state, busyStep: null, paramEdits: withoutStep(state.paramEdits, action.stepKey) },
        draftChanged: true,
      };
    case "DEVICE_ACTION_FAILED":
      return { device: { ...state, busyStep: null, error: action.message }, draftChanged: false };
    case "DEVICE_TEST_STARTED":
      return { device: { ...state, testingStep: action.stepKey, testError: null }, draftChanged: false };
    case "DEVICE_TEST_SEEN": {
      const current = state.tests[action.stepKey];
      const same = current?.testReplayId === action.testReplayId;
      // Sự kiện cũ (phát lại khi nối lại) không được đè lần thử mới hơn.
      if (current && !same && action.seq <= current.seq) return { device: state, draftChanged: false };
      const tests = {
        ...state.tests,
        [action.stepKey]: { testReplayId: action.testReplayId, verdict: action.verdict, seq: Math.max(action.seq, current?.seq ?? 0) },
      };
      const testingStep = state.testingStep === action.stepKey ? null : state.testingStep;
      // Một lần thử vừa ĐẠT là bằng chứng mới của node ⇒ lần chạy thử quy trình trước đó phải chạy lại.
      const passedNow = action.live && action.verdict === "pass" && current?.verdict !== "pass";
      return { device: { ...state, tests, testingStep }, draftChanged: passedNow };
    }
    case "DEVICE_TESTS_LOADED": {
      const tests = { ...state.tests };
      for (const item of action.items) {
        const current = tests[item.stepKey];
        if (current && current.testReplayId !== item.testReplayId && current.seq > action.seq) continue;
        tests[item.stepKey] = {
          testReplayId: item.testReplayId, verdict: item.verdict, seq: Math.max(action.seq, current?.seq ?? 0),
        };
      }
      return { device: { ...state, tests }, draftChanged: false };
    }
    case "DEVICE_TEST_FAILED":
      return {
        device: { ...state, testingStep: null, testError: { stepKey: action.stepKey, message: action.message } },
        draftChanged: false,
      };
    default:
      return { device: state, draftChanged: false };
  }
}
