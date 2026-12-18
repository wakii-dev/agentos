# Digital Workforce Glossary — AgentOS v3 (vi / en)

> **Single source of truth cho TỪ VỰNG** của AgentOS v3: nhãn hiển thị (UI vi + en), tên resource API,
> tên bảng/cột, tên trong tài liệu. Mọi nơi khác nhắc lại từ vựng này là **con trỏ**, phải theo file này.
>
> Nguồn: `docs/specs/v3-digital-workforce.html` **R-1 · R-2b · D-4 · D-4b · T-0** ·
> `docs/design/v3-digital-workforce-sdd.html` ch.2 ·
> ADR [0058](../roadmap/decisions/0058-agent-is-digital-worker-skill-is-node.md) (nhân viên số / kỹ năng) ·
> ADR [0069](../roadmap/decisions/0069-agentos-new-deployment-etl-from-v2.md) (hệ thống mới, tên sạch từ đầu).
>
> **Bản đồ máy-đọc đi kèm:** [`contracts/naming-map.json`](../../contracts/naming-map.json) — dùng cho codemod,
> schema (T-33), hợp đồng (T-34), gate tên sạch (T-20), ETL (T-41). File markdown này giải thích **vì sao**;
> file JSON là **thứ máy đọc**. Hai file phải khớp — sửa một bên thì sửa cả hai trong cùng một MR.

---

## 1. Hệ thứ bậc (D-4)

```
Pháp nhân (tenant)
└── Khối / Phòng ban / Bộ phận (org_unit)
    └── Chức danh (job_role)
        └── Nhân viên số (worker)          ← có persona "An X", danh tính, uỷ quyền L0–L5
            └── Quy trình (workflow)        ← nhân viên số sở hữu NHIỀU quy trình
                └── Kỹ năng (skill)         ← node trong DAG, 1 loại = 1 việc, KHÔNG có tên người
                    └── Ca làm / Bước (run / run_step)
                        └── Bàn làm việc (workstation = máy user có RAI Cowork)
```

**Hai luật dễ sai nhất:**

1. **Persona ở tầng nhân viên số, không ở tầng kỹ năng.** v2 gán tên "An X" cho từng node ⇒ một quy trình 5 bước
   sinh 5 "nhân viên". v3: một nhân viên số có một persona và làm nhiều quy trình; kỹ năng **không mang tên người**
   (ADR-0058 §1–§2).
2. **"agent" của v2 có HAI nghĩa.** Hàng sổ danh tính ⇒ **nhân viên số (worker)**; node trong quy trình ⇒
   **kỹ năng (skill)**. Khi đọc code/DB v2 phải phân biệt trước khi đặt tên v3
   (`contracts/naming-map.json` → `disambiguation`).

---

## 2. Bảng thuật ngữ (SoT cho UI, API, docs)

| Khái niệm (máy đọc) | vi (hiển thị) | en (hiển thị) | v2 gọi là | Định danh v3 |
|---|---|---|---|---|
| worker | **Nhân viên số** | **Digital worker** | agent (bảng `agents`) | bảng `workers`, `worker_id`, `/workers` |
| skill | **Kỹ năng** | **Skill** | agent/node (`agent_spec`) | bảng `skills`, `skill_id`, `/skills` |
| skill_type | **Loại kỹ năng** | **Skill type** | archetype (`agent_types`) | bảng `skill_types`, `/skill-types` |
| skill_version | **Phiên bản kỹ năng** | **Skill version** | — | bảng `skill_versions` |
| skill_recording | **Thao tác đã dạy** | **Recording** | `agent_recordings` | bảng `skill_recordings` |
| workflow | **Quy trình** | **Workflow** | workflow | bảng `workflows`, `/workflows` |
| workflow_version | **Phiên bản quy trình** | **Workflow version** | workflow_version | bảng `workflow_versions` |
| run | **Ca làm** | **Shift** | run / "lần chạy" | bảng `runs`, `run_id`, `/runs` |
| run_step | **Bước** | **Step** | step | bảng `run_steps` |
| workstation | **Bàn làm việc** | **Workstation** | — | bảng `edge_devices`, `/devices` |
| notebook | **Sổ tay** | **Notebook** | — | `/brain` (ADR-0065) |
| job_role | **Chức danh** | **Job role** | — | bảng `job_roles` |
| org_unit | **Khối / Phòng ban / Bộ phận** | **Division / Department / Unit** | `departments` (phẳng) | bảng `org_units` (cây, theo tenant) |
| tenant | **Pháp nhân** | **Legal entity** | tenant | bảng `tenants` |
| catalog | **Thư viện kỹ năng** | **Skill catalog** | — | `/catalog` |
| issue | **Báo sai** | **Issue** | — | bảng `issues`, `/issues` |
| delegation_level | **Cấp uỷ quyền** (L0–L5) | **Delegation level** | delegation level | `workers.delegation_level` |
| worker_invocation | **Lượt gọi kỹ năng** | **Skill invocation** | `agent_invocations` | bảng `worker_invocations` (worker + skill) |
| oshin_so | **Oshin số** | **Oshin số** | — | tên riêng, không dịch; tính năng "Đăng ký Oshin số" (`/work-intake`, quyền `work_intake.*`) |
| six_clear | **6 RÕ** | **6 CLEAR** | — | phiếu 6 RÕ của "Đăng ký Oshin số" (`contracts/schemas/work-intake-six-clear.schema.json`) |

**Ghi nhớ nhãn run.** Tên hiển thị của một lần chạy là **"Ca làm"** (EN **"Shift"**) — B chốt 2026-10-14 (OQ-1).
Định danh máy đọc **vẫn là** `runs` / `run_id` / `/runs`: nhãn đổi, định danh không đổi.

**4 chế độ làm việc** (R-34, D-9) — định danh EN kebab-case, nhãn vi:

| Định danh | vi | en |
|---|---|---|
| `ask-first` | Hỏi trước | Ask first |
| `plan-first` | Lập kế hoạch | Plan first |
| `auto-safe` | Tự chạy an toàn | Auto (safe) |
| `autonomous` | Tự chủ | Autonomous |

---

## 3. Từ CẤM trong chuỗi hiển thị (R-1)

Gate: `node scripts/lint-copy-jargon.mjs` (quét `services/ui-v2/src`, exit ≠ 0 khi vi phạm).
Danh sách cấm là **dữ liệu** trong `contracts/naming-map.json` → `copy_jargon.banned` — lint đọc từ đó, không hardcode.

| Cấm (vi + en) | Dùng thay | Vì sao |
|---|---|---|
| `agent`, `agents` | **Nhân viên số** / Digital worker | Khái niệm kỹ thuật, nghiệp vụ không đọc ra "ai làm gì" |
| `archetype` | **Loại kỹ năng** / Skill type | Từ nội bộ của registry |
| `op-chain`, `op chain` | **Các bước xử lý** / Processing steps | Tên cấu trúc dữ liệu, không phải tên việc |
| `trợ lý` | **Nhân viên số** | v2 *giấu* "agent" bằng "trợ lý"; v3 gọi đúng tên sản phẩm |

Không cấm (được dùng trong copy): **AgentOS** (tên nền tảng), **RAI Cowork** (tên client), **Tím** (persona KB),
**MCP** / **A2A** / **Agent Card** (tên chuẩn ngoài).

Bỏ qua một dòng hợp lệ: thêm marker `lint-copy-jargon-ignore` kèm lý do trên cùng dòng.

---

## 4. Những gì KHÔNG đổi tên

- **Chuẩn / thư viện ngoài:** HTTP header `User-Agent`, `navigator.userAgent`, `agentgateway` (MCP gateway OSS),
  **Agent Card** + `/.well-known/agent-card.json` (chuẩn A2A), **MCP**, `temporalio`, OWASP **Agentic** Top 10.
- **Tên lịch sử trong tài liệu và đường ETL:** mọi chỗ mô tả hiện trạng v2 (`agents`, `agent_id`, `AGENTOPS_*`,
  host `agentops.test`) giữ nguyên — đó là **nguồn đọc**, không phải đối tượng bị đổi tên.
- **3 định danh carve-out của ADR-0069 §6:** `agentops_llm_decision_total`, `AGENTOPS_TEST_PG_URL`,
  `AGENTOPS_VAULT_KEY`. Ngoài 3 mục này, mọi định danh **mới** dùng `agentos` / `AGENTOS_`.
- **`ai_invocations`** giữ tên (D-4b) — đừng lẫn với `agent_invocations` (→ `worker_invocations`).

---

## 5. Luật đặt định danh (rules §13.1)

- **Định danh trên URL/URI, slug, tên file/thư mục, object key, tên resource K8s, topic/queue:**
  tiếng Anh, ASCII lowercase **kebab-case** (`/skill-types`, `/workforce/org-chart`, `reconciliation-*.md`).
  **CẤM** tiếng Việt không dấu (`/nhan-vien-so`, `huong-dan-*.html`).
- **Nhãn hiển thị vẫn tiếng Việt** (nav, tiêu đề, breadcrumb, copy) + bản `en` cân bằng (R-35).
- **Python:** `snake_case` module/hàm, `CamelCase` class. **TypeScript:** `camelCase` biến, `PascalCase` component.
- **API path theo resource, KHÔNG tiền tố version, KHÔNG alias** (ADR-0069 §3); decorator **không** prefix `/api/`
  (ingress strip — rules §5.6).

---

## 6. Dùng file này ở đâu

| Việc | Dùng gì |
|---|---|
| Viết schema mới (T-33) | `naming-map.json` → `tables`, `columns`, `columns_dropped`, `enum_values` |
| Codemod mã nguồn (chặng 0b) | `naming-map.json` → `apply_order`, `keep`, `identifiers`, `python_modules`, `file_renames` |
| Viết OpenAPI / JSON Schema (T-34) | `naming-map.json` → `api_paths`, `jwt_claims` + bảng §2 |
| Gate tên sạch (T-20) | `naming-map.json` → `keep`, `exclude_paths`, `env_carve_out`, `metric_carve_out` |
| ETL v2 → v3 (T-41) | `naming-map.json` → `tables`, `columns`, `enum_values` (cột trái = **nguồn đọc**) |
| Viết nhãn UI / i18n (T-3, T-4, T-37) | bảng §2 + danh sách cấm §3 |
