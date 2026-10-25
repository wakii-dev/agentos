/**
 * Scenario D — native capture (spec cowork-sheet-row-enrich Rev 7 R-17/R-18,
 * contract H12 in docs/_handoff/cowork-sheet-row-enrich-o1c.md).
 *
 * Drives the PRODUCTION service worker (`src/sw.ts`, via the harness's fake
 * native port) with `replay.start {tab:"dedicated", capture:"native"}` against
 * a real local page larger than 1.5 MB, and checks, as the host would:
 *
 * * every `replay.chunk` carries the start id, index 0..total-1 in order, a
 *   constant total, and each frame's JSON is under the 1 MiB native limit;
 * * the reassembled bytes match `replay.done.capture` (sha256, bytes, chunks);
 * * the first line is the O1 `captured-url` line with `--` written `-%2D`;
 * * multi-byte UTF-8 and emoji survive, including one cut by a chunk boundary;
 * * `replay.done` has no `download`, and no download was created at all;
 * * the job window was born minimized and is gone after `replay.done`.
 *
 * Run through scripts/e2e/device_browser_e2e.sh (called from browser-e2e.mjs).
 */
import { createHash } from "node:crypto";
import { readdir } from "node:fs/promises";
import { createServer } from "node:http";
import { TextDecoder } from "node:util";

const CHUNK_BYTES = 716_800; // H12 §3
const MIB = 1_048_576;
const MARKER = "e2e-dev-native-capture-marker";
/** Vietnamese text: 2- and 3-byte UTF-8 sequences. */
const VIETNAMESE = "Tiếng Việt có dấu: ắ ằ ẳ ẵ ặ ơ ư đ — bài viết dài";
const EMOJI = "😀";
/**
 * A 6-byte unit (4-byte emoji + 2 ASCII). 716 800 mod 6 = 4, so the first three
 * chunk boundaries fall on three different offsets of the same parity inside a
 * unit; whatever the run's starting offset, at least one boundary lands INSIDE
 * an emoji. That is what makes "an emoji near a chunk boundary" a certainty
 * rather than luck; the test then proves it from the bytes.
 */
const UNIT = `${EMOJI}ab`;
const UNITS = 420_000; // 2 520 000 bytes ⇒ 4 chunks
/** The URL path has `--` and `---` to exercise the %2D rewrite (H12 §3). */
const PAGE_PATH = "/bai--viet---dai";

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function nativePage() {
  const body = UNIT.repeat(UNITS);
  const html = `<!doctype html><html lang="vi"><head><meta charset="utf-8">
<title>Bài viết rất dài</title></head><body><p id="m">${MARKER}</p>
<p>${VIETNAMESE}</p><div id="big">${body}</div><p>${MARKER}-end</p></body></html>`;
  return createServer((req, res) => {
    if (new URL(req.url, "http://127.0.0.1").pathname === PAGE_PATH) {
      res.writeHead(200, { "content-type": "text/html; charset=utf-8" });
      res.end(html);
      return;
    }
    res.writeHead(404);
    res.end("not found");
  });
}

/** Byte offsets (boundaries) that fall inside a 4-byte UTF-8 sequence. */
function emojiCuts(bytes, total) {
  const cuts = [];
  for (let k = 1; k < total; k += 1) {
    const at = k * CHUNK_BYTES;
    // Walk back to the lead byte of the sequence the boundary byte belongs to.
    let lead = at;
    while (lead > 0 && (bytes[lead] & 0xc0) === 0x80) lead -= 1;
    if (lead < at && (bytes[lead] & 0xf8) === 0xf0) cuts.push({ boundary: at, into: at - lead });
  }
  return cuts;
}

/**
 * @param {object} args
 * @param {import("playwright").BrowserContext} args.context
 * @param {import("playwright").Worker} args.worker
 * @param {(name: string, ok: boolean, detail?: string) => boolean} args.check
 * @param {string} args.downloadsDir the browser's --download-default-directory
 */
export async function runNativeCaptureScenario({ context, worker, check, downloadsDir }) {
  const server = nativePage();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const url = `${base}${PAGE_PATH}`;
  console.log(`\n\u001b[2m── Scenario D (native capture) · ${url}\u001b[0m`);
  const h = (fn, arg) => worker.evaluate(fn, arg);
  const id = "e2e-native-capture-1";
  const filename = "e2e-dev-native.html";

  try {
    const dirBefore = await readdir(downloadsDir);
    const before = await h(async () => {
      const hs = globalThis.__coworkHarness;
      return {
        frames: hs.host.frames.length,
        created: hs.downloadsCreated.length,
        items: (await chrome.downloads.search({})).length,
        windows: hs.windowsCreated.length,
        createArgs: hs.windowCreateArgs.length,
        removed: hs.windowsRemoved.length,
      };
    });
    let playwrightDownloads = 0;
    const onDownload = () => { playwrightDownloads += 1; };
    const onPage = (p) => p.on("download", onDownload);
    context.on("page", onPage);
    for (const p of context.pages()) p.on("download", onDownload);

    await h((frame) => globalThis.__coworkHarness.host.send(frame), {
      v: 1, id, type: "replay.start", tab: "dedicated", capture: "native",
      steps: [{ seq: 1, action: "navigate", url },
              { seq: 2, action: "capture_page", filename }],
    });

    // While the job runs: what Chrome itself says about the job window.
    const liveStates = [];
    let done = null;
    const deadline = Date.now() + 90_000;
    while (Date.now() < deadline) {
      const snap = await h(async ([want, from, born]) => {
        const hs = globalThis.__coworkHarness;
        const doneFrame = hs.host.frames.slice(from)
          .find((f) => f.id === want && f.type === "replay.done");
        const mine = hs.windowsCreated.slice(born).at(-1);
        let state = null;
        if (mine?.id !== undefined && !doneFrame) {
          try { state = (await chrome.windows.get(mine.id)).state; } catch { state = "gone"; }
        }
        return { done: doneFrame ?? null, state };
      }, [id, before.frames, before.windows]);
      if (snap.state && snap.state !== "gone") liveStates.push({ t: Date.now(), state: snap.state });
      if (snap.done) { done = snap.done; break; }
      await sleep(100);
    }
    context.off("page", onPage);

    const after = await h(async (from) => {
      const hs = globalThis.__coworkHarness;
      return {
        frames: hs.host.frames.slice(from),
        created: hs.downloadsCreated.length,
        items: (await chrome.downloads.search({})).length,
        windowsCreated: hs.windowsCreated,
        windowsRemoved: hs.windowsRemoved,
        createArgs: hs.windowCreateArgs,
      };
    }, before.frames);

    check("D: replay.start capture:\"native\" ⇒ replay.done success",
          done?.status === "success" && done?.steps_run === 2,
          JSON.stringify(done ?? "(no replay.done in 90 s)").slice(0, 300));

    const chunks = after.frames.filter((f) => f.type === "replay.chunk");
    const doneAt = after.frames.findIndex((f) => f.id === id && f.type === "replay.done");
    const lastChunkAt = after.frames.findLastIndex((f) => f.type === "replay.chunk");
    const total = chunks[0]?.total;
    const sizes = chunks.map((f) => Buffer.byteLength(JSON.stringify(f)));
    check("D: mọi replay.chunk mang id của replay.start, index 0..total-1 đúng thứ tự, total không đổi",
          chunks.length >= 3 && chunks.length === total
          && chunks.every((f, i) => f.id === id && f.index === i && f.total === total
                          && typeof f.data === "string" && f.v === 1),
          `chunks=${chunks.length} total=${total} ids=${[...new Set(chunks.map((f) => f.id))]}`);
    check("D: mọi mảnh gửi TRƯỚC replay.done",
          doneAt >= 0 && lastChunkAt >= 0 && lastChunkAt < doneAt,
          `last chunk @${lastChunkAt} · done @${doneAt}`);
    check("D: mỗi khung JSON < 1 MiB (giới hạn native)",
          sizes.length > 0 && sizes.every((n) => n < MIB),
          `frame bytes ${sizes.join(", ")} (max ${Math.max(...sizes)} < ${MIB})`);

    const parts = chunks.map((f) => Buffer.from(f.data, "base64"));
    const strictB64 = chunks.every((f, i) => parts[i].toString("base64") === f.data);
    const bytes = Buffer.concat(parts);
    const sha = createHash("sha256").update(bytes).digest("hex");
    const cap = done?.capture;
    check("D: base64 chuẩn có padding; mỗi mảnh ≤ 716 800 byte, chỉ mảnh cuối được ngắn hơn",
          strictB64 && parts.every((p, i) => (i < parts.length - 1 ? p.length === CHUNK_BYTES
                                                                   : p.length <= CHUNK_BYTES && p.length > 0)),
          `decoded sizes ${parts.map((p) => p.length).join(", ")}`);
    check("D: done.capture khớp bytes ghép lại (sha256, bytes, chunks == total), filename của bước",
          cap?.sha256 === sha && cap?.bytes === bytes.length && cap?.chunks === total
          && cap?.filename === filename && /^[0-9a-f]{64}$/.test(cap?.sha256 ?? ""),
          `capture=${JSON.stringify(cap)} · computed sha=${sha.slice(0, 16)}… bytes=${bytes.length}`);
    check("D: replay.done KHÔNG có khoá download",
          done !== null && !("download" in done) && !("result" in done),
          `keys=${done ? Object.keys(done).join(",") : "-"}`);

    const expectedHref = `${base}/bai%2D-viet%2D%2D-dai`;
    const firstLine = `<!--cowork:captured-url ${expectedHref} -->\n`;
    const headOk = bytes.subarray(0, Buffer.byteLength(firstLine)).toString("utf-8") === firstLine;
    check("D: dòng đầu đúng y hệt `<!--cowork:captured-url <href, -- ⇒ -%2D> -->\\n`",
          headOk, JSON.stringify(bytes.subarray(0, 120).toString("utf-8").split("\n")[0]));

    let text = null;
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      text = null;
    }
    const emojiCount = text === null ? 0 : text.split(EMOJI).length - 1;
    check("D: HTML giải mã UTF-8 chặt (fatal), không có U+FFFD, tiếng Việt + marker nguyên vẹn",
          text !== null && !text.includes("�") && text.includes(VIETNAMESE)
          && text.includes(MARKER) && text.includes(`${MARKER}-end`),
          text === null ? "UTF-8 KHÔNG hợp lệ" : `${text.length} UTF-16 units`);
    check(`D: đủ ${UNITS} emoji, không mất cái nào`,
          emojiCount === UNITS && text.includes(UNIT.repeat(UNITS)), `emoji=${emojiCount}`);
    const cuts = emojiCuts(bytes, total ?? 0);
    check("D: ít nhất một ranh giới mảnh cắt NGANG một emoji (4 byte) và nó vẫn nguyên sau khi ghép",
          cuts.length >= 1 && emojiCount === UNITS,
          cuts.map((c) => `@${c.boundary} (+${c.into})`).join(", ") || "không có");

    const dirAfter = await readdir(downloadsDir);
    const newFiles = dirAfter.filter((f) => !dirBefore.includes(f));
    check("D: không có tệp mới trong thư mục tải của trình duyệt",
          newFiles.length === 0, `mới: ${newFiles.join(",") || "không"}`);
    check("D: không tạo chrome.downloads item nào (onCreated + search)",
          after.created === before.created && after.items === before.items
          && playwrightDownloads === 0,
          `onCreated +${after.created - before.created} · search ${before.items}→${after.items} · playwright download events ${playwrightDownloads}`);

    const born = after.windowsCreated.slice(before.windows);
    const jobWindow = born.at(-1);
    const asked = after.createArgs.slice(before.createArgs);
    check("D: đúng MỘT cửa sổ job, production gọi windows.create với state:\"minimized\"",
          born.length === 1 && asked.length === 1 && asked[0]?.state === "minimized"
          && !("focused" in asked[0]),
          `create(${JSON.stringify(asked)}) · onCreated ${JSON.stringify(born)}`);
    // Chrome on macOS reports `normal` for ~200 ms after a minimized create,
    // then `minimized` (measured with a direct probe). So: it must reach
    // `minimized` within 1 s of the first sample and never leave it after.
    const firstMin = liveStates.findIndex((s) => s.state === "minimized");
    const t0 = liveStates[0]?.t ?? 0;
    check("D: trong lúc job chạy, chrome.windows.get báo cửa sổ job minimized (≤ 1 s) và giữ nguyên",
          firstMin >= 0 && liveStates[firstMin].t - t0 <= 1_000
          && liveStates.slice(firstMin).every((s) => s.state === "minimized"),
          `${liveStates.length} mẫu: ${liveStates.map((s) => `${s.state}@+${s.t - t0}ms`)
            .filter((x, i, a) => i === 0 || x.split("@")[0] !== a[i - 1].split("@")[0]).join(" → ")}`);
    // `detach` closes the window right before `replay.done` is sent; allow the
    // removal event a moment to arrive.
    let removed = after.windowsRemoved.slice(before.removed);
    for (let i = 0; i < 20 && !removed.includes(jobWindow?.id); i += 1) {
      await sleep(100);
      removed = (await h(() => globalThis.__coworkHarness.windowsRemoved)).slice(before.removed);
    }
    const stillThere = jobWindow?.id === undefined ? true
      : await h(async (wid) => { try { await chrome.windows.get(wid); return true; } catch { return false; } },
                jobWindow.id);
    check("D: cửa sổ job ĐÃ ĐÓNG sau replay.done",
          jobWindow?.id !== undefined && removed.includes(jobWindow.id) && !stillThere,
          `removed=${JSON.stringify(removed)} · còn=${stillThere}`);
    console.log(`  \u001b[2mD: ${total} chunks · decoded ${parts.map((p) => p.length).join("/")} B · `
                + `frames ${sizes.join("/")} B · page ${bytes.length} B\u001b[0m`);
  } finally {
    server.close();
  }
}

/** A local port nothing listens on: bound once, then closed (connection refused). */
async function closedPort() {
  const probe = createServer();
  await new Promise((resolve) => probe.listen(0, "127.0.0.1", resolve));
  const { port } = probe.address();
  await new Promise((resolve) => probe.close(resolve));
  return port;
}

/**
 * Scenario E — a page that never opens (spec cowork-sheet-row-enrich R-20).
 * A link to a closed local port lands the tab on Chrome's own network error
 * page (`chrome-error://chromewebdata/`). On BOTH capture paths — native chunks
 * and the Chrome Downloads path — the `capture_page` step must fail
 * `step_<seq>_page_unreachable`, with no chunk sent, no download created and no
 * artifact in `replay.done`.
 */
export async function runUnreachableCaptureScenario({ worker, check, downloadsDir }) {
  const url = `http://127.0.0.1:${await closedPort()}/khong-mo-duoc`;
  console.log(`\n\u001b[2m── Scenario E (page unreachable) · ${url}\u001b[0m`);
  const h = (fn, arg) => worker.evaluate(fn, arg);
  for (const [label, extra] of [["native", { capture: "native" }], ["download", {}]]) {
    const id = `e2e-unreachable-${label}`;
    const dirBefore = await readdir(downloadsDir);
    const before = await h(async () => {
      const hs = globalThis.__coworkHarness;
      return { frames: hs.host.frames.length, created: hs.downloadsCreated.length };
    });
    const started = Date.now();
    await h((frame) => globalThis.__coworkHarness.host.send(frame), {
      v: 1, id, type: "replay.start", tab: "dedicated", ...extra,
      steps: [{ seq: 1, action: "navigate", url },
              { seq: 2, action: "capture_page", filename: `e2e-unreachable-${label}.html` }],
    });
    let frames = [];
    let done = null;
    for (const deadline = Date.now() + 60_000; Date.now() < deadline && !done;) {
      frames = await h((from) => globalThis.__coworkHarness.host.frames.slice(from), before.frames);
      done = frames.find((f) => f.id === id && f.type === "replay.done") ?? null;
      if (!done) await sleep(100);
    }
    const created = await h(() => globalThis.__coworkHarness.downloadsCreated.length);
    const dirAfter = await readdir(downloadsDir);
    const chunks = frames.filter((f) => f.id === id && f.type === "replay.chunk").length;
    check(`E (${label}): trang lỗi mạng của trình duyệt ⇒ capture_page thất bại step_2_page_unreachable`,
          done?.status === "failed" && done?.reason === "step_2_page_unreachable",
          `${JSON.stringify(done)} · ${Date.now() - started} ms`);
    check(`E (${label}): không gửi mảnh nào, không tạo download, replay.done không mang artifact`,
          chunks === 0 && created === before.created && dirAfter.length === dirBefore.length
            && !("capture" in (done ?? {})) && !("download" in (done ?? {})),
          `chunks=${chunks} · downloads +${created - before.created} · files +${dirAfter.length - dirBefore.length}`);
  }
}
