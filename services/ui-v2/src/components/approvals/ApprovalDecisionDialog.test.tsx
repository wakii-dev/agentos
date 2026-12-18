/**
 * Hộp duyệt: AMS sửa ô được khai trước khi duyệt (spec access-request-chat-self-service
 * R-10/R-11). Lựa chọn nạp từ server (`approvalAmendmentsApi.options`, chặn mạng ở đây).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { approvalAmendmentsApi, OFF_SUGGESTED_LABEL } from "@/lib/approvalAmendments";
import { t } from "@/lib/i18n";
import type { Approval } from "@/lib/approvalsApi";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn(), labels: vi.fn() } };
});

const BASE: Approval = {
  approval_id: "ap_9", run_id: "run_9", step_id: "s03_approval", status: "pending",
  payload: { title: "Phân quyền Jira cho 31184", summary: "Người xin: DatNM11 · Người được cấp: 31184" },
};

const EDITABLE: Approval = {
  ...BASE,
  editable_inputs: [
    { name: "jira_group", type: "text", label: "Group Jira", required: false, value: "",
      has_options: true, suggested: ["bo-fptshop", "bo-ketoan-longchau", "bo-longchau", "DX all team"] },
    { name: "jira_project", type: "text", label: "Project Jira", required: false, value: "TADS" },
  ],
} as Approval;

function renderDialog(approval: Approval, onDecide = vi.fn(), fieldErrors?: Record<string, string>) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ApprovalDecisionDialog approval={approval} onClose={vi.fn()} onDecide={onDecide}
        fieldErrors={fieldErrors} />
    </QueryClientProvider>,
  );
  return onDecide;
}

const noteBox = () => screen.getByRole("textbox", { name: /^Ghi chú/ });

/** Bấm Từ chối ở chân hộp quyết định ⇒ hộp ghi chú chồng lên. */
function openReject() {
  fireEvent.click(screen.getByRole("button", { name: "Từ chối" }));
  return screen.getByRole("dialog", { name: "Từ chối phiếu" });
}

function fillReason(value = "Đúng vai trò trong project, đã kiểm.") {
  fireEvent.change(noteBox(), { target: { value } });
}

function confirmReject() {
  fireEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
}

describe("Hộp duyệt — sửa trước khi duyệt (R-10)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(approvalAmendmentsApi.labels).mockResolvedValue({});
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [{ value: "bo-longchau", label: "bo-longchau" }, { value: "bo-ketoan-qa", label: "bo-ketoan-qa" }],
    });
  });

  it("phiếu không khai ô sửa ⇒ không có phần sửa, Đồng ý không gửi amendments", () => {
    const onDecide = renderDialog(BASE);
    expect(screen.queryByText("Sửa trước khi duyệt")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).toHaveBeenCalledWith("approved", "", undefined);
  });

  it("ô điền sẵn giá trị lượt chạy; chọn từ danh sách server ⇒ gửi CHỈ ô đã đổi", async () => {
    const onDecide = renderDialog(EDITABLE);
    expect((screen.getByLabelText("Project Jira") as HTMLInputElement).value).toBe("TADS");
    fireEvent.click(screen.getByLabelText("Group Jira"));
    fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "longchau" } });
    // tìm phía server: gõ xong (debounce) mới gọi, với đúng phiếu + ô + chữ đã gõ
    await waitFor(() => expect(approvalAmendmentsApi.options).toHaveBeenCalledWith("ap_9", "jira_group", "longchau", {}));
    fireEvent.click(await screen.findByRole("button", { name: "bo-longchau" }));
    expect(screen.queryByText(t(OFF_SUGGESTED_LABEL))).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).toHaveBeenCalledWith("approved", "",
      { jira_group: "bo-longchau" });
  });

  it("chọn group ngoài các ứng viên ⇒ cờ 'Ngoài danh sách đề xuất', vẫn duyệt được (R-11)", async () => {
    const onDecide = renderDialog(EDITABLE);
    fireEvent.click(screen.getByLabelText("Group Jira"));
    fireEvent.click(await screen.findByRole("button", { name: "bo-ketoan-qa" }));
    expect(screen.getByText(t(OFF_SUGGESTED_LABEL))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).toHaveBeenCalledWith("approved", "",
      { jira_group: "bo-ketoan-qa" });
  });

  it("gõ mà chưa chọn ⇒ Đồng ý KHÔNG gửi, báo lỗi dưới ô + con trỏ về ô; chọn chữ đã gõ ⇒ gửi (T-22)", async () => {
    const onDecide = renderDialog(EDITABLE);
    const trigger = screen.getByLabelText("Group Jira");
    fireEvent.click(trigger);
    fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "bo-typed" } });
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).not.toHaveBeenCalled();
    expect(screen.getByText(/Anh chị đã gõ «bo-typed» nhưng chưa chọn/).getAttribute("role")).toBe("alert");
    expect(document.activeElement).toBe(trigger);
    fireEvent.click(await screen.findByRole("button", { name: /Dùng giá trị đã gõ: «bo-typed»/ }));
    expect(screen.queryByText(/nhưng chưa chọn/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).toHaveBeenCalledWith("approved", "",
      { jira_group: "bo-typed" });
  });

  it("Từ chối không gửi giá trị sửa", () => {
    const onDecide = renderDialog(EDITABLE);
    fireEvent.change(screen.getByLabelText("Project Jira"), { target: { value: "MAUONE" } });
    openReject();
    fillReason();
    confirmReject();
    expect(onDecide).toHaveBeenCalledWith("rejected", "Đúng vai trò trong project, đã kiểm.", undefined);
  });

  it("lỗi theo ô của server (422 fields) hiện dưới đúng ô", () => {
    renderDialog(EDITABLE, vi.fn(), { jira_project: "Không có project «NOPE» trên Jira." });
    expect(screen.getByText("Không có project «NOPE» trên Jira.")).toBeTruthy();
  });

  it("phiếu mở lại sau khi sửa ⇒ hiện lý do kiểm lại của server (payload.amendment_problem)", () => {
    const why = "Sau khi sửa (jira_group), kiểm lại cho thấy phiếu không còn đủ điều kiện.";
    const reopened = { ...EDITABLE, payload: { ...EDITABLE.payload, amendment_problem: why } } as Approval;
    renderDialog(reopened);
    expect(screen.getByRole("alert").textContent).toBe(why);
  });

  it("phiếu đã quyết ⇒ không hiện lý do mở lại", () => {
    renderDialog({ ...EDITABLE, status: "approved",
      payload: { ...EDITABLE.payload, amendment_problem: "x" } } as Approval);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("server không nạp được lựa chọn ⇒ câu lỗi trong danh sách, không vỡ hộp", async () => {
    vi.mocked(approvalAmendmentsApi.options).mockRejectedValue(new Error("boom"));
    renderDialog(EDITABLE);
    fireEvent.click(screen.getByLabelText("Group Jira"));
    expect(await screen.findByText(/Không tải được lựa chọn/)).toBeTruthy();
  });
});

describe("Hộp duyệt — link trong phần mô tả (R-20)", () => {
  const REF = "https://reqs.frt.vn/browse/MAUREF-7";
  const LINKED: Approval = {
    ...BASE,
    payload: {
      title: "Cấp quyền cho 90001",
      summary: `Lý do / căn cứ: anh A đã đồng ý miệng. Tham chiếu: ${REF}. Ticket xin quyền: không có.`,
      why: "Xem thêm javascript:alert(1) và <b>đậm</b>, mã TADS-65703.",
    },
  } as Approval;

  it("URL http(s) bấm được, mở tab mới an toàn; dấu chấm cuối câu không dính vào link", () => {
    renderDialog(LINKED);
    const link = screen.getByRole("link", { name: REF });
    expect(link.getAttribute("href")).toBe(REF);
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
    expect(screen.getByText(/Lý do \/ căn cứ: anh A đã đồng ý miệng/)).toBeTruthy();
  });

  it("scheme khác, HTML và mã Jira trần giữ nguyên là chữ (không link, không dựng thẻ)", () => {
    renderDialog(LINKED);
    expect(screen.getAllByRole("link")).toHaveLength(1);
    expect(document.querySelector("b")).toBeNull(); // the Modal may portal: whole document
    expect(screen.getByText(/javascript:alert\(1\) và <b>đậm<\/b>, mã TADS-65703\./)).toBeTruthy();
  });
});

describe("Hộp duyệt — tên bước dưới tiêu đề (#3287 R-8)", () => {
  beforeEach(() => { vi.mocked(approvalAmendmentsApi.labels).mockResolvedValue({}); });
  const stepLabel = () => document.querySelector('[data-testid="approval-step-label"]');

  it("payload.step_label ⇒ dòng tên bước (đã trim, chữ người dùng, token muted)", () => {
    renderDialog({ ...BASE, payload: { ...BASE.payload, step_label: "  Xác nhận Monitor " } } as Approval);
    const el = stepLabel();
    expect(el?.textContent).toBe("Xác nhận Monitor");
    expect(el?.getAttribute("data-i18n")).toBe("user-content");
    expect(el?.className).toContain("text-muted");
  });

  it.each([[undefined], ["  "], [3], ["Phân quyền Jira cho 31184"]])("step_label %j ⇒ không có dòng", (bad) => {
    renderDialog({ ...BASE, payload: { ...BASE.payload, step_label: bad } } as Approval);
    expect(stepLabel()).toBeNull();
  });
});

describe("Hộp duyệt — ô sửa bắt buộc", () => {
  it("ô sửa required có sao đỏ + '(bắt buộc)'; ô không bắt buộc thì không", () => {
    const required: Approval = {
      ...EDITABLE,
      editable_inputs: [
        { name: "jira_project", type: "text", label: "Project Jira", required: true, value: "TADS" },
        { name: "jira_role", type: "text", label: "Vai trò", required: false, value: "" },
      ],
    } as Approval;
    renderDialog(required);
    expect(screen.getByRole("textbox", { name: /^Project Jira\s*\(bắt buộc\)$/ })).toBeTruthy();
    expect(screen.getByRole("textbox", { name: "Vai trò" })).toBeTruthy();
  });
});

describe("Hộp duyệt — hai nút quyết định luôn thấy (#1729)", () => {
  it("Từ chối / Đồng ý nằm ở chân hộp, NGOÀI vùng cuộn của thân hộp", () => {
    renderDialog(BASE);
    const dialog = screen.getByRole("dialog");
    for (const name of ["Từ chối", "Đồng ý duyệt"]) {
      const btn = screen.getByRole("button", { name });
      expect(dialog.contains(btn)).toBe(true);
      expect(btn.closest(".overflow-auto")).toBeNull();
    }
  });

  it("phiếu đã quyết ⇒ không có nút quyết định", () => {
    renderDialog({ ...BASE, status: "approved" });
    expect(screen.queryByRole("button", { name: "Đồng ý duyệt" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Từ chối" })).toBeNull();
  });
});

describe("Hộp duyệt — không còn ô ghi chú; ghi chú chỉ hỏi khi Từ chối (R-4, R-5, ADR-0104)", () => {
  it("mở phiếu ⇒ không có ô ghi chú, nhãn hay gợi ý; không có ô Nhóm lý do", () => {
    renderDialog(BASE);
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByText("Nhóm lý do")).toBeNull();
    expect(screen.queryByText(/Ghi chú/)).toBeNull();
    expect(screen.queryByText(/bắt buộc khi Từ chối/)).toBeNull();
    expect(screen.queryByText(/Chỉ lưu ở nhật ký duyệt/)).toBeNull();
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  });

  it("Đồng ý ⇒ gửi ngay với ghi chú rỗng, không mở hộp nào", () => {
    const onDecide = renderDialog(BASE);
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).toHaveBeenCalledWith("approved", "", undefined);
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  });

  it("Từ chối ⇒ mở hộp ghi chú chồng lên phiếu, chưa gửi gì, con trỏ ở sẵn trong ô", () => {
    const onDecide = renderDialog(BASE);
    const box = openReject();
    expect(screen.getAllByRole("dialog")).toHaveLength(2);
    expect(screen.getByRole("dialog", { name: "Phân quyền Jira cho 31184" })).toBeTruthy();
    expect(box.querySelector("textarea")).toBe(noteBox());
    expect(document.activeElement).toBe(noteBox());
    expect(onDecide).not.toHaveBeenCalled();
  });

  it.each([["trống", ""], ["quá ngắn", "  ngắn  "]])(
    "Xác nhận từ chối với ghi chú %s ⇒ KHÔNG gửi, báo lỗi dưới ô + con trỏ về ô", (_label, value) => {
      const onDecide = renderDialog(BASE);
      openReject();
      fillReason(value);
      confirmReject();
      expect(onDecide).not.toHaveBeenCalled();
      const err = screen.getByText(/Từ chối cần ghi chú ít nhất 10 ký tự/);
      expect(err.getAttribute("role")).toBe("alert");
      expect(noteBox().getAttribute("aria-invalid")).toBe("true");
      expect(noteBox().getAttribute("aria-describedby")).toContain(err.id);
      expect(document.activeElement).toBe(noteBox());
    });

  it("ghi chú ≥ 10 ký tự ⇒ lỗi tắt, Xác nhận gửi ghi chú đã trim", () => {
    const onDecide = renderDialog(BASE);
    openReject();
    confirmReject();
    expect(screen.getByText(/Từ chối cần ghi chú/)).toBeTruthy();
    fillReason("  Sai người được cấp quyền.  ");
    expect(screen.queryByText(/Từ chối cần ghi chú/)).toBeNull();
    confirmReject();
    expect(onDecide).toHaveBeenCalledTimes(1);
    expect(onDecide).toHaveBeenCalledWith("rejected", "Sai người được cấp quyền.", undefined);
  });

  it("Huỷ ⇒ chỉ đóng hộp ghi chú, phiếu vẫn mở, chưa gửi gì; mở lại trên cùng phiếu ⇒ còn chữ đã gõ", () => {
    const onClose = vi.fn();
    const onDecide = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ApprovalDecisionDialog approval={BASE} onClose={onClose} onDecide={onDecide} />
      </QueryClientProvider>,
    );
    openReject();
    fillReason("Chưa đủ chứng từ đi kèm.");
    fireEvent.click(screen.getByRole("button", { name: "Huỷ" }));
    expect(screen.queryByRole("dialog", { name: "Từ chối phiếu" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Phân quyền Jira cho 31184" })).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    expect(onDecide).not.toHaveBeenCalled();
    openReject();
    expect((noteBox() as HTMLTextAreaElement).value).toBe("Chưa đủ chứng từ đi kèm.");
  });

  it("Esc chỉ đóng hộp ghi chú (hộp trên cùng), không đóng phiếu", () => {
    const onClose = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <ApprovalDecisionDialog approval={BASE} onClose={onClose} onDecide={vi.fn()} />
      </QueryClientProvider>,
    );
    openReject();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Từ chối phiếu" })).toBeNull();
    expect(screen.getByRole("dialog", { name: "Phân quyền Jira cho 31184" })).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("đổi sang phiếu khác ⇒ hộp ghi chú đóng và chữ cũ bị xoá", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const ui = (approval: Approval) => (
      <QueryClientProvider client={client}>
        <ApprovalDecisionDialog approval={approval} onClose={vi.fn()} onDecide={vi.fn()} />
      </QueryClientProvider>
    );
    const { rerender } = render(ui(BASE));
    openReject();
    fillReason("Ghi chú của phiếu trước.");
    rerender(ui({ ...BASE, approval_id: "ap_10" }));
    expect(screen.queryByRole("dialog", { name: "Từ chối phiếu" })).toBeNull();
    openReject();
    expect((noteBox() as HTMLTextAreaElement).value).toBe("");
  });
});

describe("Hộp duyệt — lời lỗi hiện đúng chỗ người dùng bấm (R-6)", () => {
  const ERROR = "Phiếu này đã được người khác quyết định.";
  function renderWith(extra: { deciding?: boolean; errorMessage?: string } = {}) {
    const onDecide = vi.fn();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const ui = (props: { deciding?: boolean; errorMessage?: string }) => (
      <QueryClientProvider client={client}>
        <ApprovalDecisionDialog approval={BASE} onClose={vi.fn()} onDecide={onDecide} {...props} />
      </QueryClientProvider>
    );
    const view = render(ui(extra));
    return { onDecide, rerenderWith: (props: { deciding?: boolean; errorMessage?: string }) => view.rerender(ui(props)) };
  }

  it("lỗi của lần gửi từ chối ⇒ hiện TRONG hộp ghi chú (không ở hai nơi), hộp còn mở, chữ còn nguyên", () => {
    const { rerenderWith } = renderWith();
    openReject();
    fillReason();
    confirmReject();
    rerenderWith({ errorMessage: ERROR });
    const box = screen.getByRole("dialog", { name: "Từ chối phiếu" });
    expect(box.textContent).toContain(ERROR);
    expect(screen.getAllByText(ERROR)).toHaveLength(1);
    expect((noteBox() as HTMLTextAreaElement).value).toBe("Đúng vai trò trong project, đã kiểm.");
  });

  it("lỗi của lần Đồng ý hiện ở đáy hộp phiếu; mở hộp từ chối ⇒ KHÔNG hiện lời lỗi của lần Đồng ý", () => {
    const { rerenderWith } = renderWith();
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    rerenderWith({ errorMessage: ERROR });
    expect(screen.getAllByText(ERROR)).toHaveLength(1);
    const box = openReject();
    expect(box.textContent).not.toContain(ERROR);
    expect(screen.queryByText(ERROR)).toBeNull();
  });

  it("Huỷ hộp từ chối sau một lần gửi lỗi ⇒ lời lỗi cũ không treo lại ở hộp phiếu; mở lại cũng không hiện", () => {
    const { rerenderWith } = renderWith();
    openReject();
    fillReason();
    confirmReject();
    rerenderWith({ errorMessage: ERROR });
    fireEvent.click(screen.getByRole("button", { name: "Huỷ" }));
    expect(screen.queryByText(ERROR)).toBeNull();
    const box = openReject();
    expect(box.textContent).not.toContain(ERROR);
  });

  it("đang gửi ⇒ Xác nhận từ chối và Huỷ bị khoá; bấm không gửi thêm lần nữa; Esc không đóng", () => {
    const { onDecide, rerenderWith } = renderWith();
    openReject();
    fillReason();
    confirmReject();
    expect(onDecide).toHaveBeenCalledTimes(1);
    rerenderWith({ deciding: true });
    const box = screen.getByRole("dialog", { name: "Từ chối phiếu" });
    const confirm = within(box).getByRole("button", { name: "Đang gửi…" });
    expect((confirm as HTMLButtonElement).disabled).toBe(true);
    expect((within(box).getByRole("button", { name: "Huỷ" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(confirm);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onDecide).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("dialog", { name: "Từ chối phiếu" })).toBeTruthy();
  });
});

describe("Hộp duyệt — ô sửa bắt buộc chặn Đồng ý (R-20)", () => {
  const REQUIRED: Approval = {
    ...BASE,
    editable_inputs: [
      { name: "jira_role", type: "text", label: "Vai trò", required: true, value: "" },
      { name: "jira_project", type: "text", label: "Project Jira", required: false, value: "TADS" },
    ],
  } as Approval;

  it("ô bắt buộc còn trống ⇒ Đồng ý KHÔNG gửi, báo lỗi dưới ô + con trỏ về ô", () => {
    const onDecide = renderDialog(REQUIRED);
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(onDecide).not.toHaveBeenCalled();
    const err = screen.getByText("Ô này bắt buộc — chọn giá trị trước khi duyệt.");
    expect(err.getAttribute("role")).toBe("alert");
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: /^Vai trò\s*\(bắt buộc\)$/ }));
  });

  it("ô bắt buộc đã điền ⇒ Đồng ý gửi, không còn lỗi", () => {
    const onDecide = renderDialog(REQUIRED);
    fireEvent.change(screen.getByRole("textbox", { name: /^Vai trò\s*\(bắt buộc\)$/ }), {
      target: { value: "developer" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Đồng ý duyệt" }));
    expect(screen.queryByText("Ô này bắt buộc — chọn giá trị trước khi duyệt.")).toBeNull();
    expect(onDecide).toHaveBeenCalledWith("approved", "",
      { jira_role: "developer" });
  });

  it("Từ chối không bị chặn bởi ô bắt buộc trống", () => {
    const onDecide = renderDialog(REQUIRED);
    openReject();
    fillReason();
    confirmReject();
    expect(onDecide).toHaveBeenCalledWith("rejected", "Đúng vai trò trong project, đã kiểm.", undefined);
  });
});

describe("Hộp duyệt — phiếu chỉ xem (R-21, can_decide=false)", () => {
  const VIEW_ONLY: Approval = {
    ...EDITABLE,
    can_decide: false,
    decide_blocked_reason: "Anh chị thấy phiếu này theo vai trò AMS nhưng người duyệt là trưởng nhóm.",
  } as Approval;

  it("không có nút Đồng ý / Từ chối, hiện lý do trong ghi chú role=status", () => {
    renderDialog(VIEW_ONLY);
    expect(screen.queryByRole("button", { name: "Đồng ý duyệt" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Từ chối" })).toBeNull();
    const note = screen.getByRole("status");
    expect(note.textContent).toBe("Anh chị thấy phiếu này theo vai trò AMS nhưng người duyệt là trưởng nhóm.");
  });

  it("thiếu lý do ⇒ hiện câu mặc định", () => {
    renderDialog({ ...VIEW_ONLY, decide_blocked_reason: undefined } as Approval);
    expect(screen.getByRole("status").textContent).toBe(
      "Phiếu này anh chị thấy nhưng không phải người duyệt nên chỉ xem được.",
    );
  });

  it("can_decide vắng ⇒ vẫn duyệt được như cũ", () => {
    renderDialog(BASE);
    expect(screen.getByRole("button", { name: "Đồng ý duyệt" })).toBeTruthy();
  });
});

describe("Hộp duyệt — phiếu đã huỷ vì ca làm kết thúc (#2111)", () => {
  it("chỉ đọc: không còn nút Đồng ý duyệt / Từ chối, không ô ghi chú", () => {
    renderDialog({ ...BASE, status: "cancelled", decided_by: "system:run_ended" } as Approval);
    expect(screen.queryByRole("button", { name: "Đồng ý duyệt" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Từ chối" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: /^Ghi chú/ })).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("đã huỷ");
  });
});
describe("Hộp duyệt — tóm tắt nhiều dòng (#2672)", () => {
  it("giữ xuống dòng của tóm tắt (mỗi shop một dòng)", () => {
    const summary = "3 shop: 2 tạo mới, 1 cập nhật.\n• Shop 89981: tạo mới.\n• Shop 89993: cập nhật, đủ trường.";
    renderDialog({ ...BASE, payload: { ...BASE.payload, summary } } as Approval);
    const box = screen.getByText((_c, el) => el?.tagName === "P" && (el.textContent ?? "") === summary);
    expect(box.className).toContain("whitespace-pre-line");
  });
});

describe("Hộp duyệt - tên của mã trên phiếu đang mở (#3081)", () => {
  const MULTI_SHOP: Approval = {
    ...BASE,
    editable_inputs: [
      { name: "region", type: "text", label: "Vùng Miền", required: false, value: "00570", has_options: true },
      { name: "region_2", type: "text", label: "Vùng Miền 2", required: false, value: "00912", has_options: true },
    ],
  } as Approval;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(approvalAmendmentsApi.labels).mockResolvedValue({});
  });

  it("hỏi tên theo đúng phiếu đang mở và hiện tên ở ô của shop sau", async () => {
    vi.mocked(approvalAmendmentsApi.labels).mockResolvedValue({
      region: { "00570": "Miền Trung" }, region_2: { "00912": "Miền Nam" } });
    renderDialog(MULTI_SHOP);
    await waitFor(() => expect(approvalAmendmentsApi.labels).toHaveBeenCalledWith("ap_9"));
    expect(approvalAmendmentsApi.labels).toHaveBeenCalledTimes(1);
    expect(await screen.findAllByText(/Miền Nam/)).not.toHaveLength(0);
  });

  it("tra tên lỗi ⇒ vẫn mở được, ô hiện mã", async () => {
    vi.mocked(approvalAmendmentsApi.labels).mockRejectedValue(new Error("down"));
    renderDialog(MULTI_SHOP);
    await waitFor(() => expect(approvalAmendmentsApi.labels).toHaveBeenCalled());
    expect(screen.getAllByText(/00912/).length).toBeGreaterThan(0);
  });

  it("phiếu đã xử lý, hoặc không có ô chọn, không gọi tra tên", () => {
    renderDialog({ ...MULTI_SHOP, status: "approved" } as Approval);
    renderDialog(BASE);
    expect(approvalAmendmentsApi.labels).not.toHaveBeenCalled();
  });
});
