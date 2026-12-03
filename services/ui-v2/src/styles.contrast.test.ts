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
 *
 * Issue #1639/#1640 mở rộng cùng file: đo các cặp token chữ/nền (light + dark) ở
 * mức WCAG AA chữ thường (≥ 4.5:1) — xem khối `describe` thứ hai bên dưới.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// vitest chạy với cwd = services/ui-v2; đọc nguồn thật thay vì import.meta.url
// (môi trường jsdom khiến import.meta.url không phải URL scheme `file:`).
// Chuẩn hoá CRLF → LF để phép cắt khối đúng cả trên checkout Windows lẫn CI.
const CSS = readFileSync(path.resolve(process.cwd(), "src/styles.css"), "utf8").replace(/\r\n/g, "\n");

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

// ── Issue #1639 + #1640: cặp token chữ/nền (chữ thường 12–14px ⇒ AA ≥ 4.5:1) ──

const OVERVIEW = readFileSync(path.resolve(process.cwd(), "src/pages/Overview.tsx"), "utf8");

const DARK_OPEN = ':root[data-theme="dark"] {';
/** Khối `:root[data-theme="dark"] { … }` duy nhất của styles.css (ADR-0110: theme theo thuộc tính, không theo @media). */
const DARK_BLOCK = (() => {
  const open = CSS.indexOf(DARK_OPEN);
  const close = CSS.indexOf("\n}", open);
  if (open < 0 || close < 0) throw new Error("không tìm thấy khối :root[data-theme=\"dark\"]");
  return CSS.slice(open, close);
})();
/** Khối @theme (giá trị light) — phần trước khối dark. */
const LIGHT_BLOCK = CSS.slice(0, CSS.indexOf(DARK_OPEN));

function tokenIn(block: string, name: string): string {
  const m = block.match(new RegExp(`${name}\\s*:\\s*([^;]+);`));
  if (!m) throw new Error(`không tìm thấy ${name}`);
  return m[1].trim();
}

type RGBA = { rgb: RGB; a: number };

function parseColor(value: string): RGBA {
  const hex = value.match(/^#[0-9a-fA-F]{6}/);
  if (hex) return { rgb: hexToRgb(hex[0]), a: 1 };
  const m = value.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+))?\s*\)/);
  if (!m) throw new Error(`không parse được màu: ${value}`);
  return { rgb: [Number(m[1]), Number(m[2]), Number(m[3])], a: m[4] === undefined ? 1 : Number(m[4]) };
}

/** Alpha-composite `fg` lên nền đặc `bg` (đúng cách trình duyệt trộn badge trong suốt). */
function over(fg: RGBA, bg: RGB): RGB {
  return fg.rgb.map((c, i) => Math.round(c * fg.a + bg[i] * (1 - fg.a))) as RGB;
}

const solid = (block: string, name: string): RGB => parseColor(tokenIn(block, name)).rgb;
const AA_TEXT = 4.5;

describe.each([
  ["light", LIGHT_BLOCK],
  ["dark", DARK_BLOCK],
] as const)("cặp token chữ/nền đạt WCAG AA (%s) — issue #1639, #1640", (_theme, block) => {
  it("--color-muted ≥ 4.5:1 trên card, card-2, bg, line-soft", () => {
    // light tuột ở card-2 (#64748b/#eef3fa = 4.27, #1640); dark giữ để chặn hồi quy.
    const muted = solid(block, "--color-muted");
    for (const surface of ["--color-card", "--color-card-2", "--color-bg", "--color-line-soft"]) {
      expect(contrast(muted, solid(block, surface)), surface).toBeGreaterThanOrEqual(AA_TEXT);
    }
  });

  it("--color-status-ok ≥ 4.5:1 trên nền badge status-ok-bg đè lên card, card-2, bg", () => {
    // Badge "Có kiểm soát": nền trong suốt nên phải trộn alpha trước khi đo (#1640: 3.39).
    const ok = solid(block, "--color-status-ok");
    const badge = parseColor(tokenIn(block, "--color-status-ok-bg"));
    for (const surface of ["--color-card", "--color-card-2", "--color-bg"]) {
      expect(contrast(ok, over(badge, solid(block, surface))), surface).toBeGreaterThanOrEqual(AA_TEXT);
    }
  });

  it("--color-accent-ink ≥ 4.5:1 trên --color-accent (nút Tiếp tục, số bước active wizard)", () => {
    // dark: trắng trên #7ea2ff = 2.47 (#1639).
    expect(contrast(solid(block, "--color-accent-ink"), solid(block, "--color-accent"))).toBeGreaterThanOrEqual(AA_TEXT);
  });
});

// ── Issue #1646 (light) + #1648 (dark): status-warn/err/info trên nền badge trong suốt ──
describe.each([
  ["light", LIGHT_BLOCK],
  ["dark", DARK_BLOCK],
] as const)("status-warn/err/info (%s) đạt WCAG AA trên nền badge trong suốt — issue #1646, #1648", (_theme, block) => {
  it.each(["warn", "err", "info"] as const)("--color-status-%s ≥ 4.5:1 trên badge đè lên card, card-2, bg", (kind) => {
    // Cùng cách đo với status-ok: nền badge là rgba ⇒ alpha-composite lên bề mặt thật trước khi đo.
    // dark trước #1648: err #ff453a = 3.82, info #2997ff = 3.92 trên card.
    const fg = solid(block, `--color-status-${kind}`);
    const badge = parseColor(tokenIn(block, `--color-status-${kind}-bg`));
    for (const surface of ["--color-card", "--color-card-2", "--color-bg"]) {
      expect(contrast(fg, over(badge, solid(block, surface))), `${kind} / ${surface}`).toBeGreaterThanOrEqual(AA_TEXT);
    }
  });
});

// ── Issue #1665: badge "Cổng duyệt" (tab-runs) trên màn Điểm nghẽn ──
describe.each([
  ["light", LIGHT_BLOCK],
  ["dark", DARK_BLOCK],
] as const)("--color-tab-runs (%s) đạt WCAG AA trên nền badge trong suốt — issue #1665", (_theme, block) => {
  it("--color-tab-runs ≥ 4.5:1 trên badge tab-runs-bg đè lên card, card-2, bg", () => {
    // light trước #1665: #3478d4 trên nền badge đè lên card = 3.83.
    const fg = solid(block, "--color-tab-runs");
    const badge = parseColor(tokenIn(block, "--color-tab-runs-bg"));
    for (const surface of ["--color-card", "--color-card-2", "--color-bg"]) {
      expect(contrast(fg, over(badge, solid(block, surface))), surface).toBeGreaterThanOrEqual(AA_TEXT);
    }
  });
});

// ── Issue #1674: ba token tab còn lại (teams · workflows · sessions) — cùng mẫu #1665 ──
describe.each([
  ["light", LIGHT_BLOCK],
  ["dark", DARK_BLOCK],
] as const)("--color-tab-{teams,workflows,sessions} (%s) đạt WCAG AA trên nền badge trong suốt — issue #1674", (_theme, block) => {
  it.each(["teams", "workflows", "sessions"])("--color-tab-%s ≥ 4.5:1 trên nền badge của chính nó đè lên card, card-2, bg", (tab) => {
    // light trước #1674: teams 3.93 · workflows 4.45 · sessions 2.64 (tệ nhất trên card-2).
    const fg = solid(block, `--color-tab-${tab}`);
    const badge = parseColor(tokenIn(block, `--color-tab-${tab}-bg`));
    for (const surface of ["--color-card", "--color-card-2", "--color-bg"]) {
      expect(contrast(fg, over(badge, solid(block, surface))), `${tab} / ${surface}`).toBeGreaterThanOrEqual(AA_TEXT);
    }
  });
});

describe("nút Dạy việc ở hero Giới thiệu chung (issue #1639)", () => {
  it("--color-on-ai-action ≥ 4.5:1 trên --color-on-ai (nền trắng cố định) và không bị dark override", () => {
    expect(contrast(solid(LIGHT_BLOCK, "--color-on-ai-action"), solid(LIGHT_BLOCK, "--color-on-ai"))).toBeGreaterThanOrEqual(AA_TEXT);
    expect(DARK_BLOCK).not.toContain("--color-on-ai");
  });

  it("PrimaryLink (bg-on-ai) dùng text-on-ai-action, không dùng text-accent theo theme", () => {
    const line = OVERVIEW.split("\n").find((l) => l.includes("bg-on-ai px-4 py-2.5"));
    expect(line, "PrimaryLink phải tồn tại").toBeDefined();
    expect(line).toContain("text-on-ai-action");
    expect(line).not.toMatch(/text-accent\b/);
  });
});

// ── U-4 (ui-ux-polish-wave-1): viền ô nhập phải thấy được (WCAG 1.4.11 — thành phần giao diện ≥ 3:1) ──
describe.each([
  ["light", LIGHT_BLOCK],
  ["dark", DARK_BLOCK],
] as const)("--color-line-field (%s) ≥ 3:1 trên card, card-2, bg — U-4", (_theme, block) => {
  it("viền ô nhập đủ tương phản với mọi bề mặt ô có thể nằm trên", () => {
    const field = solid(block, "--color-line-field");
    for (const surface of ["--color-card", "--color-card-2", "--color-bg"]) {
      expect(contrast(field, solid(block, surface)), surface).toBeGreaterThanOrEqual(3);
    }
  });
  it("--color-line giữ nguyên là đường kẻ nhạt (không dùng làm viền ô nhập)", () => {
    expect(contrast(solid(block, "--color-line"), solid(block, "--color-card"))).toBeLessThan(3);
  });
});
describe("nút khoá (U-3): chữ muted đọc được trên nền line-soft", () => {
  it.each([["light", LIGHT_BLOCK], ["dark", DARK_BLOCK]] as const)("%s ≥ 4.5:1", (_t, block) => {
    expect(contrast(solid(block, "--color-muted"), solid(block, "--color-line-soft"))).toBeGreaterThanOrEqual(AA_TEXT);
  });
});
// ── portal-shell-layout T-2: theme theo thuộc tính + biến shell ──
describe("styles.css: theme theo data-theme và biến shell (portal-shell-layout T-2)", () => {
  const count = (re: RegExp) => (CSS.match(re) ?? []).length;

  it("không còn @media (prefers-color-scheme", () => {
    expect(CSS).not.toMatch(/@media\s*\(\s*prefers-color-scheme/);
  });

  it('đúng một khối [data-theme="dark"], chứa color-scheme: dark và cả hai token glow', () => {
    expect(count(/\[data-theme="dark"\]/g)).toBe(1);
    expect(DARK_BLOCK).toMatch(/color-scheme:\s*dark\s*;/);
    expect(DARK_BLOCK).toContain("--glow-ai:");
    expect(DARK_BLOCK).toContain("--glow-ai-strong:");
  });

  it('có :root[data-theme="light"] với color-scheme: light', () => {
    expect(CSS).toMatch(/:root\[data-theme="light"\]\s*\{\s*color-scheme:\s*light\s*;\s*\}/);
  });

  it("khai báo --shell-topbar-h: 3rem và --shell-page-inset: 4.5rem đúng một lần, ngoài @theme", () => {
    expect(count(/--shell-topbar-h:\s*3rem\s*;/g)).toBe(1);
    expect(count(/--shell-page-inset:\s*4\.5rem\s*;/g)).toBe(1);
    const theme = CSS.slice(CSS.indexOf("@theme {"), CSS.indexOf("\n}", CSS.indexOf("@theme {")));
    expect(theme).not.toContain("--shell-");
  });
});
