import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { WorkforceOrgChartPage } from "@/pages/WorkforceOrgChart";
import { workforceApi, type OrgUnitNode, type SkillType } from "@/lib/workforceApi";
import { api } from "@/lib/api";
import { setLocale } from "@/lib/i18n";

vi.mock("@/lib/api", () => ({
  api: { me: vi.fn(), isAuthed: () => true, currentUser: () => ({ username: "finance.lead" }) },
}));

vi.mock("@/lib/workforceApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/workforceApi")>();
  return { ...actual, workforceApi: { getOrgChart: vi.fn(), listSkillTypes: vi.fn() } };
});

const ORG: OrgUnitNode[] = [{
  org_unit_id: "ou_fin", tenant_id: "ho", slug: "finance", name: "Khối Tài chính", kind: "division",
  head_sub: null, job_roles: [], workers: [], worker_count: 2,
  children: [{
    org_unit_id: "ou_acc", tenant_id: "ho", slug: "accounting", name: "Phòng Kế toán", kind: "department",
    head_sub: null, worker_count: 2, children: [],
    job_roles: [{
      job_role_id: "jr_led", name: "Kế toán tổng hợp", default_skill_types: ["reconcile"],
      delegation_level: 2,
      workers: [{ worker_id: "wk_01", display_name: "An Kế", visibility: "tenant", workplace: "cluster", delegation_level: 2, status: "active" }],
    }],
    workers: [
      { worker_id: "wk_01", display_name: "An Kế", visibility: "tenant", workplace: "cluster", delegation_level: 2, status: "active" },
      { worker_id: "wk_02", display_name: "An Kho", visibility: "tenant", workplace: "cluster", delegation_level: 1, status: "disabled" },
    ],
  }],
}];

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter><WorkforceOrgChartPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("sơ đồ tổ chức", () => {
  beforeEach(() => {
    vi.mocked(api.me).mockResolvedValue({ username: "finance.lead", capabilities: ["workers.read"] });
    vi.mocked(workforceApi.getOrgChart).mockReset().mockResolvedValue(ORG);
    vi.mocked(workforceApi.listSkillTypes).mockReset().mockResolvedValue(
      [{ type_id: "reconcile", display_name: "Đối soát số liệu" } as SkillType],
    );
  });

  it("chip kỹ năng của chức danh hiện tên loại kỹ năng, không hiện mã máy", async () => {
    renderPage();
    // loại dựng sẵn: tên theo type_id qua skillTypeName (VI "Đối soát"), không dùng tên thô máy chủ trả
    expect(await screen.findByText("Đối soát")).toBeTruthy();
    expect(screen.queryByText("reconcile")).toBeNull();
  });

  it("#1683: giao diện EN ⇒ chip loại kỹ năng dựng sẵn hiện tên EN dù /skill-types trả tên Việt", async () => {
    await setLocale("en");
    try {
      renderPage();
      expect(await screen.findByText("Reconcile")).toBeTruthy();
      expect(screen.queryByText("Đối soát số liệu")).toBeNull();
    } finally {
      await setLocale("vi");
    }
  });

  it("không tra được danh mục loại kỹ năng ⇒ chip vẫn hiện: loại dựng sẵn vẫn có tên theo type_id, không biến mất", async () => {
    vi.mocked(workforceApi.listSkillTypes).mockRejectedValue(new Error("down"));
    renderPage();
    expect(await screen.findByText("Đối soát")).toBeTruthy();
  });

  it("hiện cây tổ chức thật với nhãn cấp bằng tiếng Việt", async () => {
    renderPage();
    expect(await screen.findByRole("heading", { name: "Khối Tài chính" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Phòng Kế toán" })).toBeTruthy();
    expect(screen.getByText("Khối")).toBeTruthy();
    expect(screen.getByText("Phòng")).toBeTruthy();
    expect(screen.getByText("Kế toán tổng hợp")).toBeTruthy();
    // Không còn khái niệm "category / loại cũ" của v2 trong sơ đồ v3.
    expect(screen.queryByText(new RegExp(["arche", "type"].join(""), "i"))).toBeNull();
  });

  // jsdom không đo layout: khoá việc xuống dòng (không `truncate`) + tooltip tên đầy đủ cho bộ phận lồng nhau (#1666).
  it("tên bộ phận dài xuống dòng thay vì cắt '…', và có tooltip tên đầy đủ", async () => {
    const longName = "Bộ phận Đơn mua hàng và thanh toán nhà cung cấp trong nước";
    vi.mocked(workforceApi.getOrgChart).mockResolvedValue([{
      ...ORG[0]!,
      children: [{ ...ORG[0]!.children[0]!, name: longName }],
    }]);
    renderPage();
    const heading = await screen.findByRole("heading", { name: longName });
    expect(heading.className).toContain("break-words");
    expect(heading.className).not.toContain("truncate");
    expect(heading.getAttribute("title")).toBe(longName);
  });

  it("nhân viên số của một chức danh bị gập lại, bấm mới hiện", async () => {
    renderPage();
    const role = await screen.findByRole("button", { name: /Kế toán tổng hợp/ });
    expect(role.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("link", { name: /An Kế/ })).toBeNull();

    await userEvent.click(role);
    expect(role.getAttribute("aria-expanded")).toBe("true");
    const link = screen.getByRole("link", { name: /An Kế/ });
    expect(link.getAttribute("href")).toBe("/workforce/wk_01");
  });

  it("'Hiện nhân viên số' mở hết, bấm lại gập hết", async () => {
    renderPage();
    const toggle = await screen.findByRole("button", { name: "Hiện nhân viên số" });
    await userEvent.click(toggle);
    expect(screen.getByRole("link", { name: /An Kế/ })).toBeTruthy();
    await userEvent.click(screen.getByRole("button", { name: "Ẩn nhân viên số" }));
    expect(screen.queryByRole("link", { name: /An Kế/ })).toBeNull();
  });

  it("người chưa gán chức danh vẫn hiện riêng, không bị ẩn", async () => {
    renderPage();
    expect(await screen.findByText("Chưa gán chức danh")).toBeTruthy();
    expect(screen.getByRole("link", { name: /An Kho/ })).toBeTruthy();
    expect(screen.getByText("Tạm dừng")).toBeTruthy();
  });

  it("tìm lọc tại chỗ và đếm số khớp", async () => {
    renderPage();
    await screen.findByRole("heading", { name: "Phòng Kế toán" });

    await userEvent.type(screen.getByLabelText("Tìm trong sơ đồ"), "An Kho");
    expect(await screen.findByText("1 nhân viên số khớp")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Khối Tài chính" })).toBeTruthy();

    await userEvent.clear(screen.getByLabelText("Tìm trong sơ đồ"));
    await userEvent.type(screen.getByLabelText("Tìm trong sơ đồ"), "marketing");
    expect(await screen.findByText("Không có kết quả khớp")).toBeTruthy();
  });

  it("lỗi tải thì hiện thông điệp", async () => {
    vi.mocked(workforceApi.getOrgChart).mockRejectedValue(new Error("down"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent", "Không tải được sơ đồ tổ chức.",
    );
  });
});
