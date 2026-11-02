// @vitest-environment node
import { readFileSync } from "fs";
import path from "path";
import { describe, expect, it } from "vitest";
import { assetFileNames } from "./buildAssetNames";

// #1749: worker pdf.js (`pdf.worker.min.mjs?url`) phải ra đuôi `.js`, vì nginx của image ui-v2
// trả `.mjs` là application/octet-stream ⇒ trình duyệt từ chối module script ⇒ mọi PDF "bị hỏng".
describe("assetFileNames (đuôi asset khi build)", () => {
  it("đổi asset .mjs (worker pdf.js) sang .js", () => {
    expect(assetFileNames({ names: ["pdf.worker.min.mjs"] })).toBe("assets/[name]-[hash].js");
    expect(assetFileNames({ name: "pdf.worker.min.mjs" })).toBe("assets/[name]-[hash].js");
  });

  it("giữ nguyên đuôi của asset khác (css, svg, font…)", () => {
    for (const n of ["index.css", "logo.svg", "font.woff2", "x.png"]) {
      expect(assetFileNames({ names: [n] })).toBe("assets/[name]-[hash][extname]");
    }
  });

  it("vite.config.ts nối hàm này vào build.rollupOptions.output.assetFileNames", () => {
    const src = readFileSync(path.resolve(__dirname, "../../vite.config.ts"), "utf8");
    expect(src).toMatch(/import \{ assetFileNames \} from "\.\/src\/lib\/buildAssetNames"/);
    expect(src).toMatch(/output:\s*\{[^}]*\bassetFileNames,/s);
  });
});
