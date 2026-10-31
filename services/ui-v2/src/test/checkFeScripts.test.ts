import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

// TD-0410: cổng `check:fe` (CI job ui-v2 + chạy tay) PHẢI gồm ratchet token màu
// `scripts/check-fe-tokens.mjs` (rules §3.7) — không chỉ hook pre-commit. Đỏ khi gỡ
// `check:tokens` khỏi `check:fe` hoặc trỏ sai scanner.
describe("package.json check:fe", () => {
  const pkg = JSON.parse(readFileSync(resolve(__dirname, "../../package.json"), "utf8")) as {
    scripts: Record<string, string>;
  };

  it("chạy ratchet token màu như một bước của check:fe", () => {
    expect(pkg.scripts["check:tokens"]).toBe("node ../../scripts/check-fe-tokens.mjs");
    expect(pkg.scripts["check:fe"].split("&&").map((step) => step.trim())).toContain("npm run check:tokens");
  });
});

// TD-0508: lô nâng cấp KHÔNG phá vỡ (patch/minor) — giữ sàn đã kiểm bằng `npm view`
// 2026-10-20. Major (vitest 5, TypeScript 7, Playwright 1.64 cần cài lại trình duyệt)
// tách riêng. Đỏ khi hạ sàn trong package.json.
describe("package.json version floors", () => {
  const pkg = JSON.parse(readFileSync(resolve(__dirname, "../../package.json"), "utf8")) as {
    dependencies: Record<string, string>;
  };
  const floor = (range: string) => range.replace(/^[\^~]/, "").split(".").map(Number);
  const atLeast = (have: number[], want: number[]) =>
    have[0] !== want[0] ? have[0] > want[0] : have[1] !== want[1] ? have[1] > want[1] : have[2] >= want[2];

  it.each([
    ["react", [19, 3, 1]],
    ["react-dom", [19, 3, 1]],
    ["@tanstack/react-query", [5, 104, 5]],
  ] as const)("%s ≥ %j", (name, want) => {
    expect(atLeast(floor(pkg.dependencies[name]), [...want])).toBe(true);
  });
});

// spec ui-i18n-en T-4 (ADR-0100): cổng `check:i18n` nằm trong `check:fe`, và mỗi kiểm tra của
// `scripts/check-fe-i18n.mjs` ĐỎ khi bị phá — chạy script thật trên một repo giả trong thư mục tạm.
// Mỗi case chạy script thật (formatjs + TypeScript) vài lần ⇒ nới timeout cho lúc chạy song song.
describe("check:i18n (scripts/check-fe-i18n.mjs)", { timeout: 60_000 }, () => {
  const repo = resolve(__dirname, "../../../..");
  const script = resolve(repo, "scripts/check-fe-i18n.mjs");
  const pkg = JSON.parse(readFileSync(resolve(__dirname, "../../package.json"), "utf8")) as {
    scripts: Record<string, string>;
  };
  let root = "";

  const run = (...args: string[]) =>
    spawnSync(process.execPath, [script, "--root", root, ...args], { encoding: "utf8" });
  const write = (rel: string, text: string) => {
    mkdirSync(dirname(resolve(root, rel)), { recursive: true });
    writeFileSync(resolve(root, rel), text);
  };
  const SRC = "services/ui-v2/src";
  const PAGE = `${SRC}/pages/Demo.tsx`;
  const EN = `${SRC}/i18n/en/shell.json`;
  const page = (extra = "") =>
    [
      'import { defineMessages, t } from "@/lib/i18n";',
      'const M = defineMessages({ hi: { id: "shell.demo.hi", defaultMessage: "Xin chào {name}", description: "Lời chào" } });',
      'export const legacy = "Chuỗi cứng cũ";',
      extra,
      "export const Demo = () => <p>{t(M.hi, { name: \"A\" })}</p>;",
    ].join("\n");

  beforeEach(() => {
    root = mkdtempSync(join(tmpdir(), "fe-i18n-test-"));
    for (const rel of ["scripts/fe-i18n-rules.json", "contracts/naming-map.json"]) {
      write(rel, readFileSync(resolve(repo, rel), "utf8"));
    }
    write(PAGE, page());
    write(EN, JSON.stringify({ "shell.demo.hi": "Hello {name}" }));
    expect(run("--update").status).toBe(0);
  });
  afterEach(() => rmSync(root, { recursive: true, force: true }));

  it("là một bước của check:fe, có lệnh i18n:extract", () => {
    expect(pkg.scripts["check:i18n"]).toBe("node ../../scripts/check-fe-i18n.mjs");
    expect(pkg.scripts["i18n:extract"]).toBe("node ../../scripts/check-fe-i18n.mjs --update");
    expect(pkg.scripts["check:fe"].split("&&").map((s) => s.trim())).toContain("npm run check:i18n");
  });

  it("cây sạch ⇒ exit 0; --selftest xanh", () => {
    expect(run().status).toBe(0);
    expect(run("--area", "shell").status).toBe(0);
    expect(run("--selftest").status).toBe(0);
  });

  it("(a) vi.json lệch kết quả extract ⇒ đỏ", () => {
    write(`${SRC}/i18n/vi.json`, "{}\n");
    expect(run().stdout).toMatch(/\(a\).*stale/);
    expect(run().status).toBe(1);
  });

  it("(b) thiếu khoá EN / thừa khoá / sai biến ICU / id sai nhóm ⇒ đỏ", () => {
    write(EN, JSON.stringify({}));
    expect(run().status).toBe(1);
    expect(run("--area", "shell").status).toBe(1);
    write(EN, JSON.stringify({ "shell.demo.hi": "Hello {name}", "shell.demo.extra": "x" }));
    expect(run().status).toBe(1);
    write(EN, JSON.stringify({ "shell.demo.hi": "Hello {who}" }));
    expect(run().stdout).toMatch(/structurally different/);
    write(EN, JSON.stringify({ "shell.demo.hi": "Hello {name}" }));
    write(`${SRC}/i18n/en/kb.json`, JSON.stringify({ "shell.demo.hi": "Hello {name}" }));
    expect(run().stdout).toMatch(/does not belong to area "kb"|duplicate id/);
  });

  it("(c) chuỗi cứng tăng / file mới có chuỗi ⇒ đỏ; i18n-ignore được miễn; giảm ⇒ STALE ở chế độ cây, xanh ở --area", () => {
    write(PAGE, page('export const more = "Thêm một chuỗi";'));
    expect(run().stdout).toMatch(/GREW 1 -> 2/);
    expect(run("--area", "shell").status).toBe(1);
    write(PAGE, page('export const more = "Thêm một chuỗi"; // i18n-ignore: dữ liệu mẫu'));
    expect(run().status).toBe(0);
    write(`${SRC}/lib/fresh.ts`, 'export const x = "Mới tinh";\n');
    expect(run().stdout).toMatch(/NEW 1/);
    rmSync(resolve(root, `${SRC}/lib/fresh.ts`));
    write(PAGE, page().replace('export const legacy = "Chuỗi cứng cũ";', ""));
    expect(run().stdout).toMatch(/STALE baseline 1 -> 0/);
    expect(run("--area", "shell").status).toBe(0);
  });

  it("(d) bản EN dùng từ cấm hoặc sai thuật ngữ glossary ⇒ đỏ", () => {
    write(EN, JSON.stringify({ "shell.demo.hi": "Hello {name}, agent" })); // naming-ignore: test fixture proving the glossary check rejects the banned term
    expect(run().stdout).toMatch(/\(d\).*banned term "agent"/); // naming-ignore: same fixture
    write(
      PAGE,
      page().replace('defaultMessage: "Xin chào {name}"', 'defaultMessage: "Ca làm của {name}"'),
    );
    expect(run("--update").status).toBe(0);
    write(EN, JSON.stringify({ "shell.demo.hi": "Run of {name}" }));
    expect(run().stdout).toMatch(/must use "Shift"/);
    write(EN, JSON.stringify({ "shell.demo.hi": "Shift of {name}" }));
    expect(run().status).toBe(0);
  });
});
