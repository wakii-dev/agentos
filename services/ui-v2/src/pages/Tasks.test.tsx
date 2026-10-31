import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TasksPage } from "@/pages/Tasks";
import { humanTasksApi, type HumanTask } from "@/lib/approvalsApi";
import { mcpCredentialsApi, type MyCredentials } from "@/lib/mcpCredentialsApi";

vi.mock("@/lib/approvalsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalsApi")>();
  return { ...actual, humanTasksApi: { listPending: vi.fn(), complete: vi.fn() } };
});
vi.mock("@/lib/mcpCredentialsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/mcpCredentialsApi")>();
  return { ...actual, mcpCredentialsApi: { ...actual.mcpCredentialsApi, listMine: vi.fn() } };
});

/** Việc chờ đăng ký PAT đúng shape `session_resume.park_login_wait` + `mcp_person_pat`. */
const PAT_TASK: HumanTask = {
  id: "htask_pat",
  task_type: "login_required",
  title: "Cần đăng ký PAT Jira",
  description: "Anh/chị finance.lead chưa đăng ký PAT Jira. Vào Kết nối của tôi → Jira để đăng ký; quy trình sẽ tự chạy tiếp từ bước này.",
  status: "pending",
  created_at: "2026-10-27T08:00:00Z",
  expires_at: null,
  source_system: "mcp-pat:jira",
  input_fields: [
    { name: "login", label: "Đăng nhập hệ thống", type: "session_login", required: true, target_url: "/my-connections" },
  ],
};

function Where() {
  const loc = useLocation();
  return <p data-testid="where">{`${loc.pathname}${loc.search}`}</p>;
}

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
  expires_at: "2099-10-16T08:05:00Z",
  input_fields: [
    { name: "otp", label: "Mã OTP", type: "number", required: true },
    { name: "pin", label: "Mã PIN", type: "password", required: false },
  ],
};

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/tasks"]}>
        <Routes>
          <Route path="/tasks" element={<TasksPage />} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(mcpCredentialsApi.listMine).mockResolvedValue({
    tenant_id: "fptshop", tenants: ["fptshop"], items: [], max_days: 365,
    consent: { version: "v1", text: "{server}" },
    servers: [{ server_key: "jira", display_name: "Jira", enabled: true, credential_system: "jira", consent: { version: "v1", text: "{server}" } }],
  } satisfies MyCredentials);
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

  it("chat_confirm: phần tử input_fields KHÔNG có name là dữ liệu ⇒ không dựng ô, không in 'undefined'", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([
      {
        ...OTP_TASK,
        id: "htask_cc",
        task_type: "chat_confirm",
        title: "Chạy quy trình Cấp quyền?",
        description: "Xác nhận trước khi chạy việc (Cổng ý định)",
        // Đúng shape `runtime/ai/chat_confirm._payload` — kế hoạch đã cất, không phải ô nhập.
        input_fields: [
          { plan_hash: "h1", turn_id: "t1", kind: "run_workflow", target: "wf_1", params: {}, principal_sub: "u1" },
        ] as unknown as HumanTask["input_fields"],
      },
    ]);
    renderPage();
    await screen.findByText("Chạy quy trình Cấp quyền?");
    expect(screen.queryByText(/undefined/)).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    // Nhãn loại việc tiếng Việt, không phải mã `chat_confirm`.
    expect(screen.getByText("Xác nhận trong trò chuyện")).toBeTruthy();
    expect(screen.queryByText("chat_confirm")).toBeNull();
  });

  it("ô có name nhưng label rỗng/không phải chuỗi ⇒ nhãn lùi về name", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([
      {
        ...OTP_TASK,
        id: "ht_lbl",
        title: "Nhập mã",
        input_fields: [{ name: "otp_code", label: "  ", required: true }],
      },
    ]);
    renderPage();
    await screen.findByText("Nhập mã");
    expect(screen.getByLabelText("otp_code *")).toBeTruthy();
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

describe("TasksPage — việc chỉ cần một hành động (chờ đăng ký PAT, R-13)", () => {
  it("thẻ hành động: câu giải thích + một nút 'Đăng ký PAT Jira', không ô nhập, không mã máy", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([PAT_TASK]);
    renderPage();
    expect(await screen.findByText("Cần đăng ký PAT Jira")).toBeTruthy();
    expect(screen.getByText(/chưa đăng ký PAT Jira/)).toBeTruthy();
    expect(await screen.findByRole("button", { name: /Đăng ký PAT Jira/ })).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByLabelText(/Đăng nhập hệ thống/)).toBeNull();
    expect(screen.queryByRole("button", { name: /Gửi/ })).toBeNull();
    expect(screen.queryByText("login_required")).toBeNull();
    expect(screen.getByText("Cần đăng nhập / kết nối")).toBeTruthy();
  });

  it("bấm nút ⇒ sang Kết nối của tôi với hệ thống chọn sẵn, không hoàn thành việc", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([PAT_TASK]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Đăng ký PAT Jira/ }));
    expect((await screen.findByTestId("where")).textContent).toBe("/my-connections?system=jira");
    expect(humanTasksApi.complete).not.toHaveBeenCalled();
  });

  it("mọi hệ thống đi cùng một đường: tên lấy từ danh sách hệ thống, thiếu thì dùng mã hệ thống", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([
      { ...PAT_TASK, id: "htask_c", title: "Cần đăng ký PAT Confluence", source_system: "mcp-pat:confluence" },
    ]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Đăng ký PAT confluence/ }));
    expect((await screen.findByTestId("where")).textContent).toBe("/my-connections?system=confluence");
  });

  it("thiếu source_system ⇒ vẫn một nút dẫn tới đúng trang (theo nhãn mục nav)", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([{ ...PAT_TASK, source_system: null }]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: /Mở Kết nối của tôi/ }));
    expect((await screen.findByTestId("where")).textContent).toBe("/my-connections");
    expect(mcpCredentialsApi.listMine).not.toHaveBeenCalled();
  });

  it("đích là cổng ngoài (không phải trang Portal) ⇒ giữ form như cũ", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([{
      ...PAT_TASK, id: "htask_portal", title: "Cần đăng nhập cổng thuế", source_system: "thue.gov.vn",
      input_fields: [{ name: "login", label: "Đăng nhập hệ thống", type: "session_login", target_url: "https://thue.gov.vn" }],
    }]);
    renderPage();
    await screen.findByText("Cần đăng nhập cổng thuế");
    expect(screen.getByRole("button", { name: /Gửi/ })).toBeTruthy();
  });

  it("#1656: việc đã hết hạn ⇒ có nhãn 'Đã hết hạn', giải thích, KHÔNG có nút Gửi / ô nhập", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([
      { ...OTP_TASK, id: "ht_old", expires_at: "2020-10-26T08:05:00Z" },
    ]);
    renderPage();
    await screen.findByText("Nhập mã OTP cổng thuế");
    expect(screen.getByText("Đã hết hạn")).toBeTruthy();
    expect(screen.getByText(/đã hết hạn nên không thể gửi nữa/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Gửi" })).toBeNull();
    expect(screen.queryByLabelText("Mã OTP *")).toBeNull();
  });

  it("#1656: thẻ hành động (chờ PAT) đã hết hạn ⇒ không còn nút Đăng ký", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([
      { ...PAT_TASK, expires_at: "2020-10-26T08:05:00Z" },
    ]);
    renderPage();
    await screen.findByText("Cần đăng ký PAT Jira");
    expect(screen.getByText("Đã hết hạn")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Đăng ký PAT/ })).toBeNull();
  });

  it("#1656: việc chưa hết hạn hoặc không có hạn ⇒ vẫn gửi được, không có nhãn hết hạn", async () => {
    vi.mocked(humanTasksApi.listPending).mockResolvedValue([OTP_TASK, { ...PAT_TASK, id: "ht_nolimit" }]);
    renderPage();
    await screen.findByText("Nhập mã OTP cổng thuế");
    expect(screen.queryByText("Đã hết hạn")).toBeNull();
    expect(screen.getByRole("button", { name: "Gửi" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Đăng ký PAT/ })).toBeTruthy();
  });

  it("#1657: GET pending lỗi 503 ⇒ báo không tải được danh sách, KHÔNG nói 'Không gửi được'", async () => {
    const { ApiError } = await import("@/lib/http");
    vi.mocked(humanTasksApi.listPending).mockRejectedValue(new ApiError(503, "Service Unavailable", '{"detail":"upstream"}'));
    renderPage();
    expect(await screen.findByText("Không tải được danh sách — vui lòng thử lại.")).toBeTruthy();
    expect(screen.queryByText(/Không gửi được/)).toBeNull();
  });
});
