import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Button } from "@/components/ui";

// jsdom không đo layout ⇒ khoá lớp. Số đo Chromium thật (#1689): cột Thao tác ở /admin/users bị ép hẹp làm
// "Sửa vai trò" / "Vô hiệu hoá" cao 58px (2 dòng); sau khi thêm nowrap còn 38px / 36px (1 dòng).
describe("Button — nhãn luôn một dòng (#1689)", () => {
  it("mọi biến thể có whitespace-nowrap; lớp truyền vào vẫn ghi đè được", () => {
    render(
      <>
        <Button>primary</Button>
        <Button variant="ghost">ghost</Button>
        <Button variant="danger">danger</Button>
        <Button className="whitespace-normal">wrap</Button>
      </>,
    );
    for (const name of ["primary", "ghost", "danger"]) {
      expect(screen.getByRole("button", { name }).className).toContain("whitespace-nowrap");
    }
    const wrap = screen.getByRole("button", { name: "wrap" }).className;
    expect(wrap).toContain("whitespace-normal");
    expect(wrap).not.toContain("whitespace-nowrap");
  });
});
