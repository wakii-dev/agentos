# cowork-recording-reliability — Stage 1 DONE (2026-10-20)

| Lát | Kết quả | Gate (orchestrator chạy lại) |
|---|---|---|
| S1-EXT (T-1) | tab mới `about:blank`/start_url + attach đúng tab; start_url = bước 0 không navigate lại; `about:blank` không thành bước; onDetach: canceled_by_user giữ bước, target_closed gắn lại 1 lần, tab mất ⇒ tab_closed; nối lại cầu backoff 1→30 s + nối khi SW khởi động (orchestrator thêm) | vitest **105/105**, typecheck 0, build ✅ |
| S1-RS (T-2) | `recording.rs`: chưa nối ⇒ mở Chrome (`open -a "Google Chrome"` / `cmd /C start "" chrome`) + chờ ≤15 s ⇒ `record_failed:extension_not_connected`; luôn gửi `new_tab:true`; Tauri event `record_progress {steps,last_action}`; `notice` đi qua `record_stop`; **native host relay thoát khi socket app đóng** (gốc: tokio stdin không huỷ được, Chrome không đóng stdin) | cargo **284+18+8**, fmt/clippy sạch; relay test đỏ trước fix |
| S1-UI (T-3) | câu hướng dẫn theo có/không start URL, "Đã ghi N bước", "Đang mở Chrome…", thông báo dừng sớm; tách `useRecording.ts` (panel 253 dòng) | vitest **91/91**, typecheck 0 |

Hợp đồng bổ sung trong lúc chạy: `record.stop` thành công kèm `notice` (`canceled_by_user`|`tab_closed`) ⇒ `{status:"success",steps,notice}`; mã notice lạ ⇒ UI câu chung, không hiện mã.
Chưa kiểm: mở Chrome thật trên máy; Linux (`google-chrome`) ngoài phạm vi.

## Commit split (2026-10-20)

`sw.ts` crossed the 500-LOC budget (§6.2) at commit time and was split with no behaviour change: the reconnecting native port is now in `src/host-port.ts`, and the frame readers `readStartUrl` and `readParams` are in `src/host-input.ts`. `sw.ts` re-exports the old names, so the tests did not change. Re-verified after the split: tsc clean · vitest 136/136 · lane 60/60.
Commits: `32fbac6` extension · `9fa3bdb` app Rust 0.1.17 · `5b184a3` app UI + ui-v2 ErrorNote · `dda183c` E2E lane · docs (this commit).
