import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApprovalAmendFields } from "@/components/approvals/ApprovalAmendFields";
import { approvalAmendmentsApi, multiItems, type ApprovalAmendments, type ApprovalEditableField } from "@/lib/approvalAmendments";

vi.mock("@/lib/approvalAmendments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/approvalAmendments")>();
  return { ...actual, approvalAmendmentsApi: { options: vi.fn() } };
});

const PL: ApprovalEditableField = {
  name: "pl", type: "text", label: "PL", required: true, value: "PL8. Hệ thống khác", multiple: true,
};

describe("ams-w1 R-26: ô nhiều giá trị trên phiếu duyệt", () => {
  it("hiện mỗi giá trị một chip; × bỏ đúng giá trị đó", () => {
    const onChange = vi.fn();
    render(<ApprovalAmendFields approvalId="a1" fields={[PL]} edits={{ pl: "PL8. Hệ thống khác\nPL3. Bán hàng" }}
      onChange={onChange} />);
    expect(screen.getByText("PL3. Bán hàng")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Bỏ PL3. Bán hàng" }));
    expect(onChange).toHaveBeenCalledWith("pl", "PL8. Hệ thống khác");
  });

  it("ô không có danh sách: Enter thêm một giá trị (mỗi giá trị một dòng)", () => {
    const onChange = vi.fn();
    render(<ApprovalAmendFields approvalId="a1" fields={[PL]} edits={{}} onChange={onChange} />);
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "PL3. Bán hàng" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(onChange).toHaveBeenCalledWith("pl", "PL8. Hệ thống khác\nPL3. Bán hàng");
  });

  it("#2529: ô nhiều giá trị có danh sách cố định (values) ⇒ mỗi giá trị một ô tick, không có ô gõ", () => {
    // đúng hình dạng server dựng cho SR-10.1 s01_select_systems.requested_systems
    const systems: ApprovalEditableField = {
      name: "requested_systems", type: "text", label: "Hệ thống cần cấp", required: false, value: "",
      multiple: true, has_options: false, values: ["jira", "confluence", "tailieu"],
    };
    const onChange = vi.fn();
    const { rerender } = render(<ApprovalAmendFields approvalId="a1" fields={[systems]} edits={{}} onChange={onChange} />);
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.getByRole("group", { name: "Hệ thống cần cấp" })).toBeTruthy();
    const boxes = screen.getAllByRole("checkbox");
    expect(boxes.map((b) => b.getAttribute("value"))).toEqual(["jira", "confluence", "tailieu"]);
    fireEvent.click(screen.getByRole("checkbox", { name: "jira" }));
    expect(onChange).toHaveBeenLastCalledWith("requested_systems", "jira");
    rerender(<ApprovalAmendFields approvalId="a1" fields={[systems]} edits={{ requested_systems: "jira" }} onChange={onChange} />);
    expect((screen.getByRole("checkbox", { name: "jira" }) as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "confluence" }));
    expect(onChange).toHaveBeenLastCalledWith("requested_systems", "jira\nconfluence");
    rerender(<ApprovalAmendFields approvalId="a1" fields={[systems]} edits={{ requested_systems: "jira\nconfluence" }} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "jira" }));
    expect(onChange).toHaveBeenLastCalledWith("requested_systems", "confluence");
    // giá trị theo thứ tự danh sách, không theo thứ tự bấm; giá trị ngoài danh sách vẫn giữ (chip)
    rerender(<ApprovalAmendFields approvalId="a1" fields={[systems]} edits={{ requested_systems: "khac\ntailieu" }} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "jira" }));
    expect(onChange).toHaveBeenLastCalledWith("requested_systems", "khac\njira\ntailieu");
    expect(screen.getByRole("button", { name: "Bỏ khac" })).toBeTruthy();
  });

  it("multiItems bỏ rỗng + trùng, giữ thứ tự", () => {
    expect(multiItems(" a \n\nb\na ")).toEqual(["a", "b"]);
  });
});

/** Hộp có state thật — chọn xong ô đóng phải giữ TÊN của lựa chọn (R-4). */
function Harness({ fields }: { fields: ApprovalEditableField[] }) {
  const [edits, setEdits] = useState<ApprovalAmendments>({});
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ApprovalAmendFields approvalId="a1" fields={fields} edits={edits}
        onChange={(name, value) => setEdits((prev) => ({ ...prev, [name]: value }))} />
    </QueryClientProvider>
  );
}

const MON: ApprovalEditableField = {
  name: "monitor", type: "text", label: "Monitor", required: true, value: "a.nguyen", has_options: true,
  suggested: ["a.nguyen", "b.tran"], labels: { "a.nguyen": "Nguyễn Văn A", "b.tran": "Trần B" },
};

describe("approval-picker-dropdown: tên của mã trên ô sửa", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(approvalAmendmentsApi.options).mockResolvedValue({
      items: [
        { value: "a.nguyen", label: "Nguyễn Văn A", suggested: true },
        { value: "c.le", label: "Lê C", suggested: false },
      ],
      has_more: false, reason: null,
    });
  });

  it("R-1/R-2/R-5: ô đóng hiện tên + mã + nhãn 'Đề xuất'; dòng Giá trị và Đề xuất hiện «Tên (mã)»", () => {
    render(<Harness fields={[MON]} />);
    const box = screen.getByRole("combobox", { name: /Monitor/ });
    expect(box.textContent).toContain("Nguyễn Văn A");
    expect(box.textContent).toContain("a.nguyen");
    expect(box.textContent).toContain("Đề xuất");
    expect(screen.getByText("Nguyễn Văn A (a.nguyen)")).toBeTruthy();
    expect(screen.getByText("Đề xuất: Nguyễn Văn A (a.nguyen), Trần B (b.tran)")).toBeTruthy();
  });

  it("không có labels ⇒ chỉ hiện mã ở mọi chỗ (không đoán tên)", () => {
    render(<Harness fields={[{ ...MON, labels: undefined }]} />);
    expect(screen.getByRole("combobox").textContent).not.toContain("Nguyễn");
    expect(screen.getByText("Đề xuất: a.nguyen, b.tran")).toBeTruthy();
  });

  it("R-4: chọn người khác ⇒ ô đóng giữ tên; ngoài đề xuất ⇒ nhãn cảnh báo; dòng 'trước' lấy tên từ labels của phiếu", async () => {
    render(<Harness fields={[MON]} />);
    fireEvent.click(screen.getByRole("combobox"));
    fireEvent.click(await screen.findByRole("button", { name: /Lê C/ }));
    const box = screen.getByRole("combobox");
    expect(box.textContent).toContain("Lê C");
    expect(box.textContent).toContain("c.le");
    expect(box.textContent).toContain("Ngoài danh sách đề xuất");
    expect(screen.getByText(/Đã sửa \(trước: Nguyễn Văn A \(a\.nguyen\)\)/)).toBeTruthy();
  });

  it("R-4: 'Dùng giá trị đã gõ' ⇒ chỉ hiện đúng chữ đã gõ, không có tên", async () => {
    render(<Harness fields={[{ ...MON, suggested: undefined, labels: undefined, value: "" }]} />);
    fireEvent.click(screen.getByRole("combobox"));
    fireEvent.change(await screen.findByRole("searchbox"), { target: { value: "x.moi" } });
    fireEvent.click(await screen.findByRole("button", { name: /Dùng giá trị đã gõ: «x\.moi»/ }));
    expect(screen.getByRole("combobox").textContent).toContain("x.moi");
    expect(screen.getByRole("combobox").textContent).not.toContain("Đề xuất");
  });

  it("R-6: chip hiện tên + mã; × có aria-label đủ tên + mã; '+ Thêm' mở danh sách có ✓ và không tạo bản trùng", async () => {
    const field: ApprovalEditableField = {
      name: "pl", type: "text", label: "Người", required: false, value: "a.nguyen", multiple: true,
      has_options: true, labels: { "a.nguyen": "Nguyễn Văn A" },
    };
    render(<Harness fields={[field]} />);
    const chips = screen.getByRole("list", { name: "Người" });
    expect(within(chips).getByText("Nguyễn Văn A")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Bỏ Nguyễn Văn A (a.nguyen)" })).toBeTruthy();
    const add = screen.getByRole("combobox");
    expect(add.textContent).toContain("+ Thêm");
    fireEvent.click(add);
    const options = await screen.findAllByRole("option");
    expect(options.map((o) => o.getAttribute("aria-selected"))).toEqual(["true", "false"]);
    fireEvent.click(within(screen.getByRole("listbox")).getByRole("button", { name: /Nguyễn Văn A/ }));
    expect(within(screen.getByRole("list", { name: "Người" })).getAllByRole("listitem")).toHaveLength(1);
    fireEvent.click(screen.getByRole("combobox"));
    fireEvent.click(await screen.findByRole("button", { name: /Lê C/ }));
    expect(within(screen.getByRole("list", { name: "Người" })).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Bỏ Lê C (c.le)" })).toBeTruthy();
  });

  it("R-8: hai ô khác tên / nguồn đi qua cùng một ô chọn (cùng đường dữ liệu)", async () => {
    const role: ApprovalEditableField = { ...MON, name: "role", label: "Vai trò", value: "", labels: undefined, suggested: undefined };
    render(<Harness fields={[MON, role]} />);
    const boxes = screen.getAllByRole("combobox");
    expect(boxes).toHaveLength(2);
    fireEvent.click(boxes[1]);
    await waitFor(() => expect(approvalAmendmentsApi.options).toHaveBeenCalledWith("a1", "role", "", {}));
    expect(approvalAmendmentsApi.options).not.toHaveBeenCalledWith("a1", "monitor", expect.anything(), expect.anything());
  });
});

describe("#3034 (ams-sr-05-1-go-live AD-44): thẻ nhiều shop gom ô theo từng shop", () => {
  const field = (name: string, label: string, group?: string): ApprovalEditableField => ({
    name, type: "text", label, required: false, value: "", ...(group ? { group } : {}),
  });
  const amendSection = () => screen.getByRole("region", { name: "Sửa trước khi duyệt" });
  const order = () => Array.from(amendSection().querySelectorAll("[data-amend-field]")).map((el) => el.getAttribute("data-amend-field"));

  it("ô có group ⇒ khối có tiêu đề «Shop 83001», các ô nằm đúng khối", () => {
    render(<ApprovalAmendFields approvalId="a1" edits={{}} onChange={vi.fn()} fields={[
      field("skip_shops", "Bỏ qua shop"),
      field("district", "Quận", "Shop 83001"),
      field("ward", "Phường", "Shop 83001"),
    ]} />);
    const shop = screen.getByRole("region", { name: "Shop 83001" });
    expect(within(shop).getByRole("heading", { name: "Shop 83001" })).toBeTruthy();
    expect(Array.from(shop.querySelectorAll("[data-amend-field]")).map((el) => el.getAttribute("data-amend-field")))
      .toEqual(["district", "ward"]);
    expect(shop.contains(amendSection().querySelector('[data-amend-field="skip_shops"]'))).toBe(false);
    expect(order()).toEqual(["skip_shops", "district", "ward"]);
  });

  it("không có group ⇒ không có tiêu đề nhóm, thứ tự như cũ, ô là con trực tiếp của khối sửa", () => {
    render(<ApprovalAmendFields approvalId="a1" edits={{}} onChange={vi.fn()} fields={[
      field("a", "A"), field("b", "B"), field("c", "C"),
    ]} />);
    expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual(["Sửa trước khi duyệt"]);
    expect(screen.getAllByRole("region")).toHaveLength(1);
    expect(order()).toEqual(["a", "b", "c"]);
    for (const el of amendSection().querySelectorAll("[data-amend-field]")) expect(el.parentElement).toBe(amendSection());
  });

  it("hai nhóm ⇒ hai khối, khối sau có đường ngăn, khối đầu không", () => {
    render(<ApprovalAmendFields approvalId="a1" edits={{}} onChange={vi.fn()} fields={[
      field("district", "Quận", "Shop 83001"),
      field("district_2", "Quận — shop 83002", "Shop 83002"),
      field("ward_2", "Phường — shop 83002", "Shop 83002"),
    ]} />);
    const first = screen.getByRole("region", { name: "Shop 83001" });
    const second = screen.getByRole("region", { name: "Shop 83002" });
    expect(first.className).not.toContain("border-t");
    expect(second.className).toContain("border-t");
    expect(second.className).toContain("border-line");
    expect(within(second).getByText("Quận — shop 83002")).toBeTruthy();
    expect(order()).toEqual(["district", "district_2", "ward_2"]);
  });
});
