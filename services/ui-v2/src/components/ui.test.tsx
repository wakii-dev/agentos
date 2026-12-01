/**
 * Nguyên liệu UI dùng chung: ErrorNote có nút "Thử lại" (U-1) và Button khoá không còn trông như bấm được (U-3).
 */
import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import path from "node:path";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Button, ErrorNote } from "@/components/ui";

describe("ErrorNote — onRetry (U-1)", () => {
  it("không truyền onRetry ⇒ không có nút", () => {
    render(<ErrorNote message="Lỗi tải" />);
    expect(screen.getByRole("alert").textContent).toContain("Lỗi tải");
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("truyền onRetry ⇒ nút 'Thử lại' gọi đúng hàm đó", async () => {
    const onRetry = vi.fn();
    render(<ErrorNote message="Lỗi tải" onRetry={onRetry} />);
    await userEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("Button — trạng thái khoá (U-3)", () => {
  it("hover/active chỉ áp khi enabled; khoá ⇒ nền phẳng, không opacity", () => {
    render(<Button disabled>Gửi</Button>);
    const cls = screen.getByRole("button", { name: "Gửi" }).className;
    expect(cls).toContain("disabled:bg-line-soft");
    expect(cls).toContain("disabled:bg-none");
    expect(cls).toContain("disabled:shadow-none");
    expect(cls).toContain("disabled:text-muted");
    expect(cls).not.toContain("disabled:opacity-50");
    expect(cls).toContain("enabled:hover:-translate-y-px");
    expect(cls).toContain("enabled:active:scale-[0.98]");
    expect(cls.split(/\s+/)).not.toContain("hover:-translate-y-px");
  });
  it("styles.css tắt gradient + glow trên nút khoá (class không nằm trong @layer nên utility không đè được)", () => {
    const css = readFileSync(path.resolve(process.cwd(), "src/styles.css"), "utf8");
    expect(css).toMatch(/\.bg-gradient-ai:disabled\s*\{\s*background-image:\s*none/);
    expect(css).toMatch(/\.glow-ai:disabled[^{]*\{\s*box-shadow:\s*none/);
  });
});