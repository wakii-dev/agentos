/**
 * `capture_page` over native messaging (spec cowork-sheet-row-enrich R-18,
 * contract H12): when the host's `replay.start` carries `capture: "native"`, the
 * page is sent to the host as `replay.chunk` frames instead of being written by
 * Chrome Downloads. No `<a download>`, no download watcher, no file in the
 * person's Downloads folder.
 *
 * The bytes (H12 §3) are exactly those the download path saves: the UTF-8 of
 * the first line ([`CAPTURED_LINE_SOURCE`]) + `document.documentElement
 * .outerHTML`, after `String.prototype.toWellFormed()`, capped at
 * [`MAX_CAPTURE_BYTES`]. They are cut into consecutive slices of at most
 * [`CAPTURE_CHUNK_BYTES`] (700 KiB) BEFORE base64, so a frame stays well under
 * the 1 MiB native-messaging limit both sides enforce; an empty page is one
 * chunk with `data: ""`.
 *
 * How the page is read (a 12 MiB string must not ride in one CDP answer): ONE
 * `Runtime.evaluate` builds the text — first line and HTML of the same page —
 * and returns it BY REFERENCE (`{text}` held as a remote object, nothing put on
 * the page's globals). The text is then read in pieces of at most
 * [`READ_PIECE_UNITS`] UTF-16 code units with `Runtime.callFunctionOn` on that
 * object, each piece ending on a code-point boundary (a surrogate pair split
 * across two answers would be turned into two U+FFFD by the protocol's UTF-8
 * transport), and the object is released at the end. The extension joins the
 * pieces, encodes, slices, hashes (SHA-256 over the full bytes, so `replay.done`
 * names exactly what the chunks carried) and only then sends.
 *
 * Like the download path, the content is never read for meaning or logged.
 */
import { type CdpSession, CdpError } from "./cdp";
import { CAPTURED_LINE_SOURCE, type CaptureRefused, MAX_CAPTURE_BYTES, PAGE_UNREACHABLE } from "./capture";
import { CAPTURE_DEFAULT_FILENAME, type Step } from "./steps";

/** Largest slice of page bytes one `replay.chunk` carries, before base64 (H12 §3). */
export const CAPTURE_CHUNK_BYTES = 716_800;

/**
 * UTF-16 code units read from the page per `Runtime.callFunctionOn`: 256 Ki,
 * at most ~1.5 MB of JSON per answer even if every unit needed `\uXXXX`.
 */
export const READ_PIECE_UNITS = 262_144;

/** `replay.chunk` body (H12 §2). */
export type CaptureChunk = { index: number; total: number; data: string };

/** Where the chunks go: posted, in order, under the job's request id. */
export type ChunkSink = (chunk: CaptureChunk) => void;

/** `replay.done.capture` (H12 §4). */
export type CaptureDescriptor = { filename: string; bytes: number; sha256: string; chunks: number };

/**
 * Reads the page, sends it as chunks through `sink`, returns what `replay.done`
 * reports — or `{refused}`, with no chunk sent: `step_<seq>_page_unreachable`
 * (the tab is on the browser's network error page, R-20),
 * `step_<seq>_capture_too_large`, or `step_<seq>_capture_failed` when the page
 * gave no readable answer.
 */
export async function capturePageNative(
  session: CdpSession,
  step: Step,
  sink: ChunkSink,
): Promise<CaptureDescriptor | CaptureRefused> {
  const text = await readPageText(session);
  if (text === "unreachable") {
    return { refused: `step_${step.seq}_${PAGE_UNREACHABLE}` };
  }
  if (text === "too_large" || text === null) {
    return { refused: `step_${step.seq}_${text === null ? "capture_failed" : "capture_too_large"}` };
  }
  const bytes = encodeCapture(text);
  if (bytes.length > MAX_CAPTURE_BYTES) {
    // The page's own measure said it fits; the bytes decide (fail closed).
    return { refused: `step_${step.seq}_capture_too_large` };
  }
  // Hashed BEFORE any chunk leaves: a digest failure sends nothing at all.
  const sha256 = await sha256Hex(bytes);
  const slices = sliceCapture(bytes);
  slices.forEach((slice, index) => sink({ index, total: slices.length, data: base64(slice) }));
  return { filename: step.filename ?? CAPTURE_DEFAULT_FILENAME, bytes: bytes.length, sha256, chunks: slices.length };
}

/** UTF-8 of the well-formed text (a lone surrogate becomes U+FFFD, as H12 §3). */
export function encodeCapture(text: string): Uint8Array {
  return new TextEncoder().encode((text as unknown as { toWellFormed(): string }).toWellFormed());
}

/** Consecutive slices of at most [`CAPTURE_CHUNK_BYTES`]; `[empty]` for no bytes. */
export function sliceCapture(bytes: Uint8Array): Uint8Array[] {
  if (bytes.length === 0) {
    return [bytes];
  }
  const slices: Uint8Array[] = [];
  for (let start = 0; start < bytes.length; start += CAPTURE_CHUNK_BYTES) {
    slices.push(bytes.subarray(start, start + CAPTURE_CHUNK_BYTES));
  }
  return slices;
}

/** Standard, padded base64 (the service worker has `btoa`, not `Buffer`). */
export function base64(bytes: Uint8Array): string {
  let binary = "";
  for (let start = 0; start < bytes.length; start += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
  }
  return btoa(binary);
}

async function sha256Hex(bytes: Uint8Array): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes as Uint8Array<ArrayBuffer>));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/**
 * The page's text (see the module comment), `"unreachable"` when the page is
 * the browser's error document and `"too_large"` when the page's own measure is
 * over [`MAX_CAPTURE_BYTES`] (nothing more is read in either case), `null` when
 * the page gave no object to read. A page exception throws, as `evaluate` does.
 */
async function readPageText(session: CdpSession): Promise<string | "unreachable" | "too_large" | null> {
  const held = await protocol(session, "Runtime.evaluate", {
    expression: `(() => {
    ${CAPTURED_LINE_SOURCE}
    if (unreachable) { return { unreachable: true }; }
    const text = (line + document.documentElement.outerHTML).toWellFormed();
    return { text, length: text.length, bytes: new Blob([text]).size };
  })()`,
    returnByValue: false,
    awaitPromise: true,
  });
  const objectId = held?.objectId;
  if (typeof objectId !== "string") {
    return null;
  }
  try {
    const size = await call<{ unreachable?: unknown; length?: unknown; bytes?: unknown }>(
      session, objectId,
      "function () { return { unreachable: this.unreachable === true, length: this.length, bytes: this.bytes }; }",
      [],
    );
    if (size?.unreachable === true) {
      return "unreachable";
    }
    if (typeof size?.length !== "number" || typeof size.bytes !== "number") {
      return null;
    }
    if (size.bytes > MAX_CAPTURE_BYTES) {
      return "too_large";
    }
    const pieces: string[] = [];
    for (let start = 0; start < size.length;) {
      const piece = await call<string>(session, objectId, PIECE_FUNCTION, [start, READ_PIECE_UNITS]);
      if (typeof piece !== "string" || piece.length === 0) {
        return null;
      }
      pieces.push(piece);
      start += piece.length;
    }
    return pieces.join("");
  } finally {
    await release(session, objectId);
  }
}

/** `this.text[start, start+units)`, shortened by one unit so a pair is never split. */
const PIECE_FUNCTION = `function (start, units) {
    let end = Math.min(this.text.length, start + units);
    const last = this.text.charCodeAt(end - 1);
    if (end < this.text.length && last >= 0xD800 && last <= 0xDBFF) { end -= 1; }
    return this.text.slice(start, end);
  }`;

async function call<T>(session: CdpSession, objectId: string, declaration: string, args: number[]): Promise<T> {
  const result = await protocol(session, "Runtime.callFunctionOn", {
    objectId,
    functionDeclaration: declaration,
    arguments: args.map((value) => ({ value })),
    returnByValue: true,
  });
  return result?.value as T;
}

/** One protocol call whose `result` is a RemoteObject; a page exception throws. */
async function protocol(
  session: CdpSession,
  method: string,
  params: Record<string, unknown>,
): Promise<{ objectId?: string; value?: unknown } | undefined> {
  const answer = (await session.send(method, params)) as {
    exceptionDetails?: { text?: string };
    result?: { objectId?: string; value?: unknown };
  };
  if (answer.exceptionDetails) {
    throw new CdpError("page_exception", answer.exceptionDetails.text ?? "unknown");
  }
  return answer.result;
}

/** Frees the page-held text. Best effort: the capture is decided by now. */
async function release(session: CdpSession, objectId: string): Promise<void> {
  try {
    await session.send("Runtime.releaseObject", { objectId });
  } catch {
    // Cleanup only — a page that navigated away has dropped the object itself.
  }
}
