import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AudienceEditor } from "@/components/kb/AudienceEditor";
import { kbAudienceApi, type KbAudienceOptions } from "@/lib/kbAudienceApi";
import { ApiError } from "@/lib/http";
import type { KbAudienceEntry } from "@/lib/kbTypes";

vi.mock("@/lib/kbAudienceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbAudienceApi")>();
  return { ...actual, kbAudienceApi: { audienceOptions: vi.fn() } };
});

const OPTIONS: KbAudienceOptions = {
  groups: [
    { value: "/kb/hr/lead", label: "/kb/hr/lead" },
    { value: "/chains/lc/ecom", label: "/chains/lc/ecom" },
  ],
  roles: [{ value: "hr.lead", label: "hr.lead" }],
};

const EXPLAIN = /Quyền xem là ai được đọc văn bản này/;

function renderEditor(value: KbAudienceEntry[], onChange = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={client}>
      <AudienceEditor value={value} onChange={onChange} />
    </QueryClientProvider>,
  );
  return { onChange, unmount: view.unmount };
}

describe("AudienceEditor — chọn từ danh bạ (#2737)", () => {
  beforeEach(() => {
    vi.mocked(kbAudienceApi.audienceOptions).mockReset();
    vi.mocked(kbAudienceApi.audienceOptions).mockResolvedValue(OPTIONS);
  });

  it("câu giải thích Quyền xem khác Phạm vi áp dụng có ở cả hai chế độ", async () => {
    const { unmount } = renderEditor([{ kind: "all" }]);
    expect(screen.getByText(EXPLAIN)).toBeTruthy();
    expect(screen.getByText(/mọi nhân viên của công ty được đọc/)).toBeTruthy();
    unmount();
    renderEditor([{ kind: "group", value: "" }]);
    expect(screen.getByText(EXPLAIN)).toBeTruthy();
    await screen.findByRole("option", { name: "/kb/hr/lead" });
  });

  it("chế độ Tất cả trong tenant không tải danh bạ", () => {
    renderEditor([{ kind: "all" }]);
    expect(kbAudienceApi.audienceOptions).not.toHaveBeenCalled();
  });

  it("chọn một mục trong danh sách ⇒ onChange nhận đúng value", async () => {
    const { onChange } = renderEditor([{ kind: "group", value: "" }]);
    await screen.findByRole("option", { name: "/kb/hr/lead" });
    fireEvent.change(screen.getByLabelText("Tên nhóm / vai trò 1"), { target: { value: "/kb/hr/lead" } });
    expect(onChange).toHaveBeenCalledWith([{ kind: "group", value: "/kb/hr/lead" }]);
  });

  it("đổi loại sang Vai trò ⇒ danh sách là vai trò, value cũ bị xoá", async () => {
    const { onChange } = renderEditor([{ kind: "group", value: "/kb/hr/lead" }]);
    await screen.findByRole("option", { name: "/chains/lc/ecom" });
    fireEvent.change(screen.getByLabelText("Loại đối tượng 1"), { target: { value: "role" } });
    expect(onChange).toHaveBeenCalledWith([{ kind: "role", value: "" }]);
  });

  it("ô lọc thu hẹp danh sách chọn", async () => {
    renderEditor([{ kind: "group", value: "" }]);
    await screen.findByRole("option", { name: "/chains/lc/ecom" });
    fireEvent.change(screen.getByLabelText("Lọc danh bạ cho dòng 1"), { target: { value: "ecom" } });
    expect(screen.queryByRole("option", { name: "/kb/hr/lead" })).toBeNull();
    expect(screen.getByRole("option", { name: "/chains/lc/ecom" })).toBeTruthy();
  });

  it("giá trị cũ không còn trong danh bạ ⇒ hiện kèm dấu và xoá được", async () => {
    const { onChange } = renderEditor([{ kind: "group", value: "ECOM" }]);
    expect(await screen.findByText("không còn trong danh bạ")).toBeTruthy();
    expect(screen.getByText(/ECOM/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Xóa dòng quyền xem 1" }));
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("danh bạ lỗi 503 ⇒ báo lỗi, khóa lựa chọn giới hạn, dòng cũ vẫn xóa được", async () => {
    vi.mocked(kbAudienceApi.audienceOptions).mockRejectedValue(
      new ApiError(503, "Service Unavailable", JSON.stringify({ detail: { error: "KEYCLOAK_UNAVAILABLE" } })),
    );
    const { onChange } = renderEditor([{ kind: "group", value: "ECOM" }]);
    expect(await screen.findByText(/Không tải được danh bạ nhóm \/ vai trò/)).toBeTruthy();
    await waitFor(() => expect(screen.getByLabelText("Giới hạn theo nhóm / vai trò")).toHaveProperty("disabled", true));
    expect(screen.getByLabelText(/^Tất cả trong tenant/)).toHaveProperty("disabled", false);
    expect(screen.queryByText("không còn trong danh bạ")).toBeNull();
    expect(screen.getByText(/ECOM/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Xóa dòng quyền xem 1" }));
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("chọn Giới hạn ⇒ thêm một dòng nhóm rỗng; Tất cả ⇒ [{kind:all}]", () => {
    const { onChange } = renderEditor([{ kind: "all" }]);
    fireEvent.click(screen.getByLabelText("Giới hạn theo nhóm / vai trò"));
    expect(onChange).toHaveBeenCalledWith([{ kind: "group", value: "" }]);
  });

  it("điều khiển có tên truy cập được", async () => {
    renderEditor([{ kind: "role", value: "" }]);
    await screen.findByRole("option", { name: "hr.lead" });
    expect(screen.getByRole("group", { name: "Quyền xem" })).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "Loại đối tượng 1" })).toBeTruthy();
    expect(screen.getByRole("combobox", { name: "Tên nhóm / vai trò 1" })).toBeTruthy();
    expect(screen.getByRole("searchbox", { name: "Lọc danh bạ cho dòng 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Xóa dòng quyền xem 1" })).toBeTruthy();
  });
});

describe("AudienceEditor — quyền xem rỗng là \"Chưa ai được xem\" (#2751)", () => {
  beforeEach(() => {
    vi.mocked(kbAudienceApi.audienceOptions).mockReset();
    vi.mocked(kbAudienceApi.audienceOptions).mockResolvedValue(OPTIONS);
  });

  it("[] ⇒ cảnh báo không ai đọc được, không chọn sẵn Tất cả hay Giới hạn", () => {
    renderEditor([]);
    expect(screen.getByRole("alert").textContent).toMatch(/Chưa ai được xem/);
    expect(screen.getByLabelText(/^Tất cả trong tenant/)).toHaveProperty("checked", false);
    expect(screen.getByLabelText("Giới hạn theo nhóm / vai trò")).toHaveProperty("checked", false);
    expect(kbAudienceApi.audienceOptions).not.toHaveBeenCalled();
  });

  it("[] ⇒ người dùng chọn Tất cả thì onChange nhận [{kind:all}]", () => {
    const { onChange } = renderEditor([]);
    fireEvent.click(screen.getByLabelText(/^Tất cả trong tenant/));
    expect(onChange).toHaveBeenCalledWith([{ kind: "all" }]);
  });

  it("Tất cả trong tenant ⇒ không hiện cảnh báo rỗng", () => {
    renderEditor([{ kind: "all" }]);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByLabelText(/^Tất cả trong tenant/)).toHaveProperty("checked", true);
  });
});
