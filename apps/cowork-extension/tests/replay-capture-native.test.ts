/**
 * `capture_page` over native messaging (spec cowork-sheet-row-enrich R-18,
 * contract H12 §3–4): the page's bytes go out as ordered `replay.chunk` bodies
 * of at most CAPTURE_CHUNK_BYTES, and the outcome names them (`capture`) with
 * their size and SHA-256 — never a `download`.
 *
 * Driven through `replay()` against `fakePageProtocol`, so the in-page
 * expression, the piece reads and the release are the real code.
 */
import { createHash } from "node:crypto";

import { describe, expect, it } from "vitest";

import { MAX_CAPTURE_BYTES } from "../src/capture";
import { CAPTURE_CHUNK_BYTES, type CaptureChunk, READ_PIECE_UNITS, base64 } from "../src/capture-native";
import { ENVELOPE_VERSION, extensionMessage } from "../src/native";
import { replay } from "../src/replay";
import type { Step } from "../src/steps";
import { fakeCdp, page } from "./fake-cdp";
import { fakePageProtocol } from "./fake-page";

const HREF = "https://www.example.test/story.php?story_fbid=123&id=9";
const line = (href: string) => `<!--cowork:captured-url ${href} -->\n`;
const LINE_BYTES = Buffer.byteLength(line(HREF));

/** A session whose page is `html` at `href`, with a capture sink. */
function setup(html: string, href = HREF) {
  const protocol = fakePageProtocol(html, href);
  const cdp = fakeCdp({ evaluate: page({}) });
  const send = cdp.send.bind(cdp);
  cdp.send = async (method, params) => protocol.answer(method, params) ?? send(method, params);
  const chunks: CaptureChunk[] = [];
  return { cdp, protocol, chunks, sink: (chunk: CaptureChunk) => chunks.push(chunk) };
}

const STEPS: Step[] = [{ seq: 0, action: "capture_page" }];

/** The bytes the chunks carry, joined in order. */
const joined = (chunks: CaptureChunk[]) => Buffer.concat(chunks.map((c) => Buffer.from(c.data, "base64")));
const sha = (bytes: Buffer) => createHash("sha256").update(bytes).digest("hex");

async function capture(html: string, href = HREF, steps: Step[] = STEPS) {
  const run = setup(html, href);
  const outcome = await replay(run.cdp, { steps, captureChunks: run.sink });
  return { ...run, outcome };
}

describe("capture_page with capture: native", () => {
  it("sends the same bytes the download path saves, and names them in `capture`", async () => {
    const html = "<html><body>19 lượt chia sẻ</body></html>";
    const { outcome, chunks, cdp, protocol } = await capture(html);
    const bytes = Buffer.from(`${line(HREF)}${html}`, "utf8");
    expect(chunks).toEqual([{ index: 0, total: 1, data: bytes.toString("base64") }]);
    // RED when the outcome carries `download` or misses `capture`.
    expect(outcome).toEqual({
      status: "success",
      capture: { filename: "page.html", bytes: bytes.length, sha256: sha(bytes), chunks: 1 },
      steps_run: 1,
      steps_skipped: 0,
    });
    expect(outcome).not.toHaveProperty("download", expect.anything());
    // No `<a download>`, no Blob URL: nothing for Chrome Downloads to write.
    const expressions = cdp.sent.map((call) => String(call.params?.expression ?? ""));
    expect(expressions.some((e) => e.includes("link.download") || e.includes("createObjectURL"))).toBe(false);
    expect(protocol.released).toEqual(["obj-1"]);
  });

  it("names the step's own filename", async () => {
    const { outcome } = await capture("<html></html>", HREF, [{ seq: 0, action: "capture_page", filename: "r5.html" }]);
    expect(outcome).toMatchObject({ status: "success", capture: { filename: "r5.html" } });
  });

  it("sends exactly CAPTURE_CHUNK_BYTES as one chunk", async () => {
    // RED when the bound is exclusive (an extra empty chunk) or the size is off.
    const { chunks, outcome } = await capture("x".repeat(CAPTURE_CHUNK_BYTES - LINE_BYTES));
    expect(CAPTURE_CHUNK_BYTES).toBe(716_800);
    expect(chunks).toHaveLength(1);
    expect(Buffer.from(chunks[0].data, "base64").length).toBe(CAPTURE_CHUNK_BYTES);
    expect(outcome).toMatchObject({ capture: { bytes: CAPTURE_CHUNK_BYTES, chunks: 1 } });
  });

  it("fails page_unreachable on the browser's network error page and sends no chunk (R-20)", async () => {
    // RED when the error page is sent: the host uploads it and the server reads
    // "no data" — the wrong cause for a page that never opened.
    const { chunks, outcome, protocol } = await capture("<html>ERR_TIMED_OUT</html>", "chrome-error://chromewebdata/");
    expect(outcome).toEqual({ status: "failed", reason: "step_0_page_unreachable", failed_step_seq: 0 });
    expect(chunks).toEqual([]);
    expect(protocol.calls.filter((call) => call.args.length === 2)).toEqual([]);   // nothing read
    expect(protocol.released).toEqual(["obj-1"]);
  });

  it("sends one byte over CAPTURE_CHUNK_BYTES as two ordered chunks", async () => {
    const { chunks, outcome } = await capture("x".repeat(CAPTURE_CHUNK_BYTES - LINE_BYTES + 1));
    expect(chunks.map((c) => [c.index, c.total, Buffer.from(c.data, "base64").length])).toEqual([
      [0, 2, CAPTURE_CHUNK_BYTES],
      [1, 2, 1],
    ]);
    expect(outcome).toMatchObject({ capture: { bytes: CAPTURE_CHUNK_BYTES + 1, chunks: 2 } });
  });

  it("sends an empty page as one chunk with data \"\"", async () => {
    const { chunks, outcome } = await capture("", "about:blank");
    expect(chunks).toEqual([{ index: 0, total: 1, data: "" }]);
    expect(outcome).toMatchObject({ capture: { bytes: 0, chunks: 1, sha256: sha(Buffer.alloc(0)) } });
  });

  it("cuts by bytes, so a multi-byte character split across chunks keeps the bytes exact", async () => {
    // "đ" is 2 bytes: its first byte is the last of chunk 0, its second the first of chunk 1.
    const html = `${"x".repeat(CAPTURE_CHUNK_BYTES - LINE_BYTES - 1)}đ${"y".repeat(10)}`;
    const { chunks, outcome } = await capture(html);
    const expected = Buffer.from(`${line(HREF)}${html}`, "utf8");
    expect(Buffer.from(chunks[0].data, "base64").length).toBe(CAPTURE_CHUNK_BYTES);
    expect(joined(chunks).equals(expected)).toBe(true);
    expect(outcome).toMatchObject({ capture: { bytes: expected.length, sha256: sha(expected), chunks: 2 } });
  });

  it("writes a lone surrogate as U+FFFD (toWellFormed)", async () => {
    const { chunks } = await capture("a\uD800b");
    expect(joined(chunks).toString("utf8")).toBe(`${line(HREF)}a�b`);
  });

  it("reads the page in pieces without splitting a surrogate pair between two answers", async () => {
    // The pair sits on the READ_PIECE_UNITS boundary. RED when a piece may end
    // on a high surrogate: the transport turns each half into U+FFFD.
    const lead = READ_PIECE_UNITS - line(HREF).length - 1;
    const html = `${"a".repeat(lead)}😀${"b".repeat(5)}`;
    const { chunks, protocol } = await capture(html);
    expect(joined(chunks).toString("utf8")).toBe(`${line(HREF)}${html}`);
    expect(protocol.calls.filter((call) => call.args.length === 2)).toHaveLength(2);
  });

  it("hashes the full bytes: sha256 is the lowercase hex of what the chunks carry", async () => {
    const html = `${"đ".repeat(CAPTURE_CHUNK_BYTES)}`;
    const { chunks, outcome } = await capture(html);
    const bytes = joined(chunks);
    expect(chunks.map((c) => c.index)).toEqual([0, 1, 2]);
    expect(chunks.every((c) => c.total === 3)).toBe(true);
    expect(outcome).toMatchObject({ capture: { bytes: bytes.length, sha256: sha(bytes), chunks: 3 } });
    expect((outcome as { capture: { sha256: string } }).capture.sha256).toMatch(/^[0-9a-f]{64}$/);
  });

  it("sends a page of exactly MAX_CAPTURE_BYTES", async () => {
    const { chunks, outcome } = await capture("x".repeat(MAX_CAPTURE_BYTES - LINE_BYTES));
    expect(chunks).toHaveLength(Math.ceil(MAX_CAPTURE_BYTES / CAPTURE_CHUNK_BYTES));
    expect(outcome).toMatchObject({ status: "success", capture: { bytes: MAX_CAPTURE_BYTES } });
  });

  it("refuses a page over MAX_CAPTURE_BYTES and sends no chunk", async () => {
    // RED when the cap goes: a 12 MiB+ page would stream into the host.
    const { chunks, outcome, protocol } = await capture("x".repeat(MAX_CAPTURE_BYTES - LINE_BYTES + 1));
    expect(outcome).toEqual({ status: "failed", reason: "step_0_capture_too_large", failed_step_seq: 0 });
    expect(chunks).toEqual([]);
    // The page's own measure refuses it: not one piece of the 12 MiB is read.
    expect(protocol.calls.filter((call) => call.args.length === 2)).toEqual([]);
    expect(protocol.released).toEqual(["obj-1"]);
  });

  it("ends with one artifact: a capture after a download replaces it, never both", async () => {
    // RED when the outcome keeps both (H12 §4: one of download | capture | result).
    const run = setup("<html></html>");
    const completed = { id: 9, path: "/Users/an/Downloads/a.xlsx", bytes: 10 };
    const outcome = await replay(run.cdp, {
      steps: [{ seq: 0, action: "download" }, { seq: 1, action: "capture_page" }],
      downloads: { waitForCompleted: async () => completed },
      captureChunks: run.sink,
    });
    expect(outcome).toMatchObject({ status: "success", capture: { chunks: 1 } });
    expect(outcome).not.toHaveProperty("download");
  });

  it("needs no download watcher", async () => {
    // RED when native mode still demands the watcher (`download_watcher_missing`).
    const { outcome } = await capture("<html></html>");
    expect(outcome).toMatchObject({ status: "success" });
  });

  it("keeps a frame of one full chunk under the 1 MiB native-messaging limit", () => {
    const data = base64(new Uint8Array(CAPTURE_CHUNK_BYTES).fill(0xff));
    const frame = extensionMessage("replay.chunk", "nm_0123456789abcdef", { index: 17, total: 18, data });
    expect(frame).toMatchObject({ v: ENVELOPE_VERSION, type: "replay.chunk" });
    expect(data).toMatch(/^[A-Za-z0-9+/]+=*$/);
    expect(data.length).toBe(955_736);
    expect(Buffer.byteLength(JSON.stringify(frame))).toBeLessThan(1024 * 1024);
  });
});
