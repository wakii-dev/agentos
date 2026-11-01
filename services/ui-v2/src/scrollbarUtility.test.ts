import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// #1687: thanh cuộn mặc định của OS sáng chói trên nền tối. Mọi vùng cuộn của nội dung dùng MỘT utility chung
// `.scrollbar-ui` (styles.css) — test quét mã để vùng cuộn mới không quay lại thanh mặc định.
function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : /\.tsx$/.test(n) && !/\.test\.tsx$/.test(n) ? [p] : [];
  });
}

const SCROLL = /(?<![\w-])(?:[a-z0-9]+:)*overflow-(?:x-|y-)?(?:auto|scroll)(?![\w-])/;
const OK = /scrollbar-ui|scrollbar-sidebar|TAB_STRIP_CLASS/;

describe("mọi vùng cuộn dùng thanh cuộn chung (#1687)", () => {
  it("không dòng nào có overflow-(x|y)-auto/scroll mà thiếu scrollbar-ui", () => {
    const offenders = walk(join(process.cwd(), "src")).flatMap((f) =>
      readFileSync(f, "utf8").split("\n")
        .map((l, i) => ({ l, i }))
        .filter(({ l }) => SCROLL.test(l) && !OK.test(l))
        .map(({ l, i }) => `${f.split("/src/")[1]}:${i + 1}: ${l.trim().slice(0, 90)}`));
    expect(offenders).toEqual([]);
  });

  it("styles.css định nghĩa .scrollbar-ui theo token (light + dark) cho cả webkit lẫn Firefox", () => {
    const css = readFileSync(join(process.cwd(), "src/styles.css"), "utf8");
    expect(css).toContain(".scrollbar-ui::-webkit-scrollbar-thumb");
    expect(css).toMatch(/\.scrollbar-ui \{\s*scrollbar-width: thin;/);
    expect(css).toContain("var(--color-muted)");
  });
});
