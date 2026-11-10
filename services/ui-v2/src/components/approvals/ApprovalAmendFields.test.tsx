import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ApprovalAmendFields } from "@/components/approvals/ApprovalAmendFields";
import { multiItems, type ApprovalEditableField } from "@/lib/approvalAmendments";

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

  it("multiItems bỏ rỗng + trùng, giữ thứ tự", () => {
    expect(multiItems(" a \n\nb\na ")).toEqual(["a", "b"]);
  });
});
