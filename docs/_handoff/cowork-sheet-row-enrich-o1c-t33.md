# cowork-sheet-row-enrich O1c — T-33 done (Scenario D, real-browser E2E)

> Contract: H12 in `cowork-sheet-row-enrich-o1c.md`. Extension side: `cowork-sheet-row-enrich-o1c-stage-1-ext.md`.
> Branch `feat/datnm11/cowork-background-page-read`, worktree `wt-bg`. No commit. No production code changed.

## Files
| File | Change |
|---|---|
| `apps/cowork-extension/tests/e2e/native-capture-e2e.mjs` | **new**: Scenario D (`runNativeCaptureScenario`). It has its own local server. |
| `apps/cowork-extension/tests/e2e/browser-e2e.mjs` | Calls Scenario D after Scenario C and before the record lane. Adds 1 check to C: with no flag, `replay.done` has `download` and no `capture`. |
| `apps/cowork-extension/tests/e2e/harness-sw.ts` | Adds observers only: `downloadsCreated` (from `chrome.downloads.onCreated`), `windowsCreated`/`windowsRemoved` (from `chrome.windows.onCreated/onRemoved`), and `windowCreateArgs` (a pass-through wrapper on `chrome.windows.create` that records its arguments). |
| `services/ui-v2/node_modules` | Untracked symlink to `../../../agentos/services/ui-v2/node_modules`, so the runner finds Playwright. It is a local environment fix. Do not commit it. |

`scripts/e2e/device_browser_e2e.sh` is unchanged.

## What D does
D runs the **production** service worker (`src/sw.ts`) through the harness's fake native port. It sends:

`replay.start {v:1, id, tab:"dedicated", capture:"native", steps:[navigate <url>, capture_page {filename:"e2e-dev-native.html"}]}`

The page under test:
- URL: `http://127.0.0.1:<port>/bai--viet---dai`
- Body: a Vietnamese paragraph, then 420 000 × `"😀ab"` (6-byte unit).
- Size: 2 520 368 bytes as captured, so 4 chunks.

Why the 6-byte unit: 716 800 mod 6 = 4. So whatever offset the run starts at, at least one of the 3 boundaries falls inside an emoji. The test does not assume this; it proves it from the bytes.

## What D asserts (16 checks, all PASS)
- `replay.done` is `success`, with `steps_run` 2.
- Every `replay.chunk` frame:
  - has `id` = the start id;
  - has `index` 0..total-1 in order;
  - has the same `total` throughout, and there are ≥ 3 chunks.
- All chunks come before `replay.done`.
- Every frame's JSON is < 1 MiB.
- base64 is standard and padded: it round-trips exactly. Every chunk except the last decodes to exactly 716 800 bytes.
- `done.capture` matches the reassembled bytes: `sha256`, `bytes`, `chunks == total`, and `filename` = the step's filename.
- `replay.done` has no `download` key and no `result` key.
- The first line is exactly `<!--cowork:captured-url http://127.0.0.1:<port>/bai%2D-viet%2D%2D-dai -->\n`.
- Decoding the bytes as strict UTF-8 (`fatal`) succeeds, with no U+FFFD. The Vietnamese text and the start and end markers are intact.
- All 420 000 emoji are present, in one contiguous run.
- At least one chunk boundary cuts through a 4-byte emoji, and the emoji is whole after reassembly.
- No new file appears in the browser's `--download-default-directory`.
- No download is created at all:
  - `chrome.downloads.onCreated` +0;
  - `chrome.downloads.search({})` count is unchanged;
  - 0 Playwright `download` events.
- Exactly one job window is created, and production called `chrome.windows.create({url:"about:blank", state:"minimized", type:"normal"})` (no `focused`, so this is not the fallback path).
- While the job runs, `chrome.windows.get(jobWindow)` reports `minimized` within 1 s of the first sample and stays `minimized` until the end.
- After `replay.done`, the job window is removed (`onRemoved` fired, and `windows.get` throws).

Scenario C (download path, no flag) still passes all of its checks, plus the new "no capture key" check.

## Run
```
bash scripts/e2e/device_browser_e2e.sh
```
The runner builds the harness itself. It needs Node 20 (`~/.nvm/versions/node/v20.20.2/bin`) and Playwright in `services/ui-v2/node_modules` (the symlink above). Last real output:
```
── Scenario D (native capture) · http://127.0.0.1:55059/bai--viet---dai
  [PASS] D: replay.start capture:"native" ⇒ replay.done success — {"status":"success","capture":{"filename":"e2e-dev-native.html","bytes":2520368,"sha256":"dde2e077…c3cd","chunks":4},"steps_run":2,"steps_skipped":0,…}
  [PASS] D: mọi replay.chunk mang id của replay.start, index 0..total-1 đúng thứ tự, total không đổi — chunks=4 total=4 ids=e2e-native-capture-1
  [PASS] D: mọi mảnh gửi TRƯỚC replay.done — last chunk @5 · done @6
  [PASS] D: mỗi khung JSON < 1 MiB (giới hạn native) — frame bytes 955823, 955823, 955823, 493379 (max 955823 < 1048576)
  [PASS] D: base64 chuẩn có padding; mỗi mảnh ≤ 716 800 byte, chỉ mảnh cuối được ngắn hơn — decoded sizes 716800, 716800, 716800, 369968
  [PASS] D: done.capture khớp bytes ghép lại (sha256, bytes, chunks == total), filename của bước
  [PASS] D: replay.done KHÔNG có khoá download — keys=status,capture,steps_run,steps_skipped,v,id,type
  [PASS] D: dòng đầu đúng y hệt `<!--cowork:captured-url <href, -- ⇒ -%2D> -->\n` — "<!--cowork:captured-url http://127.0.0.1:55059/bai%2D-viet%2D%2D-dai -->"
  [PASS] D: HTML giải mã UTF-8 chặt (fatal), không có U+FFFD, tiếng Việt + marker nguyên vẹn — 1680336 UTF-16 units
  [PASS] D: đủ 420000 emoji, không mất cái nào — emoji=420000
  [PASS] D: ít nhất một ranh giới mảnh cắt NGANG một emoji (4 byte) và nó vẫn nguyên sau khi ghép — @716800 (+2)
  [PASS] D: không có tệp mới trong thư mục tải của trình duyệt — mới: không
  [PASS] D: không tạo chrome.downloads item nào (onCreated + search) — onCreated +0 · search 3→3 · playwright download events 0
  [PASS] D: đúng MỘT cửa sổ job, production gọi windows.create với state:"minimized" — create([{"url":"about:blank","state":"minimized","type":"normal"}]) · onCreated [{"state":"normal","focused":false,…}]
  [PASS] D: trong lúc job chạy, chrome.windows.get báo cửa sổ job minimized (≤ 1 s) và giữ nguyên — 23 mẫu: normal@+0ms → minimized@+104ms
  [PASS] D: cửa sổ job ĐÃ ĐÓNG sau replay.done
  D: 4 chunks · decoded 716800/716800/716800/369968 B · frames 955823/955823/955823/493379 B · page 2520368 B
replay 37/37 · record 43/43
80/80 checks passed
```
The same command passed twice in a row (80/80 both times, exit 0). Also green: `npx tsc --noEmit -p .` and `npx eslint tests/e2e --max-warnings=0`.

## Findings
- **No production-code problem found.** Every H12 point that D covers (§2, §3, §4, §7) holds in a real Chromium.
- **Platform fact (macOS Chrome for Testing) that shapes the window checks:**
  - When `chrome.windows.create({state:"minimized"})` resolves, and when `onCreated` fires, Chrome reports `state:"normal"` and `focused:false`.
  - About 100–200 ms later the window becomes `minimized` and stays that way.
  - I confirmed this with a standalone probe that calls the API directly, so it is Chrome's async miniaturize, not the extension.
  - My first run asserted the `onCreated` state and failed for this reason. The checks now assert two things instead: the arguments production asked for, and the sampled live state.
- **Frame headroom:** a full chunk's frame is 955 823 bytes, about 90 KiB under the 1 MiB native limit.
- **Not covered here:** the Rust host's reassembly (`capture_chunk_invalid` / `capture_mismatch`). That is cargo-tested on the host side (stage-1-host). The real native-messaging leg is T-34 (B tests the real app).
