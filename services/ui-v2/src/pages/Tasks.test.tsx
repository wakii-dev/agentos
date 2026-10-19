import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TasksPage } from "@/pages/Tasks";
import { humanTasksApi, type HumanTask } from "@/lib/approvalsApi";

vi.mock("@/lib/approvalsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalsApi")>();
  return { ...actual, humanTasksApi: { listPending: vi.fn(), complete: vi.fn() } };
});

const OTP_TASK: HumanTask = {
  id: "ht_1",
  task_type: "otp",
  title: "Nhập mã OTP cổng thuế",
  description: "Mã vừa gửi tới số điện thoại đăng ký.",
  status: "pending",
  skill_id: "sk_42",
  recording_id: null,
  step_seq: 3,
  created_at: "2026-10-16T08:00:00Z",
  expires_at: "2026-10-16T08:05:00Z",
  input_fields: [
    { name: "otp", label: "Mã OTP", type: "number", required: true },
    { name: "pin", label: "Mã PIN", type: "password", required: false },
  ],
};

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TasksPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(humanTasksApi.listPending).mockResolvedValue([OTP_TASK]);
  vi.mocked(humanTasksApi.complete).mockResolvedValue({ ok: true, task_id: "ht_1" });
});

describe("TasksPage — việc chờ tôi", () => {
  it("hiện việc với nhãn loại tiếng Việt, mốc tạo và hạn", async () => {
    renderPage();
    expect(await screen.findByText("Nhập mã OTP cổng thuế")).toBeTruthy();
    expect(screen.getByText("Nhập mã OTP")).toBeTruthy();
    expect(screen.getByText(/Hết hạn/)).toBeTruthy();
    expect(screen.getByText("Mã vừa gửi tới số điện thoại đăng ký.")).toBeTruthy();
  });

  it("form dựng ĐỘNG theo input_fields: nhãn gắn với input, bắt buộc có dấu *", async () => {
    renderPage();
    await screen.findByText("Nhập mã OTP cổng thuế");
    const otp = screen.getByLabelText("Mã OTP *") as HTMLInputElement;
    expect(otp.type).toBe("number");
    expect(otp.required).toBe(true);
    // Không bắt buộc ⇒ nhãn không có dấu *.
    const pin = screen.getByLabelText("Mã PIN") as HTMLInputElement;
    expect(pin.required).toBe(false);
    // Trường mật khẩu không được hiện chữ trên màn hình.
    expect(pin.type).toBe("password");
  });

  it("gửi ⇒ POST complete với map tên-trường → giá trị, rồi báo đã gửi", async () => {
    renderPage();
    await screen.findByText("Nhập mã OTP cổng thuế");
    fireEvent.change(screen.getByLabelText("Mã OTP *"), { target: { value: "123456" } });
    fireEvent.change(screen.getByLabelText("Mã PIN"), { target: { value: "0000" } });
    fireEvent.click(screen.getByRole("button", { name: /Gửi/ }));

    await waitFor(() => expect(humanTasksApi.complete).toHaveBeenCalledWith("ht_1", { otp: "123456", pin: "0000" }));
    expect(await screen.findByText(/Đã gửi/)).toBeTruthy();
  });

  it("việc không khai input_fields vẫn gửi được (payload rỗng)", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([
      { ...OTP_TASK, id: "ht_2", task_type: "confirm", title: "Xác nhận đã kiểm tra", input_fields: null },
    ]);
    renderPage();
    await screen.findByText("Xác nhận đã kiểm tra");
    fireEvent.click(screen.getByRole("button", { name: /Gửi/ }));
    await waitFor(() => expect(humanTasksApi.complete).toHaveBeenCalledWith("ht_2", {}));
  });

  it("trường con trỏ `{name,type:'string',value}` (issues/notify.py) hiện NHÃN theo name và điền sẵn value", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([
      {
        ...OTP_TASK,
        id: "ht_3",
        task_type: "issue_review",
        title: "Xem lại chênh lệch",
        input_fields: [
          { name: "issue_id", type: "string", value: "iss_123" },
          { name: "workflow_id", type: "string", value: "wf_9" },
        ],
      },
    ]);
    renderPage();
    await screen.findByText("Xem lại chênh lệch");
    // Thiếu `label` ⇒ lùi về `name` (bản v2 để nhãn trống).
    const issue = screen.getByLabelText("issue_id") as HTMLInputElement;
    expect(issue.value).toBe("iss_123");
    expect(issue.type).toBe("text");
    expect((screen.getByLabelText("workflow_id") as HTMLInputElement).value).toBe("wf_9");

    fireEvent.click(screen.getByRole("button", { name: /Gửi/ }));
    await waitFor(() =>
      expect(humanTasksApi.complete).toHaveBeenCalledWith("ht_3", { issue_id: "iss_123", workflow_id: "wf_9" }),
    );
  });

  it("400 (người khác đã xử lý) hiện lời giải thích, không phải 'thất bại'", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(humanTasksApi.complete).mockRejectedValue(
      new ApiError(400, "Bad Request", JSON.stringify({ detail: "task is not pending" })),
    );
    renderPage();
    await screen.findByText("Nhập mã OTP cổng thuế");
    // Phải điền trường bắt buộc, nếu không form chặn submit (required) và mutation
    // không bao giờ chạy — test sẽ "đỏ vì lý do khác".
    fireEvent.change(screen.getByLabelText("Mã OTP *"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: /Gửi/ }));
    expect(await screen.findByText(/không còn ở trạng thái chờ/)).toBeTruthy();
  });

  it("không có việc nào ⇒ nói rõ khi nào việc xuất hiện", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([]);
    renderPage();
    expect(await screen.findByText("Không có việc nào đang chờ bạn")).toBeTruthy();
  });

  it("thiếu quyền tasks.manage ⇒ cảnh báo rõ ràng", async () => {
    const cap = await import("@/lib/useCapability");
    vi.spyOn(cap, "useCapability").mockReturnValue({ allowed: false, resolved: true, loading: false });
    renderPage();
    expect(await screen.findByText(/chưa được cấp quyền xử lý việc chờ/)).toBeTruthy();
  });
});
