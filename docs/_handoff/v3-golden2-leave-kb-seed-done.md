# v3-golden2-leave · Stage 1 · Agent `kb-seed` — DONE

> Plan (SoT): `docs/_handoff/v3-golden2-leave.md` §3 (agent `kb-seed`) · Deliverables **G-11…G-15**
> Repo verified (lệnh đầu tiên): `git remote get-url origin` → `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/agentos.git` ✅
> KHÔNG commit, KHÔNG push. Không chạm file của agent khác. Không chạm `frt-aix-bo`, `kind-ho-agentops`, `kind-frt-data`, `docs/architecture/**`.
> Bản `…-stage-1-kb-seed-done.md` là con trỏ tới file này.

## 1. Scope — 5/5 deliverable ✅

| ID | Deliverable | Trạng thái | Bằng chứng |
|---|---|---|---|
| G-11 | `knowledge/kb_pack.py` — loader generic qua **ingest canonical** | ✅ | 499 LOC (budget 500) · 33 test xanh · guardrails PASS |
| G-12 | Pack DATA `packs/hr-leave-2026.json` (tổng hợp, PII-clean, đúng 1 câu "12 ngày", `Điều 4` trích dẫn được) | ✅ | `secret-scan` CLEAN · 11 section, `section_path` = `… › Chương II › Điều 4` |
| G-13 | `scripts/seed_kb_pack.py` CLI (`--pack --tenant --audience --dry-run`) | ✅ | dry-run exit 0 (không cần DB) · `--audience '[]'` ⇒ exit 2 fail-closed |
| G-14 | Ví dụ ý định: **10** `workflow:wf_leave_request` + **10** `kb:default`, `origin='seed'`, tenant-wide, xoá bằng **1 câu DELETE** | ✅ | `test_the_whole_seed_is_removable_with_one_statement` |
| G-15 | Test: idempotent · FAQ published tìm được bằng retrieval · kNN top-1 · **đỏ-khi-gỡ** | ✅ | 19 + 14 = **33 passed**, 0 skipped |

## 2. Files changed (chỉ FILES TO WRITE của `kb-seed`)

```
services/runtime/knowledge/kb_pack.py                        (mới, 499 LOC)
services/runtime/knowledge/packs/hr-leave-2026.json          (mới, DATA)
scripts/seed_kb_pack.py                                      (mới, 126 LOC)
services/tests/fixtures/golden2_leave/intent_examples.json   (mới, DATA kiểm)
services/tests/fixtures/golden2_leave/kb_expectations.json   (mới, DATA kiểm)
services/tests/test_kb_pack_seed.py                          (mới, 19 test)
services/tests/test_intent_examples_seed.py                  (mới, 14 test)
docs/_handoff/v3-golden2-leave-kb-seed-done.md               (handoff này)
docs/_handoff/v3-golden2-leave-stage-1-kb-seed-done.md       (con trỏ)
```
**0 file dùng chung bị sửa.** Không sửa `app.py`, `permissions.py`, `contracts/**`, `migrations/**`, `_app_bootstrap.py`, `guard/__init__.py`, FE.

## 3. API / hợp đồng mà stage sau tiêu thụ

```python
from services.runtime.knowledge import kb_pack

pack   = kb_pack.load_pack(kb_pack.PACK_DIR / "hr-leave-2026.json")   # -> KbPack (fail-loud)
plan   = kb_pack.plan_pack(pack, tenant_id="fptshop")                 # thuần, không DB (dry-run)
report = kb_pack.seed_kb_pack(conn, pack, tenant_id="fptshop")        # idempotent, tự commit
kb_pack.seed_intent_examples(conn, pack, tenant_id="fptshop")         # gọi trong seed_kb_pack
kb_pack.delete_intent_examples(conn, tenant_id="fptshop",
                               source_refs=pack.example_source_refs)  # 1 câu DELETE
```

`seed_kb_pack` trả:
```jsonc
{"pack_id":"hr-leave-2026","tenant_id":"fptshop","scope_ids":{"hr":<int>},
 "documents":[{"key":"leave-policy-2026","document_id":<int>,"status":"ready",
               "skipped":false,"chunk_count":<int>,"section_count":11,
               "published_faq":2,"duplicate_faq":0,"rejected_faq":0}],
 "intent_examples":{"workflow:wf_leave_request":10,"kb:default":10}}
```
Lần chạy thứ hai: `status="duplicate"`, `published_faq=0`, `duplicate_faq=2` (idempotent).

**Đường đi (canonical, không mở đường thứ hai):**
`kb_scope` upsert → `KnowledgeIngestor.ingest_document` → `store_doc_date` + `apply_date_supersede` (đúng thứ tự `activities/kb_ingest`) → `faq_gen.propose_for_sections` → `faq_publish.publish_derived` (đúng cổng R-24 của `activities/kb_derive`) → `intent.events.upsert_example` (writer DUY NHẤT của `intent_example`).
**KHÔNG gọi mô hình**: chỉ các section ĐÃ LÀ hàng Q&A (`qa_row_proposal`) được đề xuất ⇒ `propose_for_sections` không còn gì để hỏi LLM. Có test chặn: `_llm_section` bị thay bằng hàm raise `AssertionError` (loại lỗi `propose_for_sections` KHÔNG nuốt).

## 4. Số đo thật

**4.1 Test (PG :5434, `-n 2`)**
```
pytest services/tests/test_kb_pack_seed.py services/tests/test_intent_examples_seed.py -x -ra -n 2
→ 33 passed in 17.66s        (19 + 14, 0 skipped — bộ nhúng production CÓ chạy)
pytest test_intent_router.py test_intent_events.py test_kb_faq_gate.py test_kb_ingest_retrieve.py -n 2
→ 138 passed                 (các module kb-seed tái dùng — không regression)
```

**4.2 kNN trên bộ nhúng PRODUCTION `intfloat/multilingual-e5-base` (768d, cache local, `HF_HUB_OFFLINE=1`)**
`tau_route=0.82 · margin_clarify=0.02`

| id | expected | top-1 | margin | asks_how | decide |
|---|---|---|---|---|---|
| g2-int-01 | workflow:wf_leave_request | ✅ | +0.0639 | False | route |
| g2-int-02 | workflow:wf_leave_request | ✅ | +0.0489 | False | route |
| g2-int-03 | workflow:wf_leave_request | ✅ | +0.0371 | False | route |
| g2-int-04 | workflow:wf_leave_request | ✅ | +0.0483 | False | route |
| g2-int-05 | kb:default | ✅ | +0.0463 | True | route |
| g2-int-06 | kb:default | ✅ | +0.0594 | True | route |
| **g2-int-07** | kb:default | ❌ (wf) | **+0.0036** | True | **t1 / ambiguous** |
| g2-int-08 | kb:default | ✅ | +0.0421 | False | route |

**7/8 tách được bằng cosine** (margin ≥ 1.8× ngưỡng clarify). Câu thứ 8 **không tách được — đúng thiết kế**: nó HỎI cách làm bằng đúng mọi từ nội dung của một câu NHỜ LÀM, chính trường hợp `router.decide` đã ghi trong docstring ("embedding cannot separate the two MOODS"); cổng **đẩy lên T1/hỏi lại**, không tự chạy.

⚠️ **Đây là chỗ suýt sửa sai tầng (§13.3).** Lần chạy đầu test assert "8/8 top-1" → đỏ 1 câu. Thu **đủ** mẫu (1/8, kèm score), root cause theo tầng: **assert đặt sai tầng** — T0 (cosine) không hứa tách mood, tầng trên (`decide`: margin → T1 + luật mood) mới hứa. Đã sửa **một lần, ở tầng đúng**: giữ nguyên câu golden (đổi câu = fit fixture vào classifier, §7.3; thêm ví dụ tới khi cosine thắng = sửa sai tầng), khai `expect.escalates` + **lý do** ngay trong fixture, và thêm assert MẠNH HƠN cho **cả 8** câu: *không bao giờ `route` tới nhãn sai* (unsure ⇒ ASK). Không nới ngưỡng, không skip, không xfail.

**4.3 Đỏ-khi-gỡ (probe trực tiếp, không qua pytest)**

| Test | Pack **gỡ** `intent_examples` | Pack đầy đủ |
|---|---|---|
| `test_knn_top1_is_the_expected_label…` | **RED** (`câu golden lệch nhãn: [g2-int-01 …]`) | GREEN |
| `test_every_golden_question_can_reach_its_label` | **RED** | GREEN |
| `test_no_golden_question_is_ever_silently_routed…` | — | GREEN |

Thêm `test_the_expectations_are_unmet_before_the_pack_is_seeded`: trên DB đã migrate nhưng **chưa seed**, `kb_chunk` chứa "12 ngày làm việc" = 0 dòng, `kb_faq` câu hỏi mẫu = 0 dòng ⇒ mọi assert sau đó không thể xanh vì lý do khác.

**4.4 Cổng khác**
```
scripts/seed_kb_pack.py --dry-run                                   exit 0 (không cần DB)
scripts/seed_kb_pack.py --audience '[]' --dry-run                   exit 2 (fail-closed R-03)
bash scripts/secret-scan.sh …/packs …/fixtures/golden2_leave        BLOCK=0 WARN=0 INFO=0 CLEAN
grep -rn "INSERT INTO intent_example" services/runtime/knowledge     0   (chỉ events.upsert_example ghi)
AST: symbol/literal mang tên use case trong file production          0   (CLEAN, cả 2 file)
wc -l services/runtime/knowledge/kb_pack.py                          499 ≤ 500
lint-guardrails.sh: finding thuộc file kb-seed                        0
```

## 5. INTEGRATION REQUESTS (Stage 2 áp — kèm code chính xác)

**IR-KB-1 · `services/api/config_flags.py`** — cờ bật seed demo (§6.3: không đọc env ngoài config module):
```python
def kb_seed_demo_packs_enabled() -> bool:
    """Seed the tracked demo KB packs at boot (``AGENTOS_SEED_DEMO_PACKS``).

    Default OFF: a production tenant must never grow synthetic policy text by
    accident. Local/kind sets it to 1 (Golden 2)."""
    return os.environ.get("AGENTOS_SEED_DEMO_PACKS", "0").strip().lower() in ("1", "true", "yes")
```

**IR-KB-2 · `services/api/_app_bootstrap.py`** — thêm vào CUỐI `seed_registries(store)` (khuôn fail-safe như các seeder khác, `store._conn()` như `builtin_usecase_teams.seed_usecase_teams`):
```python
    # Golden 2: seed the tracked demo KB packs (synthetic, tenant-scoped). OFF by
    # default; fail-safe like every other seeder — a pack fault must not block boot.
    try:
        from .config_flags import kb_seed_demo_packs_enabled
        if kb_seed_demo_packs_enabled():
            from ..runtime.knowledge import kb_pack
            for path in sorted(kb_pack.PACK_DIR.glob("*.json")):
                pack = kb_pack.load_pack(path)
                with store._conn() as conn:
                    kb_pack.seed_kb_pack(conn, pack)
    except Exception as exc:  # noqa: BLE001 - boot must survive a bad pack
        logger.warning("kb demo pack seeding failed (non-fatal): %s", exc)
```

**IR-KB-3 · `infra/helm/agentos-{api,worker}/values-local.yaml`** — `AGENTOS_SEED_DEMO_PACKS: "1"` (chỉ overlay kind; chart KHÔNG mang default).

**KHÔNG cần IR Dockerfile** (đã verify): `infra/docker/api.Dockerfile:44` = `COPY services /app/services`, và `.dockerignore` chỉ loại `services/tests` ⇒ `services/runtime/knowledge/packs/*.json` **có** trong image. Đây cũng là lý do ví dụ ý định SEED nằm trong pack runtime chứ không nằm trong fixture test (xem AD-KB-2).

## 6. AUTONOMOUS DECISIONS

| # | Quyết định | Lý do (bằng chứng) |
|---|---|---|
| **AD-KB-1** | Pack **bắt buộc khai `business_unit`** (ở đây `"hr"`, label `FPTShop · Nhân sự`) | Unique index `uq_kb_scope_tenant_bu` là `(coalesce(tenant_id,''), coalesce(business_unit,''))`. Pack để trống BU sẽ **upsert và đổi tên** đúng dòng scope tenant-wide đang có. Có test chốt. |
| **AD-KB-2** | Ví dụ ý định **SEED** nằm trong `packs/hr-leave-2026.json`; `fixtures/golden2_leave/intent_examples.json` giữ **bộ KIỂM** (câu chưa từng thấy) + `seed_contract` | `.dockerignore:45` loại `services/tests` ⇒ fixture KHÔNG vào image ⇒ seed lúc boot (IR-KB-2) sẽ gãy nếu dữ liệu seed sống trong fixture. Lệch **ngữ nghĩa** file so với plan (vẫn đúng **đường dẫn** FILES TO WRITE). |
| **AD-KB-3** | "Đúng một câu chứa 12 ngày" = đúng **một câu phân biệt**, xuất hiện 2 lần: ở `Điều 4` và **trích nguyên văn** ở bảng hỏi đáp | Cổng R-24 đòi span FAQ nguyên văn **trong section của nó**, nên không thể chỉ có 1 lần xuất hiện mà vẫn có FAQ mang số liệu (b1–b4 cần "12"). Cùng một câu ⇒ không bao giờ sinh `kb_conflict` (R-25). Có test `test_exactly_one_sentence_states_the_annual_quota`. |
| **AD-KB-4** | Chỉ các section **Q&A đã soát** được đề xuất FAQ; điều khoản văn xuôi **không** | FAQ tất định, **0 lời gọi mô hình**, lặp lại y nguyên mỗi lần chạy; văn xuôi phục vụ truy hồi + trích dẫn T2. Tiền lệ: `services/ui-v2/e2e/helpers/kb.ts` dùng đúng shape này "để sinh FAQ **không qua LLM**". |
| **AD-KB-5** | Claim "kNN top-1 đúng nhãn" đo bằng **bộ nhúng production** (`local`), **skip loud** nếu máy không nạp được model | `MockEmbeddingProvider` là hash MD5, **không semantic** (docstring của chính nó) ⇒ assert 8/8 trên mock là vô nghĩa. Tách cổng rẻ (mock, plumbing) ↔ phép đo thật (model) đúng khuôn §7.4 guard bake-off. Model đã cache sẵn ⇒ **đã chạy thật, 0 skipped**. |
| **AD-KB-6** | `--dry-run` **không cần DB** | Đó là lưới an toàn của người vận hành; `plan_pack` là hàm thuần. |

## 7. Nợ phát hiện (cho orchestrator ghi `docs/techdebt/TECHDEBT.md` — §10)

| Sev | Mô tả | Fix đề xuất |
|---|---|---|
| **P2** | `scripts/lint-guardrails.sh` (whole-repo) đang **FAILED: 7 error(s)** — `legacy name` trong `services/runtime/activities/mcp_call.py:4`, `services/runtime/tools/mcp_policy.py:53,56,87,88,312`, `apps/cowork/src-tauri/src/http.rs:234`. **0 finding thuộc kb-seed.** | File của agent `mcp` + `cowork` cùng stage ⇒ ranh giới file, kb-seed KHÔNG sửa. Orchestrator chuyển cho chủ sở hữu trước cổng Stage 2. |
| P3 | `knowledge/intent_seed.py` vẫn ghi bảng **v2** `kb_intent_example` (đã grep) — bẫy "đường thứ ba" cho người đọc sau | Đánh dấu deprecated hoặc chuyển sang `intent.events.upsert_example` trong một batch riêng (ngoài scope slice này). |
| P3 | Nếu tenant có nhiều văn bản khớp câu hỏi nghỉ phép ở **nhiều scope khác nhau**, giao thức `kb_scope` sẽ hỏi lại phạm vi (`needs_scope`) thay vì trả lời ngay | Đúng thiết kế (ADR-0054, không bao giờ đoán). Stage 2 nếu thấy b1–b4 ra `needs_scope` thì chọn phạm vi "FPTShop · Nhân sự" trong script, **không** nới cổng. |

## 8. Lệnh để B / Stage 2 tự chạy lại

```bash
cd /Users/koi/Documents/workspaces/agentos
export AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL
perl -e 'alarm shift; exec @ARGV' 900 .venv/bin/python -m pytest \
  services/tests/test_kb_pack_seed.py services/tests/test_intent_examples_seed.py -x -ra -n 2
.venv/bin/python scripts/seed_kb_pack.py --pack services/runtime/knowledge/packs/hr-leave-2026.json --tenant fptshop --dry-run
bash scripts/secret-scan.sh services/runtime/knowledge/packs services/tests/fixtures/golden2_leave
grep -rn "INSERT INTO intent_example" services/runtime/knowledge | wc -l    # 0

# seed thật trên cụm (Stage 2 §4.2) — qua port-forward Postgres của cluster agentos
.venv/bin/python scripts/seed_kb_pack.py --pack services/runtime/knowledge/packs/hr-leave-2026.json --tenant fptshop
```

## 9. Những gì slice này KHÔNG claim

- Không đo câu trả lời do LLM soạn. b1–b4 (text-delta chứa "12", card `citation`, card `next_steps`) là **Stage 2** `scripts/golden2-leave.sh` qua **ingress** với model thật (§7.1).
- Không tạo workflow `wf_leave_request` (pack của agent `mcp`, G-08). Nhãn `workflow:wf_leave_request` chỉ **xuất hiện** trong corpus ý định; `allowed_labels` chỉ cấp nhãn đó khi `workflows` có dòng `status='published'` + `visibility='tenant'` — vì vậy test của kb-seed truyền `labels` tường minh, **không** phụ thuộc deliverable của agent khác.
- Không chạm cờ LLM/tier `decision` (IR-13 Wave 1, OQ-9).
