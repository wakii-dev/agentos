/**
 * Chiều cao trang làm việc lấy từ MỘT công thức (spec portal-shell-layout, R-3 (e)): đọc nguồn,
 * không dựng DOM. `process.cwd()` là services/ui-v2 khi chạy `npm test`.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { SHELL_PAGE_HEIGHT_CLASS } from "@/lib/shellLayout";

const read = (rel: string): string => readFileSync(join(process.cwd(), rel), "utf8").replace(/\r\n/g, "\n");

const PAGES = ["src/pages/TeachWorkflow.tsx", "src/pages/TeamCreate.tsx"];
const TOPBAR = "src/components/shell/ShellTopbar.tsx";
const topbarExists = existsSync(join(process.cwd(), TOPBAR));

describe("shellLayout — chiều cao trang", () => {
  it.each(PAGES)("%s không còn 4.5rem cứng và dùng SHELL_PAGE_HEIGHT_CLASS", (page) => {
    const src = read(page);
    expect(src).not.toContain("4.5rem");
    expect(src).toContain("SHELL_PAGE_HEIGHT_CLASS");
    expect(src).toMatch(/from "@\/lib\/shellLayout"/);
  });

  it("công thức trừ cả chiều cao thanh trên lẫn lề trang bằng biến", () => {
    expect(SHELL_PAGE_HEIGHT_CLASS).toContain("var(--shell-topbar-h)");
    expect(SHELL_PAGE_HEIGHT_CLASS).toContain("var(--shell-page-inset)");
  });

  it("styles.css khai hai biến với giá trị gốc", () => {
    const css = read("src/styles.css");
    expect(css).toMatch(/--shell-topbar-h:\s*3rem\b/);
    expect(css).toMatch(/--shell-page-inset:\s*2\.25rem\b/);
  });

  it("--shell-page-inset = đúng lề trên lg của <main> (lg:pt-9 = 2.25rem), lề dưới do trang bọc khung bỏ", () => {
    expect(read("src/lib/pageWidth.ts")).toContain("lg:pt-9");
    expect(read("src/components/AppShell.tsx")).toContain("lg:pb-0");
  });

  it.skipIf(!topbarExists)("ShellTopbar không cứng h-16/h-12, dùng hằng hoặc biến", () => {
    const src = read(TOPBAR);
    expect(src).not.toMatch(/(?<![\w-])h-(16|12)(?![\w-])/);
    expect(src).toMatch(/SHELL_TOPBAR_HEIGHT_CLASS|var\(--shell-topbar-h\)/);
  });
});
