/**
 * `useTeachDeviceSteps` — đọc bản ghi của phiên vào reducer và gọi đúng cổng khi gắn /
 * lưu tham số (spec tax-reconciliation-onboarding R-4). Đỏ khi gỡ dispatch
 * `DEVICE_RECORDINGS_LOADED` hoặc đổi body của attach / fetch-source.
 */
import { describe, expect, it, vi } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode } from "react";
import { useTeachDeviceSteps } from "@/components/teach/useTeachDeviceSteps";
import { initialTeachState } from "@/components/teach/teachReducer";
import { deviceStepApi } from "@/lib/deviceStepApi";

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useTeachDeviceSteps", () => {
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
        submitsForm: false },
      { code: "1" }));
    await waitFor(() => expect(save).toHaveBeenCalledWith("ts_1", "sk", "op", { code: "1" }));
  });
});
