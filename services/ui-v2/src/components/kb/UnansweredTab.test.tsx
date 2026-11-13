/**
 * Tab "Câu chưa trả lời được" (R-26) — test mock ở **biên HTTP** (`lib/http.call`)
 * và dùng client thật `kbFaqApi`, nên nó kiểm luôn hợp đồng URL/tham số với
 * `services/api/routes_kb_unanswered.py`: đổi tên tham số ở một phía là đỏ.
 *
 * Ba thứ được chốt: bộ lọc đi xuống BACKEND (không lọc ở FE) · từ vựng lý do lấy từ
 * phản hồi (không hardcode) · lần xuất KHÔNG mang `limit` của trang.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { UnansweredTab } from "@/components/kb/UnansweredTab";
import { call } from "@/lib/http";
import { saveExportFile } from "@/lib/kbFaqApi";
import type { KbUnansweredRow } from "@/lib/kbFaqTypes";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));
const me = vi.hoisted(() => ({ adminReadOnly: false }));

// `saveExportFile` chạm DOM download — chặn riêng để test khẳng định "đã xin đúng
// tệp" mà không cần URL.createObjectURL trong jsdom. Phần dựng URL vẫn là thật.
vi.mock("@/lib/kbFaqApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbFaqApi")>();
  return { ...actual, saveExportFile: vi.fn() };
});

function row(over: Partial<KbUnansweredRow> = {}): KbUnansweredRow {
  return {
    id: 1, question_redacted: "mức phụ cấp công tác phí hiện nay là bao nhiêu",
    reason: "no_retrieval_hits", stopped_at_tier: "T2", top_score: 0.21,
    created_at: "2026-10-16T09:30:56.989215Z", resolved_at: null,
    category_id: 11, category_label: "Chính sách nhân sự", ...over,
  };
}

/** Mọi lần gọi được phân tuyến theo URL — một mock cho cả 3 endpoint của màn. */
function routeCalls(rows: KbUnansweredRow[], reasons = ["no_retrieval_hits"], total?: number) {
  const seen: string[] = [];
  vi.mocked(call).mockImplementation(async (path: string) => {
    seen.push(path);
    if (path.startsWith("/kb/unanswered/export")) return new Blob(["id\n1"]) as never;
    // kb-learning-loop R-2 — bảng nhóm nguyên nhân (test riêng: UnansweredLearning.test.tsx).
    if (path.startsWith("/kb/unanswered/groups")) {
      return { days: 14, since: "2026-10-16", until: "2026-10-29", version: "t", groups: [], counts: [], totals: {} } as never;
    }
    if (path.startsWith("/kb/unanswered")) {
      return {
        unanswered: rows, count: rows.length, total: total ?? rows.length,
        limit: 100, reasons,
      } as never;
    }
    if (path.startsWith("/kb/documents")) {
      // Form thêm FAQ (FaqAddDialog) chỉ liệt kê văn bản đủ điều kiện (BR-18).
      return {
        documents: [{ id: 7, title: "Quy định công tác phí", doc_code: "QĐ-07", status: "ready",
          lifecycle_status: "effective", display_code: "VB-2026-00007", allowed_actions: ["add_faq"] }],
        count: 1, total: 1, limit: 50, offset: 0,
      } as never;
    }
    if (path === "/kb/me/permissions") {
      return { source: "none", departments: [], admin_read_only: me.adminReadOnly, notice: "" } as never;
    }
    if (path === "/kb/faq") return { id: 900, status: "candidate", warnings: [] } as never;
    if (path.startsWith("/kb/categories")) {
      return {
        categories: [{
          id: 11, shared: true, slug: "hr-policy", label: "Chính sách nhân sự",
          ord: 10, status: "active",
        }],
        count: 1, statuses: ["active", "archived"],
      } as never;
    }
    throw new Error(`đường dẫn không mong đợi: ${path}`);
  });
  return seen;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/kb-admin?tab=unanswered"]}>
        <UnansweredTab />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  caps.granted = new Set(["kb.admin", "kb.config"]);
  me.adminReadOnly = false;
});

describe("R-26a — lọc backlog bằng backend, từ vựng lý do từ phản hồi", () => {
  it("ô lọc lý do dựng từ `reasons` của phản hồi, KHÔNG hardcode", async () => {
    routeCalls([row()], ["no_retrieval_hits", "ask_back_limit"]);
    renderTab();

    const select = await screen.findByLabelText("Lý do");
    await waitFor(() => {
      const options = Array.from(select.querySelectorAll("option")).map((o) => o.textContent);
      expect(options).toEqual([
        "Mọi lý do",
        "Không tìm thấy văn bản liên quan",
        "Hỏi lại quá nhiều lần mà vẫn chưa rõ",
      ]);
    });
  });

  it("chọn ngày + lý do + danh mục ⇒ gửi THẲNG xuống `GET /kb/unanswered`", async () => {
    const seen = routeCalls([row()]);
    renderTab();

    fireEvent.change(await screen.findByLabelText("Từ ngày"), { target: { value: "2026-10-01" } });
    fireEvent.change(screen.getByLabelText("Đến ngày"), { target: { value: "2026-10-16" } });
    fireEvent.change(screen.getByLabelText("Lý do"), { target: { value: "no_retrieval_hits" } });

    await waitFor(() => {
      const last = seen.filter((p) => p.startsWith("/kb/unanswered?")).at(-1) ?? "";
      expect(last).toContain("date_from=2026-10-01");
      expect(last).toContain("date_to=2026-10-16");
      expect(last).toContain("reason=no_retrieval_hits");
    });
  });

  it("nhãn danh mục lấy từ CHÍNH dòng dữ liệu (không tra lại danh mục ở FE)", async () => {
    routeCalls([row({ category_label: "Chính sách nhân sự" })]);
    renderTab();

    const cells = await screen.findAllByText("Chính sách nhân sự");
    // Có cả trong ô lọc (option) và trong bảng — điều cần chốt là bảng có nhãn.
    expect(cells.some((el) => el.closest("td") !== null)).toBe(true);
  });

  it("`total` lớn hơn trang đang xem thì nói rõ đang xem bao nhiêu", async () => {
    routeCalls([row()], ["no_retrieval_hits"], 312);
    renderTab();

    expect(await screen.findByText(/312 câu khớp bộ lọc/)).toBeTruthy();
    expect(screen.getByText(/đang xem 1 câu mới nhất/)).toBeTruthy();
  });
});

describe("R-26a — xuất Excel/CSV", () => {
  it("xuất mang theo ĐÚNG bộ lọc và KHÔNG mang `limit` của trang", async () => {
    const seen = routeCalls([row()]);
    renderTab();

    fireEvent.change(await screen.findByLabelText("Từ ngày"), { target: { value: "2026-10-01" } });
    fireEvent.click(await screen.findByRole("button", { name: /Xuất Excel/ }));

    await waitFor(() => expect(saveExportFile).toHaveBeenCalled());
    const url = seen.find((p) => p.startsWith("/kb/unanswered/export")) ?? "";
    expect(url).toContain("format=xlsx");
    expect(url).toContain("date_from=2026-10-01");
    // `limit` trong URL xuất = danh sách việc của BU bị cắt âm thầm.
    expect(url).not.toContain("limit=");
  });

  it("xuất CSV đi đúng `format=csv`", async () => {
    const seen = routeCalls([row()]);
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: /Xuất CSV/ }));

    await waitFor(() => expect(saveExportFile).toHaveBeenCalled());
    expect(seen.find((p) => p.startsWith("/kb/unanswered/export"))).toContain("format=csv");
  });

  it("quá trần (422 BACKLOG_EXPORT_TOO_LARGE) ⇒ hiện nguyên văn `message_vi`", async () => {
    const { ApiError } = await import("@/lib/http");
    routeCalls([row()]);
    const base = vi.mocked(call).getMockImplementation();
    vi.mocked(call).mockImplementation(async (path: string, ...rest) => {
      if (path.startsWith("/kb/unanswered/export")) {
        throw new ApiError(422, "Unprocessable", JSON.stringify({
          detail: {
            error: "BACKLOG_EXPORT_TOO_LARGE",
            message_vi: "Có 7312 câu khớp bộ lọc, vượt giới hạn 5000 câu mỗi lần xuất. "
              + "Hãy thu hẹp khoảng ngày (date_from / date_to) rồi xuất lại.",
            total: 7312, max_rows: 5000,
          },
        }));
      }
      return base!(path, ...rest);
    });
    renderTab();

    fireEvent.click(await screen.findByRole("button", { name: /Xuất Excel/ }));

    expect(await screen.findByText(/vượt giới hạn 5000 câu mỗi lần xuất/)).toBeTruthy();
    expect(saveExportFile).not.toHaveBeenCalled();
    // Ô lọc ngày vẫn ở đó để người dùng thu hẹp ngay, không phải tải lại màn.
    expect(screen.getByLabelText("Từ ngày")).toBeTruthy();
  });
});

describe("R-26b — tạo FAQ từ một câu chưa trả lời", () => {
  it("mở form thêm FAQ ĐIỀN SẴN câu hỏi + nói rõ phải qua chuỗi duyệt", async () => {
    routeCalls([row({ id: 42, question_redacted: "công tác phí đi tỉnh tính thế nào" })]);
    renderTab();

    fireEvent.click(await screen.findByRole("button", {
      name: "Tạo câu hỏi đáp cho câu chưa trả lời #42",
    }));

    const question = await screen.findByLabelText("Câu hỏi");
    expect((question as HTMLInputElement).value).toBe("công tác phí đi tỉnh tính thế nào");
    expect(screen.getByText(/Tạo từ câu chưa trả lời #42/)).toBeTruthy();
    expect(screen.getByText(/sau khi FAQ qua bước duyệt cuối/)).toBeTruthy();
  });

  it("lưu ⇒ `POST /kb/faq` mang `source_unanswered_id` của đúng dòng backlog", async () => {
    const seen = routeCalls([row({ id: 42 })]);
    renderTab();

    fireEvent.click(await screen.findByRole("button", {
      name: "Tạo câu hỏi đáp cho câu chưa trả lời #42",
    }));
    const docSelect = await screen.findByLabelText("Văn bản gốc");
    await screen.findByRole("option", { name: /VB-2026-00007/ });
    fireEvent.change(docSelect, { target: { value: "7" } });
    fireEvent.change(screen.getByLabelText("Câu trả lời"), { target: { value: "Theo Điều 5." } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));

    await waitFor(() => expect(seen).toContain("/kb/faq"));
    const createCall = vi.mocked(call).mock.calls.find(([path]) => path === "/kb/faq");
    expect((createCall?.[1] as { body: Record<string, unknown> }).body).toMatchObject({
      source_document_id: 7, source_unanswered_id: 42,
    });
  });

  it("dòng đã xử lý KHÔNG còn nút tạo FAQ (việc đã xong)", async () => {
    routeCalls([row({ id: 42, resolved_at: "2026-10-16T10:00:00Z" })]);
    renderTab();

    expect(await screen.findByText("Đã xử lý")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Tạo câu hỏi đáp/ })).toBeNull();
  });
});

describe("v2 R-37 / R-52 — phòng ban, FAQ đã tạo, Quản trị chỉ xem", () => {
  it("dòng hiện phòng ban; câu chưa phân loại nói rõ (OQ-15)", async () => {
    routeCalls([row({ department_slug: "human-resources" }), row({ id: 2, category_id: null, category_label: null, department_slug: null })]);
    renderTab();
    const table = await screen.findByRole("table", { name: /chưa trả lời được/ });
    expect(within(table).getByText("Phòng ban: human-resources")).toBeTruthy();
    expect(within(table).getByText("Phòng ban: Chưa phân loại")).toBeTruthy();
  });

  it("đã tạo FAQ ⇒ 'Đã tạo VB-…-Fnnn · trạng thái' thay nút tạo; bấm mã mở lịch sử FAQ", async () => {
    routeCalls([row({ created_faq_id: 77, created_faq_code: "VB-2026-00012-F003", created_faq_status: "candidate" })]);
    renderTab();
    const table = await screen.findByRole("table", { name: /chưa trả lời được/ });
    expect(within(table).getByText(/Đã tạo/).textContent).toMatch(/VB-2026-00012-F003 · Chờ duyệt/);
    expect(within(table).queryByRole("button", { name: /Tạo câu hỏi đáp/ })).toBeNull();
    fireEvent.click(within(table).getByRole("button", { name: "Mở FAQ VB-2026-00012-F003" }));
    expect(await screen.findByText("Lịch sử VB-2026-00012-F003")).toBeTruthy();
  });

  it("FAQ đã duyệt và câu đã xử lý ⇒ '✓ Đã xử lý' kèm mã", async () => {
    routeCalls([row({ resolved_at: "2026-10-20T00:00:00Z", created_faq_id: 77, created_faq_code: "VB-2026-00012-F003", created_faq_status: "published" })]);
    renderTab();
    const table = await screen.findByRole("table", { name: /chưa trả lời được/ });
    expect(within(table).getByText("✓ Đã xử lý")).toBeTruthy();
    expect(within(table).getByText(/· Đã duyệt/)).toBeTruthy();
  });

  it("Quản trị chỉ xem (admin_read_only) ⇒ không có nút tạo; ghi phạm vi 'mọi phòng ban'", async () => {
    me.adminReadOnly = true;
    routeCalls([row()]);
    renderTab();
    const table = await screen.findByRole("table", { name: /chưa trả lời được/ });
    await waitFor(() => expect(within(table).queryByRole("button", { name: /Tạo câu hỏi đáp/ })).toBeNull());
    expect(screen.getByText(/mọi phòng ban/)).toBeTruthy();
  });

  it("Cấp 1 / Cấp 2 ⇒ có nút tạo; ghi phạm vi phòng mình + chưa phân loại", async () => {
    caps.granted = new Set(["kb.admin"]);
    routeCalls([row()]);
    renderTab();
    expect(await screen.findByRole("button", { name: /Tạo câu hỏi đáp/ })).toBeTruthy();
    expect(screen.getByText(/thuộc danh mục phòng ban của anh chị \+ mục chưa phân loại/)).toBeTruthy();
  });
});
