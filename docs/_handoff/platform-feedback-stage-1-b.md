# platform-feedback — Stage 1-B handoff (T-6, FE capture / diagnostics)

GitLab #1809 · spec `docs/specs/platform-feedback.html` (R-3, R-4, R-6, R-7, AD-7, AD-8, AD-14) · không commit.

## Files (all new, `services/ui-v2/src/components/feedback/`)

| File | LOC |
|---|---|
| `screenCapture.ts` / `.test.ts` | 126 / 176 |
| `screenRecorder.ts` / `.test.ts` | 205 / 229 |
| `diagnostics.ts` / `.test.ts` | 170 / 162 |
| `redact.ts` / `.test.ts` | 52 / 75 |
| `buildInfo.ts` / `.test.ts` | 19 / 41 |

No user-facing text (no `t()`, no `vi.json`), no `fetch`, no import of `lib/http.ts`, 0 new deps.

## Exit gate (verbatim)

```
$ npx vitest run src/components/feedback && npx tsc --noEmit -p tsconfig.json && npx eslint src/components/feedback; echo "GATE exit=$?"
 ✓ src/components/feedback/redact.test.ts (17 tests) 3ms
 ✓ src/components/feedback/buildInfo.test.ts (5 tests) 14ms
 ✓ src/components/feedback/screenCapture.test.ts (20 tests) 12ms
 ✓ src/components/feedback/screenRecorder.test.ts (20 tests) 20ms
 ✓ src/components/feedback/diagnostics.test.ts (11 tests) 34ms
 Test Files  5 passed (5)
      Tests  73 passed (73)
GATE exit=0
```
Extra (not in the gate): `npm run check:i18n` → `[fe-i18n] OK`, `npm run check:tokens` → `[fe-tokens] OK`.

## Error codes

`type CaptureErrorCode = "unsupported" | "denied" | "cancelled" | "failed"` (exported from `screenCapture.ts`). C maps these to messages.

| Code | When |
|---|---|
| `unsupported` | no `navigator.mediaDevices.getDisplayMedia` / no `MediaRecorder` / `isSecureContext === false` / `NotSupportedError` |
| `denied` | `NotAllowedError`, `SecurityError` (user refused, or Permissions Policy). Note: Chrome also throws `NotAllowedError` when the user closes the picker, so "dismissed picker" usually shows up as `denied` |
| `cancelled` | `AbortError` from getDisplayMedia; `recording.cancel()` |
| `failed` | everything else: `NotReadableError`, `InvalidStateError` (no user gesture), no frame within 5 s, no 2D canvas, `toBlob` null, recorder error, empty recording |

For `unsupported`/`denied`, the UI falls back to "Tải ảnh lên" (R-3).

## Exported API

### `screenCapture.ts`
```ts
export type CaptureErrorCode = "unsupported" | "denied" | "cancelled" | "failed";
export type ScreenshotResult =
  | { ok: true; blob: Blob; width: number; height: number }   // blob.type === "image/png"
  | { ok: false; code: CaptureErrorCode };
export const FRAME_TIMEOUT_MS = 5000;
export function isScreenCaptureSupported(): boolean;
export function captureScreenshot(): Promise<ScreenshotResult>;          // never rejects; always stops every track
export function captureErrorCode(err: unknown): CaptureErrorCode;
export function displayMediaOptions(video: MediaTrackConstraints | boolean): DisplayMediaStreamOptions & { preferCurrentTab?: boolean };
export function stopStream(stream: MediaStream | null | undefined): void;
export function grabFrame(stream: MediaStream): Promise<{ blob: Blob; width: number; height: number }>; // internal helper, throws
```

### `screenRecorder.ts`
```ts
export const MAX_RECORDING_SECONDS = 60;
export const RECORDER_BITS_PER_SECOND = 1_500_000;
export const RECORDER_MIME_CANDIDATES = ["video/webm;codecs=vp9", "video/webm;codecs=vp8", "video/webm", "video/mp4"] as const;
export const RECORDING_VIDEO_CONSTRAINTS: MediaTrackConstraints; // width/height ideal=max 1280/720, frameRate ideal=max 15
export type RecordingEndReason = "stopped" | "limit" | "track_ended";
export type RecordingOutcome =
  | { ok: true; blob: Blob; mimeType: string; seconds: number; reason: RecordingEndReason }
  | { ok: false; code: "cancelled" | "failed" };
export interface RecordingHandle {
  readonly mimeType: string;              // base mime without codecs, e.g. "video/webm" | "video/mp4"
  stop(): Promise<Blob>;                  // rejects RecordingError{code:"cancelled"|"failed"}
  cancel(): void;                         // drops data, stops tracks
  readonly done: Promise<RecordingOutcome>; // never rejects; resolves on stop / 60 s limit / browser "Stop sharing"
}
export type StartRecordingResult = { ok: true; recording: RecordingHandle } | { ok: false; code: CaptureErrorCode };
export interface StartRecordingOptions { maxSeconds?: number /* clamped to [1,60], default 60 */; onTick?: (seconds: number) => void }
export class RecordingError extends Error { readonly code: "cancelled" | "failed" }
export function isScreenRecordingSupported(): boolean;
export function pickRecorderMime(): string | null;   // null ⇒ browser default
export function baseMime(mime: string): string;
export function startRecording(options?: StartRecordingOptions): Promise<StartRecordingResult>;
```
Deviation from the sub-prompt's `startRecording(...) → {stop, cancel}`: the call has to be async (getDisplayMedia), so it returns `Promise<StartRecordingResult>`. Start failures come back as a typed code, the same way as `captureScreenshot`, and nothing throws. `done` exists so the UI can pick up the blob after an automatic stop (60 s or track `ended`), when no one has called `stop()`. Suggested wiring for C: `onTick` drives the seconds counter; `await recording.done`, and on `ok` attach `new File([blob], "recording." + (mimeType === "video/mp4" ? "mp4" : "webm"), { type: mimeType })`.

`Blob.type` is the base mime (`video/webm` / `video/mp4`), not `…;codecs=vp9`, so it matches the server's ALLOWED_TYPES.

### `redact.ts`
```ts
export const REDACTED = "[redacted]";
export const SENSITIVE_URL_PARAMS = ["token","access_token","id_token","refresh_token","code","state","session","sid"] as const;
export function redactText(s: string): string;   // header (cookie|set-cookie|authorization)[:=]… to end of line, JWT eyJ….eyJ….…, Bearer <tok>, email, VN phone (\+?84|0)[35789]\d{8}
export function redactUrl(u: string): string;    // values of SENSITIVE_URL_PARAMS in query AND fragment (case-insensitive, whole param name), then redactText
```
Idempotent. C should also run `redactText` on the description before preview/submit if desired; the server applies `Redactor` regardless (AD-8).

### `buildInfo.ts`
```ts
export const DEV_BUILD_ID = "dev";
export function appBuildId(doc?: Document): string; // first <script type="module" src*="/assets/"> basename, e.g. "index-AbC123.js"; else "dev"
```

### `diagnostics.ts`
```ts
export const MAX_CONSOLE_ENTRIES = 50;
export const MAX_MESSAGE_CHARS = 2000;
export const MAX_CONTEXT_BYTES = 65536;
export const MAX_FIELD_CHARS = 2000;
export type ConsoleLevel = "error" | "warn";
export interface ConsoleEntry { level: ConsoleLevel; message: string; at: string /* ISO */ }
export interface FeedbackContext { /* shape below */ }
export function installDiagnostics(): void;       // idempotent; call from FeedbackButton mount
export function uninstallDiagnostics(): void;     // restores console (if not re-wrapped by someone else), removes listeners, clears buffer
export function isDiagnosticsInstalled(): boolean;
export function recordEntry(level: ConsoleLevel, message: string): void;
export function consoleEntries(): ConsoleEntry[]; // copy, oldest → newest
export function collectContext(route: string): FeedbackContext;
export function contextBytes(ctx: FeedbackContext): number; // UTF-8 bytes of JSON.stringify(ctx)
```
The console wrapper forwards the same arguments to the original `console.error`/`console.warn`. Arguments are formatted as follows: strings as-is, `Error` as `Name: message` (no stack), objects through `JSON.stringify` (`[object]` on cycles), functions as `[function]`. Window `error` entries are `"<msg> @ <redactUrl(filename)>:<line>:<col>"`. Rejections are `"unhandledrejection: <reason>"`. Each message is redacted and then clipped to 2000 chars before it enters the buffer.

## `collectContext(route)` JSON shape (boundary with JSONB `context` and yaml of agent A)

```json
{
  "url": "https://dev-agentos.frt.vn/kb?code=[redacted]&tab=2",
  "route": "/kb",
  "timestamp": "2026-11-03T16:47:26.123Z",
  "user_agent": "Mozilla/5.0 …",
  "viewport": { "w": 1440, "h": 900 },
  "locale": "vi",
  "app_build": "index-AbC123.js",
  "console": [ { "level": "error", "message": "TypeError: x is undefined", "at": "2026-11-03T16:47:20.001Z" } ]
}
```
- All 8 top-level keys are always present. `viewport` has exactly `w` and `h` (integers). `console` has at most 50 items, each with exactly `level`, `message`, `at`.
- `url` = `redactUrl(window.location.href)`; `route` = `redactUrl(route)` (pass `useLocation().pathname`). `url`, `route`, `user_agent`, `locale` and `app_build` are each ≤ 2000 chars.
- `locale` = `document.documentElement.lang` (set by `lib/i18n.ts`), falling back to `navigator.language`.
- `JSON.stringify(ctx)` is ≤ 65536 UTF-8 bytes. If it would be larger, the oldest console entries are dropped from the returned copy; the buffer itself is unchanged.
- C sends it as `context = JSON.stringify(collectContext(pathname))`. The UI label for `user_agent` must be "Trình duyệt" (P4), never "user agent".

## G3 / freshness (MDN getDisplayMedia rechecked 2026-11-03)
- `getDisplayMedia` works only in a secure context and needs transient user activation. Without the gesture it throws `InvalidStateError`, which maps to `failed`, so C must call it directly inside the click handler with no `await` in front. It is not available on mobile browsers, so `isScreenCaptureSupported()` is false there and the UI shows the upload fallback. `min`/`exact` constraints are not allowed, so only `ideal`/`max` are used. Permission is asked every time and is never persisted.
- `preferCurrentTab` is Chromium-only. It is added only when `navigator.userAgentData` exists (feature-detect).
- Recorder mime goes through `MediaRecorder.isTypeSupported` in this order: `video/webm;codecs=vp9` → `vp8` → `video/webm` → `video/mp4` (Safari < 18.4 records mp4 only). If none matches, the browser default is used.
- `MediaRecorder.start(1000)` (1 s timeslice), `videoBitsPerSecond` 1 500 000 (≈ 11 MB / 60 s).
- 0 new npm dependencies.

## Not verified
- Real capture and recording were tested only with mocks (jsdom has no media/canvas). The orchestrator's manual Chrome desktop run (Final step 3) still needs to be done; headless counts as `unverified`.
- Not touched: everything outside the 10 files above plus this handoff. `git status` also shows an untracked `.venv` at the worktree root, which this stage did not create.
