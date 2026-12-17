/**
 * Phiếu duyệt GỬI THƯ (spec approval-mail-card R-3, R-4; approval-mail-row-reject-note R-1, R-9): khối "Thư sẽ
 * gửi", khối "Nội dung mail" thay "Ghi chú từ quy trình", tiêu đề có mã ticket trong hộp quyết định. Dòng danh sách:
 * `ApprovalList.test.tsx`; khối nội dung: `MailBodyPanel.test.tsx`. Phiếu KHÁC không đổi: xem
 * `approvalOtherCardsUnchanged.test.tsx`.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { MailViewPanel } from "@/components/approvals/MailViewPanel";
import { approvalMailBodyApi } from "@/lib/approvalMailBodyApi";
import type { Approval } from "@/lib/approvalsApi";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn().mockResolvedValue({ items: [] }), labels: vi.fn().mockResolvedValue({}) } };
});
vi.mock("@/lib/approvalMailBodyApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalMailBodyApi")>();
  return { ...actual, approvalMailBodyApi: { get: vi.fn() } };
});

const REF = "minio://agentos-ci/tenants/long_chau/mcp/jira-files/ingest/run_x/Test.xlsx";
const SUBJECT = "[Request - Data - THUỐC] Hỗ trợ xuất data";
const MAIL: Approval = {
  approval_id: "ap_m", run_id: "run_m", step_id: "approve_send", status: "pending",
  payload: {
    title: "Duyệt gửi thư",
    summary: `Gửi thư tới dieppnn@fpt.com, b@fpt.com: ${SUBJECT}`,
    mail_view: {
      to: ["dieppnn@fpt.com", "b@fpt.com"], cc: ["thuyptt45@fpt.com"], subject: SUBJECT, attachments: [REF],
      ticket_key: "TADS-68989",
    },
  },
};

function wrap(node: React.ReactNode) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(approvalMailBodyApi.get).mockResolvedValue({ html: "<p>Kính gửi anh chị</p>" });
});

describe("MailViewPanel", () => {
  it("mỗi thông tin một dòng; địa chỉ thành chip; tệp chỉ hiện TÊN", () => {
    render(wrap(<MailViewPanel approval={MAIL} />));
    const panel = screen.getByTestId("mail-view");
    expect(within(panel).getByText("Thư sẽ gửi nếu bạn đồng ý")).toBeTruthy();
    expect(within(panel).getByText("dieppnn@fpt.com")).toBeTruthy();
    expect(within(panel).getByText("b@fpt.com")).toBeTruthy();
    expect(within(panel).getByText("thuyptt45@fpt.com")).toBeTruthy();
    expect(within(panel).getByText(SUBJECT)).toBeTruthy();
    expect(within(panel).getByText("Tệp đính kèm (1)")).toBeTruthy();
    expect(within(panel).getByText("Test.xlsx")).toBeTruthy();
    expect(document.body.textContent).not.toContain("minio://");
  });

  it("CC và tệp trống ⇒ 'Không có'", () => {
    render(wrap(<MailViewPanel approval={{ ...MAIL, payload: { mail_view: { to: ["a@x.vn"], subject: "S" } } }} />));
    const panel = screen.getByTestId("mail-view");
    expect(within(panel).getAllByText("Không có")).toHaveLength(2);
  });

  it("khối «Nội dung mail» thay khối «Ghi chú từ quy trình»; khoá `note` cũ trong payload không còn được vẽ", async () => {
    const withOldNote: Approval = {
      ...MAIL, payload: { ...MAIL.payload, mail_view: { ...(MAIL.payload?.mail_view as object), note: "Ghi chú cũ của quy trình" } },
    };
    render(wrap(<MailViewPanel approval={withOldNote} />));
    expect(await screen.findByText("Kính gửi anh chị")).toBeTruthy();
    expect(within(screen.getByTestId("mail-body")).getByText("Nội dung mail")).toBeTruthy();
    expect(screen.queryByText("Ghi chú từ quy trình")).toBeNull();
    expect(screen.queryByTestId("mail-note")).toBeNull();
    expect(document.body.textContent).not.toContain("Ghi chú cũ của quy trình");
  });

  it("không có mail_view hợp lệ ⇒ không render gì và không gọi API", () => {
    const { container } = render(wrap(<MailViewPanel approval={{ ...MAIL, payload: { title: "T", summary: "S" } }} />));
    expect(container.innerHTML).toBe("");
    expect(approvalMailBodyApi.get).not.toHaveBeenCalled();
  });
});

describe("Hộp quyết định của phiếu gửi thư", () => {
  it("có mã ticket ⇒ tiêu đề [MÃ] - Duyệt gửi thư, có khối thư, KHÔNG in đoạn summary dài", async () => {
    render(wrap(<ApprovalDecisionDialog approval={MAIL} onClose={() => {}} onDecide={() => {}} />));
    expect(await screen.findByRole("dialog", { name: "[TADS-68989] - Duyệt gửi thư" })).toBeTruthy();
    expect(screen.getByTestId("mail-view")).toBeTruthy();
    expect(screen.queryByText(`Gửi thư tới dieppnn@fpt.com, b@fpt.com: ${SUBJECT}`)).toBeNull();
    expect(screen.getByRole("button", { name: "Đồng ý duyệt" })).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull(); // không còn ô ghi chú
  });

  it("không có mã ticket (hoặc sai dạng) ⇒ tiêu đề chỉ là Duyệt gửi thư", async () => {
    const mail = (ticket_key: unknown): Approval => ({
      ...MAIL, payload: { ...MAIL.payload, mail_view: { to: ["a@x.vn"], subject: "S", ticket_key } },
    });
    const first = render(wrap(<ApprovalDecisionDialog approval={mail(null)} onClose={() => {}} onDecide={() => {}} />));
    expect(await screen.findByRole("dialog", { name: "Duyệt gửi thư" })).toBeTruthy();
    first.unmount();
    render(wrap(<ApprovalDecisionDialog approval={mail("không phải mã")} onClose={() => {}} onDecide={() => {}} />));
    expect(await screen.findByRole("dialog", { name: "Duyệt gửi thư" })).toBeTruthy();
  });
});
