import { describe, expect, it, vi } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import { SearchBox } from "@/components/SearchBox";

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return sourceFiles(p);
    return /\.tsx$/.test(p) && !/\.test\.tsx$/.test(p) ? [p] : [];
  });
}

describe("SearchBox — ô tìm chuẩn (#1695)", () => {
  it("không còn ô type=\"search\" viết tay ngoài SearchBox (đỏ nếu ai quay lại tự viết)", () => {
    const offenders = sourceFiles(join(process.cwd(), "src"))
      .filter((f) => !f.endsWith(join("components", "SearchBox.tsx")))
      .filter((f) => /type=["']search["']/.test(readFileSync(f, "utf8")));
    expect(offenders).toEqual([]);
  });

  it("landmark search, nhãn hiện; hideLabel ⇒ nhãn chỉ cho trình đọc màn hình nhưng vẫn gắn với ô", () => {
    const { rerender } = render(<SearchBox label="Tìm" value="" onChange={() => {}} />);
    expect(screen.getByRole("search")).toBeTruthy();
    expect(screen.getByLabelText("Tìm")).toBeTruthy();
    expect(screen.getByText("Tìm").className).not.toContain("sr-only");
    rerender(<SearchBox hideLabel label="Tìm" value="" onChange={() => {}} />);
    expect(screen.getByText("Tìm").className).toContain("sr-only");
    expect(screen.getByRole("searchbox", { name: "Tìm" })).toBeTruthy();
  });

  it("nút ✕ xoá và trả focus về ô; Esc cũng xoá", () => {
    const onChange = vi.fn();
    render(<SearchBox label="Tìm" value="abc" onChange={onChange} />);
    const input = screen.getByRole("searchbox");
    fireEvent.click(screen.getByRole("button", { name: "Xoá nội dung tìm kiếm" }));
    expect(onChange).toHaveBeenCalledWith("");
    expect(document.activeElement).toBe(input);
    fireEvent.keyDown(input, { key: "Escape" });
    expect(onChange).toHaveBeenCalledTimes(2);
  });
});
