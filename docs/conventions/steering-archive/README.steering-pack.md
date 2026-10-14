---
inclusion: manual
---

# AgentOps Steering Pack — `.kiro/steering/`

> **Nguồn chân lý về "cách làm" của dự án `frt-aix-bo`.** Các file `.md` ở đây là
> **Kiro steering rules**: agent (Kiro/Cursor/…) tự nạp theo `inclusion` mode ở
> front-matter để enforce quy trình + kiến trúc + guardrail của team.
>
> Version-controlled → cứ `git pull` là cả team có cùng luật. Sửa luật = mở MR như code.

---

## Cách Kiro nạp (front-matter `inclusion`)

Mỗi file mở đầu bằng YAML front-matter:

```yaml
---
inclusion: always            # nạp MỌI session
---
```
```yaml
---
inclusion: fileMatch         # chỉ nạp khi context có file khớp
fileMatchPattern: 'services/ui/**'
---
```
```yaml
---
inclusion: manual            # chỉ nạp khi được gọi tên (template/tham chiếu)
---
```

---

## Bản đồ pack (category → file → khi nào áp dụng)

### 1. Process — CÁCH LÀM VIỆC (mới package cho team)
| File | inclusion | Nội dung |
|------|-----------|----------|
| `working-model.md` | always | Plan-first + spec, **sub-agent DAG**, HTML doc style, stay-on-track, **Code-Health Guardrails** (§4.1). Trỏ sang review + security. |
| `review-quality.md` | always | **Senior review loop** sau implement: self-patch, review-loop, **scope-completeness · boundary-shape · technology-freshness**, severity `[P0]–[P3]`. |
| `security-precommit.md` | always | **Secret/PII scan bắt buộc** trước mọi commit/push — pattern catalog + workflow, không bypass. |
| `large-plan-execution.md` | manual | Template orchestrate plan lớn (>7 deliverables / có dependency chain). Gọi khi cần. |

### 2. Architecture invariants — KHÔNG ĐƯỢC VI PHẠM
| File | inclusion | Nội dung |
|------|-----------|----------|
| `architecture-conformance.md` | always | Platform tổng quát — **KHÔNG per-case hardcode**; fix ở generic tier. |
| `teams-wizard-architecture.md` | always | Teams/new wizard — **1 workflow, 1 shared edit-surface** (INV-1/INV-2). |

### 3. Engineering standards
| File | inclusion | Nội dung |
|------|-----------|----------|
| `infrastructure.md` | always | **Postgres-only**, production-like (kind + Helm), no SQLite/mock/file-state. |
| `deploy.md` | always | Local kind redeploy + **E2E qua cluster** + CI `env.ci` là source-of-truth. |
| `frontend.md` | fileMatch `services/ui/**` | FE rules P0/P1: semantic token, router, typed api layer, a11y. |

### 4. Governance / ops
| File | inclusion | Nội dung |
|------|-----------|----------|
| `bmad.md` | always | **B/M/A/D roles** + Delegation Level; L3+ cần human approval trước merge. |
| `techdebt.md` | always | **Ledger-first** — ghi nợ vào `docs/techdebt/TECHDEBT.md`, xử theo batch. |

---

## Identity cá nhân — mỗi dev tự cấu hình (KHÔNG commit vào pack)

Pack này **cố ý không chứa identity cá nhân**. Mỗi dev tự khai của mình ở
**global** (không version-controlled), để spec Owner / commit author / doc attribution đúng người:

- Tạo `~/.kiro/steering/identity.md` (global, chỉ trên máy bạn), ví dụ:
  ```markdown
  ---
  inclusion: always
  ---
  # My Identity
  - Name/handle: <YourName> · Email: `<you>@fpt.com>`
  - Dùng email này cho spec Owner, commit author, doc attribution.
  ```
- Hoặc dựa vào `git config user.email` cho commit author.
- **TUYỆT ĐỐI không** commit identity cá nhân vào `.kiro/steering/` của repo (shared).

---

## Dùng thế nào

1. Clone/pull repo → agent tự nạp `always` + file khớp `fileMatch` mỗi session.
2. Trước khi build feature: đọc `working-model.md` + gate của `architecture-conformance.md`.
3. Sau khi implement: chạy `review-quality.md` loop.
4. Trước commit/push: chạy `security-precommit.md` scan (không skip).
5. Plan lớn: gọi `large-plan-execution.md`.

**Sửa luật:** mở MR sửa file tương ứng (review như code). Deviation cần lý do rõ / ADR.
