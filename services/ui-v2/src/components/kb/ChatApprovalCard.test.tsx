/**
 * Thẻ duyệt trong chat (spec chat-inline-approval R-2/R-3/R-4): nút chỉ khi server nói người
 * đang xem quyết định được; hộp quyết định + client là của `/approvals`; mọi kết cục nạp lại thẻ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ChatApprovalCard } from "@/components/kb/ChatApprovalCard";
import { approvalsApi, listLoadErrorMessage, type Approval } from "@/lib/approvalsApi";
import { ApiError } from "@/lib/http";
import type { KbApprovalCard } from "@/lib/kbTypes";

// Giữ nhãn + bộ bóc lỗi thật; chỉ chặn phần mạng.
vi.mock("@/lib/approvalsApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalsApi")>();
  return { ...actual, approvalsApi: { list: vi.fn(), decide: vi.fn() } };
});

const BUTTON = { name: "Xem và duyệt" };
const CARD: KbApprovalCard = {
  card: "approval", approval_id: "apr_1", run_id: "run_1", state: "pending",
  approver_role: "line_manager", approver_display: "Nguyễn Văn Duyệt", manager_source: "hrm",
  requested_at: "2026-10-28T09:00:00+07:00", decided_by: null, decided_at: null, comment: null,
};
const DECIDABLE: KbApprovalCard = { ...CARD, can_decide: true, blocked_reason: null };
const APPROVAL: Approval = {
  approval_id: "apr_1", run_id: "run_1", step_id: "s03_approval", approver_role: "line_manager",
  status: "pending", created_at: "2026-10-28T02:00:00Z",
  payload: { title: "Chuyển ticket FADS-1 cho AMS", summary: "Ghi comment và gán người" },
};

function renderCard(card: KbApprovalCard, onDecided?: () => void | Promise<void>, disabled?: boolean) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ChatApprovalCard card={card} onDecided={onDecided} disabled={disabled} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { client, invalidate, ...view };
}

async function openDialog() {
  fireEvent.click(screen.getByRole("button", BUTTON));
  const approve = await screen.findByRole("button", { name: "Đồng ý duyệt" });
  await act(async () => undefined); // hiệu ứng dọn form của hộp chạy xong rồi mới điền
  return approve;
}

/** Từ chối: bấm nút ở chân hộp phiếu ⇒ hộp ghi chú mở, gõ ghi chú, rồi Xác nhận từ chối. */
function openRejectBox() {
  fireEvent.click(screen.getByRole("button", { name: "Từ chối" }));
  return screen.getByRole("dialog", { name: "Từ chối phiếu" });
}

function fillReason(note = "Đã đối chiếu đủ chứng từ") {
  fireEvent.change(screen.getByRole("textbox", { name: /^Ghi chú/ }), { target: { value: note } });
}

function confirmReject() {
  fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
}

/** Câu lỗi TẢI của `listLoadErrorMessage` (#1657), không nói về một quyết định. */
const LOAD_ERROR = listLoadErrorMessage(new ApiError(500, "Server Error", "{}"));

const conflict = () => new ApiError(409, "Conflict", JSON.stringify({
  code: "APPROVAL_CONFLICT", detail: "Phiếu này đã được người khác quyết định.",
}));

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(approvalsApi.list).mockResolvedValue([APPROVAL]);
});

describe("nút chỉ khi người đang xem quyết định được (R-2)", () => {
  it("can_decide + đang chờ ⇒ nút có tên đọc được", () => {
    renderCard(DECIDABLE, vi.fn());
    expect(screen.getByRole("button", BUTTON).textContent).toContain("Xem và duyệt");
  });

  it("can_decide=false ⇒ chỉ đọc, hiện lý do của server nguyên văn", () => {
    const reason = "Bạn là người tạo yêu cầu này nên không thể tự duyệt.";
    renderCard({ ...CARD, can_decide: false, blocked_reason: reason }, vi.fn());
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
    expect(screen.getByText(reason)).toBeTruthy();
  });

  it("thiếu trường can_decide (tin cũ, bề mặt khác) ⇒ chỉ đọc, không có dòng lý do", () => {
    renderCard(CARD, vi.fn());
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
    expect(screen.queryByTestId("approval-blocked-reason")).toBeNull();
    expect(screen.getByText("Nguyễn Văn Duyệt")).toBeTruthy();
  });

  it("phiếu đã quyết ⇒ không có nút, dù trường can_decide còn true", () => {
    for (const state of ["approved", "rejected"] as const) {
      const { unmount } = renderCard({ ...DECIDABLE, state, decided_by: "duyet" }, vi.fn());
      expect(screen.queryByRole("button", BUTTON)).toBeNull();
      unmount();
    }
  });

  it("bề mặt không có `onDecided` ⇒ chỉ đọc", () => {
    renderCard(DECIDABLE);
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
  });

  it("đang có lượt chạy khác trong chat ⇒ nút khoá", () => {
    renderCard(DECIDABLE, vi.fn(), true);
    expect((screen.getByRole("button", BUTTON) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("hộp quyết định dùng chung với /approvals (R-3)", () => {
  it("nạp phiếu đầy đủ, mở hộp, Đồng ý gọi decide đúng id + lý do; xong thì đóng hộp và nạp lại thẻ", async () => {
    vi.mocked(approvalsApi.decide).mockResolvedValue({ status: "approved", terminal: true });
    const onDecided = vi.fn();
    const { invalidate } = renderCard(DECIDABLE, onDecided);
    const approve = await openDialog();
    expect(approvalsApi.list).toHaveBeenCalledWith("pending");
    expect(screen.getByRole("dialog", { name: "Chuyển ticket FADS-1 cho AMS" })).toBeTruthy();

    fireEvent.click(approve);
    await waitFor(() => expect(onDecided).toHaveBeenCalledTimes(1));
    // Đồng ý không còn ghi chú (approval-mail-row-reject-note R-4): thân không có `reason_note`.
    expect(approvalsApi.decide).toHaveBeenCalledWith("apr_1", { status: "approved" });
    expect(screen.queryByRole("dialog")).toBeNull();
    // /approvals và trang ca làm cũng thấy kết quả (R-6).
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["approvals"] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["run"] });
  });

  it("quyết định xong, focus về thẻ chứ không rơi về đầu trang (nút mở hộp đã mất)", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([APPROVAL]);
    vi.mocked(approvalsApi.decide).mockResolvedValue({ approval_id: "apr_1", status: "approved" } as never);
    let release = () => {};
    const onDecided = vi.fn(() => new Promise<void>((done) => { release = done; }));
    renderCard(DECIDABLE, onDecided);
    const approve = await openDialog();
    fireEvent.click(approve);
    await waitFor(() => expect(onDecided).toHaveBeenCalled());
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
    await waitFor(() => expect(document.activeElement?.getAttribute("tabindex")).toBe("-1"));
    await act(async () => release());
  });

  it("Từ chối vẫn đòi ghi chú như hộp ở /approvals: bấm Từ chối mở hộp ghi chú; thiếu ghi chú ⇒ không gọi decide", async () => {
    renderCard(DECIDABLE, vi.fn());
    await openDialog();
    openRejectBox();
    expect(approvalsApi.decide).not.toHaveBeenCalled();
    confirmReject();
    expect(await screen.findByText(/Từ chối cần ghi chú ít nhất 10 ký tự/)).toBeTruthy();
    expect(approvalsApi.decide).not.toHaveBeenCalled();
  });

  it("Từ chối kèm ghi chú ⇒ decide đúng id + status + reason_note; xong thì đóng cả hai hộp và nạp lại thẻ", async () => {
    vi.mocked(approvalsApi.decide).mockResolvedValue({ status: "rejected", terminal: true });
    const onDecided = vi.fn();
    renderCard(DECIDABLE, onDecided);
    await openDialog();
    openRejectBox();
    fillReason();
    confirmReject();
    await waitFor(() => expect(onDecided).toHaveBeenCalledTimes(1));
    expect(approvalsApi.decide).toHaveBeenCalledWith("apr_1", {
      status: "rejected", reason_note: "Đã đối chiếu đủ chứng từ",
    });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("server từ chối lần gửi từ chối (409) ⇒ lời lỗi hiện TRONG hộp ghi chú (một nơi), chữ đã gõ còn nguyên", async () => {
    vi.mocked(approvalsApi.decide).mockRejectedValue(conflict());
    renderCard(DECIDABLE, vi.fn());
    await openDialog();
    const box = openRejectBox();
    fillReason();
    confirmReject();
    expect(await within(box).findByText("Phiếu này đã được người khác quyết định.")).toBeTruthy();
    expect(screen.getAllByText("Phiếu này đã được người khác quyết định.")).toHaveLength(1);
    expect((screen.getByRole("textbox", { name: /^Ghi chú/ }) as HTMLTextAreaElement).value).toBe("Đã đối chiếu đủ chứng từ");
  });

  it("trong lúc nạp lại thẻ không có nút mở lại phiếu vừa quyết", async () => {
    vi.mocked(approvalsApi.decide).mockResolvedValue({ status: "rejected", terminal: true });
    let finish: () => void = () => undefined;
    const onDecided = vi.fn(() => new Promise<void>((resolve) => { finish = resolve; }));
    renderCard(DECIDABLE, onDecided);
    await openDialog();
    openRejectBox();
    fillReason();
    confirmReject();
    await waitFor(() => expect(onDecided).toHaveBeenCalled());
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
    finish();
    expect(await screen.findByRole("button", BUTTON)).toBeTruthy();
  });

  it("chưa đủ quorum ⇒ nói còn thiếu người, không báo đã duyệt", async () => {
    vi.mocked(approvalsApi.decide).mockResolvedValue({ status: "pending", approvals: 1, required: 3 });
    renderCard(DECIDABLE, vi.fn());
    const approve = await openDialog();
    fireEvent.click(approve);
    expect((await screen.findByRole("status")).textContent).toContain("2 người duyệt");
  });
});

describe("lỗi: lời thân thiện + nạp lại thẻ (R-6)", () => {
  it("phiếu vừa được quyết ở nơi khác (409) ⇒ hộp còn mở với lời backend, thẻ + /approvals nạp lại", async () => {
    vi.mocked(approvalsApi.decide).mockRejectedValue(conflict());
    const onDecided = vi.fn();
    const { invalidate } = renderCard(DECIDABLE, onDecided);
    const approve = await openDialog();
    fireEvent.click(approve);
    expect(await screen.findByText("Phiếu này đã được người khác quyết định.")).toBeTruthy();
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(onDecided).toHaveBeenCalledTimes(1);
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["approvals"] });
  });

  it("phiếu đã chốt ở nơi khác lúc bấm: server trả trạng thái đã chốt, không lỗi ⇒ đóng hộp, nạp lại thẻ, không tự báo đã duyệt", async () => {
    // `decide` trên phiếu đã chốt là gửi lại tín hiệu (routes_approvals, không wedge): trả 200.
    vi.mocked(approvalsApi.decide).mockResolvedValue({ status: "rejected", settled: true, terminal: false });
    const onDecided = vi.fn();
    renderCard(DECIDABLE, onDecided);
    const approve = await openDialog();
    fireEvent.click(approve);
    await waitFor(() => expect(onDecided).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("thẻ thành chỉ đọc sau lỗi ⇒ hộp vẫn còn để đọc lời lỗi", async () => {
    vi.mocked(approvalsApi.decide).mockRejectedValue(new ApiError(403, "Forbidden", JSON.stringify({
      code: "APPROVAL_SELF_DECISION", reason: "self_approval_forbidden",
      detail: "Bạn là người tạo yêu cầu này nên không thể tự duyệt.",
    })));
    const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
    const ui = (card: KbApprovalCard) => (
      <QueryClientProvider client={client}>
        <MemoryRouter><ChatApprovalCard card={card} onDecided={vi.fn()} /></MemoryRouter>
      </QueryClientProvider>
    );
    const { rerender } = render(ui(DECIDABLE));
    const approve = await openDialog();
    fireEvent.click(approve);
    const message = "Bạn là người tạo yêu cầu này nên không thể tự duyệt.";
    expect(await screen.findByText(message)).toBeTruthy();
    rerender(ui({ ...CARD, can_decide: false, blocked_reason: message }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.queryByRole("button", BUTTON)).toBeNull();
  });

  it("phiếu không còn trong danh sách chờ ⇒ không mở hộp, báo rõ, nạp lại thẻ", async () => {
    vi.mocked(approvalsApi.list).mockResolvedValue([]);
    const onDecided = vi.fn();
    renderCard(DECIDABLE, onDecided);
    fireEvent.click(screen.getByRole("button", BUTTON));
    expect(await screen.findByText(/không còn chờ duyệt/)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onDecided).toHaveBeenCalledTimes(1);
  });

  it("không nạp được phiếu ⇒ báo lỗi đọc, không nói về quyết định; nút còn để thử lại", async () => {
    vi.mocked(approvalsApi.list).mockRejectedValue(new ApiError(500, "Server Error", "{}"));
    renderCard(DECIDABLE, vi.fn());
    fireEvent.click(screen.getByRole("button", BUTTON));
    expect(await screen.findByText(LOAD_ERROR)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("button", BUTTON)).toBeTruthy();
    expect(approvalsApi.decide).not.toHaveBeenCalled();
  });
});
