/**
 * TeachDeviceSteps — "Bước làm trên máy" (spec cowork-teach-record-step R-2/R-3).
 *
 * Mỗi test đỏ khi gỡ bản sửa: nút "Ghi cho bước này" phải hiện ở bước device
 * CHƯA ghi và phát đúng RecordRequest (pair session+step_key) mở luồng ghi; bước
 * đã ghi KHÔNG có nút này.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RecordRequest } from "../recordRequest";
import type { TeachStepView } from "../teachDraftModel";
import { TeachDeviceSteps } from "./TeachDeviceSteps";

const ipc = vi.hoisted(() => ({
  teachStepRecordings: vi.fn(() => Promise.resolve({ steps: [] as unknown[] })),
  recordingStepsGet: vi.fn(),
  testReplayStart: vi.fn(),
  testReplayGet: vi.fn(),
}));

vi.mock("../ipc", () => ipc);

const deviceStep = (stepKey: string, extra: Partial<TeachStepView> = {}): TeachStepView => ({
  id: stepKey,
  name: `Bước ${stepKey}`,
  mission: "mở cổng, đăng nhập, tải file",
  kindLabel: "Lấy dữ liệu",
  sources: [],
  isDevice: true,
  stepKey,
  proposedEffect: "read",
  targetUrl: "https://report.frt.vn/",
  ...extra,
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("TeachDeviceSteps — bước device chưa ghi", () => {
  it("hiện nút 'Ghi cho bước này' cho bước device pending và phát RecordRequest đúng", async () => {
    ipc.teachStepRecordings.mockResolvedValueOnce({ steps: [] });
    const onRecordStep = vi.fn<(r: RecordRequest) => void>();
    render(
      <TeachDeviceSteps
        sessionId="ts_7f3a"
        steps={[deviceStep("src_report")]}
        reloadTick={0}
        testReplays={{}}
        onRecordStep={onRecordStep}
      />,
    );

    const btn = await screen.findByTestId("device-step-record-src_report");
    fireEvent.click(btn);
    expect(onRecordStep).toHaveBeenCalledWith({
      teach_session_id: "ts_7f3a",
      step_key: "src_report",
      start_url: "https://report.frt.vn/",
      label: "Bước src_report",
    });
  });

  it("bước ĐÃ bound recording → KHÔNG có nút ghi (chỉ hiện ở danh sách đã ghi)", async () => {
    ipc.teachStepRecordings.mockResolvedValueOnce({
      steps: [{ step_key: "src_report", recording_id: "rec_A", name: "Tải báo cáo", step_count: 12, effect: "read" }],
    });
    const onRecordStep = vi.fn();
    render(
      <TeachDeviceSteps
        sessionId="ts_7f3a"
        steps={[deviceStep("src_report")]}
        reloadTick={0}
        testReplays={{}}
        onRecordStep={onRecordStep}
      />,
    );

    await screen.findByTestId("device-steps");
    expect(screen.queryByTestId("device-step-record-src_report")).toBeNull();
  });

  it("start_url null khi bước không có target_url (user tự gõ địa chỉ)", async () => {
    ipc.teachStepRecordings.mockResolvedValueOnce({ steps: [] });
    const onRecordStep = vi.fn<(r: RecordRequest) => void>();
    render(
      <TeachDeviceSteps
        sessionId="ts_7f3a"
        steps={[deviceStep("src_x", { targetUrl: null, name: "" })]}
        reloadTick={0}
        testReplays={{}}
        onRecordStep={onRecordStep}
      />,
    );
    fireEvent.click(await screen.findByTestId("device-step-record-src_x"));
    expect(onRecordStep).toHaveBeenCalledWith({
      teach_session_id: "ts_7f3a",
      step_key: "src_x",
      start_url: null,
      label: "src_x",
    });
  });

  it("không có bước device nào & không có bound → không render gì", async () => {
    ipc.teachStepRecordings.mockResolvedValueOnce({ steps: [] });
    const { container } = render(
      <TeachDeviceSteps
        sessionId="ts_7f3a"
        steps={[{ ...deviceStep("t1"), isDevice: false, stepKey: "" }]}
        reloadTick={0}
        testReplays={{}}
        onRecordStep={vi.fn()}
      />,
    );
    await waitFor(() => expect(ipc.teachStepRecordings).toHaveBeenCalled());
    expect(container.querySelector('[data-testid="device-steps-pending"]')).toBeNull();
    expect(container.querySelector('[data-testid="device-steps"]')).toBeNull();
  });
});
