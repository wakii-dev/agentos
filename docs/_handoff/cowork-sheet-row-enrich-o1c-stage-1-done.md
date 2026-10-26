# O1c Stage 1 — done (2026-10-25)

EXT (T-31) and HOST (T-32) each wrote a handoff: `cowork-sheet-row-enrich-o1c-stage-1-{ext,host}.md`. Both follow
H12 with no deviation.

## Exit gate (orchestrator rerun, both sides in one tree)
- Extension: `npx vitest run` gives **317 passed** (18 files); `tsc --noEmit` is clean.
- Host: `cargo test` gives **539 passed, 0 failed**. That covers lib 496, ipc_surface 21, native_bridge 9 (both sides
  agree on message types incl. `replay.chunk`), native_capture_bridge 1 and native_install 12.

## As built
- Host adds `capture: "native"` to every job whose steps include `capture_page`. The write-confirm replay keeps the
  download path.
- Chunk routing sits in the bridge (`src/bridge/capture.rs`), keyed by request id. Orphan chunks are ignored and
  counted. A bad chunk never closes the connection. `MAX_FRAME_BYTES` stays 1 MiB.
- Reason codes: `capture_chunk_invalid`, `capture_mismatch`, `capture_and_other_artifact`, `capture_write_failed`.
  Outside the grant the job degrades with `grant_miss`, as downloads do.
- Upload tail is shared: `granted_destination` → `upload_granted` (`read_granted` → `result_ref` → `put_bytes`).
- Extension:
  - reads the page in 256 Ki-char pieces (`Runtime.callFunctionOn`) and never splits a surrogate pair;
  - computes sha256 in the service worker;
  - sends chunks of ≤ 716 800 bytes (frame ≈ 956 KB);
  - creates the window `state:"minimized"` (fallback: unfocused, then minimized).

## Known limit
A recording with two `capture_page` steps fails loud (`capture_chunk_invalid`). Server page-read recordings have
exactly one.

## T-30 (partial)
FB, 3 real links, logged out: normal vs minimized (CDP `Browser.setWindowBounds`). The reader gives identical
values (2347/4/19 · 4732→4733 live drift/restricted/171 · 45750/476/~1600) and the same load time (~4–5 s).
Caveat: in Playwright the page still reports `visibilityState=visible`, so the real-extension minimized behaviour is
proven only by B's app test (T-34). TikTok is pending until the VPN is off.
