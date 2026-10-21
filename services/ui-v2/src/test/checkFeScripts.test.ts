import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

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
