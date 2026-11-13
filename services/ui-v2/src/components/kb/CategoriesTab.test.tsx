import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CategoriesTab } from "@/components/kb/CategoriesTab";
import { kbApi, type KbCategoryWithOwner } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/kbApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbApi")>();
  return {
    ...actual,
    kbApi: { ...actual.kbApi, listCategories: vi.fn(), createCategory: vi.fn(), patchCategory: vi.fn() },
  };
});

const caps = vi.hoisted(() => ({ granted: new Set<string>(["kb.admin", "kb.config"]) }));
vi.mock("@/lib/useCapability", () => ({
  useCapabilitySet: () => ({ can: (k: string) => caps.granted.has(k), resolved: true, loading: false }),
  useCapability: (k: string) => ({ allowed: caps.granted.has(k), resolved: true, loading: false }),
}));

const SHARED: KbCategoryWithOwner = {
  id: 1, shared: true, slug: "human-resources", label: "Nhân sự", ord: 10, status: "active",
  owner_contact: null, owner_department_slug: null,
};
const OWN: KbCategoryWithOwner = {
  id: 11, shared: false, slug: "payroll-ops", label: "Vận hành lương", ord: 20, status: "active",
  owner_contact: null, owner_department_slug: null,
};

function renderTab(rows: KbCategoryWithOwner[] = [SHARED, OWN]) {
  vi.mocked(kbApi.listCategories).mockResolvedValue({
    categories: rows, count: rows.length, statuses: ["active", "archived"],
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <CategoriesTab />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  caps.granted = new Set(["kb.admin", "kb.config"]);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("R-12 (#12) — danh mục nghiệp vụ là dữ liệu", () => {
  it("hiện cả hàng dùng chung và hàng riêng, kèm mã (slug)", async () => {
    renderTab();
    const table = await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    expect(within(table).getByText("Nhân sự")).toBeTruthy();
    expect(within(table).getByText("human-resources")).toBeTruthy();
    expect(within(table).getByText(/dùng chung toàn FRT/)).toBeTruthy();
    expect(within(table).getByText("Vận hành lương")).toBeTruthy();
  });

  it("hàng DÙNG CHUNG chỉ đọc + chỉ đúng cách tạo bản riêng (409 CATEGORY_IS_SHARED)", async () => {
    renderTab([SHARED]);
    const table = await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    expect(within(table).getByText("Dùng chung — chỉ đọc.")).toBeTruthy();
    expect(within(table).getByText(/cùng mã “human-resources”/)).toBeTruthy();
    expect(within(table).queryByRole("button", { name: /^Lưu trữ danh mục/ })).toBeNull();
  });

  it("xoá = LƯU TRỮ (soft-delete), không có DELETE", async () => {
    vi.mocked(kbApi.patchCategory).mockResolvedValue({ ...OWN, status: "archived" });
    renderTab([OWN]);

    fireEvent.click(await screen.findByRole("button", { name: "Lưu trữ danh mục Vận hành lương" }));

    await waitFor(() => expect(kbApi.patchCategory).toHaveBeenCalledWith(11, { status: "archived" }));
  });

  it("hàng đã lưu trữ dùng lại được", async () => {
    vi.mocked(kbApi.patchCategory).mockResolvedValue({ ...OWN, status: "active" });
    renderTab([{ ...OWN, status: "archived" }]);

    fireEvent.click(await screen.findByRole("button", { name: "Dùng lại danh mục Vận hành lương" }));

    await waitFor(() => expect(kbApi.patchCategory).toHaveBeenCalledWith(11, { status: "active" }));
  });

  it("mã danh mục phải là tiếng Anh kebab-case (chặn trước khi gọi API)", async () => {
    renderTab();

    fireEvent.change(await screen.findByLabelText("Mã danh mục"), { target: { value: "Nhân sự" } });
    fireEvent.change(screen.getByLabelText("Nhãn tiếng Việt"), { target: { value: "Nhân sự" } });
    fireEvent.click(screen.getByRole("button", { name: /Lưu danh mục/ }));

    expect(await screen.findByText(/phải là tiếng Anh, chữ thường, nối bằng dấu/)).toBeTruthy();
    expect(kbApi.createCategory).not.toHaveBeenCalled();
  });

  it("tạo danh mục gửi slug đã chuẩn hoá + nhãn + thứ tự", async () => {
    vi.mocked(kbApi.createCategory).mockResolvedValue(OWN);
    renderTab();

    fireEvent.change(await screen.findByLabelText("Mã danh mục"), { target: { value: " Payroll-Ops " } });
    fireEvent.change(screen.getByLabelText("Nhãn tiếng Việt"), { target: { value: "Vận hành lương" } });
    fireEvent.change(screen.getByLabelText("Thứ tự"), { target: { value: "20" } });
    fireEvent.change(screen.getByLabelText("Mã phòng ban"), { target: { value: "human-resources" } });
    fireEvent.click(screen.getByRole("button", { name: /Lưu danh mục/ }));

    await waitFor(() => expect(kbApi.createCategory).toHaveBeenCalledWith({
      slug: "payroll-ops", label: "Vận hành lương", ord: 20, owner_department_slug: "human-resources",
    }));
  });
});

describe("R-30 (TD-0560) — bề mặt nhập đầu mối của danh mục", () => {
  it("kèm đầu mối khi tạo danh mục (chỉ gửi trường đã nhập)", async () => {
    vi.mocked(kbApi.createCategory).mockResolvedValue(OWN);
    renderTab([SHARED]); // không có hàng riêng ⇒ chỉ có form tạo, nhãn không trùng

    fireEvent.change(await screen.findByLabelText("Mã danh mục"), { target: { value: "tax-ops" } });
    fireEvent.change(screen.getByLabelText("Nhãn tiếng Việt"), { target: { value: "Thuế" } });
    fireEvent.change(screen.getByLabelText("Đầu mối liên hệ"), { target: { value: "Phòng Thuế · tax@fpt.com" } });
    fireEvent.change(screen.getByLabelText("Mã phòng ban"), { target: { value: "Tax-Ops" } });
    fireEvent.click(screen.getByRole("button", { name: /Lưu danh mục/ }));

    await waitFor(() => expect(kbApi.createCategory).toHaveBeenCalledWith({
      slug: "tax-ops", label: "Thuế", ord: 0,
      owner_contact: "Phòng Thuế · tax@fpt.com", owner_department_slug: "tax-ops",
    }));
  });

  it("mã phòng ban sai kebab-case bị chặn trước khi gọi API", async () => {
    renderTab([SHARED]);

    fireEvent.change(await screen.findByLabelText("Mã danh mục"), { target: { value: "tax-ops" } });
    fireEvent.change(screen.getByLabelText("Nhãn tiếng Việt"), { target: { value: "Thuế" } });
    fireEvent.change(screen.getByLabelText("Mã phòng ban"), { target: { value: "Phòng Thuế" } });
    fireEvent.click(screen.getByRole("button", { name: /Lưu danh mục/ }));

    expect(await screen.findByText(/Mã phòng ban phải là tiếng Anh/)).toBeTruthy();
    expect(kbApi.createCategory).not.toHaveBeenCalled();
  });

  it("sửa đầu mối trên hàng riêng ⇒ PATCH chỉ trường đã đổi", async () => {
    vi.mocked(kbApi.patchCategory).mockResolvedValue({
      ...OWN, owner_contact: "hr@fpt.com", owner_department_slug: "human-resources",
    });
    renderTab([OWN]);
    const table = await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    // Nhãn "Đầu mối liên hệ" cũng có ở form TẠO ⇒ scope vào bảng để lấy ô của hàng.
    fireEvent.change(within(table).getByLabelText("Đầu mối liên hệ"), { target: { value: "hr@fpt.com" } });
    fireEvent.change(within(table).getByLabelText("Mã phòng ban"), { target: { value: "human-resources" } });
    fireEvent.click(within(table).getByRole("button", { name: "Lưu đầu mối danh mục Vận hành lương" }));

    await waitFor(() => expect(kbApi.patchCategory).toHaveBeenCalledWith(11, {
      owner_contact: "hr@fpt.com", owner_department_slug: "human-resources",
    }));
  });

  it("xoá đầu mối = gửi chuỗi rỗng (không bỏ qua trường)", async () => {
    vi.mocked(kbApi.patchCategory).mockResolvedValue({ ...OWN, owner_contact: null });
    renderTab([{ ...OWN, owner_contact: "cu@fpt.com", owner_department_slug: "human-resources" }]);
    const table = await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    fireEvent.change(within(table).getByLabelText("Đầu mối liên hệ"), { target: { value: "" } });
    fireEvent.click(within(table).getByRole("button", { name: "Lưu đầu mối danh mục Vận hành lương" }));

    await waitFor(() => expect(kbApi.patchCategory).toHaveBeenCalledWith(11, { owner_contact: "" }));
  });

  it("hàng dùng chung KHÔNG có ô sửa đầu mối", async () => {
    renderTab([SHARED]);
    await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    // Chỉ còn form TẠO có nhãn này; không có ô sửa đầu mối trên hàng dùng chung.
    expect(screen.queryByRole("button", { name: /Lưu đầu mối danh mục/ })).toBeNull();
  });
});

describe("v2 R-25 — mã phòng ban bắt buộc", () => {
  it("bảng có cột Mã phòng ban; hàng thiếu mã được đánh dấu cần bổ sung", async () => {
    renderTab([{ ...OWN, owner_department_slug: "human-resources" }, { ...OWN, id: 12, slug: "old", owner_department_slug: null }]);
    const table = await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    expect(within(table).getByRole("columnheader", { name: "Mã phòng ban" })).toBeTruthy();
    expect(within(table).getAllByText("Chưa có — cần bổ sung")).toHaveLength(1);
  });

  it("tạo mới thiếu mã phòng ban ⇒ chặn trước khi gọi API", async () => {
    renderTab([SHARED]);

    fireEvent.change(await screen.findByLabelText("Mã danh mục"), { target: { value: "tax-ops" } });
    fireEvent.change(screen.getByLabelText("Nhãn tiếng Việt"), { target: { value: "Thuế" } });
    fireEvent.click(screen.getByRole("button", { name: /Lưu danh mục/ }));

    expect(await screen.findByText(/Nhập mã phòng ban sở hữu danh mục — bắt buộc/)).toBeTruthy();
    expect(kbApi.createCategory).not.toHaveBeenCalled();
  });

  it("server trả 422 DEPARTMENT_REQUIRED ⇒ hiện câu của server", async () => {
    vi.mocked(kbApi.createCategory).mockRejectedValue(new ApiError(422, "Unprocessable", JSON.stringify({
      detail: { error: "DEPARTMENT_REQUIRED", detail: "Danh mục phải có mã phòng ban sở hữu." },
    })));
    renderTab([SHARED]);

    fireEvent.change(await screen.findByLabelText("Mã danh mục"), { target: { value: "tax-ops" } });
    fireEvent.change(screen.getByLabelText("Nhãn tiếng Việt"), { target: { value: "Thuế" } });
    fireEvent.change(screen.getByLabelText("Mã phòng ban"), { target: { value: "unknown-dept" } });
    fireEvent.click(screen.getByRole("button", { name: /Lưu danh mục/ }));

    expect(await screen.findByText("Danh mục phải có mã phòng ban sở hữu.")).toBeTruthy();
  });

  it("xoá trống mã phòng ban của hàng ⇒ chặn, không PATCH", async () => {
    renderTab([{ ...OWN, owner_department_slug: "human-resources" }]);
    const table = await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    fireEvent.change(within(table).getByLabelText("Mã phòng ban"), { target: { value: "" } });
    fireEvent.click(within(table).getByRole("button", { name: "Lưu đầu mối danh mục Vận hành lương" }));

    expect(await within(table).findByText(/Mã phòng ban là bắt buộc/)).toBeTruthy();
    expect(kbApi.patchCategory).not.toHaveBeenCalled();
  });
});

describe("v2 R-26 — chỉ Quản trị (kb.config) ghi danh mục", () => {
  it("R-48: không có kb.config ⇒ ghi chú chỉ đọc; biểu mẫu, ô sửa, nút lưu trữ HIỆN nhưng KHOÁ, không gọi API", async () => {
    caps.granted = new Set(["kb.admin"]);
    renderTab([SHARED, { ...OWN, owner_contact: "hr@fpt.com", owner_department_slug: "human-resources" }]);
    const table = await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    expect(screen.getByRole("note").textContent).toMatch(/chế độ chỉ đọc/);
    const createInputs = ["Mã danh mục", "Nhãn tiếng Việt", "Thứ tự"].map((l) => screen.getByLabelText(l));
    createInputs.push(document.getElementById("kb-cat-new-dept") as HTMLElement);
    for (const el of createInputs) expect(el.matches(":disabled")).toBe(true);
    const saveNew = screen.getByRole("button", { name: /Lưu danh mục/ });
    expect(saveNew.matches(":disabled")).toBe(true);

    const ownerInput = document.getElementById(`kb-cat-owner-${OWN.id}`) as HTMLInputElement;
    expect(ownerInput.value).toBe("hr@fpt.com");
    expect(ownerInput.matches(":disabled")).toBe(true);
    expect((document.getElementById(`kb-cat-dept-${OWN.id}`) as HTMLElement).matches(":disabled")).toBe(true);
    const archive = within(table).getByRole("button", { name: "Lưu trữ danh mục Vận hành lương" });
    expect(archive.matches(":disabled")).toBe(true);
    expect(within(table).getByText("Dùng chung — chỉ đọc.")).toBeTruthy();

    // Không có đường gửi: kể cả khi dữ liệu hợp lệ và sự kiện vẫn được bắn (fireEvent bỏ qua `disabled`).
    fireEvent.change(screen.getByLabelText("Mã danh mục"), { target: { value: "tax-ops" } });
    fireEvent.change(screen.getByLabelText("Nhãn tiếng Việt"), { target: { value: "Thuế" } });
    fireEvent.change(document.getElementById("kb-cat-new-dept") as HTMLElement, { target: { value: "finance" } });
    fireEvent.change(ownerInput, { target: { value: "tax@fpt.com" } });
    fireEvent.submit(saveNew.closest("form") as HTMLFormElement);
    fireEvent.click(within(table).getByRole("button", { name: /Lưu đầu mối/ }));
    fireEvent.click(archive);
    await new Promise((r) => setTimeout(r, 0));
    expect(kbApi.createCategory).not.toHaveBeenCalled();
    expect(kbApi.patchCategory).not.toHaveBeenCalled();
  });

  it("có kb.config ⇒ biểu mẫu tạo + ô sửa trên hàng riêng", async () => {
    renderTab();
    await screen.findByRole("table", { name: /Danh mục nghiệp vụ/ });

    expect(document.getElementById("kb-cat-new-dept")).toBeTruthy();
    expect(document.getElementById(`kb-cat-dept-${OWN.id}`)).toBeTruthy();
  });
});
