import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Badge } from "@/components/ui";

// jsdom không đo layout ⇒ khoá lớp: viên nhãn luôn một dòng (#1681, "Đang hoạt động" bị bẻ 3 dòng).
describe("Badge — một dòng theo mặc định (#1681)", () => {
  it("có whitespace-nowrap để cột bảng hẹp không bẻ chữ", () => {
    render(<Badge className="bg-status-ok-bg text-status-ok">Đang hoạt động</Badge>);
    const el = screen.getByText("Đang hoạt động");
    expect(el.className).toContain("whitespace-nowrap");
    expect(el.className).toContain("bg-status-ok-bg"); // lớp truyền vào vẫn giữ
  });

  it("nhãn dài chủ động truyền whitespace-normal ⇒ thắng whitespace-nowrap (không tràn khung)", () => {
    render(<Badge className="whitespace-normal bg-status-warn-bg">Bản ghi đã đổi sau lần chạy thử — chạy thử lại</Badge>);
    const el = screen.getByText(/Bản ghi đã đổi/);
    expect(el.className).toContain("whitespace-normal");
    expect(el.className).not.toContain("whitespace-nowrap");
  });
});
