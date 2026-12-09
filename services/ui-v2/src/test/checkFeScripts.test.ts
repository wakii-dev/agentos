import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { pathToFileURL } from "node:url";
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

// spec ui-i18n-en Rev 2 / R-10 (ADR-0100 "Build-time compilation"): bước build biên dịch catalog
// (scripts/build-fe-i18n.mjs) và cổng bundle (scripts/check-fe-bundle-i18n.mjs) ĐỎ khi bị phá.
// Chạy script thật trong tiến trình node riêng (như các khối trên), trên thư mục ui giả.
describe("i18n build (scripts/build-fe-i18n.mjs + check-fe-bundle-i18n.mjs)", { timeout: 60_000 }, () => {
  const repo = resolve(__dirname, "../../../..");
  const ui = resolve(__dirname, "../..");
  const buildScript = resolve(repo, "scripts/build-fe-i18n.mjs");
  const bundleScript = resolve(repo, "scripts/check-fe-bundle-i18n.mjs");
  const pkg = JSON.parse(readFileSync(resolve(ui, "package.json"), "utf8")) as { scripts: Record<string, string> };
  let root = "";
  const write = (rel: string, text: string) => {
    mkdirSync(dirname(resolve(root, rel)), { recursive: true });
    writeFileSync(resolve(root, rel), text);
  };
  /** Chạy `body` (ESM, có sẵn `b` = module build-fe-i18n, `root`) ⇒ { status, out, err }. */
  const node = (body: string) => {
    const code = `import * as b from ${JSON.stringify(pathToFileURL(buildScript).href)};\nconst root = ${JSON.stringify(root)};\n${body}`;
    const r = spawnSync(process.execPath, ["--input-type=module", "-e", code], { encoding: "utf8" });
    return { status: r.status, out: r.stdout.trim(), err: r.stderr };
  };
  const VI = {
    "shell.b.title": { defaultMessage: "Tiêu đề trang tổng quan", description: "Tiêu đề chính của trang demo" },
    "shell.a.count": { defaultMessage: "Có {n, plural, other {# mục}} — <b>đậm</b>", description: "Đếm số mục trên trang" },
  };
  const EN = { "shell.b.title": "Overview page title", "shell.a.count": "{n, plural, other {# items}} — <b>bold</b>" };

  beforeEach(() => {
    root = mkdtempSync(join(tmpdir(), "fe-i18n-build-"));
    write("src/i18n/vi.json", JSON.stringify(VI));
    write("src/i18n/en/shell.json", JSON.stringify(EN));
  });
  afterEach(() => rmSync(root, { recursive: true, force: true }));

  it("build chạy cổng bundle; có lệnh i18n:compile", () => {
    expect(pkg.scripts.build.split("&&").map((s) => s.trim())).toEqual(["tsc -b", "vite build", "npm run check:bundle-i18n"]);
    expect(pkg.scripts["check:bundle-i18n"]).toBe("node ../../scripts/check-fe-bundle-i18n.mjs");
    expect(pkg.scripts["i18n:compile"]).toBe("node ../../scripts/build-fe-i18n.mjs");
  });

  it("catalog = mảng AST theo thứ tự id đã sắp, đúng như `formatjs compile --ast`", () => {
    const r = node("const c = b.compileCatalogs(root); console.log(JSON.stringify({ ids: c.ids, id: c.buildId.get('shell.b.title'), en: c.en, mod: b.catalogModule('X', c.vi).slice(0, 60) }));");
    expect(r.status, r.err).toBe(0);
    const c = JSON.parse(r.out) as { ids: string[]; id: string; en: unknown[]; mod: string };
    expect(c.ids).toEqual(["shell.a.count", "shell.b.title"]);
    expect(c.id).toBe("1");
    const cli = spawnSync(resolve(ui, "node_modules/.bin/formatjs"), [
      "compile", join(root, "src/i18n/en/shell.json"), "--ast", "--format", "simple",
    ], { encoding: "utf8" });
    expect(cli.status).toBe(0);
    const ast = JSON.parse(cli.stdout) as Record<string, unknown>;
    expect(c.en).toEqual([ast["shell.a.count"], ast["shell.b.title"]]);
    expect(c.mod).toMatch(/^export const X = \/\*#__PURE__\*\/ JSON\.parse\(/);
  });

  it("thiếu / thừa khoá EN, lỗi cú pháp ICU ⇒ ném lỗi (không catalog dở)", () => {
    const compile = () => node("b.compileCatalogs(root);");
    write("src/i18n/en/shell.json", JSON.stringify({ "shell.b.title": "x" }));
    expect(compile().err).toMatch(/missing 1/);
    write("src/i18n/en/shell.json", JSON.stringify({ ...EN, "shell.c.extra": "x" }));
    expect(compile().err).toMatch(/extra 1/);
    write("src/i18n/en/shell.json", JSON.stringify({ ...EN, "shell.b.title": "Broken {" }));
    expect(compile().err).toMatch(/ICU parse error/);
    expect(compile().status).not.toBe(0);
  });

  it("overrideIdFn: id → build id; descriptor không có trong vi.json hoặc vi.json cũ ⇒ ném lỗi", () => {
    const call = (args: string) => node(`const c = b.compileCatalogs(root); const fn = b.makeOverrideIdFn(c.viText, c.buildId); console.log(fn(${args}));`);
    expect(call('"shell.b.title", "Tiêu đề trang tổng quan", "x", "a.tsx"').out).toBe("1");
    expect(call('"shell.z.unknown", "Gì đó", "x", "a.tsx"').err).toMatch(/not in src\/i18n\/vi\.json/);
    expect(call('"shell.b.title", "Tiêu đề đã sửa", "x", "a.tsx"').err).toMatch(/stale/);
    expect(call('undefined, "Gì đó", "x", "a.tsx"').err).toMatch(/without an id/);
  });

  it("nạp catalog i18n khi đường dẫn module dùng dấu phân cách Windows", () => {
    const r = node(`
      const [, catalogs] = b.i18nBuildPlugins(() => null, root);
      const base = root.replaceAll("/", String.fromCharCode(92));
      const slash = String.fromCharCode(92);
      console.log(JSON.stringify(["vi", "en"].map((locale) =>
        catalogs.load([base, "src", "i18n", locale + "Messages.ts?import"].join(slash))
      )));
    `);
    expect(r.status, r.err).toBe(0);
    const [vi, en] = JSON.parse(r.out) as string[];
    expect(vi).toMatch(/^export const VI_MESSAGES/);
    expect(en).toMatch(/^export const EN_MESSAGES/);
  });

  it("cổng bundle: bundle sạch ⇒ 0; id đọc được / description / chữ vi trong code / thiếu catalog ⇒ đỏ", () => {
    const assets = join(root, "dist/assets");
    const main = 'const M={title:{id:"1"},count:{id:"0"}};export{M};';
    const r = node(`import { mkdirSync, writeFileSync } from "node:fs"; const c = b.compileCatalogs(root);
      mkdirSync(${JSON.stringify(assets)}, { recursive: true });
      writeFileSync(${JSON.stringify(join(assets, "i18n-vi-abc.js"))}, b.catalogModule("VI_MESSAGES", c.vi));
      writeFileSync(${JSON.stringify(join(assets, "enMessages-abc.js"))}, b.catalogModule("EN_MESSAGES", c.en));`);
    expect(r.status, r.err).toBe(0);
    const setMain = (extra = "") => writeFileSync(join(assets, "index-abc.js"), main + extra);
    const run = () => spawnSync(process.execPath, [bundleScript, "--dist", join(root, "dist"), "--ui", root], { encoding: "utf8" });
    setMain();
    const clean = run();
    expect(clean.status, clean.stdout).toBe(0);
    expect(clean.stdout).toMatch(/sample vi text \(only in the vi catalog\): "Tiêu đề trang tổng quan"/);
    setMain('const x="shell.b.title";');
    expect(run().stdout).toMatch(/\(a\) index-abc\.js: 1 readable id/);
    setMain('const x="Tiêu đề chính của trang demo";');
    expect(run().stdout).toMatch(/\(b\)/);
    setMain('const x="Ti\\u00eau \\u0111\\u1ec1 trang t\\u1ed5ng quan";');
    expect(run().stdout).toMatch(/\(c\) index-abc\.js/);
    setMain('const d={id:"0",defaultMessage:"x"};');
    expect(run().stdout).toMatch(/\(d\)/);
    setMain("const d={description:'y'};");
    expect(run().stdout).toMatch(/\(d\)/);
    // Chuỗi rỗng không mang chữ nguồn — mã thư viện (pdf.js) có `description:""` (#1747).
    setMain('a.setAttribute("data-l10n-args",JSON.stringify({description:""}));const e={defaultMessage:\'\',description:``};');
    const vendor = run();
    expect(vendor.status, vendor.stdout).toBe(0);
    setMain();
    rmSync(join(assets, "i18n-vi-abc.js"));
    const broken = run();
    expect(broken.stdout).toMatch(/\(e\)/);
    expect(broken.status).toBe(1);
  });
});
