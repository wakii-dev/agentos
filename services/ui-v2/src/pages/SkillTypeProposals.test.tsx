import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { SkillTypeProposalsPage } from "@/pages/SkillTypeProposals";
import { ApiError } from "@/lib/http";
import { workforceApi, type SkillTypeProposal } from "@/lib/workforceApi";
import { api } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn(), isAuthed: () => true, currentUser: () => ({ username: "finance.lead" }) },
}));

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return {
    ...actual,
    workforceApi: {
      listProposals: vi.fn(), getProposal: vi.fn(), listSkillTypes: vi.fn(),
      proposeSkillType: vi.fn(), editProposal: vi.fn(), withdrawProposal: vi.fn(),
      approveProposal: vi.fn(), rejectProposal: vi.fn(),
    },
  };
});

function proposal(over: Partial<SkillTypeProposal> = {}): SkillTypeProposal {
  return {
    id: "pr_1", proposed_id: "tax_reconcile", reason: "Cần đối soát thuế theo tháng.",
    suggested_config_schema: { type: "object", properties: { period: { type: "string" } } },
    proposed_by: "finance.lead", tenant_id: "ho", status: "pending",
    created_at: "2026-10-10T01:00:00Z",
    history: [{ action: "proposed", by: "finance.lead", at: "2026-10-10T01:00:00Z" }],
    ...over,
  };
}

const CAPS_REVIEWER = ["skill_type.list", "skill_type.review", "skill_type.propose"];

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><SkillTypeProposalsPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("trang Đề xuất loại kỹ năng", () => {
  beforeEach(() => {
    vi.mocked(api.me).mockResolvedValue({ username: "finance.lead", capabilities: CAPS_REVIEWER });
    const m = vi.mocked(workforceApi);
    m.listProposals.mockReset().mockResolvedValue([proposal()]);
    m.getProposal.mockReset();
    m.listSkillTypes.mockReset().mockResolvedValue([]);
    m.approveProposal.mockReset().mockResolvedValue(proposal({ status: "approved" }));
    m.rejectProposal.mockReset().mockResolvedValue(proposal({ status: "rejected" }));
    m.editProposal.mockReset().mockResolvedValue(proposal());
    m.withdrawProposal.mockReset().mockResolvedValue(proposal({ status: "withdrawn" }));
    m.proposeSkillType.mockReset().mockResolvedValue(proposal({ id: "pr_2" }));
  });

  it("mặc định mở tab Chờ duyệt và lọc theo đúng trạng thái", async () => {
    renderPage();
    await screen.findByText("tax_reconcile");
    expect(vi.mocked(workforceApi.listProposals)).toHaveBeenCalledWith("pending");
    expect(screen.getByRole("tab", { name: "Chờ duyệt" }).getAttribute("aria-selected")).toBe("true");
  });

  it("tab Tất cả bỏ tham số trạng thái", async () => {
    renderPage();
    await screen.findByText("tax_reconcile");
    await userEvent.click(screen.getByRole("tab", { name: "Tất cả" }));
    await waitFor(() => expect(vi.mocked(workforceApi.listProposals)).toHaveBeenCalledWith(undefined));
  });

  it("duyệt gọi đúng API", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Duyệt/ }));
    await waitFor(() => expect(vi.mocked(workforceApi.approveProposal)).toHaveBeenCalledWith("pr_1"));
  });

  it("từ chối BẮT BUỘC có lý do, và lý do được gửi lên", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Từ chối/ }));

    const confirm = screen.getByRole("button", { name: "Xác nhận từ chối" });
    expect(confirm).toHaveProperty("disabled", true);

    await userEvent.type(screen.getByLabelText("Lý do từ chối"), "Trùng với loại đã có");
    await userEvent.click(screen.getByRole("button", { name: "Xác nhận từ chối" }));
    await waitFor(() =>
      expect(vi.mocked(workforceApi.rejectProposal)).toHaveBeenCalledWith("pr_1", "Trùng với loại đã có"));
  });

  it("chủ sở hữu sửa được lý do + khuôn; JSON sai thì CHẶN tại chỗ", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Sửa/ }));

    // `fireEvent.change` cho ô JSON: `userEvent.type` coi `{` là ký tự điều khiển
    // nên phải escape, dễ gõ lệch nội dung mà test vẫn "xanh vì lý do khác".
    const schema = screen.getByLabelText("Khuôn cấu hình (JSON)");
    fireEvent.change(schema, { target: { value: "{ broken" } });
    await userEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    expect(await screen.findByText(/không phải JSON hợp lệ/)).toBeTruthy();
    expect(vi.mocked(workforceApi.editProposal)).not.toHaveBeenCalled();

    fireEvent.change(schema, { target: { value: '{"type":"object","properties":{}}' } });
    await userEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    await waitFor(() =>
      expect(vi.mocked(workforceApi.editProposal)).toHaveBeenCalledWith("pr_1", {
        reason: "Cần đối soát thuế theo tháng.",
        suggested_config_schema: { type: "object", properties: {} },
      }));
  });

  it("rút lại cần xác nhận rồi mới gọi API", async () => {
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Rút lại/ }));
    expect(vi.mocked(workforceApi.withdrawProposal)).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Xác nhận rút" }));
    await waitFor(() => expect(vi.mocked(workforceApi.withdrawProposal)).toHaveBeenCalledWith("pr_1"));
  });

  it("không phải chủ sở hữu thì KHÔNG có nút Sửa/Rút, vẫn duyệt được", async () => {
    vi.mocked(workforceApi.listProposals).mockResolvedValue([proposal({ proposed_by: "someone.else" })]);
    renderPage();
    await screen.findByText("tax_reconcile");
    expect(screen.queryByRole("button", { name: /Sửa/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /Rút lại/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Duyệt/ })).toBeTruthy();
  });

  it("thiếu quyền duyệt thì ẩn Duyệt/Từ chối", async () => {
    vi.mocked(api.me).mockResolvedValue({ username: "finance.lead", capabilities: ["skill_type.list", "skill_type.propose"] });
    renderPage();
    await screen.findByText("tax_reconcile");
    await waitFor(() => expect(screen.queryByRole("button", { name: /Duyệt/ })).toBeNull());
    expect(screen.queryByRole("button", { name: /^Từ chối/ })).toBeNull();
  });

  it("đề xuất đã xử lý thì không còn nút thao tác", async () => {
    vi.mocked(workforceApi.listProposals).mockResolvedValue([
      proposal({ status: "rejected", rejection_reason: "Trùng loại" }),
    ]);
    renderPage();
    const code = await screen.findByText("tax_reconcile");
    // Scope vào THẺ: "Bị từ chối" cũng là nhãn một tab.
    const card = within(code.closest("div.rounded-2xl") as HTMLElement);
    expect(card.getByText("Bị từ chối")).toBeTruthy();
    expect(screen.getByText(/Lý do từ chối: Trùng loại/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Duyệt/ })).toBeNull();
  });

  it("lỗi thao tác hiện thông điệp của backend", async () => {
    vi.mocked(workforceApi.approveProposal).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({
        detail: { code: "PROPOSAL_NOT_PENDING", detail: "Đề xuất không còn chờ duyệt." },
      })),
    );
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Duyệt/ }));
    expect(await screen.findByText("Đề xuất không còn chờ duyệt.")).toBeTruthy();
  });

  it("chi tiết so khuôn đang dùng với khuôn đề xuất + lịch sử", async () => {
    vi.mocked(workforceApi.getProposal).mockResolvedValue({
      proposal: proposal(),
      existing_skill_type: {
        display_name: "Đối soát", delegation_level: 1, default_tools: ["excel"],
        config_schema: { type: "object", properties: { source: { type: "string" } } },
      },
    });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Chi tiết/ }));

    expect(await screen.findByText("Khuôn đang dùng")).toBeTruthy();
    expect(screen.getByText("Khuôn đề xuất")).toBeTruthy();
    expect(screen.getByText("+ period")).toBeTruthy();
    expect(screen.getByText("− source")).toBeTruthy();
    // Mốc lịch sử; chữ này trùng nhãn tab nên đọc trong danh sách lịch sử.
    const history = screen.getByRole("list");
    expect(within(history).getByText("Gửi đề xuất")).toBeTruthy();
  });

  it("mã mới thì nói rõ là sẽ tạo loại kỹ năng mới", async () => {
    vi.mocked(workforceApi.getProposal).mockResolvedValue({ proposal: proposal(), existing_skill_type: null });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: /Chi tiết/ }));
    expect(await screen.findByText(/duyệt sẽ tạo một loại kỹ năng mới/)).toBeTruthy();
  });

  it("#1714: ô mã có ví dụ là định danh tiếng Anh, không slug Việt không dấu", async () => {
    renderPage();
    await userEvent.click(screen.getByRole("tab", { name: "Gửi đề xuất" }));
    const input = (await screen.findByLabelText("Mã loại kỹ năng")) as HTMLInputElement;
    expect(input.placeholder).toBe("new_skill_type");
    expect(input.placeholder).not.toMatch(/vi_du|ky_nang/);
  });

  it("tab Gửi đề xuất: chặn JSON sai, gửi đúng body, báo trùng mã", async () => {
    renderPage();
    await userEvent.click(screen.getByRole("tab", { name: "Gửi đề xuất" }));
    expect(await screen.findByRole("heading", { name: "Đề xuất loại kỹ năng mới" })).toBeTruthy();

    await userEvent.type(screen.getByLabelText("Mã loại kỹ năng"), "tax_reconcile");
    await userEvent.type(screen.getByLabelText("Lý do cần loại kỹ năng này"), "Đối soát thuế");

    const schema = screen.getByLabelText("Khuôn cấu hình (JSON)");
    fireEvent.change(schema, { target: { value: "khong-phai-json" } });
    await userEvent.click(screen.getByRole("button", { name: /Gửi đề xuất/ }));
    expect(await screen.findByText(/không phải JSON hợp lệ/)).toBeTruthy();
    expect(vi.mocked(workforceApi.proposeSkillType)).not.toHaveBeenCalled();

    fireEvent.change(schema, { target: { value: '{"type":"object","properties":{}}' } });
    await userEvent.click(screen.getByRole("button", { name: /Gửi đề xuất/ }));
    await waitFor(() =>
      expect(vi.mocked(workforceApi.proposeSkillType)).toHaveBeenCalledWith({
        proposed_id: "tax_reconcile", reason: "Đối soát thuế",
        suggested_config_schema: { type: "object", properties: {} },
      }));
    expect(await screen.findByText("Đã gửi đề xuất — chờ người duyệt xem xét.")).toBeTruthy();
  });

  it("trùng mã (409 PROPOSAL_INVALID) thì nói rõ ngay trên form", async () => {
    vi.mocked(workforceApi.proposeSkillType).mockRejectedValue(
      new ApiError(409, "Conflict", JSON.stringify({ detail: { code: "PROPOSAL_INVALID", detail: "đã pending" } })),
    );
    renderPage();
    await userEvent.click(screen.getByRole("tab", { name: "Gửi đề xuất" }));
    await userEvent.type(await screen.findByLabelText("Mã loại kỹ năng"), "tax_reconcile");
    await userEvent.click(screen.getByRole("button", { name: /Gửi đề xuất/ }));
    expect(await screen.findByText(/đang có một đề xuất chờ duyệt hoặc đã tồn tại/)).toBeTruthy();
  });

  it("danh mục có sẵn thì lấy được khuôn làm điểm khởi đầu", async () => {
    vi.mocked(workforceApi.listSkillTypes).mockResolvedValue([{
      type_id: "reconcile", display_name: "Đối soát", description: "",
      config_schema: { type: "object", properties: { left: { type: "string" } } },
      delegation_level: 1, default_tools: ["excel"], execution_mode: "deterministic", category: "verify",
    }]);
    renderPage();
    await userEvent.click(screen.getByRole("tab", { name: "Gửi đề xuất" }));
    await userEvent.selectOptions(
      await screen.findByLabelText("Dựa trên loại kỹ năng đang có"), "reconcile");

    const schema = screen.getByLabelText("Khuôn cấu hình (JSON)") as HTMLTextAreaElement;
    expect(JSON.parse(schema.value)).toEqual({ type: "object", properties: { left: { type: "string" } } });
    // Công cụ mặc định của loại kỹ năng gốc hiện ra để người đề xuất biết mình kế thừa gì.
    expect(screen.getByText("excel")).toBeTruthy();
  });
});
