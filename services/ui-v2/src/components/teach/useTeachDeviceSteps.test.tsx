/**
 * `useTeachDeviceSteps` — đọc bản ghi của phiên vào reducer và gọi đúng cổng khi gắn /
 * lưu tham số (spec tax-reconciliation-onboarding R-4). Đỏ khi gỡ dispatch
 * `DEVICE_RECORDINGS_LOADED` hoặc đổi body của attach / fetch-source.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { useTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import { initialTeachState } from "@/components/teach/teachReducer";
import { deviceStepApi } from "@/lib/deviceStepApi";
import { ApiError } from "@/lib/http";
import { deviceTestReplayApi } from "@/lib/deviceTestReplayApi";

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useTeachDeviceSteps", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(deviceTestReplayApi, "listForSession").mockResolvedValue([]);
  });

  it("R-6: mở phiên ⇒ đọc lần chạy thử mới nhất của mỗi bước từ server (seq lúc hỏi), vào reducer", async () => {
    vi.spyOn(deviceStepApi, "listSessionRecordings").mockResolvedValue([]);
    const list = vi.spyOn(deviceTestReplayApi, "listForSession").mockResolvedValue([{
      test_replay_id: "etr_7", teach_session_id: "ts_1", step_key: "a", recording_id: "rec_1",
      recording_version: 1, param_schema_hash: "h", verdict: "fail", stale: false, created_at: "x",
    }]);
    const dispatch = vi.fn();
    const state = { ...initialTeachState, sync: { ...initialTeachState.sync, lastSeq: 12 } };
    renderHook(() => useTeachDeviceSteps({ sessionId: "ts_1", state, dispatch, refreshDraft: vi.fn() }), { wrapper });
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith({
      type: "DEVICE_TESTS_LOADED", seq: 12, items: [{ stepKey: "a", testReplayId: "etr_7", verdict: "fail" }],
    }));
    expect(list).toHaveBeenCalledWith("ts_1");
  });

  it("nạp bản ghi của phiên vào reducer; gắn + lưu tham số đi qua cổng có sẵn", async () => {
    const rows = [{ step_key: "a", recording_id: "rec_1", recorded_here: true, step_count: 3 }];
    vi.spyOn(deviceStepApi, "listSessionRecordings").mockResolvedValue(rows);
    const attach = vi.spyOn(deviceStepApi, "attachRecording")
      .mockResolvedValue({ recording_id: "rec_1", step_key: "b" });
    const save = vi.spyOn(deviceStepApi, "setFixedParams").mockResolvedValue({});
    const dispatch = vi.fn();
    const refreshDraft = vi.fn();
    const { result } = renderHook(() => useTeachDeviceSteps({
      sessionId: "ts_1", state: initialTeachState, dispatch, refreshDraft,
    }), { wrapper });

    await waitFor(() => expect(dispatch).toHaveBeenCalledWith(
      { type: "DEVICE_RECORDINGS_LOADED", recordings: rows }));

    act(() => result.current.attach("b", "rec_1"));
    await waitFor(() => expect(refreshDraft).toHaveBeenCalled());
    expect(attach).toHaveBeenCalledWith("rec_1", { teach_session_id: "ts_1", step_key: "b" });
    expect(dispatch).toHaveBeenCalledWith({ type: "DEVICE_ACTION_DONE", stepKey: "b" });

    act(() => result.current.saveParams(
      { stepKey: "a", skillId: "sk", opId: "op", name: "", fixedParams: {}, targetUrl: "", recording: null,
        submitsForm: false, mapStepId: null, proposedEffect: null },
      { code: "1" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith("ts_1", "sk", "op", { code: "1" }));
  });

  it("TD-0674: đổi loại thao tác gọi PUT effect; 409 hiện chữ của server, gắn với bản ghi", async () => {
    vi.spyOn(deviceStepApi, "listSessionRecordings").mockResolvedValue([]);
    const setEffect = vi.spyOn(deviceStepApi, "setRecordingEffect")
      .mockResolvedValueOnce({ recording_id: "rec_1", effect: "write" })
      .mockRejectedValueOnce(new ApiError(409, "Conflict",
        JSON.stringify({ detail: "Bản ghi đã đóng băng — ghi lại hoặc sửa để tạo bản nháp mới." })));
    const { result } = renderHook(() => useTeachDeviceSteps({
      sessionId: "ts_1", state: initialTeachState, dispatch: vi.fn(), refreshDraft: vi.fn(),
    }), { wrapper });

    act(() => result.current.setEffect("rec_1", "write"));
    await waitFor(() => expect(setEffect).toHaveBeenCalledWith("rec_1", "write"));
    await waitFor(() => expect(result.current.effectSaving).toBeNull());
    expect(result.current.effectError).toBeNull();

    act(() => result.current.setEffect("rec_1", "read"));
    await waitFor(() => expect(result.current.effectError).toEqual({
      recordingId: "rec_1", message: "Bản ghi đã đóng băng — ghi lại hoặc sửa để tạo bản nháp mới.",
    }));
    expect(setEffect).toHaveBeenLastCalledWith("rec_1", "read");
  });

  it("R-6: Chạy thử bước này gửi job thử (không phải lượt chạy) rồi ghi con trỏ vào reducer", async () => {
    vi.spyOn(deviceStepApi, "listSessionRecordings").mockResolvedValue([]);
    const create = vi.spyOn(deviceTestReplayApi, "create").mockResolvedValue({
      test_replay_id: "etr_9", teach_session_id: "ts_1", step_key: "a", recording_id: "rec_1",
      recording_version: 1, param_schema_hash: "h", verdict: "pending", stale: false, created_at: "x",
    });
    const dispatch = vi.fn();
    const state = { ...initialTeachState, sync: { ...initialTeachState.sync, lastSeq: 41 } };
    const { result } = renderHook(() => useTeachDeviceSteps({
      sessionId: "ts_1", state, dispatch, refreshDraft: vi.fn(),
    }), { wrapper });
    const step = {
      stepKey: "a", skillId: "sk", opId: "op", name: "Tải", fixedParams: {}, targetUrl: "", submitsForm: false,
      mapStepId: "map_0", proposedEffect: null, recording: { step_key: "a", recording_id: "rec_1", recorded_here: true, step_count: 3 },
    };
    act(() => result.current.runTest(step, { branch: "HN" }));
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith({
      type: "DEVICE_TEST_SEEN", stepKey: "a", testReplayId: "etr_9", verdict: "pending", seq: 41, live: true,
    }));
    expect(dispatch).toHaveBeenCalledWith({ type: "DEVICE_TEST_STARTED", stepKey: "a" });
    expect(create).toHaveBeenCalledWith({
      teach_session_id: "ts_1", step_key: "a", recording_id: "rec_1", sample: { branch: "HN" },
    });
  });

  it("R-6: máy chưa sẵn sàng ⇒ lỗi gắn với bước, không im lặng", async () => {
    vi.spyOn(deviceStepApi, "listSessionRecordings").mockResolvedValue([]);
    vi.spyOn(deviceTestReplayApi, "create").mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({ detail: "device_offline" })));
    const dispatch = vi.fn();
    const { result } = renderHook(() => useTeachDeviceSteps({
      sessionId: "ts_1", state: initialTeachState, dispatch, refreshDraft: vi.fn(),
    }), { wrapper });
    const step = {
      stepKey: "a", skillId: "sk", opId: "op", name: "", fixedParams: {}, targetUrl: "", submitsForm: false,
      mapStepId: null, proposedEffect: null, recording: { step_key: "a", recording_id: "rec_1", recorded_here: true, step_count: 3 },
    };
    act(() => result.current.runTest(step, {}));
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith({
      type: "DEVICE_TEST_FAILED", stepKey: "a", message: "device_offline",
    }));
  });

  it("L5: máy thiếu file.write ⇒ câu tiếng Việt nói lý do + việc cần cấp, không phải mã", async () => {
    vi.spyOn(deviceStepApi, "listSessionRecordings").mockResolvedValue([]);
    vi.spyOn(deviceTestReplayApi, "create").mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({ detail: "download_write_capability_missing" })));
    const dispatch = vi.fn();
    const { result } = renderHook(() => useTeachDeviceSteps({
      sessionId: "ts_1", state: initialTeachState, dispatch, refreshDraft: vi.fn(),
    }), { wrapper });
    const step = {
      stepKey: "a", skillId: "sk", opId: "op", name: "", fixedParams: {}, targetUrl: "", submitsForm: false,
      mapStepId: null, proposedEffect: null, recording: { step_key: "a", recording_id: "rec_1", recorded_here: true, step_count: 3 },
    };
    act(() => result.current.runTest(step, {}));
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({
      type: "DEVICE_TEST_FAILED", stepKey: "a", message: expect.stringContaining("file.write"),
    })));
  });
});
