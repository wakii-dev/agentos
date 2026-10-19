# v3-docs-r3 — Stage 1 (board review) — DONE

> Ghi phản hồi của B vào board review (VI + EN) mà **không sửa** nội dung đánh giá gốc của board.
> Ngày: 2026-10-14 · Repo: `/Users/koi/Documents/workspaces/agentos`

## 1. Files changed (chỉ 2 file, như scope cho phép)

| File | Thay đổi | Dòng |
|---|---|---|
| `docs/architecture/v3-digital-workforce-board-review.html` | +1 mục mục lục, +1 section `#ch11` "Quyết định của B — 2026-10-14" | +116 / −0 |
| `docs/architecture/v3-digital-workforce-board-review.en.html` | +1 TOC item, +1 section `#ch11` "Builder decisions — 2026-10-14" | +116 / −0 |

**Diff là thuần bổ sung** — `git diff -U0 | grep '^-[^-]'` → rỗng; 2 hunk mỗi file (`@@ -86,0 +87 @@` mục lục, `@@ -421,0 +423,115 @@` section mới). §1–§10 của board không đổi một byte.

File đọc (không sửa): `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` (nguồn sự thật cho mọi quyết định ghi vào §11).

> `git status` còn báo `docs/roadmap/decisions/0058-*.md` và `docs/specs/v3-digital-workforce.html` modified — **không do stage này**; stage này chỉ ghi 2 file board review + handoff này.

## 2. Nội dung đã ghi (§11, cấu trúc giống nhau ở VI/EN)

| Mục | Nội dung |
|---|---|
| 11.1 | Nền thay đổi: v3 = AgentOS, deployment + DB mới, ETL v2→v3, chuyển user theo bộ phận, local `agentos`/`agentos-infra` + `agentos.test`, brand `agentos-*` + ADR-0069 |
| 11.2 | **Bảng OQ-23…OQ-38** (16 dòng, đủ) → quyết định B, nhãn `đồng ý` / `khác board` / `không còn` + lý do ngắn khi khác board |
| 11.3 | **Bảng 7 P0** → B-P0-1 `đóng` (hệ thống mới, không RENAME); B-P0-2…7 `xử lý trong spec/SDD lượt này` (B-P0-6 một phần thay: bỏ dòng năng lực kỹ sư×tuần; B-P0-7 giữ spike, Win+mac cùng lúc) |
| 11.4 | **Release train: 3 chặng chạy SONG SONG** (`khác board`) — bước 0 barrier schema/tên mới, rồi 3 node song song (`∥`), Win+mac cùng lúc, Linux sau; callout giải thích số đo "done" thành cổng phát hành của chính chặng |
| 11.5 | **Quyết định mới không có trong board**: (a) polyglot ADR-0067 (bảng tầng→công nghệ: BFF TS/Fastify, Granian, **Edge Gateway Rust tokio+axum**, Tauri 2, **bỏ sidecar Python**) + luật contract-first/guardrail/OTel + "không port hết sang Rust"; (b) BFF token-handler ADR-0068; (c) chế độ làm việc kiểu Claude (4×3) |
| 11.6 | Quyết định kèm: "Ca làm"/Shift (khác board), marketplace khép vòng trong v3 (khác board), golden synthetic, HO, bỏ `archetype`, revoke |
| 11.7 | 4 OQ còn mở (cert Authenticode/Apple ID · endpoint vLLM GPU · metadata SSO + danh sách MCP/REST · máy Win có OpenSSH) |

**Các OQ ghi rõ "khác board"**: OQ-23 (không còn), OQ-24 (S3), OQ-25 (đội AI agent, cohort Win+mac), OQ-29 (path không prefix version), OQ-30 (EN làm luôn), OQ-32 (đảo mobile Tauri ↔ FPT Chat), OQ-33 (extension trong trình duyệt user, không clone profile), OQ-35 (Redis giả định HA), OQ-37 (`devices.manage` chỉ IT; `screen`/`desktop_action` user tự duyệt), OQ-38 (không còn). Còn lại `đồng ý` (26, 27, 28, 31, 34, 36 — kèm bổ sung).

## 3. Hợp đồng / shape

Không có hợp đồng code. Hợp đồng tài liệu duy nhất: **khi §1–§10 (board) và §11 (B) lệch nhau thì §11 thắng** — đã ghi thành note cuối §11 ở cả 2 bản. Dòng board mất đối tượng (B-P0-1, OQ-23, OQ-38, B-P1-11…14) **giữ nguyên** trong §3/§4 để lưu lịch sử lý luận.

Style: dùng lại đúng class CSS có sẵn (`card`, `callout ok`, `tablewrap`, `pill go|cgo|p0|p3`, `flow`/`fnode srv|dev|out|gate`/`farrow`, `small`, `muted`) — không thêm CSS, không thêm dependency, không mermaid/ASCII-art.

## 4. Exit gate (đã chạy, output thật)

```
== HTMLParser ==
OK  docs/architecture/v3-digital-workforce-board-review.html      bytes=128030
OK  docs/architecture/v3-digital-workforce-board-review.en.html   bytes=138399

== grep -c OQ-38 (HEAD vs working tree) ==
...board-review.html     before=9  after=13  delta=+4
...board-review.en.html  before=9  after=13  delta=+4
```

Kiểm thêm (cùng script python3, cả 2 file):
- `h2 id` = ch1…ch11, **unique**; **0 link mục lục chết**.
- 16 dòng `OQ-23`…`OQ-38` có đủ trong `#ch11`; 7 dòng `B-P0-1`…`B-P0-7` có đủ.
- Khoá polyglot có mặt: `Fastify 5.12.7`, `openid-client`, `Granian 2.8.4`, `tokio + axum`, `Tauri 2 (CLI 2.12.2)`.

Test count: không có unit/E2E cho stage docs-only (0 test thêm). Không chạy build/deploy.

## 5. Context7 / version

**Không gọi Context7 ở stage này** — stage chỉ *ghi lại* quyết định của B, không tự đề xuất công nghệ. Mọi version trong §11.5 (Fastify 5.12.7 · openid-client 6.8.8 · Granian 2.8.4 · msgspec 0.22 · orjson 3.13 · openapi-typescript 7.13 · Tauri CLI 2.12.2 · Temporal Rust SDK GA 2026-09-23) **chép nguyên văn từ `v3-digital-workforce-decisions-2026-10-14.md`**, trạng thái `carried-from-B, chưa verify lại ở stage này`. Stage sau (sửa SDD/ADR-0067…0069) **phải** Context7 verify từng version trước khi code và ghi vào §Design.

## 6. Việc cho stage sau

1. ADR mới: **0067** (polyglot), **0068** (BFF token-handler), **0069** (brand + env prefix `AGENTOS_*`) — chưa tồn tại, phải tạo.
2. Viết lại spec/SDD theo §11: xoá đường rename vật lý, thêm ETL v2→v3, path không prefix version, EN i18n, mobile Tauri vào v3, marketplace khép vòng, `edge_jobs.kind` bỏ `'op'`, bỏ cột `archetype`.
3. Sửa 7 P0 theo §11.3 (B-P0-1 chỉ cần ghi "đóng + lý do", không code).
4. §Reviewer Log của spec: thêm `Pass 3 — quyết định B 2026-10-14` (append-only).
