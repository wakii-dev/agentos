/**
 * Điều hướng chính — **đúng MỘT mục đang mở** (rules §3.7 a11y).
 *
 * Vì sao có file này: từ v3-teach-byot O-7, "Dạy việc" nằm ở `/workflows/new`,
 * tức là **nằm trong** đường của "Chạy quy trình" (`/workflows`). `NavLink` của
 * react-router khớp theo TIỀN TỐ theo mặc định và tự gắn `aria-current="page"`
 * (đã verify Context7 — `/websites/reactrouter_6_30_3` §NavLink end / aria-current),
 * nên ở `/workflows/new` cả hai mục cùng sáng và cùng mang `aria-current="page"`:
 * trình đọc màn hình đọc ra HAI trang hiện tại, người dùng thấy hai tab bật.
 *
 * Luật chốt ở đây (đỏ khi gỡ bản sửa):
 *   • `/workflows/new` ⇒ chỉ "Dạy việc";
 *   • `/workflows/wf-42` ⇒ vẫn là "Chạy quy trình" (trang con của danh sách —
 *     KHÔNG được mất highlight khi sửa luật trên);
 *   • luôn có **nhiều nhất một** `aria-current="page"`.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AppShell } from "@/components/AppShell";

vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: () => true, loading: false }),
}));

vi.mock("@/lib/api", () => ({
  api: { currentUser: () => ({ username: "finance.lead", name: "Lead" }), logout: vi.fn() },
}));

function renderAt(pathname: string) {
  render(
    <MemoryRouter initialEntries={[pathname]}>
      <AppShell><div>noi-dung</div></AppShell>
    </MemoryRouter>,
  );
}

/** Nhãn của các mục nav đang mang `aria-current="page"`. */
function currentLabels(): string[] {
  return screen
    .getAllByRole("link")
    .filter((el) => el.getAttribute("aria-current") === "page")
    .map((el) => (el.textContent ?? "").trim());
}

describe("AppShell — mục điều hướng đang mở", () => {
  beforeEach(() => vi.clearAllMocks());

  it("ở /workflows/new chỉ 'Dạy việc' là mục đang mở (không sáng kèm 'Chạy quy trình')", () => {
    renderAt("/workflows/new");
    expect(currentLabels()).toEqual(["Dạy việc"]);
  });

  it("ở /workflows/new/:sessionId vẫn chỉ 'Dạy việc'", () => {
    renderAt("/workflows/new/draft-1");
    expect(currentLabels()).toEqual(["Dạy việc"]);
  });

  it("ở trang con của danh sách quy trình, 'Chạy quy trình' vẫn là mục đang mở", () => {
    renderAt("/workflows/wf-42");
    expect(currentLabels()).toEqual(["Chạy quy trình"]);
  });

  it("ở /workflows chính nó, 'Chạy quy trình' là mục đang mở", () => {
    renderAt("/workflows");
    expect(currentLabels()).toEqual(["Chạy quy trình"]);
  });

  it("'Văn phòng số' là thẻ <a href> mở cả trang /living-enterprise/ (app riêng, không phải route router)", () => {
    renderAt("/workflows");
    const link = screen.getByRole("link", { name: "Văn phòng số" });
    expect(link.getAttribute("href")).toBe("/living-enterprise/");
    expect(link.getAttribute("aria-current")).toBeNull();
    // `<Link>` sẽ đổi route trong router (mục này sáng lên); thẻ <a> thường thì router đứng yên.
    // Chặn điều hướng cả trang của jsdom ở `document` (chạy SAU handler của React ở root container).
    const stop = (e: Event) => e.preventDefault();
    document.addEventListener("click", stop);
    fireEvent.click(link);
    document.removeEventListener("click", stop);
    expect(currentLabels()).toEqual(["Chạy quy trình"]);
  });
});

describe("AppShell — nút nổi «Báo lỗi» không đè nội dung cuối trang", () => {
  it("vùng cuộn <main> chừa khoảng trống đáy bằng FAB_CLEARANCE_CLASS (đỏ khi gỡ)", async () => {
    const { FAB_CLEARANCE_CLASS } = await import("@/components/feedback/FeedbackButton");
    renderAt("/workflows/wf-42");
    const main = screen.getByRole("main");
    expect(main.className.split(/\s+/)).toContain(FAB_CLEARANCE_CLASS);
    // không còn py-* ghi đè padding đáy
    expect(main.className).not.toMatch(/(^|\s)(lg:)?py-/);
  });
});
