/**
 * Offline self-test of the `i18n-en` lane's scanner (`helpers/i18nScan.ts`) — project
 * `i18n-en-selftest`, no cluster, no login: `page.setContent` only. The lane depends on it,
 * so a scanner that silently stopped seeing Vietnamese fails here before a real run can
 * "pass" on EKS.
 */
import { expect, test } from "@playwright/test";
import {
  EN_ALLOWLIST, SCAN_ROOTS, allowlistHits, collectUiText, msg, stripAllowed, vietnameseOffenders,
} from "./helpers/i18nScan";

test("VI_CHAR_RE: letters with diacritics are Vietnamese, plain ASCII is not", () => {
  const chunk = (text: string) => [{ text, where: "t" }];
  for (const vi of ["Cài đặt", "Đăng nhập", "ơ", "ư", "ỹ", "Ạ", "Nhật ký"]) {
    expect(vietnameseOffenders(chunk(vi), []), vi).toHaveLength(1);
  }
  for (const en of ["Settings", "Run a workflow", "12/10/2026 09:30", "AgentOS — ok", "naïve café"]) {
    // "naïve"/"café": ï/é — é IS in the set (Vietnamese uses it), ï is not.
    const hits = vietnameseOffenders(chunk(en), []);
    expect(hits.length, en).toBe(en.includes("é") ? 1 : 0);
  }
});

test("allowlist removes only the exact token, the rest of the chunk is still judged", () => {
  expect(vietnameseOffenders([{ text: "Asking Tím…", where: "t" }])).toEqual([]);
  expect(vietnameseOffenders([{ text: "Long Châu · Policy Q&A", where: "t" }])).toEqual([]);
  expect(vietnameseOffenders([{ text: "Hỏi Tím", where: "t" }])).toHaveLength(1);
  expect(stripAllowed("Ask Tím", EN_ALLOWLIST)).not.toContain("í");
  expect(allowlistHits([{ text: "Ask Tím" }, { text: "x" }].map((c) => ({ ...c, where: "t" })), EN_ALLOWLIST))
    .toEqual(["Tím"]);
});

test("offenders are de-duplicated, trimmed, truncated and capped", () => {
  const long = `Đ${"a".repeat(300)}`;
  const out = vietnameseOffenders([
    { text: "  Cài   đặt ", where: "main" }, { text: "Cài đặt", where: "main" },
    { text: long, where: "main" }, { text: "Nhật ký", where: "aside" },
  ], EN_ALLOWLIST, 2);
  expect(out).toEqual([
    { where: "main", snippet: "Cài đặt" },
    { where: "main", snippet: `${long.slice(0, 120)}…` },
  ]);
});

test("msg fails loud on a missing id", () => {
  expect(msg({ a: "A" }, "a")).toBe("A");
  expect(() => msg({}, "nav.gone")).toThrow(/nav\.gone/);
});

test("collectUiText: visible copy + attributes, minus user-content, hidden and non-root", async ({ page }) => {
  await page.setContent(`
    <header>Ngoài vùng quét</header>
    <aside><nav aria-label="Điều hướng chính"><a href="/x">Cài đặt</a></nav></aside>
    <main>
      <h1>Settings</h1>
      <h2 data-i18n="user-content">Quy trình của tôi <b>Đối soát</b></h2>
      <p hidden>Ẩn hidden</p>
      <p style="display:none">Ẩn display</p>
      <span aria-hidden="true">Ẩn aria</span>
      <input placeholder="Tìm kiếm" />
      <button title="Lưu" data-i18n="user-content">x</button>
      <select><option>Tiếng Việt</option><option>English</option></select>
      <script>var s = "Mã";</script>
      <div role="dialog"><p>Hộp thoại lồng</p></div>
    </main>
    <div role="dialog"><p>Hộp thoại ngoài</p></div>
  `);
  const chunks = await page.evaluate(collectUiText, SCAN_ROOTS);
  const texts = chunks.map((c) => c.text.trim());
  expect(texts).toEqual(expect.arrayContaining([
    "Điều hướng chính", "Cài đặt", "Settings", "Tìm kiếm", "Tiếng Việt", "English",
    "Hộp thoại lồng", "Hộp thoại ngoài",
  ]));
  for (const gone of ["Ngoài vùng quét", "Quy trình của tôi", "Đối soát", "Ẩn hidden", "Ẩn display",
    "Ẩn aria", "Lưu", "var s = \"Mã\";"]) {
    expect(texts, gone).not.toContain(gone);
  }
  // The nested dialog is walked once (through main), not twice.
  expect(texts.filter((t) => t === "Hộp thoại lồng")).toHaveLength(1);
  const off = vietnameseOffenders(chunks).map((o) => o.snippet);
  expect(off).not.toContain("Settings");
  expect(off).toContain("Cài đặt");
});
