# Stage D · agent `e2e` — deploy + E2E thật qua ingress kind (Wave 1, chặng 1)

> Repo `/Users/koi/Documents/workspaces/agentos` — verified `git remote get-url origin` →
> `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` · nhánh `main` · HEAD `35e4362`
> Luật: `docs/_handoff/v3-chang1-wave1-brief.md` + `.kiro/steering/rules.md` §0 §5 §8 §12 §13
> **KHÔNG commit · KHÔNG push** · KHÔNG chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`
> Bắt đầu 2026-10-16 15:40 +07

## Trạng thái: ✅ XONG (stage D · phần E2E) — KHÔNG commit, KHÔNG push, KHÔNG sửa code

| # | Bước | Trạng thái |
|---|------|-----------|
| 0 | Đọc brief + `integration-done` + `integration-infra-done` + API shape 9 handoff | ✅ |
| 1 | `deploy-fast.sh --helm api worker bff` + `deploy-fast.sh ui-v2 bff` | ✅ §1 |
| 2 | Verify top-down §5.8 (pods · log · migration · `OMP_NUM_THREADS`) | ✅ §2 |
| 3 | E2E qua ingress — **43 lệnh**, bảng đầy đủ | ✅ §3 |
| 4 | Lỗi/bất thường → §13.3 (tái hiện → root cause theo tầng) — **9 phát hiện, 0 phải sửa code** | ✅ §4 |
| 5 | `AGENTOS_DEV_AUTH` = 0 (chứng minh 3 tầng) | ✅ §5 |

**Một câu:** toàn bộ bề mặt Wave 1 (workers · org-chart · skills · vòng đời workflow+version+pin ·
issues+timeline · intent · BFF cookie/CSRF · funnel metrics) **sống thật qua ingress kind**;
**0 lỗi tầng code** phải sửa; **2 việc CHỜ B** (§4 F1, F2) là *khoảng trống năng lực*, không phải bug.


## 0. Trạng thái cụm TRƯỚC khi deploy (đã kiểm, không suy đoán)

```
kubectl --context kind-agentos get pods -n agentos
agentos-api-778f4c6f7b-5f92b              1/1 Running 0  7h4m
agentos-bff-b94c4fc74-kl99g               1/1 Running 0  6h
agentos-edge-gateway-6f9cc54bc5-qf5mq     1/1 Running 0  25h
agentos-ui-v2-9f454bc48-72q7x             1/1 Running 0  6h19m
agentos-worker-669448df78-jhl8z           1/1 Running 0  25h
agentos-worker-browser-77f94fd9c4-7hk6r   1/1 Running 0  25h
```
ns `agentos-infra`: 12/12 Running (Postgres · Keycloak(+pg) · Temporal ×6 · MinIO · Redis · OTel).

Ghi chú: API pod 7h4m / worker 25h ⇒ **chưa** có code Wave 1 (stage C landing 10:46–15:35).

---

## 1. Bước 1 — deploy (thật, context `kind-agentos`)

```
perl -e 'alarm shift; exec @ARGV' 1800 ./scripts/deploy-fast.sh --helm api worker bff
→ exit 0, "all done in 1212s"
  [api]    built 421s  · kind load 137s · helm upgrade 50s
  [worker] built 1004s · kind load 182s · helm upgrade 26s
  [bff]    built 10s   · kind load 9s   · helm upgrade 0s   ← KHÔNG roll pod
./scripts/deploy-fast.sh ui-v2 bff        → exit 0, "all done in 20s" (rollout restart cả 2)
```

⚠️ **Bẫy đã gặp lại đúng như `bff-auth` handoff §4 cảnh báo:** `--helm` cho bff báo
`helm upgrade in 0s` và pod vẫn **6h20m tuổi** (image tag cố định `:dev` + `pullPolicy: Never`
⇒ Deployment spec không đổi ⇒ không có rollout). Đã chạy thêm `deploy-fast.sh bff` để
rollout restart. **Không** tin "helm upgrade OK" là "pod đã có code mới** — phải xem tuổi pod.

Pod sau deploy (0 restart toàn bộ):
```
agentos-api-55c75b7f8c-882p6             1/1 Running 0  11m
agentos-bff-6c5b757f5c-dr7mf             1/1 Running 0  24s
agentos-edge-gateway-6f9cc54bc5-qf5mq    1/1 Running 0  26h   (không nằm trong scope deploy)
agentos-ui-v2-799b54f777-k5qsv           1/1 Running 0  25s
agentos-worker-5fbf4b68d6-r5qh5          1/1 Running 0  66s
agentos-worker-browser-6d9cbc7b6-5d2q9   1/1 Running 0  66s
```

## 2. Bước 2 — verify top-down (§5.8)

| # | Kiểm | Lệnh | Kết quả |
|---|------|------|---------|
| 2.1 | Pod Running, 0 restart | `kubectl get pods -n agentos` | ✅ 6/6 Running, **RESTARTS=0** |
| 2.2 | Log sạch traceback | `logs --tail=4000 \| grep -icE "error\|traceback\|exception"` | ✅ api 1 · worker 1 · bff/ui-v2/edge **0** — và **1 hit đó KHÔNG phải lỗi**: dòng `INFO \| Registered 3 interim workforce error code(s): WORKER_INVALID…` (chữ "error code" khớp grep). **0 traceback thật** |
| 2.3 | Migration Wave 1 đã chạy trong DB cụm | SQL `pg_tables` | ✅ `intent_event` · `intent_example` · `etl_id_map` · `etl_watermark` · `cross_tenant_policies` · `human_tasks` · `issues` · `runs` · `workflow_versions` |
| 2.4 | Cột nullable theo IR-L3 | `information_schema.columns` | ✅ `human_tasks.skill_id nullable=YES` · `human_tasks.workflow_id nullable=YES` (IR-L3 đóng bug NotNullViolation) · `runs.workflow_version_id nullable=YES` (= IR-3 **HOÃN** có chủ đích, cần backfill) |
| 2.5 | RLS đúng ý migration | `pg_class.relrowsecurity` | ✅ `intent_event=true`, `intent_example=true` (`intent_gateway.RLS_TABLES` = đúng 2 bảng này) · `etl_id_map=false` + `cross_tenant_policies=false` — **đúng thiết kế**: `etl_bookkeeping.py:25` ghi rõ "no `tenant_id` and therefore no RLS policy", `cross_tenant_policies` là bảng policy toàn cục |
| 2.6 | `OMP/MKL_NUM_THREADS` trong pod env | `kubectl exec … echo $OMP_NUM_THREADS` | ✅ api `OMP=1 MKL=1` · worker `OMP=1 MKL=1` (perf IR-1 đã vào pod thật) |
| 2.7 | `AGENTOS_DEV_AUTH` | cùng lệnh | ✅ **`0`** ở cả api lẫn worker — không cần bật, **không** chạm (bước 5) |
| 2.8 | Ingress sống | `curl -sk --resolve …` | ✅ `/api/healthz` 200 `{"status":"ok"}` · `/bff/healthz` 200 `{"status":"ok","service":"agentos-bff"}` · `/` 200 `<!doctype html><html lang="vi">` |

Dữ liệu seed trong DB cụm (bối cảnh cho §3): `workers=34` · `workflows=22` · `skill_types=17` · `skills=0` · `runs=0` (trước E2E).

---

## 3. Bước 3 — E2E THẬT qua ingress (43 lệnh)

Tiền tố mọi lệnh: `curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443…`
Không `port-forward`, không `uvicorn`, không `TestClient` (§5.2). Token lấy bằng login thật.

### 3.1 Sức khoẻ + hai đường đăng nhập

| # | Lệnh | HTTP | Shape thật (trích) |
|---|------|------|--------------------|
| 1 | `GET /api/healthz` | **200** | `{"status":"ok"}` |
| 2 | `GET /bff/healthz` | **200** | `{"status":"ok","service":"agentos-bff"}` |
| 3 | `GET /` | **200** | `<!doctype html><html lang="vi">` (portal ui-v2) |
| 4 | `POST /api/auth/login` `{finance.lead/demo}` | **200** | `{access_token:<redacted len=1510>, user:{username,email,name,roles[5],groups}}` · roles = `finance.tax_lead, finance.operator, default-roles-agentos, offline_access, uma_authorization` ⇒ realm **`agentos`** |
| 5 | `POST /bff/auth/login` + `Origin` + cookie jar | **200** | `{user:{…}}` — **chỉ 1 khoá, KHÔNG có token** ✓ (bất biến BFF); `Set-Cookie` ×2: `__Host-agentos_session` (**HttpOnly**), `__Host-agentos_csrf` (JS đọc được cho double-submit) |

### 3.2 Workforce (T-1b) — WorkerPage + cây tổ chức thật

| # | Lệnh | HTTP | Shape thật (trích) |
|---|------|------|--------------------|
| 6 | `GET /api/workers?limit=3` | **200** | envelope `{has_more, items, next_cursor}`; `has_more=true`, cursor keyset `eyJ0IjoiMjAyNi0x…`; `items[0]` = **đúng 15 khoá** `worker_id · display_name · job_role · org_unit · owner_sub · manager_sub · visibility · workplace · delegation_level · status · workflows · usage · open_issues · created_at · updated_at`; ví dụ `{worker_id:"reconcile_bank_txn_v1", display_name:"An Binh", visibility:"personal", status:"active", delegation_level:1, open_issues:0}` · **không rò `tenant_id`** (kiểm `any('tenant_id' in i)` → `False`) |
| 7 | `GET /api/workforce/org-chart` | **200** | **cây thật, KHÔNG phải 7 category phẳng**: list 4 Khối gốc, **19 node**, **12 nhân viên số đã xếp chỗ**. Node = `{children, head_sub, job_roles, kind, name, org_unit_id, slug, tenant_id, worker_count, workers}`. Trích: `finance Khối Tài chính → finance-accounting Phòng Kế toán (1) → finance-reconciliation Bộ phận Đối soát (**6**) · finance-tax Bộ phận Thuế (**4**)`; cùng cấp có `supply-chain`, `hr`, `retail-operations` |

### 3.3 Skills (T-27) — GET + chứng minh filter không "xanh rỗng"

| # | Lệnh | HTTP | Shape thật (trích) |
|---|------|------|--------------------|
| 8 | `GET /api/skills?status=published&limit=3` | **200** | `{"items":[],"next_cursor":null,"has_more":false}` — **0 hàng** |
| — | SQL cụm | — | `skills total=0` ⇒ trang rỗng là **điều kiện dữ liệu**, không phải lỗi scope/visibility. Nhưng "200 + rỗng" **không chứng minh được gì** ⇒ đi tiếp 9–11 |
| 9 | `POST /api/skills` `{skill_type:"mapping", name, description}` | **201** | **đúng 15 khoá contract**: `{skill_id:"skl_236bd139d203", skill_type:"mapping", name, description, owner_sub:"finance.lead", org_unit:null, visibility:"personal", status:"draft", current_version:null, current_version_id:null, replaced_by:null, based_on:null, forked_from_version:null, created_at, updated_at}` |
| 10 | `GET /api/skills?limit=5` | **200** | `n=1`, `status=["draft"]`, khoá khớp 1:1 với #9 |
| 11 | `GET /api/skills?status=published` | **200** | `n=0` ⇒ **filter thật sự filter** (draft bị loại đúng), không phải bảng rỗng che lỗi |

### 3.4 Vòng đời workflow + version + diff + restore (T-28)

| # | Lệnh | HTTP | Shape thật (trích) |
|---|------|------|--------------------|
| 12 | `POST /api/workflows` (2 step, 1 input) | **200** | `{id:"finance.e2e_stage_d_doi_soat_cad35c", name, status:"draft"}` — slug Việt-hoá đúng (`doi_soat`, không rơi chữ) |
| 13 | `POST /api/workflows/{id}/publish` | **200** | `{id, status:"published", version_id:"wfv_12db683de6084cb3", version:"**1.0.0**"}` |
| 14 | `PUT /api/workflows/{id}` (đã publish) | **409** | RFC7807 đầy đủ: `code:"RESOURCE_CONFLICT"`, `detail:"Không thể sửa định nghĩa của quy trình đang hoạt động hoặc đã lên lịch."`, `resolution:"Tạo hoặc sao chép bản nháp, sửa rồi xuất bản thành phiên bản mới."`, `location.field:"definition"`, `trace_id` ⇒ **đúng thiết kế** (`_dataset_read_access.assert_workflow_definition_mutable`), fail-loud + degrade-to-resolvable (§0 inv-4) |
| 15 | `POST …/publish` lần 2 | **200** | `{version_id:"wfv_e41dc562dbc740f3", version:"**1.1.0**"}` — hết hardcode `'1.0.0'` (đóng pin IR-1) |
| 16 | `GET /api/workflows/{id}/versions` | **200** | **list trần** 2 phần tử, khoá `id` (**không** `version_id`), `version`, `definition_hash`, `gate_signature:null`, `skill_refs:[]`, `published_by`, `published_at`, + `definition_json` **và** `definition` (trùng nội dung) |
| 17 | `GET …/versions/diff?from=1.0.0&to=1.1.0` | **200** | `{workflow_id, from:{version_id:"wfv_12db…",version:"1.0.0"}, to:{version_id:"wfv_e41d…",version:"1.1.0"}, diff:{steps_added:[],steps_removed:[],steps_changed:[],inputs_added:[],inputs_removed:[],**identical:true**}}` |
| 18 | `GET …/versions/diff?from=wfv_12db…&to=wfv_e41d…` | **200** | y hệt #17 ⇒ **diff nhận CẢ semver LẪN version id** (`alias="from"`, docstring "version id or semver") — nên khoá `id` ở #16 **không** làm FE kẹt |
| 19 | `POST …/clone` | **200** | `{id:"finance.e2e_stage_d_clone_44eee4", name, based_on:"finance.e2e_stage_d_doi_soat_cad35c", forked_from_version:"1.1.0", owner_sub:"finance.lead"}` — lineage đủ |
| 20 | `PUT /api/workflows/{clone}` (**bản nháp**) | **200** | `{id, updated:true}` ⇒ nháp **sửa được**; #14 chỉ chặn bản đã publish (xác nhận guard đúng phạm vi) |
| 21 | `POST …/{clone}/publish` | **200** | `{status:"published", version_id:"wfv_7afa36c656e84f09", version:"1.0.0"}` |
| 22 | `GET …/{clone}/versions` | **200** | `n=1` · `1.0.0` · hash `2cecec3f6bee` (**khác** hash gốc `653c0d8a…`) · **3 step** ⇒ nội dung sửa ở #20 đã vào version |
| 23 | `POST …/versions/1.0.0/restore` | **200** | `{status:"published", restored_from:{version_id:"wfv_12db…",version:"1.0.0"}, version_id:"wfv_2dd9fbc1383b40ea", version:"**1.2.0**", definition_hash:"653c0d8a…"}` ⇒ restore = **publish bản mới** (append-only, không UPDATE hàng cũ — đúng trigger immutable) |

### 3.5 Pin phiên bản khi chạy (T-26) — **điểm quan trọng nhất**

| # | Lệnh | HTTP | Shape thật (trích) |
|---|------|------|--------------------|
| 24 | `POST /api/runs {workflow_id:clone}` | **200** | `{run_id:"run_c6853208256b41b9", workflow_version_id:"**wfv_7afa36c656e84f09**"}` = đúng version hiện hành của clone |
| 25 | `POST /api/runs {workflow_id:gốc}` | **200** | `{run_id:"run_7bba3cd03b5a46a3", workflow_version_id:"**wfv_2dd9fbc1383b40ea**"}` = **1.2.0**, bản hiện hành sau restore ⇒ pin **giải đúng về current** |
| 26 | `POST /api/runs {+ workflow_version_id:"wfv_12db…"}` (bản CŨ) | **200** | `{run_id:"run_27f69e50fff14f93", workflow_version_id:"**wfv_12db683de6084cb3**"}` = **1.0.0** ⇒ pin tường minh được **tôn trọng nguyên văn**, không bị ghi đè bằng current |
| 27 | SQL cụm `runs` | — | **`total=3 unpinned=0 pinned=3`** ⇒ **0 run không ghim** (yêu cầu của brief ĐẠT). Từng hàng:<br>`run_27f69e…→wfv_12db…` · `run_7bba3c…→wfv_2dd9f…` · `run_c68532…→wfv_7afa3…` |

> Lưu ý trung thực: `runs.workflow_version_id` **vẫn nullable** (pin IR-3 cố ý HOÃN vì cần backfill).
> "0 unpinned" đo trên **3/3 run do chính E2E này tạo qua API thật** — chưa có run lịch sử nào trong cụm
> để kiểm backfill. Ràng buộc `NOT NULL` vẫn là việc của IR-3.

### 3.6 Báo sai → timeline (T-29)

| # | Lệnh | HTTP | Shape thật (trích) |
|---|------|------|--------------------|
| 28 | `POST /api/issues` `{kind:"wrong_output", description:"Số khớp chỉ 7/10", expected, run_id, step_id, workflow_id, workflow_version_id}` | **201** | **đúng 18 khoá** contract; `{issue_id:"iss_42b2a6c00b1f4ed8", status:"open", assignee_sub:"finance.lead", **human_task_id:"htask_7f37a36aeae6"**, fixed_in_version_id:null, skill_id:null, skill_version_id:null}` — `human_task_id` **không null** ⇒ IR-L3 đã đóng bug `NotNullViolation` của `create_task` |
| 29 | `GET /api/issues/{id}/timeline` | **200** | `{issue_id, status:"open", notifications:[{event:"received", status:"open", channel:"in_app", message:"Đã nhận báo sai của anh chị. Người phụ trách sẽ xem và phản hồi.", issue_id, workflow_id, reporter_sub:"finance.lead", fixed_in_version_id:null, at}]}` — giọng persona `anh chị` đúng §4.7 |
| 30 | SQL `human_tasks` | — | `htask_7f37a36aeae6 type=**issue** skill_id=**NULL** workflow_id=**finance.e2e_stage_d_clone_44eee4** status=pending tenant=fptshop` ⇒ quy thuộc đúng cấp **workflow** (không silent-wrong), `TASK_TYPES += "issue"` hoạt động |

### 3.7 Intent Gateway (T-15) — 3 câu mẫu

| # | Lệnh (`POST /api/intent/route`, `surface:"kb_chat"`) | HTTP | Kết quả thật |
|---|------|------|--------------|
| 31 | `"Đối soát sao kê ngân hàng tháng 9 với sổ kế toán giúp em"` (yêu cầu HÀNH ĐỘNG) | **200** | `outcome=plan label=kb:default label_source=t0 decision=**fallback**` · `t0_top=[]` · `t1=null` · `confidence=0.0` · `gate="allow"` · `plan.kind="kb_answer"` |
| 32 | `"Quy trình hoàn thuế GTGT gồm những bước nào?"` (câu HỎI) | **200** | **y hệt** #31 |
| 33 | `"Xin chào"` (chào) | **200** | **y hệt** #31 |
| 34 | SQL `intent_event` | — | **3 hàng** ghi đủ (`surface=kb_chat`, `decision=fallback`, `kind=kb_answer`, `target=kb:default`, `t0_top=[]`, `t1=null`) · câu #33 lưu là **`«NAME_1» chào`** ⇒ **redactor CHẠY trước khi vào LLM/DB** (§4.6 ✓) |

⚠️ 3 câu rất khác nhau cho **cùng một kết quả** ⇒ đã truy nguyên theo §13.3, **KHÔNG phải lỗi code** → §4 F1 + F3 + F4.

### 3.8 RBAC (auth default DENY + ownership)

| # | Lệnh | HTTP | Kết quả |
|---|------|------|---------|
| 35 | `POST /api/auth/login {finance.auditor/demo}` | **200** | roles `['finance.auditor', …]` — user **có** trong realm |
| 36 | auditor `POST /api/workflows` | **200** ⚠️ | Tạo được `custom.auditor_should_not_create_282a98`. **Brief kỳ vọng 403** → xem §4 **F7** (`workflow.create` khai `open_to_all=True`, nhãn "Tạo quy trình (**bản nháp**)") |
| 37 | auditor `POST /api/issues` | **201** ⚠️ | Cùng lý do (`issue.report` = `open_to_all=True`) |
| 38 | auditor `POST …/{của finance.lead}/transfer` | **403** ✓ | `"chuyển chủ sở hữu quy trình của người khác cần quyền workflow.transfer_any"` |
| 39 | auditor `POST …/unarchive` | **403** ✓ | `"requires one of roles for 'workflow.unarchive': ['platform.admin']"` |
| 40 | auditor `PUT …/{của finance.lead}` | **403** ✓ | `code=PERMISSION_DENIED` · `"quy trình … thuộc finance.lead — chỉ chủ sở hữu hoặc quản trị viên sửa được"` ⇒ **IR-L7 (bug P1 đồng nghiệp sửa quy trình người khác) đã bịt, verify LIVE** |
| 41 | **ẩn danh** `POST /api/workflows` | **401** ✓ | auth default DENY đúng |

### 3.9 BFF cookie + CSRF (T-36)

| # | Lệnh | HTTP | Kết quả |
|---|------|------|---------|
| 42a | `POST /bff/api/workflows` — cookie, **thiếu** `X-CSRF-Token` | **403** ✓ | `{"error":"forbidden","reason":"csrf_token_missing"}` |
| 42b | …+ `X-CSRF-Token` đúng + `Origin` same-origin | **200** ✓ | `{"id":"custom.csrf_probe_with_token_2f92dd",…}` ⇒ proxy BFF→core chạy xuyên thật |
| 42c | …token đúng nhưng `Origin: https://evil.example` | **403** ✓ | `{"reason":"origin_mismatch"}` — **phòng vệ 2 lớp** (token + origin) |
| 42d | `GET /bff/api/workflows` bằng cookie (không CSRF) | **200** ✓ | GET miễn CSRF, đúng thiết kế |
| 42e | `POST /bff/api/auth/login` (thử mint token qua proxy) | **404** ✓ | denylist chặn — không mint được token qua BFF |

### 3.10 Metrics trong pod (R-29)

| # | Lệnh | Kết quả |
|---|------|---------|
| 43 | `kubectl exec deploy/agentos-api -c api -- curl -s localhost:8000/metrics` | 71 662 byte · **`grep -c agentos_` = 330** (≫ cổng R-29 ≥ 6) |

**6/6 series funnel R-29 có mặt** (HELP khai đủ 6):

| Series | Sample | Giá trị thật |
|---|---|---|
| `agentos_edge_devices_active_weekly` | 1 | `{tenant="fptshop"} 0.0` |
| `agentos_time_to_first_workflow_seconds` | 0 | HELP có, chưa có quan sát (histogram) |
| `agentos_issues_per_100_runs` | 1 | `{tenant="fptshop"} **66.667**` = **2 issue / 3 run** ⇒ **đo đúng traffic E2E vừa tạo** |
| `agentos_runs_with_device_step_ratio` | 1 | `{tenant="fptshop"} 0.0` |
| `agentos_edge_steps_degraded_ratio` | 0 | HELP có, chưa có device |
| `agentos_intent_clarify_ratio` | 1 | `{tenant="fptshop"} 0.0` ⇒ khớp #31–33 (0 lượt clarify) |

*(Lần grep đầu tôi tìm `funnel` nên chỉ thấy 2 series hạ tầng `…_scrape_errors_total` / `…_cache_age_seconds` — **grep sai mẫu, không phải thiếu metric**; 6 series thật mang tên nghiệp vụ. Ghi lại để agent sau không lặp.)*

**Chuỗi quan sát khớp nhau (cross-check, không chỉ "có metric"):**
```
agentos_intent_route_total{kind="kb_answer",path="t0"}                               3.0   ← đúng 3 lượt #31–33
agentos_intent_seconds_bucket{stage="t0_knn", …}                                     3.0
agentos_guard_decision_total{action="allow",category="none",direction="input",surface="kb_chat"} 3.0
agentos_llm_concurrency_wait_seconds_bucket{feature="guard.input", …}                2.0
```
⇒ **guard `check_input` chạy trên CẢ 3 lượt intent** (§4.5 — surface không lách được guard), và guard gọi LLM thật (1 lượt đi fastpath/cache nên 2 ≠ 3).

### 3.11 Sức khoẻ SAU toàn bộ 43 lệnh E2E (không chỉ sau deploy)

```
kubectl get pods -n agentos            → 6/6 Running, RESTARTS=**0** (api 28m · bff/ui-v2 17m · worker 18m)
api  logs | grep -cE "Traceback|CRITICAL|\" 5[0-9][0-9] "   → **0**
api  logs | grep "ERROR" (trừ dòng INFO "error code(s)")    → **rỗng**
bff  logs | grep -iE "error|traceback"                      → **rỗng**
```
⇒ 43 lệnh (gồm 409/403/401/404 có chủ đích) **không** sinh traceback, **không** sinh 5xx, **không** restart pod.
Mọi mã lỗi đều là lỗi **nghiệp vụ có hợp đồng** (RFC7807 / `{error,reason}`), không phải crash.


---

## 4. Bước 4 — 9 phát hiện, truy nguyên theo §13.3. **0 phát hiện cần sửa code.**

> Mỗi dòng đều: tái hiện được → root cause **theo tầng** (file:dòng) → kết luận "bug / thiết kế / khoảng trống".
> Tôi **KHÔNG sửa code**: không có defect tầng code nào; 2 việc là *quyết định của B* (brief: "lỗi là quyết định cần B ⇒ ghi CHỜ B, không tự quyết").

### F1 🔴 **CHỜ B** — Intent Gateway đã deploy nhưng **vô hiệu**: `intent_example` rỗng ⇒ **mọi** lượt rơi về `kb:default`

* **Tái hiện:** 3/3 câu (#31–33) → `decision=fallback`, `t0_top=[]`, `t1=null`, `confidence=0.0`.
* **Root cause theo tầng:** `services/runtime/intent/router.py:153` —
  `if not top: return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, 0.0, 0.0, (), "no_candidate")`,
  docstring: *"nothing scored … ⇒ fallback to the KB cascade — the safe direction"*. SQL cụm: **`intent_example total=0`**.
  Kho nhãn T0 rỗng ⇒ kNN trả 0 ứng viên ⇒ nhánh fail-safe. T1 **cố ý không** được gọi (T1 chỉ trọng tài **giữa** các ứng viên gần nhau — 0 ứng viên thì không có gì để trọng tài).
* **Không phải bug:** hành vi đúng như thiết kế, và là **chiều an toàn**. Decision tier cấu hình **đủ** trong pod (đã kiểm: `LLM_DECISION_ENABLED=true`, `PROVIDER=openai_compat`, `MODEL=gemma-4-26B-A4B-it`, `BASE_URL_set=yes`, `API_KEY_set=yes`, `TOP_LOGPROBS=20` — intent IR-13/14 của `integ-infra` đã vào pod thật).
* **Nhưng:** T-15 hiện **không mang lại giá trị định tuyến nào** trên cụm. **CHỜ B:** ai sở hữu việc **seed `intent_example`** (seed tay? sinh từ `ai/eval/intent_golden_generate.py`? ETL từ v2?) và seed ở wave nào. Không seed thì mọi mốc chất lượng intent (OQ-5 confusion matrix, `tau_route`) **không đo được**.

### F2 🔴 **CHỜ B** — cổng duyệt `workflow.publish_wide` **không đường nào chạm tới được** (governance chết)

* **Tái hiện:** auditor publish kèm body `{"visibility":"department"}` → **200** (ngỡ là hở quyền).
* **Truy nguyên (đã kiểm, không suy đoán):** cổng đọc **visibility đã LƯU**, không phải field trong body —
  `routes_workflows.py:509` `if needs_approver(wf.get("visibility")) and not has_lifecycle_permission(p, "workflow.publish_wide")`.
  `publish` **không nhận** field `visibility` ⇒ body của tôi bị bỏ qua ⇒ **probe của tôi sai, code đúng**.
  SQL cụm xác nhận: workflow đó `visibility=personal`.
* **Nhưng phát sinh điều thật hơn:** SQL `visibility histogram: **personal = 25**` — **không có** workflow nào wide.
  Và **mọi writer đều hardcode `'personal'`**: `_workflows_lifecycle_routes.py:385` (clone), `create_workflow`,
  `runtime/intent/dispatch.py:224`. **Không route nào UPDATE `workflows.visibility`** (đã grep `UPDATE workflows … visibility` → rỗng).
  ⇒ `needs_approver()` (`_workflows_lifecycle_state.py:468`, `(visibility or "personal") in WIDE_SCOPES`) **luôn False** trên đường sản phẩm.
* **Không phải hở quyền** (mặc định là phạm vi hẹp an toàn; không ai được phép quá mức) — mà là **cổng duyệt BMAD L3+ không bao giờ nổ**.
  Chỗ duy nhất ghi `'tenant'` là fixture eval `ai/eval/intent_golden_run.py:138`, không phải đường sản phẩm.
* **CHỜ B:** bề mặt nào cho người dùng "mở phạm vi ra bộ phận/tenant" (wizard? `PATCH /workflows/{id}` thêm `visibility`?) và thuộc wave nào. Tới khi có, test duyệt-publish chỉ chạy được ở unit, **không** E2E được.

### F3 🟡 P3 — lý do fallback bị **rơi** ở biên API (chẩn đoán mỏng, không phải silent-wrong)

* Router tính `reason` phân biệt rõ: `"no_candidate"` / `"below_tau_route"` / `"short_circuit_guard"` (`router.py:155,161,167`).
* `gateway.py` nhánh cuối (`OUTCOME_PLAN`) **không truyền** `reason=` ⇒ API trả `reason:""`; bảng `intent_event` **cũng không có cột `reason`** (cột: `id, tenant_id, principal_sub, surface, turn_id, text_redacted, t0_top, t1, decision, kind, target, plan_hash, confirmed, confirmed_label, created_at`).
* **Vì sao chỉ P3:** `decision:"fallback"` **có** được trả, và `t0_top` **có** lưu ⇒ phân biệt được: `t0_top=[]` ⇒ `no_candidate`; `t0_top=[…]` + fallback ⇒ `below_tau_route`. Nên **suy ra được**, chỉ là phải suy. Không sửa (ngoài scope, §13.1.6 cấm vẽ vời) → đề nghị ledger.

### F4 🟡 P3 — redactor **over-redact** trước khi embed ⇒ ăn vào chất lượng khớp intent

* **Bằng chứng:** `intent_event.text_redacted` của `"Xin chào"` = **`«NAME_1» chào"`** ("Xin" bị nhận là tên người).
* **Tầng:** `gateway.py:186-189` embed **bản đã redact**: `router.knn(..., query_vector=router.embed(redacted), ...)`.
* **Hệ quả:** câu chào thuần không bao giờ khớp nhãn chào — mà router **có** `END_TURN_LABELS` + `tau_short_circuit` dành riêng cho lượt kết thúc (`router.py:165`). Redaction sai một từ phổ biến nhất tiếng Việt sẽ **vô hiệu nhánh đó**.
* Redactor (`ai/redactor.py`) là code **có trước** Wave 1 (không nằm trong FILES TO WRITE của agent nào) ⇒ không sửa. Hiện bị F1 che (kho nhãn rỗng nên chưa ai thấy). **Sẽ lộ ngay khi seed xong `intent_example`** ⇒ nên xử **cùng** F1.

### F5 🟢 P3 — `versions` list trả `id`, `publish` trả `version_id` (lệch tên, **có chủ đích**, không chặn FE)

Đã kiểm 2 phía: `_workflows_lifecycle_routes.py:148-162` ghi rõ *"Returns a bare list, unchanged from the handler it replaces: the /templates UI already consumes that shape, and silently wrapping it in an envelope would break the consumer with a green test on this side"*. Và `diff` nhận **cả** semver **lẫn** version id (#17 vs #18 cho kết quả y hệt) ⇒ FE lái được diff từ output của list. Ghi để FE biết, **không** đề nghị đổi.

### F6 🟢 P3 — payload `versions` **nhân đôi** định nghĩa + lộ `tenant_id`

Mỗi phần tử có **cả** `definition_json` **và** `definition` (nội dung trùng khít) ⇒ gấp đôi payload cho một workflow lớn; và có `tenant_id` — đúng khoá isolation mà schema `Worker` **cố ý loại** (#6). Không phải lỗ bảo mật (cùng tenant của người gọi), nhưng **lệch chuẩn** giữa 2 endpoint. → ledger.

### F7 🟡 **CHỜ B** — kỳ vọng RBAC của brief **trái** thiết kế Wave 1 (không phải bug)

Brief: *"user chỉ-đọc (finance.auditor) bị **403** khi POST /workflows"*. Thực tế **200/201** (#36, #37).
**Root cause:** `_lifecycle_permissions.py:80,105` khai **tường minh** `open_to_all=True` cho `workflow.create`
("Tạo quy trình (**bản nháp**)") và `issue.report`; `open_to_all` = *"any authenticated principal holding a valid app role"*.
Thiết kế là: **ai cũng được tạo bản nháp của mình + báo sai**; cổng thật nằm ở `publish_wide` (approver),
`transfer_any`/`unarchive` (admin) — và **3 cổng đó deny đúng** (#38–40).
⇒ Đây là **lệch spec↔design**, cần B chốt: (a) giữ `open_to_all` (auditor tạo nháp riêng là vô hại), hay
(b) siết `workflow.create`/`issue.report` theo vai. **Tôi KHÔNG tự siết** — đó là quyết định policy, và
`permissions.py` ngoài phạm vi agent này.

### F8 🟢 vận hành — `--helm` một mình **không** roll pod (bẫy lặp lại lần 2)

`--helm bff` báo `helm upgrade in 0s` mà pod vẫn **6h20m tuổi** (image tag cố định `:dev` + `pullPolicy: Never` ⇒ Deployment spec không đổi ⇒ không rollout). Đúng cảnh báo `bff-auth` §4 đã ghi. Phải chạy thêm `deploy-fast.sh <svc>`. **Đã xử trong §1.** Khuyến nghị: xác minh bằng **tuổi pod**, không bằng dòng "helm upgrade OK".

### F9 🟢 P3 — publish khi định nghĩa **không đổi** vẫn bơm version mới

#13→#15: `1.0.0` và `1.1.0` **cùng** `definition_hash 653c0d8a…` (vì PUT ở giữa bị 409 nên nội dung y nguyên). Lệch với đường skills — `POST /skills/{id}/versions` khai **"idempotent theo nội dung"**. Không sai chức năng (lifecycle AD-2 nói publish lần 2 ra 1.1.0), nhưng 2 bề mặt **không nhất quán** ⇒ ledger / B chốt có cần no-op guard theo hash.

---

## 5. Bước 5 — `AGENTOS_DEV_AUTH`: **KHÔNG bật, không cần revert** (chứng minh 3 tầng)

Tôi **không** bật dev-auth ở bất kỳ bước nào — mọi lệnh E2E dùng **JWT thật** từ Keycloak realm `agentos`
(login `finance.lead` / `finance.auditor`) hoặc **cookie phiên BFF** thật. Bằng chứng gián tiếp: #41 ẩn danh → **401**
(nếu dev-auth bật thì sẽ không 401).

| Tầng kiểm (§5.10) | Lệnh | Kết quả |
|---|---|---|
| Env **pod thật** | `kubectl exec deploy/agentos-api -c api -- sh -c 'echo $AGENTOS_DEV_AUTH'` | **`0`** |
| Env **pod thật** (worker) | `… deploy/agentos-worker -c worker …` | **`0`** |
| **direct-env** trên Deployment (thứ THẮNG `envFrom`) | `get deploy agentos-api -o jsonpath=…env[?(@.name=="AGENTOS_DEV_AUTH")]` | **rỗng** ⇒ không có literal override |
| **ConfigMap** | `get cm -o jsonpath=…data.AGENTOS_DEV_AUTH` | `agentos-api-config=**0**` · `agentos-worker-config=**0**` |

---

## 6. Dấu chân của agent này (drift check §13.4)

* **Code: KHÔNG sửa dòng nào.** `git status --porcelain docs/_handoff/v3-chang1-w1-e2e-done.md` → `?? …` (**chỉ** file handoff này, untracked). `find services contracts infra scripts -newermt '2026-10-16 15:40' -name '*.py' -o -name '*.ts'` → **rỗng**.
* 176 entry `M`/`D` khác trong `git status` là của **9 agent Wave 1 + stage C/integ-infra**, dirty **trước** khi tôi bắt đầu — tôi không chạm, không revert, không claim.
* **KHÔNG commit, KHÔNG push.** Không chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`. Không `git stash`.
* **Không in token/secret**: `access_token` luôn hiện dưới dạng `<redacted len=…>`; cookie chỉ in **tên + flag**, không in giá trị; env secret chỉ in `API_KEY_set=yes/NO`.

### 6.1 Dữ liệu E2E để lại trong cụm (cố ý GIỮ — quyết định tự chọn, chờ B phê)

| Loại | Id |
|---|---|
| workflow | `finance.e2e_stage_d_doi_soat_cad35c` (3 version) · `finance.e2e_stage_d_clone_44eee4` · `custom.auditor_should_not_create_282a98` (probe RBAC #36) · `custom.csrf_probe_with_token_2f92dd` (probe CSRF #42b) |
| skill | `skl_236bd139d203` |
| run | `run_c6853208256b41b9` · `run_7bba3cd03b5a46a3` · `run_27f69e50fff14f93` |
| issue / human_task | `iss_42b2a6c00b1f4ed8` + `htask_7f37a36aeae6` (và 1 issue của auditor ở #37) |
| intent_event | 3 turn (`turn_037000ed229f`, `turn_3643c9d8f536`, `turn_0b02478a2e24`) |

**AD-E1 — GIỮ, không xoá.** Lý do: (a) đây là **bằng chứng** của bảng §3, xoá đi thì số không tái lập được;
(b) `agentos_issues_per_100_runs=66.667` trong §3.10 **tham chiếu chính các hàng này** — xoá là làm sai metric vừa báo;
(c) cụm kind v3 local, không có người dùng thật. Tên probe đặt rõ ràng để agent sau phân biệt với seed thật.
⚠️ Hàng `custom.auditor_should_not_create_282a98` **không** phải lỗi — xem F7.

---

## 7. Nợ đề nghị ghi `docs/techdebt/TECHDEBT.md` (§10)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | ai/intent | **F1** `intent_example` rỗng trên cụm ⇒ Intent Gateway vô hiệu, 100 % lượt rơi `kb:default` | Chốt chủ sở hữu + đường seed kho nhãn T0; không seed thì mọi mốc intent không đo được |
| P2 | api/governance | **F2** `workflow.publish_wide` không đường nào chạm tới (mọi writer hardcode `visibility='personal'`, không route nào UPDATE) ⇒ cổng duyệt L3+ chết | Thêm bề mặt "mở phạm vi" (wizard / `PATCH` visibility) rồi E2E lại cổng duyệt |
| P3 | ai/intent | **F3** `reason` fallback rơi ở API + không có cột trong `intent_event` | Truyền `reason=verdict_t0.reason` ở nhánh `OUTCOME_PLAN` + thêm cột audit |
| P3 | ai | **F4** redactor biến `"Xin chào"` → `"«NAME_1» chào"` **trước khi embed** ⇒ vô hiệu nhánh `END_TURN_LABELS`/`tau_short_circuit` | Chỉnh redactor cho chào hỏi tiếng Việt, hoặc embed bản chưa redact (cân nhắc §4.6) — xử **cùng** F1 |
| P3 | api | **F6** `versions` nhân đôi `definition_json`+`definition` và lộ `tenant_id` | Chốt một khoá; bỏ `tenant_id` cho khớp chuẩn của `Worker` |
| P3 | api | **F9** publish không đổi nội dung vẫn ra version mới (hash y hệt), lệch với skills "idempotent theo nội dung" | B chốt: no-op guard theo `definition_hash` cho publish |
| P3 | docs/ops | **F8** `--helm` báo OK nhưng pod chạy image cũ (lặp lần 2) | Ghi vào runbook deploy: luôn xác minh **tuổi pod**; hoặc cho `deploy-fast.sh --helm` tự `rollout restart` |

---

## 8. CHƯA làm (nói rõ, không claim)

1. **Senior review (§8)** — stage D còn phần review; handoff này **chỉ** là phần deploy + E2E.
2. **Playwright UI E2E** — chưa chạy (`npm run e2e:kb`). Tôi verify portal ở mức ingress trả HTML 200 + các endpoint FE tiêu thụ; **không** verify render/wiring trên browser. Wave 1 không có owner FE (ui-v2 không đổi) nên không có flow UI mới để lái, nhưng **đây vẫn là khoảng trống** so với §1 bước 7 nếu B muốn phủ UI.
3. **Golden/eval AI** — không chạy (KB golden không thuộc Wave 1; và `kb_golden_run.DEFAULT_BASE` còn trỏ tên v2 — nợ P2 của `integ-infra` §7).
4. **Backfill `runs.workflow_version_id` + `NOT NULL`** — pin IR-3 vẫn HOÃN; "0 unpinned" chỉ đo trên 3 run mới (§3.5).
5. **Cổng duyệt publish wide** — không E2E được (F2).
6. **`edge-gateway`** — không nằm trong scope deploy của brief; pod vẫn 26h tuổi (không roll).


