# chat-run-result-tables — stage 0 done (2026-11-04)

## Chuẩn bị
- `bash scripts/contracts/install.sh` exit 0 · `services/ui-v2` `npm ci` exit 0 · `apps/cowork` `npm ci` exit 0.
- `make contracts-check` exit 0 trên HEAD (`[contracts/check] OK`).
- Python: `../../.venv/bin/python` (3.12, checkout chính).

## Ràng buộc môi trường (quan trọng cho mọi cổng thoát)
- Máy điều phối **không có** `~/.kube/agentos-eks-dev.yaml` và không có AWS profile ⇒ `scripts/test-eks.sh` và `deploy-fast.sh` (dev EKS) **không chạy được** từ máy này. Pipeline `RUN_CI` đang kẹt runner (#1815).
- Cổng backend đợt này = chạy **từng file** local `../../.venv/bin/python -m pytest --noconftest -o addopts='' -q -p no:cacheprovider services/tests/<file>` (không PG). Test cần PG (`pg_store`/import `services.api.app`) ghi "chưa chạy (cần PG)", không giả.
- Kiểm khói dev EKS (T-7) không làm được từ máy này ⇒ E2E thật trên CI sau merge (OQ-2).

## Baseline đỏ trên HEAD (không PG)
- 77 file chạy được; 10 file cần PG ngay khi import: `tmp/baseline-1818/baseline-1818-nopg.txt`.
- 255 dòng FAILED/ERROR (247 ERROR thiếu fixture PG, 8 FAILED): `tmp/baseline-1818/baseline-1818.txt`; kết quả từng file: `tmp/baseline-1818/baseline-1818-files.txt`.
- Xanh trên HEAD: `test_run_result_tables.py` 26 · `test_chat_cards_schema.py` 90 · `test_run_status_contract.py` 11 · `test_s3_w2_golden.py` 44 · `test_s3_w2_pack.py` 23 pass/1 skip/2 error (PG) · `test_run_summary_row_enrich.py` 7 pass/10 error (PG) · `test_chat_card_form_hints.py` 5.
- Cổng mỗi stage: danh sách đỏ sau sửa ⊆ baseline (so danh sách, không so số).
