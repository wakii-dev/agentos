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

  it("wrap: nội dung dài/tuỳ ý được xuống dòng và bẻ chuỗi không khoảng trắng, không còn nowrap", () => {
    render(<Badge wrap className="bg-status-warn-bg">mcp:inside.leave_balance_with_a_very_long_tool_identifier_that_never_breaks</Badge>);
    const el = screen.getByText(/mcp:inside\.leave_balance/);
    expect(el.className).toContain("whitespace-normal");
    expect(el.className).toContain("max-w-full");
    expect(el.className).toMatch(/break-words|overflow-wrap:anywhere/);
    expect(el.className).not.toContain("whitespace-nowrap");
  });

  it("không truyền wrap ⇒ vẫn nowrap dù className có lớp khác", () => {
    render(<Badge className="text-[11px]">Đang hoạt động</Badge>);
    expect(screen.getByText("Đang hoạt động").className).toContain("whitespace-nowrap");
  });

  it("forward data-*, aria-*, title xuống <span> (#1696) — không bỏ âm thầm", () => {
    render(<Badge data-i18n="user-content" aria-label="nhãn" title="tooltip" data-testid="b">từ khoá</Badge>);
    const el = screen.getByTestId("b");
    expect(el.getAttribute("data-i18n")).toBe("user-content");
    expect(el.getAttribute("aria-label")).toBe("nhãn");
    expect(el.getAttribute("title")).toBe("tooltip");
    expect(el.className).toContain("whitespace-nowrap"); // rest không đè className nội bộ
  });
});
