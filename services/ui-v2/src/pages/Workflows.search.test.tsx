/** #1678 giai đoạn 1 — ô tìm `q` cho /workflows: gửi lên máy chủ, giữ trên URL, rỗng/lỗi/đếm đúng. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Link, MemoryRouter, useLocation } from "react-router-dom";
import { WorkflowsPage } from "@/pages/Workflows";
import { api } from "@/lib/api";
import type { WorkflowListItem } from "@/lib/types";

vi.mock("@/lib/api", () => ({ api: { listWorkflows: vi.fn() } }));
vi.mock("@/lib/departmentsApi", () => ({ departmentsApi: { list: vi.fn().mockResolvedValue([]) } }));

function Where() {
  const loc = useLocation();
  return <output data-testid="where">{loc.pathname + loc.search}</output>;
}

function renderPage(initial = "/workflows") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}><WorkflowsPage /><Where /><Link to="/workflows">sidebar-tat-ca</Link><Link to="/workflows?q=bar">link-bar</Link></MemoryRouter>
    </QueryClientProvider>,
  );
}

function wf(names: string[]): WorkflowListItem[] {
  return names.map((name, i) => ({ id: `wf-${i}`, name, status: "active" })) as unknown as WorkflowListItem[];
}

const calls = () => vi.mocked(api.listWorkflows).mock.calls.map((c) => c[0]);

describe("trang Chạy quy trình — tìm kiếm (#1678 giai đoạn 1)", () => {
  beforeEach(() => vi.mocked(api.listWorkflows).mockReset());

  it("gõ từ khoá ⇒ (sau debounce) gọi API với q, ghi ?q= lên URL, đếm theo total đã lọc", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (p) =>
      p?.q === "thuế"
        ? { items: wf(["Quyết toán thuế"]), page: 1, page_size: 100, total: 1 }
        : { items: wf(["A", "B", "C"]), page: 1, page_size: 100, total: 150 });
    renderPage();
    expect(await screen.findByText("150 quy trình")).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox", { name: "Tìm quy trình" }), { target: { value: "thuế" } });
    expect(await screen.findByText("1 quy trình khớp “thuế”")).toBeTruthy();
    expect(calls().at(-1)).toMatchObject({ page: 1, q: "thuế" });
    expect(screen.getByTestId("where").textContent).toBe("/workflows?q=thu%E1%BA%BF");
    // gõ nhanh nhiều phím chỉ tốn một request cho từ khoá cuối (debounce)
    expect(calls().filter((c) => c?.q === "thuế")).toHaveLength(1);
  });

  it("mở thẳng /workflows?q=… ⇒ ô tìm điền sẵn và request đầu đã có q (chia sẻ link được)", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(["Hợp đồng"]), page: 1, page_size: 100, total: 1 });
    renderPage("/workflows?q=h%E1%BB%A3p");
    expect((screen.getByRole("searchbox", { name: "Tìm quy trình" }) as HTMLInputElement).value).toBe("hợp");
    await screen.findByText("Hợp đồng");
    expect(calls()[0]).toMatchObject({ page: 1, q: "hợp" });
  });

  it("không khớp ⇒ empty-state nêu từ khoá + nút Xoá tìm kiếm (xoá được q khỏi URL, về danh sách đầy đủ)", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (p) =>
      p?.q ? { items: [], page: 1, page_size: 100, total: 0 }
        : { items: wf(["A"]), page: 1, page_size: 100, total: 1 });
    renderPage("/workflows?q=zzz");
    expect(await screen.findByText("Không có quy trình nào khớp “zzz”")).toBeTruthy();
    expect(screen.queryByText(/Sang tab/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Xoá tìm kiếm" }));
    await screen.findByRole("heading", { level: 2, name: "A" });
    expect(screen.getByTestId("where").textContent).toBe("/workflows");
  });

  it("nút ✕ trong ô tìm xoá từ khoá", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(["A"]), page: 1, page_size: 100, total: 1 });
    renderPage("/workflows?q=a");
    await screen.findByRole("heading", { level: 2, name: "A" });
    fireEvent.click(screen.getByRole("button", { name: "Xoá nội dung tìm kiếm" }));
    expect((screen.getByRole("searchbox", { name: "Tìm quy trình" }) as HTMLInputElement).value).toBe("");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/workflows"));
  });

  it("lỗi tải ⇒ báo lỗi + nút Thử lại gọi lại API", async () => {
    vi.mocked(api.listWorkflows).mockRejectedValueOnce(new Error("boom"));
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(["A"]), page: 1, page_size: 100, total: 1 });
    renderPage();
    expect(await screen.findByText("Không tải được danh sách quy trình.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    await screen.findByRole("heading", { level: 2, name: "A" });
    expect(calls()).toHaveLength(2);
  });

  it("đổi từ khoá giữ danh sách cũ trên màn tới khi kết quả mới về (không nhấp nháy spinner)", async () => {
    let release: (v: unknown) => void = () => {};
    vi.mocked(api.listWorkflows).mockImplementation((p) =>
      p?.q === "x"
        ? new Promise((resolve) => { release = resolve as (v: unknown) => void; }) as never
        : Promise.resolve({ items: wf(["Cũ"]), page: 1, page_size: 100, total: 1 }));
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "Cũ" });
    fireEvent.change(screen.getByRole("searchbox", { name: "Tìm quy trình" }), { target: { value: "x" } });
    await waitFor(() => expect(calls().some((c) => c?.q === "x")).toBe(true));
    expect(screen.getByRole("heading", { level: 2, name: "Cũ" })).toBeTruthy();
    expect(screen.queryByText("Đang tải…")).toBeNull(); // không quay về spinner trong lúc chờ
    release({ items: wf(["Mới"]), page: 1, page_size: 100, total: 1 });
    await screen.findByRole("heading", { level: 2, name: "Mới" });
  });

  it("#1678 P2: URL đổi từ ngoài khi trang không remount ⇒ ô tìm đồng bộ theo (không ghi từ khoá cũ)", async () => {
    vi.mocked(api.listWorkflows).mockImplementation(async (p) => ({
      items: wf([p?.q ? `Khớp ${p.q}` : "Tất cả"]), page: 1, page_size: 100, total: 1,
    }));
    renderPage("/workflows?q=foo");
    const box = () => screen.getByRole("searchbox", { name: "Tìm quy trình" }) as HTMLInputElement;
    await screen.findByRole("heading", { level: 2, name: "Khớp foo" });
    expect(box().value).toBe("foo");

    fireEvent.click(screen.getByText("sidebar-tat-ca")); // như bấm mục “Chạy quy trình” ở sidebar
    await screen.findByRole("heading", { level: 2, name: "Tất cả" });
    expect(box().value).toBe("");

    fireEvent.click(screen.getByText("link-bar"));
    await screen.findByRole("heading", { level: 2, name: "Khớp bar" });
    expect(box().value).toBe("bar");
    // đồng bộ ngược không tạo vòng lặp với debounce: không có request thừa cho q đã đồng bộ
    await new Promise((r) => setTimeout(r, 450));
    expect(calls().filter((c) => c?.q === "bar")).toHaveLength(1);
    expect(screen.getByTestId("where").textContent).toBe("/workflows?q=bar");
  });

  it("gõ dở khi URL chưa kịp cập nhật không bị đồng bộ ngược ghi đè", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(["A"]), page: 1, page_size: 100, total: 1 });
    renderPage("/workflows?q=a");
    await screen.findByRole("heading", { level: 2, name: "A" });
    const input = screen.getByRole("searchbox", { name: "Tìm quy trình" }) as HTMLInputElement;
    fireEvent.change(input, { target: { value: "ab" } });
    fireEvent.change(input, { target: { value: "abc" } });
    expect(input.value).toBe("abc");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/workflows?q=abc"));
    expect(input.value).toBe("abc");
  });

  it("#1678 P2: bấm ✕ trả focus về ô nhập (nút ✕ unmount khi rỗng)", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(["A"]), page: 1, page_size: 100, total: 1 });
    renderPage("/workflows?q=a");
    await screen.findByRole("heading", { level: 2, name: "A" });
    const input = screen.getByRole("searchbox", { name: "Tìm quy trình" });
    const clear = screen.getByRole("button", { name: "Xoá nội dung tìm kiếm" });
    clear.focus();
    fireEvent.click(clear);
    expect(screen.queryByRole("button", { name: "Xoá nội dung tìm kiếm" })).toBeNull();
    expect(document.activeElement).toBe(input);
  });

  it("ô tìm nằm trong landmark role=search", async () => {
    vi.mocked(api.listWorkflows).mockResolvedValue({ items: wf(["A"]), page: 1, page_size: 100, total: 1 });
    renderPage();
    await screen.findByRole("heading", { level: 2, name: "A" });
    const landmark = screen.getByRole("search");
    expect(landmark.contains(screen.getByRole("searchbox", { name: "Tìm quy trình" }))).toBe(true);
  });
});
