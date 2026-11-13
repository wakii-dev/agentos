# v3-docs-r3 · Stage 1 (spec VI) — DONE

> Ngày: 2026-10-14 · Owner: KhoiPD@fpt.com · Vòng 3
> SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` (ưu tiên tuyệt đối)
> Nguồn finding: `docs/architecture/v3-digital-workforce-board-review.html` (7 P0, 53 P1, release train, OQ-23…38, §8 danh sách sửa sự thật)
> **Stage EN đọc file này** để đồng bộ `docs/specs/v3-digital-workforce.en.html`.

## 1. File đã đổi (đúng 1 file)

| File | Trạng thái |
|---|---|
| `docs/specs/v3-digital-workforce.html` | sửa (441 → 606 dòng, +431/−98 theo `git diff --stat`) |

Không sửa file nào khác. (`git status` cho thấy các file architecture/SDD/ADR do **stage khác** đang sửa song song — không phải stage này.)

## 2. Requirements mới / sửa

| ID | Nội dung | Priority |
|---|---|---|
| **R-2b** (sửa) | Tên sạch từ đầu trong hệ thống mới — **KHÔNG rename tại chỗ**; gate: `grep` định danh cũ = 0 ngoài allowlist, `grep -c "RENAME"` = 0, migration + boot ×2 trên DB trắng. Thay bản "đại phẫu rename" ⇒ đóng B-P0-1 + OQ-23 | Must |
| **R-2** (ghi chú) | Thêm note "vòng 3 sửa": path `/v3/*` và mệnh đề "không rename" đã bị thay bởi R-2b + D-4b | Must |
| **R-8 / R-8b / R-9** (ghi chú) | R-8: bỏ `replay_engine.py` trên máy ⇒ tay trình duyệt = extension (R-33). R-8b: desktop automation viết **Rust**, Win+mac cùng lúc, Linux sau và không desktop automation, vision hoãn. R-9: overlay **native** (B-P0-5) + trần chế độ (R-34) | Must |
| **R-28** (nâng) | Marketplace khép vòng **đủ trong v3** (publish → install materialize → upgrade → uninstall), install 2 lần idempotent | Should → **Must** |
| **R-29** | Số đo sản phẩm: 5 số đo + baseline funnel trước chặng 2 + 6 metric `agentos_*` + kế hoạch theo **stage/agent** (đóng B-P0-6) | Must |
| **R-30** | ETL v2→v3 idempotent + đối soát dòng/checksum (5 nhóm dữ liệu, ca làm 90 ngày) + chuyển user theo bộ phận + **tắt v2 sau +30 ngày** | Must |
| **R-31** | BFF token-handler (Fastify + openid-client, cookie HttpOnly, CSRF, không nghiệp vụ/LLM) — trình duyệt không giữ token | Must |
| **R-32** | Edge Gateway **Rust** (tokio + axum), outbox per-device, EdDSA, revoke ≤ 5 s, `cargo clippy -D warnings` | Must |
| **R-33** | Extension MV3 + 2 chế độ phiên (B: Chrome user đang dùng = mặc định; A: profile riêng Cowork theo lịch) + tải/đẩy file; **không clone profile** | Must |
| **R-34** | 4 chế độ làm việc (`ask-first`/`plan-first`/`auto-safe`/`autonomous`) dưới trần policy + **Undo 30 s**; test ma trận 4×3 | Must |
| **R-35** | i18n **EN** trong v3 (catalog vi/en balanced, `scripts/i18n-check.mjs`) | Must |
| **R-36** | Mobile Tauri **ngay trong v3** (chat · duyệt L3+ · sổ tay · thông báo); FPT Chat inbound để sau | Must |
| **R-37** | Granian thay uvicorn + msgspec/orjson/polars + `py-spy`; baseline **5,3 rps/pod**, mục tiêu **≥ 15 rps/pod**, TTFF p95 ≤ 1,4 s | Must (Granian) / Should (mốc) |
| **R-38** | Contract-first polyglot: OpenAPI + JSON Schema = SoT, codegen 3 ngôn ngữ, `make contracts-check` diff = 0, 3 linter CI, OTel xuyên 4 tầng | Must |

## 3. Tasks — tổ chức lại theo 3 chặng SONG SONG

- **CHẶNG 0 (barrier duy nhất, làm đầu tiên):** T-0 · **T-33** schema mới (CHECK đúng tên + đủ trạng thái, enum `edge_jobs.kind` không có `'op'`) · **T-34** hợp đồng + codegen + 3 linter · **T-35** scaffolding polyglot + namespace `agentos`/`agentos-infra` + host `agentos.test` · T-20 (đổi nghĩa: **gate tên sạch**, không còn codemod rename).
- **CHẶNG 1 "Tin cậy lần chạy"** (song song): T-1…T-4, T-26…T-32, T-15, T-16, T-23 + mới **T-36** BFF · **T-37** i18n EN · **T-38** marketplace đủ vòng · **T-39** Granian · **T-40** số đo sản phẩm · **T-41** ETL + cutover.
- **CHẶNG 2 "Làm việc nơi có dữ liệu"** (gate vào = **T-42 spike** trên máy Win/mac thật — B-P0-7): T-5, T-6, **T-7 Edge Gateway Rust**, T-8, **T-9 local runtime Rust** (thay PyInstaller/sidecar — đã bỏ), **T-43 extension + 2 chế độ + file**, T-10…T-13, **T-44** 4 chế độ + Undo, T-17, T-18, **T-45 mobile Tauri**, T-21 ký số.
- **CHẶNG 3 "Lực lượng số"**: **T-22 desktop automation Rust**, T-14, T-19, T-24 (phát hành + chuyển user + tắt v2), **T-46 Linux (sau, không desktop automation)**.
- Mỗi chặng có dòng **"Done = số đo"**; mọi task trạng thái ⬜.
- **Đã bỏ:** task đóng gói PyInstaller / sidecar Python; task codemod rename lõi.

## 4. Open Questions

- **Đã trả lời (date 2026-10-14):** OQ-1 ("Ca làm"/Shift) · OQ-20 (marketplace trong v3) · OQ-21 (personal L≤2 tự duyệt) · OQ-22 (bỏ cột `archetype`) · **OQ-23 = KHÔNG CÒN ÁP DỤNG** · OQ-24 (A = KhoiPD, DPIA ×3, S3 FPT Cloud **hoặc** AWS) · OQ-25 (đội = AI agent, đo bằng stage; cohort ~10 kế toán FPTShop Win+mac; demo chặng 1) · OQ-26 (HO chỉ đọc, gộp frt→ho, admin = KhoiPD) · OQ-27 (Gemma 4 readout, không Jev API, clarify-only khi chưa có GPU endpoint) · **OQ-28** (máy không chạy op, bỏ `'op'`) · **OQ-29** (path theo resource, không tiền tố version, không alias) · **OQ-30** (có EN) · OQ-31 (Tier-0/1) · **OQ-32** (mobile ngay, FPT Chat sau) · **OQ-33** (A+B, không clone profile) · **OQ-34** (4 chế độ + Undo 30 s) · OQ-35 (Redis giả định HA) · OQ-36 (SSO công ty broker vào Keycloak) · OQ-37 (`devices.manage` chỉ IT; `screen`/`desktop_action` user tự duyệt; vision hoãn) · **OQ-38 = KHÔNG CÒN ÁP DỤNG**.
- **Mở mới (§9 file quyết định)** — Decision = `MỞ`, Date = `mở 2026-10-14`:
  - **OQ-39** cert Windows Authenticode + Apple Developer ID (B kiểm) — chặn **phát hành pilot**, không chặn dev/spike.
  - **OQ-40** endpoint vLLM GPU cho bake-off decision tier — chưa có ⇒ clarify-only, T1 off.
  - **OQ-41** metadata SSO công ty + danh sách endpoint MCP/REST Inside/SSC — chưa có ⇒ Golden 2 chạy mock MCP.
  - **OQ-42** máy Windows có OpenSSH cho E2E từ xa (đến chặng 2).

## 5. Design

- **D-1** kiến trúc lại theo polyglot + thêm lớp "Di chuyển" (ETL + v2 song song). **D-2** bỏ op trên máy. **D-4b** đổi thành **bản đồ tên cho schema mới (không `RENAME`)**, cột trái = nguồn đọc của ETL. **D-5** canonical path theo ngôn ngữ (BFF/extension/ETL/edge-gateway Rust; bỏ dòng sidecar Python) + 6 hợp đồng biên. **D-6** bảng công nghệ **đã chốt** (bỏ PyInstaller/sidecar Python, **xoá Electron**).
- **Mới: D-7** bản đồ ngôn ngữ (visual HTML bằng CSS box, dùng CSS var — không sơ đồ dạng text) · **D-8** xử lý 7 P0 (B-P0-1…7) · **D-9** ma trận 4 chế độ × 3 cấp hiệu ứng.
- **ADR:** liệt kê 0058…0069; slug mới đã khớp file thật: `0067-polyglot-language-placement`, `0068-bff-token-handler-fastify`, `0069-agentos-new-deployment-etl-from-v2`.
- **Autonomous Decisions** ghi rõ: đánh số R/T/OQ, mốc ≥ 15 rps/pod, mốc ≥ 2 000 WSS/pod, tên metric/script/schema mới (đều gắn `mới`), tập trạng thái workflow, và **ghi chú lệch**: B nói "ui-v2 đã có i18n" nhưng grep cho thấy ui-v2 **chưa** có lớp i18n (nhãn VI hardcode `services/ui-v2/src/lib/labels.ts`); khuôn chỉ có ở legacy `services/ui/src/i18n/{en,vi}.json`. Quyết định "có EN" giữ nguyên.

## 6. Version đã verify (2026-10-14) — stage EN dùng lại, không kiểm lại

| Thư viện | Version | Nguồn |
|---|---|---|
| fastify | 5.12.7 | `npm view` |
| openid-client | 6.8.8 | `npm view` |
| openapi-typescript | 7.13.0 | `npm view` |
| @tauri-apps/cli · crate `tauri` | 2.12.2 · 2.12.3 | `npm view` · crates.io |
| granian | 2.8.4 | PyPI (lưu ý `pip index` trên Python 3.9 trả 2.5.7 do `Requires-Python`) |
| msgspec · orjson | 0.22.0 · 3.13.0 | PyPI (Python 3.9 trả 0.20.0 · 3.11.5) |
| maturin | 1.15.0 | `pip index` + PyPI |
| tokio · axum | 1.53.3 · 0.8.9 | crates.io `max_stable_version` |
| crate `windows` | 0.62.2 | crates.io |

Fact code đã verify: `infra/docker/api.Dockerfile:55` còn `CMD ["uvicorn", …]` · `services/ui-v2/src/lib/authToken.ts:6` = `AUTH_TOKEN_KEY = "agentops-v2.token"` · baseline `~5,3 rps/pod`, TTFF p95 1,4 s trong `docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md` · ui-v2 **0 hit** `i18n`/`useTranslation`.

## 7. Exit gate — kết quả thật

```
$ python3 -c "import html.parser,sys;html.parser.HTMLParser().feed(open('docs/specs/v3-digital-workforce.html').read());print('parse ok')"
parse ok

$ grep -c 'Pass ' docs/specs/v3-digital-workforce.html
3                      # Pass 0 · Pass 1 · Pass 2 (append-only, không ghi đè)

$ grep -n 'mermaid' docs/specs/v3-digital-workforce.html
(rỗng)

$ grep -c '<td>—</td><td>—</td>' docs/specs/v3-digital-workforce.html
0                      # OQ-20…38 không còn trống (trước khi sửa: 3)
```

Kiểm thêm khi render qua HTTP local (Playwright, đã tắt server sau khi xong):
`h2` = 9 đúng thứ tự template (Changelog · Context · Requirements · Design · Tasks · Verification · Open Questions · References · Reviewer Log) · 21 `h3` · 15 bảng · 2 khối sơ đồ visual (D-1 17 node, D-7 16 node) render có chiều cao thật · `badCells` (tr > 5 cột) = 0 · ô `<td>` rỗng = 0 · overflow ngang = 0 · console chỉ 1 lỗi `favicon.ico 404` (không liên quan nội dung).

## 8. Lưu ý cho stage EN

1. Bản VI là **nguồn**; dịch đúng thuật ngữ: Ca làm = **Shift** · Nhân viên số = **Digital Worker** · Kỹ năng = **Skill** · Quy trình = **Workflow** · Bàn làm việc = **Workstation** · Chức danh = **Job role** · chế độ: giữ nguyên định danh `ask-first` / `plan-first` / `auto-safe` / `autonomous`.
2. **Giữ nguyên** mọi định danh máy đọc (path `/workers`, `/skills`, `/runs`, `/devices`; tên file/slug ADR; tên metric `agentos_*`; `edge-job.schema.json`) — không dịch, không đổi kebab-case.
3. **Giữ 3 câu "KHÔNG CÒN ÁP DỤNG"** (OQ-23, OQ-38, B-P0-1) — đây là quyết định, không phải chỗ trống để điền.
4. Bản EN phải có **Pass 2** tương ứng trong Reviewer Log (append, không ghi đè Pass 0/1) và cùng 4 exit gate.
5. Chưa làm ở stage này: SDD, tài liệu kiến trúc, nội dung ADR-0067/0068/0069 (các stage khác đang chạy song song).
