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
 *
 * spec work-intake T-22 (R-17, R-18, AD-28): cổng "một trong" chung cho mục nav và cổng route — mục
 * "Quản lý đăng ký Oshin số" hiện / vào được với `work_intake.manage` HOẶC `work_intake.view_all`; thiếu cả
 * hai ⇒ ẩn mục + NoPermission khi vào thẳng URL; cổng chuỗi cũ không đổi hành vi.
 */
import { describe, expect, it, vi, beforeEach } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AppShell } from "@/components/AppShell";
import { capabilityAllowed } from "@/lib/nav";

/** `null` = chưa biết quyền (fail-open như cũ); mảng = server đã trả `capabilities` chắc chắn. */
let caps: string[] | null = null;
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({
    can: (p: string) => (caps === null ? true : caps.includes(p)),
    resolved: caps !== null,
    loading: false,
  }),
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
  beforeEach(() => { vi.clearAllMocks(); caps = null; });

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

/** Nhãn các mục nav theo thứ tự hiển thị. */
function navLabels(): string[] {
  const nav = screen.getByRole("navigation", { name: "Điều hướng chính" });
  return Array.from(nav.querySelectorAll("a")).map((el) => (el.textContent ?? "").trim());
}

const REGISTER = "Đăng ký Oshin số";
const MINE = "Phiếu của tôi";
const MANAGE = "Quản lý đăng ký Oshin số";
const TEACH = "Dạy việc";
const BASE = ["work_intake.submit", "workers.read"];

describe("AppShell — Đăng ký Oshin số: nav + cổng \"một trong\" (spec work-intake R-17, R-18, AD-28)", () => {
  beforeEach(() => { caps = null; });

  it("capabilityAllowed: chuỗi = đúng quyền đó; mảng = một trong; không khai = qua", () => {
    const can = (p: string) => p === "b";
    expect(capabilityAllowed(undefined, can)).toBe(true);
    expect(capabilityAllowed("b", can)).toBe(true);
    expect(capabilityAllowed("a", can)).toBe(false);
    expect(capabilityAllowed(["a", "b"], can)).toBe(true);
    expect(capabilityAllowed(["a", "c"], can)).toBe(false);
  });

  it("ba mục đứng ngay trước 'Dạy việc': Đăng ký → Phiếu của tôi (D38) → Quản lý → Dạy việc", () => {
    caps = [...BASE, "work_intake.manage"];
    renderAt("/overview");
    const order = navLabels();
    expect(order.indexOf(MANAGE)).toBe(order.indexOf(TEACH) - 1);
    expect(order.indexOf(MINE)).toBe(order.indexOf(TEACH) - 2);
    expect(order.indexOf(REGISTER)).toBe(order.indexOf(TEACH) - 3);
  });

  it("người gửi (chỉ submit): thấy Đăng ký → Phiếu của tôi ngay trước Dạy việc, KHÔNG thấy Quản lý", () => {
    caps = [...BASE];
    renderAt("/work-intake");
    const order = navLabels();
    expect(order).toContain(REGISTER);
    expect(order).not.toContain(MANAGE);
    expect(order.indexOf(MINE)).toBe(order.indexOf(TEACH) - 1);
    expect(order.indexOf(REGISTER)).toBe(order.indexOf(TEACH) - 2);
    expect(currentLabels()).toEqual([REGISTER]);
  });

  it("D38: 'Phiếu của tôi' trỏ /work-intake/mine; ở đó CHỈ mục này sáng (tiền tố dài nhất)", () => {
    caps = [...BASE, "work_intake.manage"];
    renderAt("/work-intake/mine");
    const nav = screen.getByRole("navigation", { name: "Điều hướng chính" });
    const link = Array.from(nav.querySelectorAll("a")).find((a) => (a.textContent ?? "").trim() === MINE);
    expect(link?.getAttribute("href")).toBe("/work-intake/mine");
    expect(currentLabels()).toEqual([MINE]);
    expect(screen.getByText("noi-dung")).toBeTruthy();
  });

  it("thiếu submit ⇒ không thấy Đăng ký lẫn Phiếu của tôi; vào thẳng /work-intake hay /work-intake/mine ⇒ NoPermission work_intake.submit", () => {
    caps = ["workers.read"];
    renderAt("/work-intake");
    expect(navLabels()).not.toContain(REGISTER);
    expect(navLabels()).not.toContain(MINE);
    expect(screen.getByTestId("no-permission-capability").textContent).toContain("work_intake.submit");
    expect(screen.queryByText("noi-dung")).toBeNull();
    cleanup();
    renderAt("/work-intake/mine");
    expect(screen.getByTestId("no-permission-capability").querySelector("code")?.textContent).toBe("work_intake.submit");
    expect(screen.queryByText("noi-dung")).toBeNull();
  });

  it.each([["work_intake.manage"], ["work_intake.view_all"]])(
    "chỉ có %s ⇒ thấy Quản lý, vào được /work-intake/manage và /work-intake/manage/:id",
    (perm) => {
      caps = ["workers.read", perm];
      renderAt("/work-intake/manage");
      expect(navLabels()).toContain(MANAGE);
      expect(screen.queryByTestId("no-permission")).toBeNull();
      expect(screen.getByText("noi-dung")).toBeTruthy();
      expect(currentLabels()).toEqual([MANAGE]);
    },
  );

  it("chỉ view_all: chi tiết /work-intake/manage/:id kế thừa cổng một-trong (tiền tố dài nhất)", () => {
    caps = ["work_intake.view_all"];
    renderAt("/work-intake/manage/wi-1");
    expect(screen.queryByTestId("no-permission")).toBeNull();
    expect(screen.getByText("noi-dung")).toBeTruthy();
  });

  it("thiếu cả manage lẫn view_all ⇒ ẩn mục Quản lý; vào thẳng URL ⇒ NoPermission nêu cả hai quyền", () => {
    caps = [...BASE];
    renderAt("/work-intake/manage/wi-1");
    expect(navLabels()).not.toContain(MANAGE);
    const need = screen.getByTestId("no-permission-capability").textContent ?? "";
    expect(need).toContain("work_intake.manage");
    expect(need).toContain("work_intake.view_all");
    expect(screen.queryByText("noi-dung")).toBeNull();
  });

  it("ở /work-intake/manage/:id chỉ 'Quản lý…' sáng", () => {
    caps = [...BASE, "work_intake.manage"];
    renderAt("/work-intake/manage/wi-1");
    expect(currentLabels()).toEqual([MANAGE]);
  });

  it.each(["/work-intake/wi-1", "/work-intake/wi-1/story", "/work-intake/new"])(
    "%s ⇒ chỉ 'Đăng ký Oshin số' sáng",
    (path) => {
      caps = [...BASE, "work_intake.manage"];
      renderAt(path);
      expect(currentLabels()).toEqual([REGISTER]);
    },
  );

  it("cổng chuỗi cũ không đổi: thiếu workers.read ⇒ ẩn 'Nhân viên số' và /workforce/w-1 ⇒ NoPermission workers.read", () => {
    caps = ["work_intake.submit"];
    renderAt("/workforce/w-1");
    expect(navLabels()).not.toContain("Nhân viên số");
    expect(screen.getByTestId("no-permission-capability").textContent).toContain("workers.read");
  });
});

describe("AppShell — bậc bleed cho luồng kể việc (spec work-intake AD-13)", () => {
  beforeEach(() => { caps = null; });

  it.each(["/work-intake", "/work-intake/new", "/work-intake/wi-1/story", "/work-intake/wi-1/questions", "/work-intake/wi-1/six-clear"])(
    "%s ⇒ khung bleed: không max-width, <main> bỏ lề trong (nền trang chạm sát)",
    (path) => {
      renderAt(path);
      const frame = screen.getByText("noi-dung").parentElement as HTMLElement;
      expect(frame.dataset.widthTier).toBe("bleed");
      expect(frame.className).toContain("max-w-none");
      const main = screen.getByRole("main");
      expect(main.className).not.toMatch(/(^|\s)(sm:|lg:)?(px|pt)-/);
    },
  );

  it.each(["/work-intake/mine", "/work-intake/wi-1", "/work-intake/manage", "/work-intake/manage/wi-1", "/overview"])(
    "%s ⇒ màn Portal giữ khung standard và lề trong của <main>",
    (path) => {
      renderAt(path);
      const frame = screen.getByText("noi-dung").parentElement as HTMLElement;
      expect(frame.dataset.widthTier).toBe("standard");
      expect(screen.getByRole("main").className.split(/\s+/)).toEqual(expect.arrayContaining(["px-4", "pt-7", "lg:px-10", "lg:pt-9"]));
    },
  );
});
