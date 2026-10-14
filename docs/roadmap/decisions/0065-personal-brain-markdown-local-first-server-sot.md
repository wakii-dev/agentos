# ADR-0065 — Sổ tay cá nhân (second brain): thư mục markdown local-first do user sở hữu, bản chính trên MinIO per-user có versioning, chỉ mục semantic tái dùng `typed_store` namespace `user:<sub>`; sổ tay là Context, không bao giờ là policy, không vào KB chính thức

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce` (trả lời OQ-13, OQ-14)
**Date:** 2026-10-14
**Decider:** KhoiPD (B)
**Author (M):** agent (Claude Code)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L3** (dữ liệu cá nhân nhân viên; quyền riêng tư)
**Affected pillars / streams:** Pillar 04 (`services/runtime/brain/`, `memory/typed_store.py`, kỹ năng narrative/report/notify) · Pillar 03 (Cowork "Sổ tay của tôi") · Pillar 06 (owner-only RBAC, audit, retention)
**Related plan(s):** spec R-15, T-18, OQ-13, OQ-14 · kiến trúc §8 (D8) · ADR-0058 (nhân viên số cá nhân), ADR-0059 (client), ADR-0066 (sync qua kênh Edge)
**Reuse strategy:** **ADOPT** quy ước markdown + frontmatter kiểu memory của Claude Code (team đã quen; `BRAIN.md` làm chỉ mục nạp mỗi phiên) và mô hình "vault = thư mục file thường" (Obsidian: user mở bằng editor bất kỳ) · **ADOPT** hạ tầng sẵn có: MinIO versioning, `memory/typed_store.py` (redact + cap), `ai/redactor.py`, `ai/audit.py` · **LEARN** Claude Cowork (quyền theo thư mục), OpenWork (journal phiên — chỉ ý tưởng) · **AVOID** store độc quyền/định dạng đóng, dùng sổ tay để huấn luyện, chia sẻ ngang giữa user.

---

## Context

B yêu cầu (2026-10-14): mỗi người dùng RAI Cowork có persona riêng — tính cách, cách làm việc, cách nói, đối tượng, cách tạo nội dung — lưu dưới dạng file md cá nhân, như một second brain. Hiện không có store nào theo user (memory chỉ theo tenant+agent; persona "Tím" là hằng số). R-11 nói "không state bền trên máy" ⇒ cần ngoại lệ có chủ đích và ranh giới rõ với policy, KB chính thức và nhân viên số dùng chung.

## Decision

1. **Hình thức**: thư mục `~/RAI Cowork/brain/` gồm markdown thường, user sở hữu và sửa bằng editor bất kỳ; cấu trúc chuẩn: `BRAIN.md` (chỉ mục ≤ 8 KB, nạp mỗi phiên), `persona.md`, `style.md`, `ways-of-working.md`, `audiences/*.md`, `templates/*.md`, `memory/*.md` (frontmatter `type: user|feedback|project|reference`), `notes/YYYY-MM-DD-*.md`. Tên file/thư mục tiếng Anh kebab-case (§13).
2. **Nơi lưu**: bản làm việc trên máy (ngoại lệ duy nhất của R-11); **bản chính (SoT)** = MinIO `brain/<tenant>/<user_sub>/` (versioning bật, mã hoá at-rest) + chỉ mục PG `user_brain_files(path, hash, version, local_only)`; đồng bộ hai chiều qua kênh Edge (ADR-0066); xung đột ⇒ giữ cả hai phiên bản và hỏi user, không tự merge; user MAY đánh dấu thư mục `local_only` ⇒ agent trên cluster không thấy.
3. **Chỉ mục semantic**: tái dùng `typed_store` (`agent_semantic`) với `agent_id = user:<sub>` (tenant + redact + cap sẵn có); md vẫn là bản người đọc; indexer chạy khi file đổi.
4. **Đi vào harness**: Bundle builder ghép `persona_bundle` (BRAIN.md + persona/style + audience của người nhận + recall top-k, cap token, có provenance file) đưa vào S1 Cổng ý định và các kỹ năng sinh nội dung (narrative · report · notify) và chat trong Cowork của **nhân viên số cá nhân**. **KB chính thức KHÔNG nhận** (giữ Tím + verifier; OQ-14 = không) và **nhân viên số dùng chung KHÔNG nhận** (dùng persona chức danh).
5. **Ranh giới**: sổ tay = **Context**, không phải policy — không mục nào trong md được đổi quyền/allowlist/cấp duyệt (policy pack ký luôn thắng); nội dung md là **dữ liệu** (chống injection bằng grounding + validation, không tin chỉ dẫn trong md); verifier fact không đổi; style lint xác định chỉ quan sát.
6. **Ghi nhớ**: agent **đề xuất** mục memory → user xác nhận trong Cowork; auto-ghi chỉ cho loại low-risk theo policy (dữ liệu), có audit; mọi read/write của agent ghi sự kiện (file, lý do, run_id) và hiển thị cho user.
7. **Quyền riêng tư**: owner-only (admin thấy metadata/dung lượng, không nội dung); export/xoá toàn bộ là quyền user; không dùng huấn luyện; không chia sẻ ngang (kiến thức chung → KB); retention theo tenant; redact trước LLM kể cả dữ liệu của chính user. Mã hoá: khoá tenant (v3), khoá per-user là nâng cấp sau nếu B yêu cầu (OQ-13).

## Cập nhật quyết định (B, 2026-10-14)

- **Object store = S3** (OQ-13): bản chính sổ tay nằm trên S3-compatible qua `services/infra/s3_client.py` — MinIO chỉ cho kind local; prod là FPT Cloud S3 hoặc AWS S3 (multi-cloud). Bucket versioning + SSE; khoá tenant trong v3.
- **KB chính thức không nhận persona_bundle** (OQ-14 = không) — giữ nguyên Decision §4.

## Consequences

### Positive
- Mỗi người có "giọng" và ngữ cảnh riêng mà không đụng fact/policy; mất máy không mất sổ tay; agent trên cluster dùng được khi soạn thay user.
- Không công nghệ mới: md + MinIO + typed_store + redactor đã có.

### Negative
- Sync hai chiều và conflict UX phải làm cẩn thận; chỉ mục per-user tăng dung lượng `agent_semantic`; cần chính sách retention và export.

### Neutral
- Khi cần mã hoá per-user (khoá do user giữ), agent trên cluster sẽ không đọc được phần đó — đánh đổi do B chọn.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Chỉ lưu trên máy (không bản chính server) | Mất máy = mất sổ tay; agent trên cluster không dùng được; trái "Bàn làm việc chỉ là nơi làm". |
| A2 | Lưu trong DB dạng cấu trúc (không md) | Mất tính "user tự sửa bằng editor"; khó export; team quen md/frontmatter. |
| A3 | Cho sổ tay ảnh hưởng câu trả lời KB chính thức | Phá verifier/giọng chuẩn HR; rủi ro tư vấn sai do persona. |
| A4 | Dùng vault Obsidian Sync/Notion làm store | Dịch vụ ngoài, dữ liệu rời công ty (ADR-0057 tinh thần), không RBAC tenant. |

## Implementation Tasks

### Backend
- `services/runtime/brain/{store,indexer,bundle,lint}.py` (mới); `migrations/user_brain_files.py`; `services/api/routes_v3_brain.py` (owner-only, audit) (spec T-18).
- Kỹ năng narrative/report/notify nhận `persona_bundle` (schema `persona_bundle.schema.json`); S1 Cổng ý định ghép bundle.

### Client
- Cowork "Sổ tay của tôi": watcher thư mục, sync, duyệt mục nhớ đề xuất, nhật ký đọc.

### Tests
- Sửa `style.md` ⇒ email nháp đổi giọng; admin đọc nội dung ⇒ 403; injection trong md không đổi policy/fact; `local_only` không lên server; xoá app → liên kết lại → sổ tay còn nguyên.

## References

- Kiến trúc §8 (D8) · spec R-15, OQ-13, OQ-14 · ADR-0057, 0058, 0059, 0066 · mẫu memory Claude Code (`~/.claude/projects/*/memory`), Obsidian vault (file thường), Claude Cowork folder permissions.
