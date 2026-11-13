# ADR-0069 — AgentOS v3 là **hệ thống mới chạy song song** AgentOps v2: deployment riêng, schema sạch (không `RENAME`, không compat-view), ETL idempotent có đối soát, chuyển user theo bộ phận, tắt v2 sau bộ phận cuối + 30 ngày; API theo resource không tiền tố version; env prefix `AGENTOS_*` + metric namespace `agentos_*`

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11). Di chuyển dữ liệu người dùng ⇒ tham chiếu **DPIA** (Cowork · Sổ tay · HO).
**BMAD Delegation Level:** **L3** (di chuyển dữ liệu sản xuất, cutover người dùng, tắt hệ thống đang chạy — không đảo ngược được nếu làm sai)
**Affected pillars / streams:** Pillar 04 (schema mới, ETL) · Pillar 05 (namespace/chart/ingress/DNS, DevOps GitOps) · Pillar 06 (governance cutover, audit, retention) · Pillar 03 (FE trỏ API mới)
**Related plan(s):** SoT `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §0, §2 · **thay OQ-23, xoá B-P0-1** · ADR-0058 (tên sạch từ đầu), ADR-0067 (ngôn ngữ theo tầng), ADR-0066/0068 (chart mới), ADR-0062 (gộp tenant `frt`→`ho`)
**Reuse strategy:** **ADOPT** hạ tầng và khuôn code đã chạy của v2 (Helm chart, migrations runner `services/runtime/migrate.py`, `services/infra/s3_client.py`, bootstrap kind) — **copy khuôn, không chia sẻ dữ liệu**; **AVOID** mọi hình thức sửa tại chỗ trên DB v2.

---

## Context

v3 = **AgentOS**, repo riêng (GitLab `frt-public-projects/aix-bo/agentos`), **không còn là nâng cấp tại chỗ** của AgentOps v2. Đã verify: commit gốc `54d9eed chore: init AgentOS (v3) from frt-aix-bo @4588cb94`.

**Tại sao không sửa tại chỗ (B-P0-1 — đã verify trên code):** repo **replay toàn bộ DDL idempotent mỗi lần boot** — `services/runtime/store.py:187-188` gọi `migrations.ensure_schema(...)`, dẫn tới `services/runtime/migrations/__init__.py::apply` → `_apply_all` (dòng 271+) chạy **toàn bộ `POSTGRES_SCHEMA`** mỗi lần. Trong mô hình đó, một migration `RENAME agents → workers` có guard `to_regclass('workers') IS NULL` sẽ (a) để DDL cũ **tạo lại `agents` rỗng** mỗi boot, hoặc (b) nếu codemod DDL cũ thành `workers` thì `workers` **rỗng được tạo trước**, guard false, `agents` **không bao giờ** được rename ⇒ **mất toàn bộ worker**. Thêm vào đó: 26 FK/ALTER lịch sử trỏ tên cũ, 27 constraint/index tên `*agent*` không tự đổi, và phải có **cửa sổ bảo trì** (OQ-23). Deployment mới đạt đúng mục tiêu "tên sạch" (ADR-0058 §5) mà **không** mang lớp rủi ro này.

**Tại sao phải nói rõ env prefix:** đã đếm trên code — **667 tên env `AGENTOPS_*` khác nhau** trong `services/**/*.py`, và việc đọc env **không tập trung**: 90 file đọc `os.environ`/`os.getenv`, trong đó chỉ **10** file là module config. Nên "đổi prefix" **không** là thao tác một chỗ; phải quyết định tường minh kèm đánh đổi.

## Decision

### 1. Hai hệ chạy song song (MUST)

- **AgentOS v3 = deployment mới**, **không** dùng chung DB / bucket / realm / namespace với v2.
- **Local (kind) — sửa 2026-10-15 (B):** **kind cluster riêng `agentos`** (`infra/kind/cluster.yaml`), ingress hostPort **8080/8443** (v2 giữ 80/443 trên `ho-agentops`), host **`agentos.test`** → `https://agentos.test:8443`; namespace **`agentos`** (app) + **`agentos-infra`** (PostgreSQL · Keycloak · Temporal · MinIO riêng). Lý do đổi: 2026-10-15 Docker VM dùng chung cạn RAM (load ~290) làm API server `ho-agentops` timeout cho cả v2 lẫn v3; cluster riêng cho phép `kind delete cluster --name agentos` mà không chạm dữ liệu v2, và `scripts/deploy-fast.sh` có guard từ chối mọi context/ns/image `agentops`. *(Bản gốc 2026-10-14: dùng chung cluster `ho-agentops` — đã thay.)*
- **Prod:** cluster/namespace riêng theo DevOps GitOps; domain AgentOS do DevOps cấp. v2 tiếp tục phục vụ tới khi tắt (§4).
- Brand hạ tầng: chart/image/deployment/namespace đặt **`agentos-*`** (`agentos-api`, `agentos-ui`, `agentos-worker`, `agentos-bff`, `agentos-edge-gateway`).

### 2. Schema sạch từ đầu (MUST) — không `RENAME`, không compat-view, không alias

- DB mới được tạo bằng migrations của repo mới với **tên đích ngay từ lần đầu** (`workers`, `skills`, `skill_types`, `job_roles`, `org_units`, `workflows`, `runs`, `worker_invocations`… — ADR-0058 §5).
- **CẤM**: migration `RENAME` trên dữ liệu sản xuất; compat-view/alias "tạm"; cột/bảng mang tên cũ "cho tương thích".
- ⇒ **B-P0-1 không còn tồn tại**; **OQ-23 (cửa sổ bảo trì để rename) bị xoá**, thay bằng cutover theo bộ phận (§4).
- Migration vẫn **idempotent** (`IF NOT EXISTS`), chạy **2 lần không lỗi**, qua `services/runtime/migrate.py` (khuôn hiện có).

### 3. API theo resource, **không tiền tố version** (MUST)

- `/workers`, `/skills`, `/skill-types`, `/runs`, `/devices`, `/brain`, `/mcp`, `/a2a` — **không** `/v1`, `/v3`, **không** alias (thay OQ-29 cũ).
- Metadata ở **gốc origin** khi chuẩn yêu cầu (`/.well-known/oauth-protected-resource/mcp` — ADR-0060; `/.well-known/agent-card.json` — ADR-0062).
- Slug/path/định danh trên URL là **tiếng Anh, ASCII lowercase kebab-case** (rules §13.1).

### 4. ETL v2 → v3 (MUST: chạy lại được + đối soát)

**Phạm vi (đúng danh sách B chốt):**

| Nhóm | Nội dung | Ghi chú |
|---|---|---|
| Quy trình | `workflows` + **version** | giữ lịch sử version; map id cũ → id mới |
| Thao tác đã ghi | recording | kèm artifact trên object store (S3-compatible, `services/infra/s3_client.py`) |
| Tri thức | KB **văn bản + chunk + FAQ** | re-embed nếu model/chiều khác; đối soát số chunk |
| Danh tính | user · role · tenant | **gộp tenant `frt` → `ho`** (ADR-0062) |
| Lịch sử chạy | **90 ngày gần nhất** | run cũ hơn **ở lại v2 chế độ chỉ-đọc** |

**Luật ETL:**
1. **Idempotent**: chạy lại không nhân bản (upsert theo khoá tự nhiên + bảng map `etl_id_map(entity, src_id, dst_id)`); có **watermark** per entity để chạy nhiều lượt (lượt đầu dài, lượt chốt ngắn).
2. **Đối soát bắt buộc**: so **số dòng** và **checksum** (hash nội dung đã chuẩn hoá) nguồn ↔ đích cho từng nhóm; **lệch ⇒ fail-loud**, không "tiếp tục và cảnh báo"; báo cáo đối soát lưu lại làm bằng chứng cutover.
3. **Một chiều**: v2 → v3. **Không** dual-write, **không** sync hai chiều (§Alternatives A3).
4. **Cấu hình nguồn tách riêng**: job ETL đọc kết nối v2 bằng **khoá riêng** (`AGENTOS_ETL_SOURCE_DB_URL`, `AGENTOS_ETL_SOURCE_S3_*` — **mới**), **không** đọc chung biến môi trường của core v3 và **không** trộn hai bộ cấu hình trong một tiến trình dài hạn.
5. **Dry-run trước**: chế độ chỉ đọc + in báo cáo đối soát, không ghi.
6. **Dữ liệu cá nhân mới (sổ tay/brain) KHÔNG nằm trong ETL** — v2 không có; tạo mới trong v3 (ADR-0065).

### 5. Cutover theo bộ phận (MUST)

1. Chuyển **dần theo bộ phận** (không big-bang): bộ phận nào chuyển thì ETL lượt chốt cho bộ phận đó → user đăng nhập hệ mới → **v2 chuyển chỉ-đọc cho bộ phận đó**.
2. **Tắt v2 sau khi bộ phận cuối cùng chuyển xong + 30 ngày.** Trong 30 ngày đó v2 là **chỉ-đọc toàn hệ** (tra cứu lịch sử).
3. **Rollback của một bộ phận** = mở lại quyền ghi trên v2 cho bộ phận đó + đánh dấu dữ liệu đã ghi ở v3 là `migration_rollback` (không xoá, có audit) + chạy lại ETL ở lượt sau. Rollback **không** phải xoá hệ mới.
4. Mỗi lượt cutover có **bằng chứng**: báo cáo đối soát (§4.2) + checklist RAI (L3) + người ký (A = KhoiPD).

### 6. Danh pháp định danh của deployment mới: env prefix `AGENTOS_*` + metric namespace `agentos_*` (MUST) — kèm đánh đổi

- **Quyết định:** mọi biến môi trường **của deployment mới** dùng prefix **`AGENTOS_*`**; chart/`env.ci` của repo mới chỉ set `AGENTOS_*`; khoá nguồn của ETL theo §4.4.
- **Metric namespace (MUST):** mọi **series Prometheus mới** của v3 dùng prefix **`agentos_`** (`agentos_edge_*`, `agentos_bff_*`, `agentos_intent_*`, `agentos_brain_*`, `agentos_a2a_*`, `agentos_redactor_*`, 6 số đo sản phẩm của spec R-29). **Lý do bắt buộc, không phải thương hiệu:** hai hệ chạy **song song** (§1) và cùng bị scrape; một series **trùng tên** phát ra từ cả v2 lẫn v3 thì dashboard/alert không phân biệt được nguồn trừ khi dựa vào label của scrape job — đúng lớp lỗi im lặng mà §6 đang chống. Cổng: `curl -s $API/metrics | grep -c '^agentos_'` ≥ 6 (spec R-29, board **B-P0-6**) và **0** series mới mang prefix `agentops_`.
- **Carve-out tường minh (chỉ 3 mục, có tên):** định danh **kế thừa nguyên văn** từ code v2 được fork sang repo mới **giữ tên cũ** tới khi codemod ở §6.1 chạy, và **phải nằm trong allowlist** của gate §6.3 — không mở rộng tuỳ ý:
  1. `agentops_llm_decision_total` — đã tồn tại trong `services/runtime/ai/metrics.py` (không phải series mới);
  2. `AGENTOPS_TEST_PG_URL` — harness test PG-only yêu cầu, đã verify ở `services/tests/conftest.py:526,605,1069` (đổi tên là một phần của codemod, **không** phải cấu hình runtime của app);
  3. `AGENTOPS_VAULT_KEY` — khoá vault của v2, chỉ xuất hiện khi mô tả hiện trạng v2 hoặc đường ETL đọc v2 (`services/runtime/session_vault.py:65`).
  Ngoài 3 mục trên, **mọi định danh mới** (env, metric, chart, image, namespace, DB, bucket, topic) dùng `agentos`/`AGENTOS_`. Định danh mới mang prefix cũ = vi phạm §6, fail theo gate §6.3.
- **Đánh đổi (nói thẳng):** đã đếm **667 tên `AGENTOPS_*`** trong `services/**/*.py` và việc đọc env **không** tập trung (90 file đọc env, 10 file là config) ⇒ đổi prefix là **codemod lớn**, chạm nhiều file, và mọi chỗ bỏ sót sẽ **rơi về default im lặng** (đúng lớp lỗi khó thấy nhất). Giảm rủi ro bằng:
  1. **Chuẩn hoá đọc env về module config trước** (luật config tập trung, rules §6.3), rồi mới đổi prefix tại đó;
  2. **Fail-loud trong giai đoạn chuyển**: nếu thấy biến `AGENTOPS_*` (prefix cũ) ở deployment mới ⇒ **raise lúc khởi động** kèm tên biến, **không** im lặng bỏ qua;
  3. **Gate `grep`** trong CI: 0 lần đọc `AGENTOPS_` trong code của deployment mới và **0 series mới** `agentops_*`, với **allowlist đúng 3 mục** ở carve-out trên (+ module ETL đọc v2).
- **Lựa chọn bị loại:** giữ `AGENTOPS_*` trong ruột (chi phí 0 nhưng lẫn thương hiệu + lẫn cấu hình giữa hai hệ đang chạy **song song** — chính thứ gây sự cố drift kiểu `env.ci`), và đổi prefix "dần dần" (hai prefix cùng tồn tại ⇒ không ai biết biến nào đang có hiệu lực).

## Consequences

### Positive
- **Không có cửa sổ bảo trì, không có migration rename**: hai hệ chạy song song, user chuyển theo bộ phận, lỗi của một bộ phận không hạ cả công ty (B-P0-1 và OQ-23 biến mất).
- Schema/API/từ vựng **sạch từ ngày đầu** ⇒ không nợ compat-view, không alias phải xoá sau, không hai từ vựng trong cùng một DB.
- v2 vẫn là nguồn tra cứu lịch sử (chỉ-đọc) trong suốt quá trình ⇒ rủi ro mất dữ liệu thấp; ETL chạy lại được nên sai một lượt không phải thảm hoạ.
- Cluster kind riêng (`agentos`, cổng 8080/8443) ⇒ dev chạy được **cả hai** hệ song song trên một máy mà không giành ingress/API server của nhau (sửa 2026-10-15).

### Negative
- **Chi phí vận hành kép trong giai đoạn chuyển**: 2 DB, 2 Keycloak, 2 Temporal, 2 MinIO/bucket, 2 bộ dashboard/alert, 2 bộ chart — cùng người vận hành.
- **ETL là một hệ thống thật**, không phải script: phải có dry-run, watermark, đối soát, báo cáo, test; dữ liệu KB có thể cần **re-embed** (tốn GPU/thời gian).
- Người dùng ở hai bộ phận khác nhau **ở hai hệ khác nhau** trong một thời gian ⇒ truyền thông nội bộ và hỗ trợ phức tạp hơn; liên thông chéo giữa hai hệ **không** được hỗ trợ (chỉ đọc lịch sử ở v2).
- **Codemod env prefix** chạm nhiều file và có rủi ro bỏ sót (giảm thiểu bằng §6).
- Lịch sử run > 90 ngày **không** sang hệ mới ⇒ báo cáo dài hạn phải truy vấn v2 (hoặc export) trong 30 ngày cuối.

### Neutral
- Việc tắt v2 là một quyết định vận hành riêng (D + A ký), không nằm trong ADR này ngoài mốc "+30 ngày".
- Nếu DevOps muốn giữ cluster riêng cho prod v3 thì mô hình không đổi (ADR này chỉ ghim "không chia sẻ dữ liệu" + "namespace/host riêng").

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | **Nâng cấp tại chỗ + `RENAME`** trên DB v2 (phương án vòng 2 của ADR-0058) | B-P0-1: cơ chế replay-DDL mỗi boot (`store.py:187-188` → `migrations/__init__.py::apply` → `_apply_all`) làm guard rename sai thứ tự ⇒ **mất toàn bộ worker** hoặc tạo bảng rỗng mỗi boot; 26 FK/ALTER lịch sử + 27 constraint/index tên cũ; cần cửa sổ bảo trì (OQ-23). |
| A2 | **Big-bang cutover** (tắt v2 một đêm, bật v3) | Rủi ro tập trung vào một đêm; không rollback theo bộ phận; không có đường tra cứu lịch sử nếu ETL lệch; trái quyết định của B. |
| A3 | **Dual-write / sync hai chiều** v2 ↔ v3 | Hai schema khác nghĩa (worker/skill vs agent-node) ⇒ không có phép map hai chiều đúng; xung đột ghi không giải được tự động; chi phí gấp đôi mà vẫn phải cutover. |
| A4 | **Chỉ chuyển dữ liệu khi user dùng tới** (lazy migration) | Đọc chéo hai DB trong đường nóng; không đối soát được; nợ vĩnh viễn một lớp adapter. |
| A5 | **Chuyển toàn bộ lịch sử run** (không cắt 90 ngày) | Khối lượng lớn nhất, giá trị thấp nhất (run cũ hầu như chỉ tra cứu); v2 chỉ-đọc phục vụ được nhu cầu đó. |
| A6 | **Giữ env prefix `AGENTOPS_*`** trong deployment mới | Hai hệ chạy song song mà cùng tên biến ⇒ lẫn cấu hình (đúng lớp sự cố drift `env.ci` đã gặp); lẫn thương hiệu. Đánh đổi đã ghi ở §6. |
| A7 | **API có tiền tố version** (`/v3/...`) + alias | Version trong path là nợ vĩnh viễn khi đã có hệ mới hoàn toàn; alias làm hai đường cùng tồn tại (trái "một canonical path"). |
| A8 | **Cluster kind thứ hai cho local** | ~~Rejected 2026-10-14~~ → **CHỌN 2026-10-15 (B)**: chung cluster làm v2 và v3 cản nhau khi Docker VM cạn RAM (API server timeout); chi phí RAM đo được chấp nhận (VM 24 GB: used 10,1 GB / available 13,8 GB với cả hai cluster). |

## Implementation Tasks

### Infra (Pillar 05)
- `infra/kind/` + `infra/helm/bootstrap/` (khuôn hiện có `infra/helm/bootstrap/install-all.sh`): script dựng **ns `agentos-infra`** (PG · Keycloak · Temporal · MinIO riêng) + **ns `agentos`**, thêm `/etc/hosts` cho **`agentos.test`**, ingress trên ingress-nginx đã có. Không sửa ns/host của v2.
- Chart mới `infra/helm/agentos-{api,ui,worker,bff,edge-gateway}/` (**mới**, khuôn `infra/helm/agentops-*`); DevOps GitOps: repo cấu hình riêng cho từng service mới (prefix `AGENTOS_*`).
- `scripts/deploy-fast.sh` (hiện có) — thêm target cho deployment mới (ns/chart `agentos-*`) hoặc bản tương đương trong repo mới.

### Backend
- `services/runtime/migrations/` — schema sạch (ADR-0058 §5), idempotent, chạy 2 lần; `services/runtime/migrate.py` (hiện có) làm entrypoint.
- `services/etl_v2/` (**mới**): reader v2 (DSN/S3 từ `AGENTOS_ETL_SOURCE_*`), mapper theo nhóm (§4), `etl_id_map`, watermark, **đối soát số dòng + checksum**, chế độ `--dry-run`, báo cáo ra file + log; exit ≠ 0 khi lệch.
- Config: module config của repo mới chỉ đọc `AGENTOS_*`; **raise lúc khởi động** nếu phát hiện biến prefix cũ (§6.2).

### Frontend
- `services/ui-v2` (deployment mới): base URL trỏ **BFF** (ADR-0068), đường dẫn **không tiền tố version**.

### Tests
- ETL: chạy 2 lần ⇒ số dòng/checksum không đổi (**idempotent**, đỏ-khi-gỡ); cố ý làm lệch 1 dòng ⇒ **exit ≠ 0**; gộp `frt`→`ho` đúng số user/role; run > 90 ngày **không** sang v3; artifact recording mở được từ bucket mới.
- Migration: chạy 2 lần trên DB trống ⇒ không lỗi; **grep gate**: 0 `RENAME`, 0 compat-view, 0 alias trong migrations của repo mới; 0 lần đọc `AGENTOPS_` trong code deployment mới; **0 series mới `agentops_*`** trên `/metrics` (allowlist = 3 mục carve-out §6).
- E2E thật qua ingress `https://agentos.test/...` (không dev server, rules §1 bước 7).

### Documentation
- `docs/runbook/cutover-v2-to-v3.md` (**mới**): thứ tự bộ phận, lệnh ETL lượt đầu/lượt chốt, bảng đối soát, chuyển v2 sang chỉ-đọc, điều kiện rollback, mốc tắt v2 (+30 ngày), ai ký.
- `README.md` / `CLAUDE.md` của repo mới: namespace/host/lệnh của hệ mới; nêu rõ v2 ở repo cũ.

## References

- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §0, §2, §3, §8
- Board review: `docs/architecture/v3-digital-workforce-board-review.html` **B-P0-1** (+ §8 dòng 4, 5, 6 — các dòng về migration rename nay không còn áp dụng vì không rename)
- Sự thật code: `services/runtime/store.py:187-188` (`ensure_schema` mỗi boot) · `services/runtime/migrations/__init__.py::apply` / `_apply_all` (dòng 271+, replay toàn bộ `POSTGRES_SCHEMA`) · đếm env: **667** tên `AGENTOPS_*` trong `services/**/*.py`, 90 file đọc env (10 file config) · commit gốc `54d9eed` (init từ `frt-aix-bo @4588cb94`)
- Related ADRs: **0058** (tên sạch, bỏ `archetype`, "Ca làm"), **0067** (ngôn ngữ theo tầng), **0068** (BFF), **0066** (Edge Gateway), **0062** (gộp `frt`→`ho`, HO chỉ đọc), **0065** (sổ tay — ngoài phạm vi ETL), 0060/0061 (MCP)
