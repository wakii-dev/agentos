/**
 * Phiếu duyệt KHÁC phiếu gửi thư phải hiển thị Y HỆT trước khi có khối "Thư sẽ gửi"
 * (spec `approval-mail-card` R-6). Ghi lại hiện trạng (chữ + `data-testid`) của hộp quyết định và
 * dòng danh sách cho nhiều hình dạng phiếu: bản ghi này được chụp trên mã CHƯA sửa rồi giữ nguyên —
 * đổi hiển thị của bất kỳ phiếu nào trong đây là test đỏ.
 *
 * Gồm cả phiếu "giống mail" nhưng KHÔNG có `payload.mail_view` hợp lệ: chỉ khoá `mail_view` có
 * `to`/`subject` mới đổi hiển thị.
 */
import { describe, expect, it, vi } from "vitest";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalDecisionDialog } from "@/components/approvals/ApprovalDecisionDialog";
import { ApprovalList } from "@/components/approvals/ApprovalList";
import type { Approval } from "@/lib/approvalsApi";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn().mockResolvedValue({ items: [] }), labels: vi.fn().mockResolvedValue({}) } };
});
// Giờ phụ thuộc múi giờ máy ⇒ cố định để bản ghi chạy giống nhau ở mọi nơi.
vi.mock("@/lib/format", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/format")>();
  return { ...actual, fmtDateTime: () => "<giờ>", fmtConversationTime: () => "<giờ>" };
});

const BASE = { approval_id: "ap_1", run_id: "run_1", step_id: "s05_approval", status: "pending", created_at: "2026-12-01T01:00:00Z" };

const SHAPES: Record<string, Approval> = {
  chiCoSummary: { ...BASE, payload: { summary: "Duyệt đối soát sổ phụ tháng 11" } },
  titleVaSummary: { ...BASE, payload: { title: "Phân quyền Jira cho 31184", summary: "Người xin: DatNM11 · Người được cấp: 31184" } },
  phieuTicket: {
    ...BASE,
    payload: {
      title: "[AUTO ASSIGN][TADS-1] Gắn trường monitor", summary: "Gắn Monitor cho ticket TADS-1",
      ticket_view: { issue_key: "TADS-1", title: "Voucher hoàn điểm sai", priority: "High", reporter: "an.nv", status: "Open" },
    },
  },
  viecSeLam: {
    ...BASE,
    payload: {
      title: "Ghi comment lên ticket",
      planned_actions: [{
        step_id: "s05", server: "jira", tool: "add_comment", conditional: false, arguments: { issue: "TADS-1" },
        actor: "service", actor_name: "", ticket: "TADS-1", ticket_url: "", label: "Ghi comment lên Jira", lines: ["Comment: Đã kiểm"],
      }],
    },
  },
  suaTruocKhiDuyet: {
    ...BASE,
    payload: { title: "Phân quyền Jira cho 31184", summary: "Người xin: DatNM11" },
    editable_inputs: [{ name: "jira_project", type: "text", label: "Project Jira", required: false, value: "TADS" }],
  } as Approval,
  giongMailNhungKhongCoMailView: {
    ...BASE,
    payload: { title: "Duyệt gửi thư tay", summary: "Gửi thư tới a@x.vn: Chào", to: ["a@x.vn"], subject: "Chào" },
  },
  mailViewThieuToVaSubject: {
    ...BASE,
    payload: { title: "Phiếu lạ", summary: "Tóm tắt lạ", mail_view: { cc: ["a@x.vn"], note: "ghi chú" } },
  },
  mailViewSaiKieu: { ...BASE, payload: { title: "Phiếu lạ 2", summary: "Tóm tắt lạ 2", mail_view: "không phải object" } },
};

function capture() {
  const text = document.body.textContent ?? "";
  const ids = Array.from(document.body.querySelectorAll("[data-testid]")).map((el) => el.getAttribute("data-testid")).sort();
  return { text, ids };
}

async function flush() {
  await new Promise((resolve) => setTimeout(resolve, 20));
}

function wrap(node: React.ReactNode) {
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("Phiếu duyệt khác phiếu gửi thư — hiển thị không đổi (spec approval-mail-card R-6)", () => {
  it("hộp quyết định + dòng danh sách của mọi hình dạng phiếu giữ nguyên", async () => {
    const seen: Record<string, { dialog: ReturnType<typeof capture>; list: ReturnType<typeof capture> }> = {};
    for (const [name, approval] of Object.entries(SHAPES)) {
      const dialog = render(wrap(<ApprovalDecisionDialog approval={approval} onClose={() => {}} onDecide={() => {}} />));
      await flush();
      const dialogView = capture();
      dialog.unmount();
      const list = render(wrap(<ApprovalList items={[approval]} onOpen={() => {}} />));
      await flush();
      const listView = capture();
      list.unmount();
      seen[name] = { dialog: dialogView, list: listView };
    }
    expect(seen).toMatchInlineSnapshot(`
      {
        "chiCoSummary": {
          "dialog": {
            "ids": [],
            "text": "Duyệt đối soát sổ phụ tháng 11Chờ duyệtCa làm: run_1Tạo lúc <giờ>Ghi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "Duyệt đối soát sổ phụ tháng 11<giờ>Chờ duyệtXem ca làm →",
          },
        },
        "giongMailNhungKhongCoMailView": {
          "dialog": {
            "ids": [],
            "text": "Duyệt gửi thư tayChờ duyệtCa làm: run_1Tạo lúc <giờ>Gửi thư tới a@x.vn: ChàoGhi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "Duyệt gửi thư tay<giờ>Chờ duyệtXem ca làm →",
          },
        },
        "mailViewSaiKieu": {
          "dialog": {
            "ids": [],
            "text": "Phiếu lạ 2Chờ duyệtCa làm: run_1Tạo lúc <giờ>Tóm tắt lạ 2Ghi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "Phiếu lạ 2<giờ>Chờ duyệtXem ca làm →",
          },
        },
        "mailViewThieuToVaSubject": {
          "dialog": {
            "ids": [],
            "text": "Phiếu lạChờ duyệtCa làm: run_1Tạo lúc <giờ>Tóm tắt lạGhi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "Phiếu lạ<giờ>Chờ duyệtXem ca làm →",
          },
        },
        "phieuTicket": {
          "dialog": {
            "ids": [
              "ticket-view",
            ],
            "text": "[AUTO ASSIGN][TADS-1] Gắn trường monitorChờ duyệtCa làm: run_1Tạo lúc <giờ>Gắn Monitor cho ticket TADS-1Thông tin ticketTiêu đềVoucher hoàn điểm saiMức ưu tiênHighNgười tạoan.nvTrạng tháiOpenMã ticketTADS-1Ghi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "[AUTO ASSIGN][TADS-1] Gắn trường monitorHigh · TADS-1 · Voucher hoàn điểm sai<giờ>Chờ duyệtXem ca làm →",
          },
        },
        "suaTruocKhiDuyet": {
          "dialog": {
            "ids": [],
            "text": "Phân quyền Jira cho 31184Chờ duyệtCa làm: run_1Tạo lúc <giờ>Người xin: DatNM11Sửa trước khi duyệtChỉ các ô quy trình cho phép sửa. Giá trị mới được kiểm lại trước khi chạy tiếp và ghi vết (ai, lúc nào, cũ → mới).Project JiraGiá trị: TADSGhi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "Phân quyền Jira cho 31184<giờ>Chờ duyệtXem ca làm →",
          },
        },
        "titleVaSummary": {
          "dialog": {
            "ids": [],
            "text": "Phân quyền Jira cho 31184Chờ duyệtCa làm: run_1Tạo lúc <giờ>Người xin: DatNM11 · Người được cấp: 31184Ghi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "Phân quyền Jira cho 31184<giờ>Chờ duyệtXem ca làm →",
          },
        },
        "viecSeLam": {
          "dialog": {
            "ids": [
              "planned-action",
              "planned-roles",
              "planned-technical",
            ],
            "text": "Ghi comment lên ticketChờ duyệtCa làm: run_1Tạo lúc <giờ>Nếu duyệt, hệ thống sẽComment: Đã kiểmTADS-1Chi tiết kỹ thuậtjira.add_commentissue: TADS-1Người duyệt: bạn · Thực hiện bằng tài khoản dịch vụNếu từ chối: không thực hiện các việc này.Ghi chú * (bắt buộc khi Từ chối)Không bắt buộc khi Đồng ý; bắt buộc (ít nhất 10 ký tự) khi Từ chối. Chỉ lưu ở nhật ký duyệt, không đăng lên Jira.Từ chốiĐồng ý duyệt",
          },
          "list": {
            "ids": [],
            "text": "Ghi comment lên ticket<giờ>Chờ duyệtXem ca làm →",
          },
        },
      }
    `);
  });

  it("không phiếu nào ở đây có khối thư", async () => {
    for (const approval of Object.values(SHAPES)) {
      const view = render(wrap(<ApprovalDecisionDialog approval={approval} onClose={() => {}} onDecide={() => {}} />));
      await flush();
      expect(document.body.querySelector('[data-testid="mail-view"]')).toBeNull();
      view.unmount();
    }
  });
});
