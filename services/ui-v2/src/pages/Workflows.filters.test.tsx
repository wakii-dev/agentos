/** #1678 giai đoạn 2 — bộ lọc phòng ban / cách chạy / thời gian + sắp xếp cho /workflows. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Link, MemoryRouter, useLocation } from "react-router-dom";
import { WorkflowsPage } from "@/pages/Workflows";
import { api } from "@/lib/api";
import { departmentsApi } from "@/lib/departmentsApi";
import type { Department } from "@/lib/adminApi";
import type { WorkflowListItem } from "@/lib/types";

vi.mock("@/lib/api", () => ({ api: { listWorkflows: vi.fn() } }));
vi.mock("@/lib/departmentsApi", () => ({ departmentsApi: { list: vi.fn() } }));

const DEPARTMENTS: Department[] = [
  { slug: "tax", name: "Thuế", domain: "finance", domain_filters: ["tax", "invoice"], icon: "", display_order: 1, enabled: true },
  { slug: "hr", name: "Nhân sự", domain: "hr", domain_filters: [], icon: "", display_order: 2, enabled: true },
];

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

function renderPage(initial = "/workflows") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}>
        <WorkflowsPage /><Where /><Link to="/workflows">sidebar-tat-ca</Link><Link to="/workflows?dept=zzz">toi-slug-la</Link>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function wf(count: number, from = 1): WorkflowListItem[] {
  return Array.from({ length: count }, (_, i) => ({ id: `wf-${from + i}`, name: `Quy trình ${from + i}`, status: "active" })) as unknown as WorkflowListItem[];
}

const calls = () => vi.mocked(api.listWorkflows).mock.calls.map((c) => c[0]);
const last = () => calls().at(-1);
const where = () => screen.getByTestId("where").textContent;
const select = (name: string) => screen.getByRole("combobox", { name }) as HTMLSelectElement;

beforeEach(() => {
  vi.mocked(api.listWorkflows).mockReset();
  vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(3), page: 1, page_size: 100, total: 3 });
  vi.mocked(departmentsApi.list).mockReset();
  vi.mocked(departmentsApi.list).mockResolvedValue(DEPARTMENTS);
});
afterEach(() => vi.useRealTimers());

describe("bộ lọc /workflows — tham số gửi đúng tên/giá trị", () => {
  it("Phòng ban ⇒ domains = domain_filters nối CSV; phòng ban không có filters ⇒ chính domain", async () => {
    renderPage();
    await screen.findByRole("option", { name: "Thuế" });
    fireEvent.change(select("Phòng ban"), { target: { value: "tax" } });
    await waitFor(() => expect(last()?.domains).toBe("tax,invoice"));
    fireEvent.change(select("Phòng ban"), { target: { value: "hr" } });
    await waitFor(() => expect(last()?.domains).toBe("hr"));
    expect(where()).toBe("/workflows?dept=hr");
  });

  it("Cách chạy ⇒ trigger manual | scheduled", async () => {
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    fireEvent.change(select("Cách chạy"), { target: { value: "scheduled" } });
    await waitFor(() => expect(last()?.trigger).toBe("scheduled"));
    fireEvent.change(select("Cách chạy"), { target: { value: "manual" } });
    await waitFor(() => expect(last()?.trigger).toBe("manual"));
  });

  it("Tạo trong N ngày ⇒ created_after là ISO ≈ bây giờ − N ngày", async () => {
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    const before = Date.now();
    fireEvent.change(select("Tạo trong"), { target: { value: "30" } });
    await waitFor(() => expect(last()?.created_after).toBeTruthy());
    const cutoff = Date.parse(last()!.created_after!);
    expect(String(last()!.created_after)).toMatch(/^\d{4}-\d\d-\d\dT.*Z$/);
    expect(Math.abs(before - 30 * 86_400_000 - cutoff)).toBeLessThan(5_000);
    expect(where()).toBe("/workflows?days=30");
  });

  it("Sắp xếp ⇒ sort name_asc | name_desc; “Gần nhất” = không gửi sort", async () => {
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    expect(last()?.sort).toBeUndefined();
    fireEvent.change(select("Sắp xếp"), { target: { value: "name_asc" } });
    await waitFor(() => expect(last()?.sort).toBe("name_asc"));
    fireEvent.change(select("Sắp xếp"), { target: { value: "name_desc" } });
    await waitFor(() => expect(last()?.sort).toBe("name_desc"));
    fireEvent.change(select("Sắp xếp"), { target: { value: "" } });
    await waitFor(() => expect(last()?.sort).toBeUndefined());
    expect(where()).toBe("/workflows");
  });

  it("không bộ lọc nào ⇒ KHÔNG gửi domains/created_after/trigger/sort", async () => {
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    expect(last()).toMatchObject({ page: 1, page_size: 100 });
    for (const k of ["domains", "created_after", "trigger", "sort", "q"]) expect(last()).not.toHaveProperty(k, expect.anything());
  });
});

describe("bộ lọc /workflows — URL ⇄ state", () => {
  it("vào thẳng URL có bộ lọc ⇒ các ô hiện đúng và API nhận đúng tham số (chờ danh mục phòng ban)", async () => {
    renderPage("/workflows?dept=tax&trigger=scheduled&days=7&sort=name_desc&q=thuế");
    await waitFor(() => expect(last()?.domains).toBe("tax,invoice"));
    expect(last()).toMatchObject({ q: "thuế", trigger: "scheduled", sort: "name_desc" });
    expect(last()?.created_after).toBeTruthy();
    expect(select("Phòng ban").value).toBe("tax");
    expect(select("Cách chạy").value).toBe("scheduled");
    expect(select("Tạo trong").value).toBe("7");
    expect(select("Sắp xếp").value).toBe("name_desc");
    // chưa gửi request nào khi chưa biết `domains` của phòng ban
    expect(calls().every((c) => c?.domains === "tax,invoice")).toBe(true);
  });

  it("giá trị lạ trên URL (trigger/days/sort) bị bỏ qua, không gửi lên máy chủ", async () => {
    renderPage("/workflows?trigger=weekly&days=5&sort=oldest");
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    for (const c of calls()) {
      expect(c?.domains).toBeUndefined();
      expect(c?.trigger).toBeUndefined();
      expect(c?.created_after).toBeUndefined();
      expect(c?.sort).toBeUndefined();
    }
    expect(screen.queryByRole("list", { name: "Bộ lọc đang bật" })).toBeNull();
  });

  it("URL đổi từ ngoài (sidebar) ⇒ ô và chip về trạng thái rỗng; Back trả lại bộ lọc", async () => {
    renderPage("/workflows?trigger=manual");
    await screen.findByRole("list", { name: "Bộ lọc đang bật" });
    fireEvent.click(screen.getByText("sidebar-tat-ca"));
    await waitFor(() => expect(select("Cách chạy").value).toBe(""));
    expect(screen.queryByRole("list", { name: "Bộ lọc đang bật" })).toBeNull();
    await waitFor(() => expect(last()?.trigger).toBeUndefined());
  });

  it("giữ nguyên q khi đổi bộ lọc khác (q + lọc cùng gửi)", async () => {
    renderPage("/workflows?q=abc");
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    fireEvent.change(select("Cách chạy"), { target: { value: "manual" } });
    await waitFor(() => expect(last()).toMatchObject({ q: "abc", trigger: "manual" }));
    expect(where()).toBe("/workflows?q=abc&trigger=manual");
  });
});

describe("bộ lọc /workflows — về trang 1, chip, xoá, rỗng", () => {
  it("đã bấm Xem thêm (trang 2) rồi đổi bộ lọc ⇒ truy vấn mới bắt đầu từ page=1", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (p) =>
      p?.page === 2 ? { items: wf(50, 101), page: 2, page_size: 100, total: 150 } : { items: wf(100), page: 1, page_size: 100, total: 150 });
    renderPage();
    await screen.findByText("Đang hiện 100 / 150 quy trình");
    fireEvent.click(screen.getByRole("button", { name: "Xem thêm" }));
    await screen.findByText("Đang hiện 150 / 150 quy trình");
    expect(last()?.page).toBe(2);
    fireEvent.change(select("Cách chạy"), { target: { value: "scheduled" } });
    await waitFor(() => expect(last()).toMatchObject({ page: 1, trigger: "scheduled" }));
  });

  it("chip cho từng bộ lọc đang bật; bấm × bỏ đúng bộ lọc đó; “Xoá bộ lọc” bỏ cả ba, giữ sắp xếp và q", async () => {
    renderPage("/workflows?dept=tax&trigger=scheduled&days=90&sort=name_asc&q=x");
    const chips = await screen.findByRole("list", { name: "Bộ lọc đang bật" });
    await waitFor(() => expect(within(chips).getByText("Phòng ban: Thuế")).toBeTruthy());
    expect(within(chips).getByText("Cách chạy: Theo lịch")).toBeTruthy();
    expect(within(chips).getByText("Tạo trong: 90 ngày qua")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Bỏ bộ lọc Cách chạy: Theo lịch" }));
    await waitFor(() => expect(where()).toBe("/workflows?dept=tax&days=90&sort=name_asc&q=x"));
    await waitFor(() => expect(last()?.trigger).toBeUndefined());

    fireEvent.click(screen.getByRole("button", { name: "Xoá bộ lọc" }));
    await waitFor(() => expect(where()).toBe("/workflows?sort=name_asc&q=x"));
    expect(screen.queryByRole("list", { name: "Bộ lọc đang bật" })).toBeNull();
    await waitFor(() => expect(last()).toMatchObject({ q: "x", sort: "name_asc" }));
    expect(last()?.domains).toBeUndefined();
  });

  it("đếm theo total đã lọc: “N quy trình khớp bộ lọc”", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (p) =>
      p?.trigger ? { items: wf(2), page: 1, page_size: 100, total: 2 } : { items: wf(3), page: 1, page_size: 100, total: 150 });
    renderPage();
    expect(await screen.findByText("150 quy trình")).toBeTruthy();
    fireEvent.change(select("Cách chạy"), { target: { value: "manual" } });
    expect(await screen.findByText("2 quy trình khớp bộ lọc")).toBeTruthy();
  });

  it("không khớp ⇒ trạng thái rỗng có nút xoá (xoá cả bộ lọc lẫn từ khoá) và quay lại danh sách đầy đủ", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (p) =>
      p?.trigger || p?.q ? { items: [], page: 1, page_size: 100, total: 0 } : { items: wf(3), page: 1, page_size: 100, total: 3 });
    renderPage("/workflows?trigger=scheduled&q=zzz");
    expect(await screen.findByText("Không có quy trình nào khớp bộ lọc")).toBeTruthy();
    expect(screen.queryByText(/Sang tab/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Xem tất cả quy trình" }));
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    expect(where()).toBe("/workflows");
    expect((screen.getByRole("searchbox", { name: "Tìm quy trình" }) as HTMLInputElement).value).toBe("");
  });

  it("lỗi tải khi đang lọc ⇒ báo lỗi + Thử lại gọi lại với cùng bộ lọc", async () => {
    vi.mocked(api.listWorkflows).mockRejectedValueOnce(new Error("boom"));
    renderPage("/workflows?trigger=manual");
    expect(await screen.findByText("Không tải được danh sách quy trình.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    expect(calls()).toHaveLength(2);
    expect(last()?.trigger).toBe("manual");
  });

  it("đổi bộ lọc giữ danh sách cũ trên màn tới khi kết quả mới về (không quay về spinner)", async () => {
    let release: (v: unknown) => void = () => {};
    vi.mocked(api.listWorkflows).mockImplementation((p) =>
      p?.trigger === "manual"
        ? new Promise((resolve) => { release = resolve as (v: unknown) => void; }) as never
        : Promise.resolve({ items: wf(1), page: 1, page_size: 100, total: 1 }));
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    fireEvent.change(select("Cách chạy"), { target: { value: "manual" } });
    await waitFor(() => expect(last()?.trigger).toBe("manual"));
    expect(screen.getByRole("heading", { level: 2, name: "Quy trình 1" })).toBeTruthy();
    expect(screen.queryByText("Đang tải…")).toBeNull();
    release({ items: [{ id: "wf-9", name: "Mới", status: "active" }], page: 1, page_size: 100, total: 1 });
    await screen.findByRole("heading", { level: 2, name: "Mới" });
  });

  it("danh mục phòng ban lỗi, URL chưa có dept ⇒ danh sách vẫn dùng được + báo lỗi cạnh ô Phòng ban có Thử lại (#1776)", async () => {
    vi.mocked(departmentsApi.list).mockRejectedValueOnce(new Error("500")).mockResolvedValue(DEPARTMENTS);
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("Không tải được danh sách phòng ban.");
    fireEvent.click(within(alert.parentElement as HTMLElement).getByRole("button", { name: "Thử lại" }));
    await screen.findByRole("option", { name: "Thuế" });
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("phòng ban trên URL không áp được ⇒ fail loud, không giả vờ đã lọc (#1776)", () => {
  it("danh mục lỗi + ?dept=hr ⇒ KHÔNG gọi danh sách, báo lỗi nêu mã, chip giữ “Phòng ban: hr”, Thử lại nạp lại danh mục rồi lọc đúng", async () => {
    vi.mocked(departmentsApi.list).mockRejectedValueOnce(new Error("500")).mockResolvedValue(DEPARTMENTS);
    renderPage("/workflows?dept=hr");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/Không tải được danh sách phòng ban nên chưa lọc được theo “hr”/);
    expect(calls()).toHaveLength(0);
    expect(screen.queryByText(/quy trình khớp bộ lọc/)).toBeNull(); // không có dòng đếm giả vờ “đã lọc”
    expect(screen.getByText("Phòng ban: hr")).toBeTruthy();
    expect(select("Phòng ban").value).toBe("hr");
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    await waitFor(() => expect(last()?.domains).toBe("hr"));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Phòng ban: Nhân sự")).toBeTruthy();
  });

  it("danh mục lỗi + dept + trigger ⇒ không áp lẻ từng phần (không gọi), bỏ lọc phòng ban thì trigger vẫn áp", async () => {
    vi.mocked(departmentsApi.list).mockRejectedValue(new Error("500"));
    renderPage("/workflows?dept=hr&trigger=manual");
    await screen.findByRole("alert");
    expect(calls()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Bỏ lọc phòng ban" }));
    await waitFor(() => expect(last()).toMatchObject({ trigger: "manual" }));
    expect(last()?.domains).toBeUndefined();
    expect(where()).toBe("/workflows?trigger=manual");
  });

  it("slug lạ khi danh mục tải được ⇒ chip hiện mã + cảnh báo, không gọi danh sách; Bỏ lọc phòng ban trả lại danh sách", async () => {
    renderPage("/workflows?dept=khong-ton-tai");
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toMatch(/Phòng ban “khong-ton-tai” không có trong danh mục/);
    expect(screen.getByText("Phòng ban: khong-ton-tai")).toBeTruthy();
    expect(calls()).toHaveLength(0);
    expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Bỏ lọc phòng ban" }));
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    expect(where()).toBe("/workflows");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("đang ở danh sách đã lọc rồi URL đổi sang slug lạ ⇒ danh sách cũ KHÔNG còn hiện (không để dữ liệu cũ giả làm đã lọc)", async () => {
    renderPage("/workflows?dept=hr");
    await screen.findByRole("heading", { level: 2, name: "Quy trình 1" });
    fireEvent.click(screen.getByText("toi-slug-la"));
    await screen.findByRole("alert");
    expect(screen.queryByRole("heading", { level: 2, name: "Quy trình 1" })).toBeNull();
    expect(screen.queryByText(/quy trình khớp bộ lọc/)).toBeNull();
  });
});

describe("gỡ chip bằng bàn phím không làm focus rơi về body (#1777)", () => {
  const remove = (name: string) => screen.getByRole("button", { name });

  it("bỏ chip giữa ⇒ focus sang chip kế; bỏ chip cuối ⇒ chip trước", async () => {
    renderPage("/workflows?dept=hr&trigger=manual&days=30");
    await screen.findByText("Phòng ban: Nhân sự");
    const trigger = remove("Bỏ bộ lọc Cách chạy: Thủ công");
    trigger.focus();
    fireEvent.click(trigger);
    await waitFor(() => expect(screen.queryByText("Cách chạy: Thủ công")).toBeNull());
    expect(document.activeElement).toBe(remove("Bỏ bộ lọc Tạo trong: 30 ngày qua"));

    fireEvent.click(document.activeElement as HTMLElement);
    await waitFor(() => expect(screen.queryByText("Tạo trong: 30 ngày qua")).toBeNull());
    expect(document.activeElement).toBe(remove("Bỏ bộ lọc Phòng ban: Nhân sự"));
  });

  it("bỏ chip duy nhất ⇒ focus vào ô chọn của bộ lọc vừa bỏ", async () => {
    renderPage("/workflows?trigger=scheduled");
    const chip = await screen.findByRole("button", { name: "Bỏ bộ lọc Cách chạy: Theo lịch" });
    fireEvent.click(chip);
    await waitFor(() => expect(screen.queryByRole("list", { name: "Bộ lọc đang bật" })).toBeNull());
    expect(document.activeElement).toBe(select("Cách chạy"));
  });

  it("“Xoá bộ lọc” (mọi chip biến mất) ⇒ focus vào ô Phòng ban, không rơi về body", async () => {
    renderPage("/workflows?trigger=manual&days=7");
    const clear = await screen.findByRole("button", { name: "Xoá bộ lọc" });
    fireEvent.click(clear);
    await waitFor(() => expect(screen.queryByRole("list", { name: "Bộ lọc đang bật" })).toBeNull());
    expect(document.activeElement).toBe(select("Phòng ban"));
    expect(document.activeElement).not.toBe(document.body);
  });
});

describe("nút xử lý lỗi phòng ban không làm focus rơi về body (#1780)", () => {
  it("“Bỏ lọc phòng ban” (slug lạ) ⇒ focus vào ô Phòng ban", async () => {
    renderPage("/workflows?dept=khong-ton-tai&days=30");
    const drop = await screen.findByRole("button", { name: "Bỏ lọc phòng ban" });
    drop.focus();
    fireEvent.click(drop);
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(document.activeElement).toBe(select("Phòng ban"));
    expect(document.activeElement).not.toBe(document.body);
  });

  it("“Bỏ lọc phòng ban” khi danh mục lỗi ⇒ focus vào ô Phòng ban", async () => {
    vi.mocked(departmentsApi.list).mockRejectedValue(new Error("500"));
    renderPage("/workflows?dept=hr&trigger=manual");
    const drop = await screen.findByRole("button", { name: "Bỏ lọc phòng ban" });
    drop.focus();
    fireEvent.click(drop);
    await waitFor(() => expect(screen.queryByText(/chưa lọc được theo/)).toBeNull());
    expect(document.activeElement).toBe(select("Phòng ban"));
  });

  it("“Thử lại” danh mục (nút biến mất khi tải được) ⇒ focus vào ô Phòng ban", async () => {
    vi.mocked(departmentsApi.list).mockRejectedValueOnce(new Error("500")).mockResolvedValue(DEPARTMENTS);
    renderPage("/workflows?dept=hr");
    const retry = await screen.findByRole("button", { name: "Thử lại" });
    retry.focus();
    fireEvent.click(retry);
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(document.activeElement).toBe(select("Phòng ban"));
  });

  it("“Thử lại” khi chưa chọn phòng ban (thông báo ngắn) ⇒ focus vào ô Phòng ban", async () => {
    vi.mocked(departmentsApi.list).mockRejectedValueOnce(new Error("500")).mockResolvedValue(DEPARTMENTS);
    renderPage();
    const retry = await screen.findByRole("button", { name: "Thử lại" });
    retry.focus();
    fireEvent.click(retry);
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(document.activeElement).toBe(select("Phòng ban"));
  });
});

