import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RecordingStudioPage } from "@/pages/RecordingStudio";
import { RecordingStudioEditPage } from "@/pages/RecordingStudioEdit";
import { recordingApi, runtimeParamOf, type RecordingSummary } from "@/lib/recordingApi";
import { api } from "@/lib/api";
import type { RecordingDetail, RecordingStep } from "@/lib/types";
import {
  LOGIN_BOUNDARY_ACTION, bindDate, boundaryIndex, fromRecording, makeBoundary, move, remove,
  setSelector, toPayloadSteps,
} from "@/components/recording/stepEditorModel";

vi.mock("@/lib/recordingApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/recordingApi")>();
  return {
    ...actual,
    recordingApi: {
      list: vi.fn(), versions: vi.fn(), diff: vi.fn(), rollback: vi.fn(), updateRecording: vi.fn(),
    },
  };
});

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, api: { ...actual.api, recordingGet: vi.fn() } };
});

function step(seq: number, over: Partial<RecordingStep> = {}): RecordingStep {
  return {
    seq, action: "click", selectors: [{ strategy: "css", value: `#btn-${seq}` }], value: null,
    timeout_seconds: 10, dynamic: false, sensitive: false, description_auto: `Bấm nút ${seq}`, ...over,
  };
}

const DETAIL: RecordingDetail = {
  recording_id: "rec-1", skill_id: "skill-1", version: 3, status: "active",
  recorded_steps: [
    step(0),
    step(1, { action: "fill", value: "01/10/2026", description_auto: "Nhập từ ngày" }),
    step(2, { action: "download", description_auto: "Tải tệp báo cáo" }),
  ],
};

const SUMMARIES: RecordingSummary[] = [
  { id: "rec-1", version: 3, status: "active", recorded_at: "2026-10-10T03:00:00Z", recorded_by: "khoi", step_count: 3 },
  { id: "rec-0", version: 2, status: "archived", recorded_at: "2026-10-01T03:00:00Z", recorded_by: "khoi", step_count: 2 },
];

function LocationProbe() {
  const loc = useLocation();
  return <span data-testid="path">{loc.pathname}</span>;
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <LocationProbe />
        <Routes>
          <Route path="/recording-studio/:skillId" element={<RecordingStudioPage />} />
          <Route path="/recording-studio/:skillId/recordings/:recordingId/edit" element={<RecordingStudioEditPage />} />
          <Route path="/recording-studio/:skillId/recordings/:recordingId/review" element={<span>màn xem lại</span>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(recordingApi.list).mockResolvedValue(SUMMARIES);
  vi.mocked(api.recordingGet).mockResolvedValue(DETAIL);
});

describe("stepEditorModel", () => {
  it("đánh số lại seq 0..n-1 khi lưu (xóa/đổi thứ tự không được giữ seq cũ)", () => {
    const steps = fromRecording(DETAIL.recorded_steps);
    const afterMove = move(steps, 0, 1);
    const payload = toPayloadSteps(afterMove);
    expect(payload.map((s) => s.seq)).toEqual([0, 1, 2]);
    expect(payload[0].description_auto).toBe("Nhập từ ngày");

    const afterRemove = remove(afterMove, afterMove[1]._id);
    expect(toPayloadSteps(afterRemove).map((s) => s.seq)).toEqual([0, 1]);
  });

  it("lọc dòng mốc đăng nhập ra khỏi payload và trả vị trí mốc", () => {
    const steps = [...fromRecording(DETAIL.recorded_steps)];
    steps.splice(1, 0, makeBoundary());
    expect(boundaryIndex(steps)).toBe(1);
    const payload = toPayloadSteps(steps);
    expect(payload).toHaveLength(3);
    expect(payload.some((s) => s.action === LOGIN_BOUNDARY_ACTION)).toBe(false);
  });

  it("gán ngày runtime rồi bỏ gán thì trả lại ngày gốc đã ghi", () => {
    const steps = fromRecording(DETAIL.recorded_steps);
    const id = steps[1]._id;
    const bound = bindDate(steps, id, "date_from");
    expect(bound[1].value).toBe("{{runtime.date_from}}");
    expect(bound[1].dynamic).toBe(true);
    expect(runtimeParamOf(bound[1].value)).toBe("date_from");

    const unbound = bindDate(bound, id, "");
    expect(unbound[1].value).toBe("01/10/2026");
    expect(unbound[1].dynamic).toBe(false);
  });

  it("sửa dấu nhận biết chỉ đổi phần tử đầu, giữ các selector còn lại", () => {
    const steps = fromRecording([step(0, { selectors: [{ strategy: "css", value: "#a" }, { strategy: "xpath", value: "//a" }] })]);
    const next = setSelector(steps, steps[0]._id, "#b");
    expect(next[0].selectors).toEqual([{ strategy: "css", value: "#b" }, { strategy: "xpath", value: "//a" }]);
  });

  it("move không ra khỏi biên", () => {
    const steps = fromRecording(DETAIL.recorded_steps);
    expect(move(steps, 0, -1)).toBe(steps);
    expect(move(steps, steps.length - 1, 1)).toBe(steps);
  });
});

describe("RecordingStudioPage", () => {
  it("liệt kê bản ghi của kỹ năng kèm trạng thái", async () => {
    renderAt("/recording-studio/skill-1");
    expect(await screen.findByText("v3")).toBeTruthy();
    expect(screen.getByText("Đang dùng")).toBeTruthy();
    expect(screen.getByText("Đã lưu trữ")).toBeTruthy();
    await waitFor(() => expect(recordingApi.list).toHaveBeenCalledWith("skill-1"));
  });

  it("chưa có bản ghi ⇒ nói rõ thay vì để trống", async () => {
    vi.mocked(recordingApi.list).mockResolvedValue([]);
    renderAt("/recording-studio/skill-1");
    expect(await screen.findByText("Kỹ năng này chưa có bản ghi nào")).toBeTruthy();
  });
});

describe("RecordingStudioEditPage", () => {
  it("lưu gửi seq đã đánh số lại + mốc đăng nhập", async () => {
    vi.mocked(recordingApi.updateRecording).mockResolvedValue({ ok: true });
    renderAt("/recording-studio/skill-1/recordings/rec-1/edit");

    fireEvent.click(await screen.findByRole("button", { name: /Thêm mốc/ }));
    fireEvent.click(screen.getByRole("button", { name: "Xóa bước 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));

    await waitFor(() => expect(recordingApi.updateRecording).toHaveBeenCalled());
    const [skillId, recordingId, body] = vi.mocked(recordingApi.updateRecording).mock.calls[0];
    expect(skillId).toBe("skill-1");
    expect(recordingId).toBe("rec-1");
    expect(body.recorded_steps?.map((s) => s.seq)).toEqual([0, 1]);
    expect(body.session_phase_end).toBe(2); // mốc được thêm ở cuối, sau khi xóa bước 1 còn index 2
    expect(await screen.findByText("Đã lưu thay đổi.")).toBeTruthy();
  });

  it("gán 'Từ ngày' lưu đúng placeholder runtime", async () => {
    vi.mocked(recordingApi.updateRecording).mockResolvedValue({ ok: true });
    renderAt("/recording-studio/skill-1/recordings/rec-1/edit");
    fireEvent.change(await screen.findByLabelText("Gán ngày cho bước 2"), { target: { value: "date_from" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    await waitFor(() => expect(recordingApi.updateRecording).toHaveBeenCalled());
    const body = vi.mocked(recordingApi.updateRecording).mock.calls[0][2];
    expect(body.recorded_steps?.[1].value).toBe("{{runtime.date_from}}");
    expect(body.recorded_steps?.[1].dynamic).toBe(true);
  });

  // Chốt chặn silent-wrong T-31: bản active không bị ghi đè, backend trả id MỚI.
  it("copy-on-write ⇒ đi theo recording_id mới và nói rõ đã tạo bản nháp", async () => {
    vi.mocked(recordingApi.updateRecording).mockResolvedValue({
      ok: true, copy_on_write: true, recording_id: "rec-2", version: 4,
      parent_recording_id: "rec-1", status: "draft",
    });
    renderAt("/recording-studio/skill-1/recordings/rec-1/edit");
    fireEvent.click(await screen.findByRole("button", { name: "Lưu thay đổi" }));

    await waitFor(() =>
      expect(screen.getByTestId("path").textContent).toBe("/recording-studio/skill-1/recordings/rec-2/edit"));
    expect(await screen.findByText(/bản nháp v4/)).toBeTruthy();
  });

  it("lỗi 403 khi lưu ⇒ nói thiếu quyền recording.manage", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(recordingApi.updateRecording).mockRejectedValue(new ApiError(403, "Forbidden", ""));
    renderAt("/recording-studio/skill-1/recordings/rec-1/edit");
    fireEvent.click(await screen.findByRole("button", { name: "Lưu thay đổi" }));
    expect(await screen.findByText(/chưa được cấp quyền quản lý bản ghi/)).toBeTruthy();
  });
});
