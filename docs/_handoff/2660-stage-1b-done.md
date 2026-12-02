# 2660 — stage 1b done (vòng 2: demo seed chỉ bỏ pack mà pack sync SẼ cài)

## Quy tắc (một nguồn)
Demo seed bỏ qua pack P ⇔ pack sync sẽ cài P: `pack_sync_mode() != off` (mode sai ⇒ coi như off, khớp `start_pack_sync`
log ERROR) VÀ `pack_sync_maintainer()` khác rỗng (cùng hàm `config_flags_extra`; `pack_sync._pass` không cài gì khi rỗng)
VÀ P ∈ `libraries ∪ workers` của `pack_sync.load_manifest()`. Pack `excluded` / không có trong manifest ⇒ demo seed vẫn cài.
`load_manifest()` raise `PackSyncError` ⇒ sync coi như không cài gì ⇒ demo seed cài như cũ + log WARNING 1 dòng.
Không danh sách ca đặc biệt, không hardcode "device-sample", không parse JSON riêng.

## File đã sửa
- `services/api/_demo_pack_seed.py` (MỚI, 80 LOC) — `packs_left_to_sync()`, `seed_demo_packs`, `start_demo_pack_seed`
  (chuyển từ `_app_bootstrap.py`, theo mẫu tách `_approval_expiry_sweep.py`). Import lười giữ nguyên nên test
  monkeypatch `workforce_seed.*` vẫn ăn. Log info: "demo seed: N worker packs left to pack sync" (N = số pack trong
  `available_packs()` thuộc tập sync cài).
- `services/api/_app_bootstrap.py` — bỏ 2 hàm trên, `from ._demo_pack_seed import seed_demo_packs, start_demo_pack_seed
  # noqa: F401` ⇒ `boot.seed_demo_packs` / `boot.start_demo_pack_seed` còn nguyên (caller duy nhất: `seed_registries` +
  test). Comment Golden 2 trong `seed_registries` khôi phục đúng nguyên văn trước vòng 1.
- `services/tests/test_demo_pack_boot_seed.py` — `_fake` đặt/xoá tường minh `AGENTOS_PACK_SYNC_MODE` +
  `AGENTOS_PACK_SYNC_MAINTAINER` và monkeypatch `pack_sync.load_manifest`.
- Không đụng `pack_sync.py`, manifest, `services/runtime/intent/*`, helm values.

## LOC
`_app_bootstrap.py` 500 → 460 (budget 500; không có dòng trong `scripts/.code-health-size-baseline.tsv` — grep rỗng, không
có ceiling sai). `_demo_pack_seed.py` 80.

## Test (9 pass)
Mới: sync auto + maintainer + pack ∈ workers ⇒ không cài, `excluded` ⇒ vẫn cài; pack không có trong manifest (mode
approve) ⇒ vẫn cài; maintainer unset / `""` / `"  "` ⇒ cài mọi worker pack; `PackSyncError` ⇒ cài mọi pack + WARNING;
log đếm đúng số pack nhường sync. Giữ: bad pack không chặn pack sau, chạy nền, off/unset, mode sai.

## Gate đã chạy
- `uvx ruff check` 3 file: sạch. `python3 -m py_compile`: OK.
- `bash scripts/lint-guardrails.sh --staged` (add → chạy → reset): không BLOCK, size PASS; 5 WARN bare `except Exception`
  có sẵn ở `_app_bootstrap.py` (dòng 65/81/90/108/158), không phải code mới.
- pytest `test_demo_pack_boot_seed.py` chạy LOCAL với `psycopg` bị stub (`--noconftest`, không PG): 9 passed.
- Đột biến (đỏ khi gỡ bản sửa): bỏ kiểm maintainer ⇒ 1 đỏ; gộp `excluded` vào tập bỏ qua ⇒ 2 đỏ; bỏ qua mọi pack ⇒ 3 đỏ;
  khôi phục ⇒ 9 xanh.
- Đọc manifest THẬT (mode auto + maintainer đặt): 66/67 pack nhường sync; pack duy nhất demo seed còn cài là `device-sample`
  (khớp `excluded` của manifest ⇒ `wk_device_sample_v1` của 4 E2E vẫn có trên DB mới).

## CHƯA kiểm
- pytest qua đường chuẩn (Job EKS với PG: `bash scripts/test-eks.sh services/tests/test_demo_pack_boot_seed.py`) chưa chạy;
  kết quả trên là stub psycopg, không chạm DB.
- Chưa boot thật trên dev EKS với `AGENTOS_SEED_DEMO_PACKS=1` + `AGENTOS_PACK_SYNC_MODE=auto` để xem log "N worker packs
  left to pack sync" và `wk_device_sample_v1` có mặt sau khi DB mới.
- Chưa chạy 4 E2E dùng `wk_device_sample_v1`.
- Giá trị `AGENTOS_PACK_SYNC_MAINTAINER` trên `env.ci` chưa kiểm (P2: nếu rỗng ở môi trường nào đó thì không ai cài pack
  của manifest — pack sync tự log ERROR, ngoài phạm vi sửa ở đây).
