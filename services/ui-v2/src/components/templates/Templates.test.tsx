import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { TemplatesPage } from "@/pages/Templates";
import { TemplatesRunPage } from "@/pages/TemplatesRun";
import { MARKETPLACE_BASE, templatesApi, type TemplateDetail, type TemplateListing } from "@/lib/templatesApi";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/templatesApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/templatesApi")>();
  return {
    ...actual,
    templatesApi: { list: vi.fn(), get: vi.fn(), discovery: vi.fn(), install: vi.fn(), review: vi.fn() },
  };
});

const LISTING: TemplateListing = {
  id: "lst-1", publisher_id: "aix", pack_id: "pack-doi-soat", version: "1.2.0",
  name: "Đối soát ví điện tử", description: "Ghép sao kê ví với doanh thu cửa hàng.",
  vertical: "finance", region_code: "vn", pricing_model: "free", price: 0,
  status: "published", ratings_avg: 4.6, ratings_count: 7, install_count: 12,
  fpt_verified: true, created_at: "2026-09-01T03:00:00Z", updated_at: "2026-10-01T03:00:00Z",
};

const DETAIL: TemplateDetail = {
  ...LISTING,
  reviews: [{ id: "rv-1", listing_id: "lst-1", tenant_id: "ho", rating: 5, comment: "Dùng được ngay", created_at: "2026-10-02T03:00:00Z" }],
};

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/templates" element={<TemplatesPage />} />
          <Route path="/templates/:id/run" element={<TemplatesRunPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(templatesApi.list).mockResolvedValue({ listings: [LISTING], count: 1 });
  vi.mocked(templatesApi.discovery).mockResolvedValue({ featured: [LISTING], top_rated: [], trending: [] });
  vi.mocked(templatesApi.get).mockResolvedValue(DETAIL);
});

describe("đường dẫn marketplace", () => {
  // TD-0561: core đăng ký trần `/marketplace` (ingress/BFF strip `/api` — rules §5.6),
  // nên path gửi vào `call()` KHÔNG được mang thêm `/api` (thành `/bff/api/api/...`).
  it("gọi router marketplace không kèm tiền tố /api thừa", () => {
    expect(MARKETPLACE_BASE).toBe("/marketplace");
  });
});

describe("TemplatesPage", () => {
  it("hiện thẻ mẫu kèm lĩnh vực, điểm đánh giá và số lần cài", async () => {
    renderAt("/templates");
    expect(await screen.findByRole("heading", { name: "Mẫu quy trình" })).toBeTruthy();
    expect((await screen.findAllByText("Đối soát ví điện tử")).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/4\.6 \/ 5 · 7 đánh giá/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/12 lần cài/).length).toBeGreaterThan(0);
  });

  it("nhập từ khóa thì gọi lại API với search và quay về trang đầu", async () => {
    renderAt("/templates");
    await screen.findByRole("heading", { name: "Mẫu quy trình" });
    fireEvent.change(screen.getByLabelText("Tìm theo tên"), { target: { value: "ví" } });
    await waitFor(() =>
      expect(templatesApi.list).toHaveBeenCalledWith(expect.objectContaining({ search: "ví", offset: 0 })));
  });

  it("lọc theo lĩnh vực gửi đúng tham số vertical", async () => {
    renderAt("/templates");
    await screen.findByRole("heading", { name: "Mẫu quy trình" });
    fireEvent.change(screen.getByLabelText("Lĩnh vực"), { target: { value: "tax" } });
    await waitFor(() =>
      expect(templatesApi.list).toHaveBeenCalledWith(expect.objectContaining({ vertical: "tax" })));
  });

  it("không có mẫu nào ⇒ nói rõ, không để màn trống", async () => {
    vi.mocked(templatesApi.list).mockResolvedValue({ listings: [], count: 0 });
    vi.mocked(templatesApi.discovery).mockResolvedValue({ featured: [], top_rated: [], trending: [] });
    renderAt("/templates");
    expect(await screen.findByText("Chưa có mẫu quy trình nào được phát hành")).toBeTruthy();
  });
});

describe("TemplatesRunPage", () => {
  it("mở chi tiết mẫu + đánh giá đã có", async () => {
    renderAt("/templates/lst-1/run");
    expect(await screen.findByRole("heading", { name: "Đối soát ví điện tử" })).toBeTruthy();
    expect(screen.getByText("pack-doi-soat")).toBeTruthy();
    expect(screen.getByText("Dùng được ngay")).toBeTruthy();
  });

  it("cài mẫu gọi install rồi báo đã cài", async () => {
    vi.mocked(templatesApi.install).mockResolvedValue({
      id: "ins-1", tenant_id: "ho", listing_id: "lst-1", version: "1.2.0",
      installed_at: "2026-10-17T03:00:00Z", config_overrides: {}, auto_update: true,
    });
    renderAt("/templates/lst-1/run");
    fireEvent.click(await screen.findByRole("button", { name: "Cài cho pháp nhân" }));
    await waitFor(() => expect(templatesApi.install).toHaveBeenCalledWith("lst-1"));
    expect(await screen.findByText(/Đã cài cho pháp nhân/)).toBeTruthy();
  });

  it("409 ⇒ nói 'đã có trong đơn vị', không hiện lỗi đỏ", async () => {
    vi.mocked(templatesApi.install).mockRejectedValue(new ApiError(409, "Conflict", "Already installed"));
    renderAt("/templates/lst-1/run");
    fireEvent.click(await screen.findByRole("button", { name: "Cài cho pháp nhân" }));
    expect(await screen.findByText("Mẫu này đã được cài cho pháp nhân của bạn.")).toBeTruthy();
  });

  it("mẫu chưa phát hành ⇒ chặn nút cài và nói lý do", async () => {
    vi.mocked(templatesApi.get).mockResolvedValue({ ...DETAIL, status: "pending_review" });
    renderAt("/templates/lst-1/run");
    expect(await screen.findByText("Mẫu này chưa được phát hành nên chưa cài được.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Cài cho pháp nhân" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("gửi đánh giá đúng số sao + nhận xét", async () => {
    vi.mocked(templatesApi.review).mockResolvedValue({
      id: "rv-2", listing_id: "lst-1", tenant_id: "ho", rating: 4, comment: "Ổn", created_at: "2026-10-17T03:00:00Z",
    });
    renderAt("/templates/lst-1/run");
    fireEvent.change(await screen.findByLabelText("Số sao"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Nhận xét"), { target: { value: "Ổn" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi đánh giá" }));
    await waitFor(() => expect(templatesApi.review).toHaveBeenCalledWith("lst-1", { rating: 4, comment: "Ổn" }));
  });

  it("403 khi chưa cài ⇒ nói phải cài trước", async () => {
    vi.mocked(templatesApi.review).mockRejectedValue(new ApiError(403, "Forbidden", "Must install before reviewing"));
    renderAt("/templates/lst-1/run");
    fireEvent.click(await screen.findByRole("button", { name: "Gửi đánh giá" }));
    expect(await screen.findByText("Phải cài mẫu cho pháp nhân trước khi đánh giá.")).toBeTruthy();
  });
});
