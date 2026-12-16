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

/** Giá trị của token trong khối theme; token không khai ở khối dark lấy từ @theme (light). `var(--x)` (bí danh,
 * vd token paper của work-intake #3247) được giải tiếp trong CÙNG khối theme đó, nên bí danh theo đúng sáng/tối. */
function resolveToken(block: string, name: string): string {
  const own = block.match(new RegExp(`${name}\\s*:\\s*([^;]+);`));
  const value = own ? own[1].trim() : tokenIn(LIGHT_BLOCK, name);
  const alias = value.match(/^var\((--[\w-]+)\)$/);
  return alias ? resolveToken(block, alias[1]) : value;
}
const solid = (block: string, name: string): RGB => parseColor(resolveToken(block, name)).rgb;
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
// ── work-intake T-6 (OQ-4): token "paper" của Đăng ký Oshin số đạt WCAG AA ──
const WORK_INTAKE_CSS = readFileSync(path.resolve(process.cwd(), "src/styles/work-intake.css"), "utf8");
// Giá trị gốc của prototype trượt: chữ trắng trên accent 4,23 (sáng) / 3,12 (tối); viền ô nhập bằng
// --line 1,28. Bản sửa OQ-4 đo 5,45 / 6,06 và field-line 3,20–4,94. Đỏ nếu ai trả về màu prototype.
describe.each([
  ["light", LIGHT_BLOCK],
  ["dark", DARK_BLOCK],
] as const)("token paper (%s) đạt WCAG AA — work-intake OQ-4", (_theme, block) => {
  const PAPER_SURFACES = ["--color-paper", "--color-paper-card"] as const;

  it("--color-paper-accent-ink ≥ 4.5:1 trên --color-paper-accent (nút chính, chip ví dụ đang chọn)", () => {
    expect(contrast(solid(block, "--color-paper-accent-ink"), solid(block, "--color-paper-accent"))).toBeGreaterThanOrEqual(AA_TEXT);
  });

  it("--color-paper-field-line ≥ 3:1 trên paper và card (viền ô nhập, WCAG 1.4.11)", () => {
    const field = solid(block, "--color-paper-field-line");
    for (const surface of PAPER_SURFACES) {
      expect(contrast(field, solid(block, surface)), surface).toBeGreaterThanOrEqual(3);
    }
  });

  it("--color-paper-line giữ là đường kẻ nhạt (< 3:1), không thay cho viền ô nhập", () => {
    expect(contrast(solid(block, "--color-paper-line"), solid(block, "--color-paper-card"))).toBeLessThan(3);
  });

  it.each(["--color-paper-ink", "--color-paper-muted", "--color-paper-accent"])(
    "%s ≥ 4.5:1 trên paper, card, accent-bg (chữ thường: thân, gợi ý, số thao tác)",
    (fgName) => {
      const fg = solid(block, fgName);
      for (const surface of [...PAPER_SURFACES, "--color-paper-accent-bg"]) {
        expect(contrast(fg, solid(block, surface)), `${fgName} / ${surface}`).toBeGreaterThanOrEqual(AA_TEXT);
      }
    },
  );

  // Hai cặp OQ-4 vòng 2: prototype ok #3d7a54 trượt ở theme sáng — pill 4,30:1, tag 4,15 (card) / 3,96 (paper).
  it("--color-paper-ok ≥ 4.5:1 trên --color-paper-accent-bg (.wi-pill.wi-ok)", () => {
    expect(contrast(solid(block, "--color-paper-ok"), solid(block, "--color-paper-accent-bg"))).toBeGreaterThanOrEqual(AA_TEXT);
  });

  it("--color-paper-ok ≥ 4.5:1 trên nền tint ok của .wi-tag.wi-a đè lên paper, card", () => {
    // Tỉ lệ tint đọc từ chính work-intake.css (một nguồn): color-mix(srgb, ok N%, transparent) = ok alpha N/100.
    const rule = WORK_INTAKE_CSS.match(/\.wi-tag\.wi-a\s*\{([^}]*)\}/);
    expect(rule, ".wi-tag.wi-a phải tồn tại").not.toBeNull();
    const pct = rule![1].match(/color-mix\(in srgb,\s*var\(--color-paper-ok\)\s*(\d+)%,\s*transparent\)/);
    expect(pct, "nền .wi-tag.wi-a là tint của --color-paper-ok").not.toBeNull();
    const ok = solid(block, "--color-paper-ok");
    const tint: RGBA = { rgb: ok, a: Number(pct![1]) / 100 };
    for (const surface of PAPER_SURFACES) {
      expect(contrast(ok, over(tint, solid(block, surface))), surface).toBeGreaterThanOrEqual(AA_TEXT);
    }
  });
});

// ── work-intake T-6 vòng 3: phạm vi độ ưu tiên 0, nền Portal trả về mặc định trình duyệt, không mã màu ──
type CssRule = { selectors: string[]; decls: [string, string][] };

/** Tách theo dấu phẩy ở mức ngoài cùng (bỏ qua dấu phẩy trong ngoặc). */
function splitTop(text: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let cur = "";
  for (const ch of text) {
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (ch === "," && depth === 0) {
      out.push(cur.trim());
      cur = "";
    } else cur += ch;
  }
  if (cur.trim()) out.push(cur.trim());
  return out;
}

/** Rule thường của một stylesheet (đi vào @media/@container/@supports/@layer; bỏ @keyframes, @import). */
function parseRules(css: string): CssRule[] {
  const src = css.replace(/\r\n/g, "\n").replace(/\/\*[\s\S]*?\*\//g, "");
  const rules: CssRule[] = [];
  const walk = (text: string) => {
    let i = 0;
    while (i < text.length) {
      const open = text.indexOf("{", i);
      if (open < 0) return;
      const prelude = text.slice(i, open).replace(/^[\s\S]*;/, "").trim();
      let depth = 1;
      let j = open + 1;
      while (j < text.length && depth > 0) {
        if (text[j] === "{") depth++;
        if (text[j] === "}") depth--;
        j++;
      }
      const body = text.slice(open + 1, j - 1);
      if (prelude.startsWith("@")) {
        if (!/^@keyframes/.test(prelude)) walk(body);
      } else {
        const decls = body
          .split(";")
          .map((d) => d.trim())
          .filter(Boolean)
          .map((d) => [d.slice(0, d.indexOf(":")).trim(), d.slice(d.indexOf(":") + 1).trim()] as [string, string]);
        rules.push({ selectors: splitTop(prelude), decls });
      }
      i = j;
    }
  };
  walk(src);
  return rules;
}

/** Bỏ mọi nhóm :where(…) (độ ưu tiên 0) khỏi một bộ chọn. */
function stripWhere(sel: string): string {
  let out = sel;
  for (;;) {
    const at = out.indexOf(":where(");
    if (at < 0) return out;
    let depth = 0;
    let k = at + 6;
    for (; k < out.length; k++) {
      if (out[k] === "(") depth++;
      if (out[k] === ")" && --depth === 0) break;
    }
    out = out.slice(0, at) + out.slice(k + 1);
  }
}

/** Compound cuối của một bộ chọn (tách theo khoảng trắng/tổ hợp ở mức ngoài ngoặc). */
function lastCompound(sel: string): string {
  let depth = 0;
  let cut = 0;
  for (let k = 0; k < sel.length; k++) {
    const ch = sel[k];
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (depth === 0 && /[\s>+~]/.test(ch)) cut = k + 1;
  }
  return sel.slice(cut).trim();
}

const WI_RULES = parseRules(WORK_INTAKE_CSS);
const WI_SELECTORS = WI_RULES.flatMap((r) => r.selectors);

describe("work-intake.css: gốc phạm vi có độ ưu tiên 0 (review P1-1)", () => {
  it("đọc được bộ chọn của file (chặn test xanh rỗng)", () => {
    expect(WI_SELECTORS.length).toBeGreaterThan(250);
  });

  it("không bộ chọn nào bắt đầu bằng '.wi-root ' hay ':is(' — prototype có độ ưu tiên của chính bộ chọn", () => {
    const bad = WI_SELECTORS.filter((s) => /^\.wi-root\s/.test(s) || s.startsWith(":is("));
    expect(bad).toEqual([]);
  });

  it(".wi-root chỉ xuất hiện trong :where(); class react-flow__* chỉ dưới :where(.wi-flow)", () => {
    expect(WI_SELECTORS.filter((s) => stripWhere(s).includes(".wi-root"))).toEqual([]);
    const flow = WI_SELECTORS.filter((s) => s.includes(".react-flow"));
    expect(flow.length).toBeGreaterThan(0);
    expect(flow.filter((s) => !s.startsWith(":where(.wi-flow) "))).toEqual([]);
  });
});

describe("work-intake.css: nền Portal trả về mặc định trình duyệt trong .wi-root (review P2-1)", () => {
  // Một nguồn: chính preflight Tailwind mà styles.css @import và các rule toàn cục của styles.css.
  const PREFLIGHT = readFileSync(path.resolve(process.cwd(), "node_modules/tailwindcss/preflight.css"), "utf8");
  // Giống hệt mặc định trình duyệt, và revert không thắng được `!important` của preflight.
  const SAME_AS_UA = new Set(["[hidden]"]);
  const SHORTHAND: Record<string, string[]> = {
    margin: ["margin-inline-end"],
    padding: ["padding-block"],
    border: ["border-top-width", "border-color"],
    font: ["font-family", "line-height", "font-size", "font-weight"],
  };
  const ROOT = ":where(.wi-root)";

  /** Đích của một bộ chọn trong work-intake.css: phần sau gốc phạm vi, tách danh sách :where(a, b). */
  function targets(sel: string): string[] {
    if (sel === ROOT) return ["(root)"];
    if (sel === ":where(.wi-root, .wi-root *)") return ["(root)", "*"];
    if (!sel.startsWith(`${ROOT} `)) return [];
    const rest = sel.slice(ROOT.length + 1).trim();
    const m = rest.match(/^:where\((.*)\)$/);
    return m ? splitTop(m[1]) : [rest];
  }
  /** Đích của bộ chọn preflight: compound cuối, bỏ :where(…). html/:host/body → gốc .wi-root (thuộc tính kế thừa). */
  function preflightTarget(sel: string): string {
    const last = lastCompound(stripWhere(sel).trim());
    return ["html", ":host", "body"].includes(last) ? "(root)" : last;
  }
  function covered(target: string, prop: string): boolean {
    const want = (p: string) => p === prop || (SHORTHAND[p] ?? []).includes(prop) || p === prop.replace(/^-webkit-/, "");
    return WI_RULES.some((r) => {
      const ts = r.selectors.flatMap(targets);
      const hit = ts.includes(target) || (ts.includes("*") && /^[a-z]/.test(target));
      return hit && r.decls.some(([p]) => want(p));
    });
  }
  const pairs = (rules: CssRule[]) =>
    rules.flatMap((r) =>
      r.selectors
        .filter((s) => !SAME_AS_UA.has(stripWhere(s).trim()) && !s.startsWith("[hidden]"))
        .flatMap((s) => r.decls.map(([p]) => [preflightTarget(s), p] as const)),
    );

  it("mọi cặp (bộ chọn, thuộc tính) của preflight Tailwind được trả về trong :where(.wi-root)", () => {
    const all = pairs(parseRules(PREFLIGHT));
    expect(all.length).toBeGreaterThan(60);
    const missing = all.filter(([t, p]) => !covered(t, p)).map(([t, p]) => `${t} { ${p} }`);
    expect([...new Set(missing)]).toEqual([]);
  });

  it("thuộc tính kế thừa body của Portal đặt (styles.css) được đặt lại trên gốc .wi-root", () => {
    const body = parseRules(CSS).filter((r) => r.selectors.includes("body"));
    const inherited = new Set(["color", "font-family", "-webkit-font-smoothing", "line-height", "letter-spacing"]);
    const props = body.flatMap((r) => r.decls.map(([p]) => p)).filter((p) => inherited.has(p));
    expect(props.length).toBeGreaterThan(0);
    expect(props.filter((p) => !covered("(root)", p))).toEqual([]);
  });

  it("rule ô chọn toàn cục của styles.css tự loại phạm vi .wi-root (độ ưu tiên giữ nguyên)", () => {
    const sel = parseRules(CSS).flatMap((r) => r.selectors).filter((s) => /^select\b/.test(s));
    expect(sel.length).toBeGreaterThanOrEqual(2);
    expect(sel.filter((s) => !s.includes(":not(:where(.wi-root *))"))).toEqual([]);
  });

  it("khối trả nền đứng trước rule đầu tiên chép từ prototype (để prototype thắng khi cùng độ ưu tiên)", () => {
    const firstProto = WI_RULES.findIndex((r) => r.decls.some(([p]) => p === "container"));
    const lastRevert = WI_RULES.map((r) => r.decls.some(([, v]) => v === "revert")).lastIndexOf(true);
    expect(firstProto).toBeGreaterThan(0);
    expect(lastRevert).toBeLessThan(firstProto);
  });
});

describe("work-intake.css: bất biến màu (review P3-3)", () => {
  const code = WORK_INTAKE_CSS.replace(/\/\*[\s\S]*?\*\//g, "");

  it("không mã màu (hex, rgb, hsl, oklch, tên màu) và không khối theme — màu chỉ qua var(--color-paper-*)", () => {
    expect(code.match(/#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|oklab|lab|lch)\(|(?<![\w-])(?:white|black|gr[ae]y|red|green|blue)(?![\w-])/g)).toBeNull();
    expect(code).not.toContain("data-theme");
    expect(code).not.toContain("prefers-color-scheme");
  });

  it("viền của input/select/textarea và .wi-chip dùng --color-paper-field-line (trừ chip đang chọn, viền trùng màu nền)", () => {
    const isField = (s: string) => {
      const last = lastCompound(stripWhere(s).trim());
      return /^(input|select|textarea)\b/.test(last) || /^\.wi-chip(?![\w-])/.test(last);
    };
    const rules = WI_RULES.filter((r) => r.selectors.some(isField) && !r.selectors.every((s) => s.includes("[aria-pressed=true]")));
    const borders = rules.flatMap((r) => r.decls.filter(([p, v]) => /^border(-color)?$/.test(p) && v !== "revert"));
    expect(borders.length).toBeGreaterThanOrEqual(5);
    expect(borders.filter(([, v]) => !v.includes("var(--color-paper-field-line)"))).toEqual([]);
  });
});
