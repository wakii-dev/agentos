# dc-pilot — Stage 2 done (T-1, T-2) — 2026-11-10

## File
| File | Việc |
|---|---|
| `.dc.toml` | mới |
| `scripts/dc/check.sh`, `checklib.py`, `generate.sh`, `metrics.py`, `README.md` | mới |
| `scripts/ci/tests/test_dc_check.py` (52 test), `test_dc_metrics.py` (8 test) | mới |
| `docs/roadmap/decisions/0101-dc-autonomous-commit-on-dc-branches.md` | mới |
| `.kiro/steering/rules.md` | P8.1: ngoại lệ dc; P2.2: một dòng lệnh |
| `docs/specs/dc-pilot.html`, `docs/_handoff/dc-pilot.md` | mới |

## Hợp đồng
- `bash scripts/dc/check.sh [--accept]` — thoát 0 đạt · 1 cổng đỏ · 2 không chạy được. Đo diff từ
  `merge-base(origin/ci, HEAD)` tới cây trên đĩa. Bản tóm tắt lý do đỏ in ở cuối output.
- `bash scripts/dc/generate.sh` — sinh lại client khi `contracts/` (trừ `generated/`) hoặc file Python sở hữu
  schema (`chat_card_schema.py`, `chat_card_run_result.py`) đổi.
- `python3 scripts/dc/metrics.py run <run dir> --repo <clone> [--ledger f.jsonl] [--operator f.json]` — một bản ghi JSON mỗi lượt:
  `run, issue, backend, started, outcome, impact, secs, phases, usd, credits, agent_calls, operator{interventions, gate_blocks, eks}, tasks{n, by_status,
  rounds_total, rounds_max, reasons, decisions}, waiting, publish_error, fix_notes, mr{iid, url, state, created_at,
  merged_at, closed_at, hours_to_merge, commits, commits_after_open, human_notes, review_findings, follow_up_issue,
  diff{files, insertions, deletions, test_files, outside_issue_files}, post_merge{window_days, complete, rework_commits}}`.
- `python3 scripts/dc/metrics.py baseline --repo <clone> --since <ngày>`.

## Exit gate (đã chạy bằng lệnh)
Bảng đầy đủ ở spec §Verification. Tóm tắt: `dc.doctor` 13/13 ✓; lệnh kiểm chạy trong sandbox thật của dc
(`dc.gates.run_check`, `allow_localhost` bật): xanh trên cây sạch (15 s), đỏ với secret giả, `os.getenv` ngoài
allowlist, lỗi ruff mới, lỗi eslint, test vitest mới đỏ, lỗi kiểu ở bff, vùng cổng, OpenAPI chưa sinh lại;
`--accept` có đổi ui-v2: 104 s (các lần chạy này là trước review; số test sau từng lượt review ở hai mục dưới).

## Senior review lượt 1 (T-3) — đã vá
Bảng đầy đủ ở spec §Reviewer Log. Mỗi lỗi đã tái hiện bằng lệnh trước khi vá.
- Diff của lệnh kiểm: nhận symlink mới, đổi tên (xoá + thêm), đổi kiểu, tên có dấu; chỉ bỏ đúng thư mục dc
  không commit. Trước đó file mới dưới `target/` không được quét, đổi tên file ra khỏi vùng cổng thì lọt.
- Vùng cổng thêm mọi script hook chạy từ worktree (`scripts/check*`, `scripts/lint-*`, `scripts/lib/`,
  `scripts/hooks/`, `Makefile`).
- Không chạy mã chưa ai rà: dọn `node_modules` link về đúng link tới clone chính, `.venv` ở gốc worktree là đỏ,
  `PYTHONPYCACHEPREFIX`.
- Hết đỏ giả khi diff chỉ có file `.py` mới; test đỏ ở file test mới có tóm tắt; vitest lỗi ngoài test là đỏ.
- `metrics.py`: ghi sổ đo qua file tạm rồi đổi tên; forge trả không phải danh sách thì báo lỗi.
- Đã chạy sau khi vá: 47 test xanh (157 s, trước là 66 s); trong sandbox thật (`dc.gates.run_check`): `generate.sh` khi đổi
  `chat_card_schema.py` (4 s), `check.sh` có đổi ui-v2 + bước G (44 s), `--accept` có đổi ui-v2 (100 s) đều xanh; ngoài sandbox: tool đặt sẵn
  trong `node_modules/.bin` bị thay, test mới đỏ và unhandled rejection đều đỏ kèm tóm tắt.

## Sau review lượt 1: ba mục để lại + Senior review lượt 2 — đã vá
Bảng đầy đủ ở spec §Reviewer Log (Pass 2). Mỗi lỗi đã tái hiện bằng lệnh trước khi vá.
- Vùng cổng thêm cấu hình công cụ và dừng ngay khi chạm; lượt 2 thêm `.npmrc` (`script-shell` làm mọi
  `npm run` / `npx` của cổng thoát 0) và `vitest.workspace.*`; file mới có dấu nháy kép trong tên không còn lọt; `grep`
  lỗi thì thoát 2, không coi là "không chạm".
- `PYTHONSAFEPATH=1`: file mới `scripts/json.py` từng được hai script cổng của hook import thay thư viện chuẩn
  (lệnh kiểm xanh); nay không.
- `.dc.toml` `gate_paths` chỉ gắn nhãn MR cho ba file dữ liệu cổng đọc.
- `metrics.py`: bỏ note `[dc-pilot]` khỏi `human_notes`; `post_merge` (đổi tên file tính là xoá + thêm; chỉ commit
  tạo sau lúc merge); file `--operator` (thiếu thì `null`, sai khuôn thì lỗi).
- Đã chạy sau khi vá lượt 2: `pytest scripts/ci/tests/test_dc_check.py scripts/ci/tests/test_dc_metrics.py` 60 passed
  (93 s); `bash -n`, `ruff check` sạch; ngoài sandbox, trong một clone tạm có toolchain contracts: đổi
  `chat_card_schema.py` ⇒ bước G chạy đủ với `PYTHONSAFEPATH`, lệnh kiểm xanh (8 s).
- Chưa chạy lại sau lượt 2: lệnh kiểm trong sandbox thật của dc (`dc.gates.run_check`); `--accept` có đổi ui-v2;
  `grep -E` của GNU (máy này chỉ có grep của macOS).

## Điều học được khi chạy thật
- Link cả `node_modules/.vite-temp` của clone chính làm vitest ghi ra ngoài sandbox (EPERM) ⇒ chỉ link gói + `.bin`.
- Test bff mở cổng 127.0.0.1 ⇒ `.dc.toml` cần `allow_localhost = true`.
- Test vitest liên quan tới diff cũng gặp test đỏ sẵn ⇒ `check` cũng phải so với merge-base, không chỉ `--accept`.
- dc chỉ giữ 4.000 ký tự cuối của output lệnh kiểm ⇒ lý do đỏ phải in lại ở cuối.
- `git add` vào index tạm làm git cập nhật mtime của object có sẵn trong kho thật (không đổi nội dung); trong
  sandbox thao tác đó bị chặn và không ảnh hưởng kết quả.

## Chưa làm / chưa đo
- `metrics.py` không tự đọc kết quả `test-eks`, độ chính xác của cổng, số lần người can thiệp: người vận hành ghi
  vào file `--operator`. Job `deploy-eks` đỏ sau merge: bản ghi chưa có cột.
- Chờ B quyết ở spec §Reviewer Log: baseline i18n (Pass 1); các mục để lại của Pass 2.
- pytest qua `scripts/test-eks.sh`: chưa chạy lần nào trong stage này (thuộc T-4).
- Lệnh kiểm chưa chạy trong một lượt `dc run` thật (cần `.dc.toml` có trên `ci` trước).
- Job `assurance-selftest` chưa chạy (CI opt-in); image của job không có ruff ⇒ 2 test cần ruff sẽ tự bỏ qua ở đó.

## Khoảng trống của kit (sẽ thành issue ở repo kit, T-5)
1. Không có khoá "vùng cấm" cấu hình được trong `.dc.toml` (đang chặn bằng lệnh kiểm).
2. Message commit `dc: <task>` và tiêu đề MR không theo conventional commit; không cấu hình được.
3. dc không nhận việc trên tracker (gán, trạng thái, milestone).
4. `report.json` thiếu số issue, backend, model, giờ bắt đầu, phát hiện review theo mức, cỡ diff.
5. Output lệnh kiểm bị cắt còn 4.000 ký tự cuối, không báo cho script biết.
6. Không có chế độ chạy cổng của repo trên diff nhánh; mỗi repo phải tự dựng.
