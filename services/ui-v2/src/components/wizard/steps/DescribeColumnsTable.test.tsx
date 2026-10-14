import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DescribeColumnsTable } from "@/components/wizard/steps/DescribeColumnsTable";
import type { DescribeColumn } from "@/lib/types";

const columns: DescribeColumn[] = [
  {
    output_col: "Response time",
    sources: [{ file: "tickets.xlsx", col: "First response time" }],
    description: "Tính thời gian phản hồi đầu tiên của yêu cầu.",
  },
];

describe("DescribeColumnsTable", () => {
  it("mở trình chỉnh sửa đầy đủ và chỉ lưu khi người dùng xác nhận", () => {
    const onChange = vi.fn();
    render(<DescribeColumnsTable columns={columns} available={columns[0].sources} onChange={onChange} />);

    fireEvent.click(screen.getByRole("button", { name: "Xem & chỉnh sửa đầy đủ" }));
    expect(screen.getByRole("dialog", { name: "Xem và chỉnh sửa đầy đủ cách tính" })).toBeTruthy();

    const fullEditor = screen.getByLabelText("Cách tính");
    fireEvent.change(fullEditor, { target: { value: "Mô tả đầy đủ đã chỉnh sửa." } });
    expect(onChange).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Lưu thay đổi" }));
    expect(onChange).toHaveBeenCalledWith([
      { ...columns[0], description: "Mô tả đầy đủ đã chỉnh sửa." },
    ]);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("hủy bỏ thay đổi trong trình chỉnh sửa đầy đủ", () => {
    const onChange = vi.fn();
    render(<DescribeColumnsTable columns={columns} available={[]} onChange={onChange} />);

    fireEvent.click(screen.getByRole("button", { name: "Xem & chỉnh sửa đầy đủ" }));
    fireEvent.change(screen.getByLabelText("Cách tính"), { target: { value: "Không lưu" } });
    fireEvent.click(screen.getByRole("button", { name: "Hủy" }));

    expect(onChange).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
