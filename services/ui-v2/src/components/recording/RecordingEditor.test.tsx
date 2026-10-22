import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RecordingEditor } from "@/components/recording/RecordingEditor";
import { recordingStepsApi, type RecordingParamsView, type RecordingStepsView } from "@/lib/recordingStepsApi";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/recordingStepsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/recordingStepsApi")>();
  return { ...actual, recordingStepsApi: { getSteps: vi.fn(), putSteps: vi.fn(), getParams: vi.fn(), putParams: vi.fn() } };
});

const STEPS: RecordingStepsView = {
  recording_id: "rec_tmp", skill_id: null, status: "draft", version: 1, effect: "write", session_phase_end: null,
  submit_seq: 6,
  suggestions: [{ seq: 2, reason: "repeated_passive" }, { seq: 3, reason: "duplicate_click" }],
  steps: [
    { seq: 0, action: "navigate", url: "https://p.example", description_auto: "Mở cổng" },
    { seq: 2, action: "scroll", description_auto: "Cuộn" },
    { seq: 3, action: "click", description_auto: "Bấm lặp" },
    { seq: 4, action: "input", value: "01/10/2026", description_auto: "Nhập từ ngày" },
    { seq: 6, action: "click", submits: true, description_auto: "Gửi" },
  ],
};

const PARAMS: RecordingParamsView = {
  recording_id: "rec_tmp", version: 1, param_schema_hash: "a".repeat(64),
  param_schema: { schema_version: 2, params: [], expectations: null },
};

function renderEditor(onVersionChange = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RecordingEditor recordingId="rec_tmp" host="teach" onVersionChange={onVersionChange} /></QueryClientProvider>);
  return onVersionChange;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(recordingStepsApi.getSteps).mockImplementation(async (id) => ({ ...STEPS, recording_id: id }));
  vi.mocked(recordingStepsApi.getParams).mockImplementation(async (id) => ({ ...PARAMS, recording_id: id }));
});

describe("RecordingEditor (host teach) — R-3 / R-4", () => {
  it("hiện gợi ý nhiễu tất định + điểm gửi; bỏ nhiễu rồi lưu = PUT giữ seq gốc, đi theo phiên bản mới", async () => {
    vi.mocked(recordingStepsApi.putSteps).mockResolvedValue({
      recording_id: "rec_v2", parent_recording_id: "rec_tmp", version: 2, status: "draft", effect: "write",
      submit_seq: 6, teach_steps_rebound: 1, upgrade_proposals: [],
    });
    const onVersion = renderEditor();
    expect(await screen.findByText(/Có vẻ là nhiễu: Cuộn/)).toBeTruthy();
    expect(screen.getAllByText("Điểm gửi").length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "Bỏ 2 bước có vẻ là nhiễu" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu danh sách bước" }));
    await waitFor(() => expect(recordingStepsApi.putSteps).toHaveBeenCalled());
    const [id, body] = vi.mocked(recordingStepsApi.putSteps).mock.calls[0];
    expect(id).toBe("rec_tmp");
    expect(body.map((s) => s.seq)).toEqual([0, 4, 6]);
    await waitFor(() => expect(onVersion).toHaveBeenCalledWith(expect.objectContaining({ recording_id: "rec_v2" })));
    await waitFor(() => expect(recordingStepsApi.getSteps).toHaveBeenCalledWith("rec_v2"));
  });

  it("xoá bước gửi ⇒ server từ chối recording_invalid, lỗi hiện có tên", async () => {
    vi.mocked(recordingStepsApi.putSteps).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: [{ loc: ["body", "steps"], msg: "Bước 6 là bước gửi (điểm xác nhận R-13) nên không xoá được.", type: "recording_invalid", key: null, reason: "check" }],
    })));
    renderEditor();
    await screen.findByText("Gửi");
    fireEvent.click(screen.getByRole("button", { name: "Xóa bước 5" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu danh sách bước" }));
    expect(await screen.findByText(/recording_invalid.*Bước 6 là bước gửi/)).toBeTruthy();
  });

  it("đánh dấu ô ngày là tham số ⇒ date dd/MM/yyyy tháng trước, lưu PUT params với bind seq gốc", async () => {
    vi.mocked(recordingStepsApi.putParams).mockImplementation(async (id, schema) => ({ ...PARAMS, recording_id: id, param_schema: schema }));
    renderEditor();
    await screen.findByText("Nhập từ ngày");
    fireEvent.click(screen.getByRole("button", { name: "Đánh dấu giá trị bước 4 là tham số" }));
    expect(await screen.findByText(/Tham số: Từ ngày/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Lưu tham số" }));
    await waitFor(() => expect(recordingStepsApi.putParams).toHaveBeenCalled());
    const [, schema] = vi.mocked(recordingStepsApi.putParams).mock.calls[0];
    expect(schema.params[0]).toMatchObject({
      key: "date_from", type: "date", format: "dd/MM/yyyy", mode: "relative", default: { relative: "M-1:SOM" },
      bind: { step_seq: 4, field: "value" },
    });
  });

  it("lưu tham số của bản đang chạy ⇒ server tách phiên bản mới, editor đi theo id mới (review MAP-3)", async () => {
    vi.mocked(recordingStepsApi.putParams).mockImplementation(async (_id, schema) => ({ ...PARAMS, recording_id: "rec_fork", version: 2, param_schema: schema }));
    renderEditor();
    await screen.findByText("Nhập từ ngày");
    fireEvent.click(screen.getByRole("button", { name: "Đánh dấu giá trị bước 4 là tham số" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu tham số" }));
    await waitFor(() => expect(recordingStepsApi.getSteps).toHaveBeenCalledWith("rec_fork"));
  });

  it("lỗi server param_invalid{key, reason} hiện đúng dòng tham số", async () => {
    vi.mocked(recordingStepsApi.getParams).mockResolvedValue({
      ...PARAMS,
      param_schema: { schema_version: 2, expectations: null, params: [{
        key: "branch", label: "Chi nhánh", type: "enum", mode: "runtime", required: true, enum_values: ["HN"],
        default: null, bind: { step_seq: 4, field: "value" }, check: null,
      }] },
    });
    vi.mocked(recordingStepsApi.putParams).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: [{ loc: ["body", "params", 0, "default"], msg: "parameter 'branch': 'X' is not an allowed value", type: "param_invalid", key: "branch", reason: "enum" }],
    })));
    renderEditor();
    const row = await screen.findByRole("listitem", { name: /Chi nhánh/ });
    fireEvent.change(within(row).getByLabelText("Nhãn"), { target: { value: "Chi nhánh kho" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu tham số" }));
    expect(await within(row).findByText(/Giá trị không nằm trong danh sách cho phép/)).toBeTruthy();
  });

  it("danh sách bước chưa lưu ⇒ khoá bảng tham số (bind phải trỏ phiên bản đã lưu)", async () => {
    renderEditor();
    await screen.findByText("Gửi");
    fireEvent.click(screen.getByRole("button", { name: "Xóa bước 2" }));
    expect(screen.getByText(/Danh sách bước có thay đổi chưa lưu/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Đánh dấu giá trị bước 3 là tham số" })).toBeNull();
  });
});
