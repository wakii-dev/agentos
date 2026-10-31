/**
 * Tương phản tiêu đề gradient trang đăng nhập (issue #1636).
 *
 * `.text-gradient-ai` tô chữ `<h1>` ở hero bằng một linear-gradient trên nền
 * sidebar tối. Điểm đậm nhất của `--gradient-ai` gốc (#3157d5) chỉ đạt ~2.4:1
 * trên nền hero ⇒ dưới ngưỡng WCAG 2.2 SC 1.4.3 (chữ lớn cần ≥ 3:1). Bản sửa
 * trỏ `.text-gradient-ai` sang `--gradient-ai-text` sáng hơn.
 *
 * Test đọc thẳng styles.css (không dựng layout — jsdom không tính clip chữ),
 * trích các điểm màu của `--gradient-ai-text` và khẳng định MỌI điểm đạt ≥ 3:1
 * trên nền hero tối NHẤT. Đỏ nếu ai trỏ lại `--gradient-ai` (tối) hoặc hạ sáng
 * điểm đầu gradient.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// vitest chạy với cwd = services/ui-v2; đọc nguồn thật thay vì import.meta.url
// (môi trường jsdom khiến import.meta.url không phải URL scheme `file:`).
const CSS = readFileSync(path.resolve(process.cwd(), "src/styles.css"), "utf8");

type RGB = [number, number, number];

function hexToRgb(hex: string): RGB {
  const h = hex.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB;
}

/** Luminance tương đối (WCAG 2.x). */
function relLuminance([r, g, b]: RGB): number {
  const lin = (c: number) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

function contrast(fg: RGB, bg: RGB): number {
  const l1 = relLuminance(fg) + 0.05;
  const l2 = relLuminance(bg) + 0.05;
  return Math.max(l1, l2) / Math.min(l1, l2);
}

/** Lấy giá trị một custom property từ khối :root của styles.css. */
function cssVar(name: string): string {
  const m = CSS.match(new RegExp(`${name}\\s*:\\s*([^;]+);`));
  if (!m) throw new Error(`không tìm thấy biến ${name} trong styles.css`);
  return m[1].trim();
}

/** Mọi điểm màu hex trong một chuỗi linear-gradient. */
function gradientStops(value: string): RGB[] {
  const hexes = value.match(/#[0-9a-fA-F]{6}/g);
  if (!hexes || hexes.length === 0) throw new Error(`gradient không có điểm màu hex: ${value}`);
  return hexes.map(hexToRgb);
}

// Nền tối nhất mà tiêu đề hero nằm lên (radial hero + hai sidebar token):
// #263f91 (điểm sáng-nhất của nền ⇒ tương phản THẤP nhất), #172554, #111f43, #101b31.
const WORST_CASE_BACKGROUNDS: RGB[] = [
  hexToRgb("#263f91"),
  hexToRgb("#172554"),
  hexToRgb("#111f43"),
  hexToRgb("#101b31"),
];

describe("tiêu đề gradient trang đăng nhập đạt WCAG AA (issue #1636)", () => {
  it(".text-gradient-ai dùng token chữ riêng, không dùng --gradient-ai nền tối", () => {
    const rule = CSS.match(/\.text-gradient-ai\s*\{([^}]*)\}/);
    expect(rule, ".text-gradient-ai phải tồn tại").not.toBeNull();
    expect(rule![1]).toContain("var(--gradient-ai-text)");
    expect(rule![1]).not.toContain("var(--gradient-ai)");
  });

  it("mọi điểm của --gradient-ai-text đạt ≥ 3:1 trên nền hero tối nhất (chữ lớn)", () => {
    const stops = gradientStops(cssVar("--gradient-ai-text"));
    expect(stops.length).toBeGreaterThanOrEqual(2);
    let worst = Infinity;
    for (const stop of stops) {
      for (const bg of WORST_CASE_BACKGROUNDS) {
        worst = Math.min(worst, contrast(stop, bg));
      }
    }
    // 3:1 là ngưỡng AA cho chữ lớn (≥ 24px, hoặc ≥ 18.66px đậm). h1 là 36px.
    expect(worst).toBeGreaterThanOrEqual(3);
  });
});
