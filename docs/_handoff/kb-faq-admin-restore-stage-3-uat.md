# kb-faq-admin-restore — Stage 3 · agent `uat` (T-13 · R-11, with R-8 / R-9 / R-10)

> Spec `docs/specs/kb-faq-admin-restore.html` · branch `fix/v3-kb-faq-admin-restore` · 2026-10-22 · Owner KhoiPD@fpt.com
> Kind lock held by `kb-restore-orchestrator` (not touched). Nothing redeployed. No DB writes, no `kb.faq.*` settings touched.

## 1. Files

| File | Change |
|---|---|
| `docs/guides/kb-uat-pack.html` | **new** — port of `frt-aix-bo/docs/guides/kb-uat-pack.html` (v2 @ `20862458`) + section 10 (13 v3 admin rows) + summary + row→test mapping appendix. Self-contained, inline CSS, light/dark, Vietnamese. |
| `services/ui-v2/e2e/kb-uat.spec.ts` | **new** — lane `kb-uat`, 13 tests (345 LOC). |
| `services/ui-v2/e2e/kb-uat-hr.setup.ts` | **new** — logs in hr.operator / hr.lead / hr.approver once through `/login`, saves `storageState` (`e2e/.auth/hr.*.json`, gitignored). Name deliberately does NOT match the `kb-auth` regex `/auth\.setup\.ts/`. |
| `services/ui-v2/e2e/helpers/kbUat.ts` | **new** — `KBUAT` marker, `HR_AUTH_STATE`, `ocrUnavailableReason()`, synthetic Q&A doc, synthetic **image-only PDF** builder (`jpegToPdf` + `scannedPolicyPdf`), `findDoc`, `archiveLaneDocs` (cleanup through the product's own Gỡ/Bỏ endpoints). |
| `services/ui-v2/playwright.config.ts` | projects `kb-uat-auth` (setup) + `kb-uat` (depends on it). |
| `scripts/e2e-local.sh` | lane `kb_uat` (in `LANES_ALL`, not in `LANES_QUICK`; header, `--list`, optional-project check, `need_playwright`). `kb_uat_ocr_probe` asks the worker pod, with the product rule `ai/image_fetch.can_deliver_image`, whether it can hand an OCR page image (URL signed exactly like `pdf_ocr._store_page_image`) to the model; prints only ok/no. `no` ⇒ `E2E_KB_UAT_OCR=unavailable:<reason>` ⇒ OCR test SKIPPED with reason. No answer ⇒ OCR test mandatory. `shellcheck` clean. |
| `Makefile` | target `e2e-kb-uat` (+ help line, `.PHONY`, lane lists in the comment). |

## 2. Row count reconciliation (R-11)

v2 pack has **41 numbered rows** in 9 sections (`grep -c 'class="no"'` = 41). The RCA's "65" is the count of `<tr>` tags
including header/summary rows (`grep -c '<tr>'` = 65 on the same file, only one revision in v2 history). v3 pack:
**54 rows = 41 v2 (numbering 1.1–9.5 kept for comparison with v2) + 13 v3 admin rows (10.1–10.13)**: menu position,
upload, a document's FAQs, "Tách người duyệt" default, R-9 edit-then-send at step 1, step 2, step 3 release, sod
`no_self_edit` (manual), unpublish, QMS link-only, QMS sync (manual), OCR Duyệt, OCR Bỏ. Summary table and the "three
columns must add up to 54" rule kept; "Không kiểm được" never counts as "Đạt" (also stated for the lane: skipped ≠ passed).

Mapping appendix (generated from the same row list as the checklist, so they cannot drift):
**27 automated · 18 partial · 9 manual-with-reason.** Rows already covered by lanes `kb` / `kb-admin` point to those
tests (not duplicated into `kb-uat`); some rows point to vitest/pytest where the behaviour is pinned below the UI.
Manual rows and reasons: 1.4 / 1.5 / 7.3 (need real HR content with known answers), 2.3 (per-doc download setting),
3.3 (needs a real outage), 5.5 (load test), 6.2 (judgement; measured by `kb_faq_golden` grounded_rate), 8.3, 10.11
(no QMS source/endpoint on kind: `GET /kb/sources` = `[]`).

## 3. Test → behaviour (lane `kb-uat`)

| Test | Proves |
|---|---|
| UAT-10.1 ×2 | R-10: for hr.operator and hr.approver (kb.admin) nav link #3 = "Quản trị kho văn bản", #2 = "Hỏi đáp quy định", #1 = "Giới thiệu chung"; click → `/kb-admin`. |
| UAT-10.2 | hr.operator uploads via the form → "Đã xử lý xong — văn bản sẵn dùng." → FAQ generated, not published, visible in step-1 queue. |
| UAT-10.3 | FAQ tab → "Văn bản nguồn" picker → only FAQ rows of that `document_id` (cross-checked with `GET /kb/faq?document_id=`). |
| UAT-10.4 | Every active stage `sod_mode == "off"` (API) and the "Tách người duyệt" column shows "Không yêu cầu" (shared stage = label; own stage = select value `off`). |
| UAT-10.5 | **R-9**: hr.operator (step 1, `can_edit`) clicks Sửa in the queue, edits the question, Lưu → `GET /kb/faq/{id}` has the new question and `edited_by = hr.operator`; the same user clicks "Duyệt FAQ #id" → row leaves the queue (no 403) and the FAQ is in `lead-review`. |
| UAT-10.6 / 10.7 | hr.lead approves step 2 (not published yet); hr.approver "Phát hành văn bản" on the document group → `published`. The 3-step chain is walked by the configured roles. |
| UAT-10.8 | Ask the edited question twice in kb-chat → both answers contain 145.000 and a "Xem văn bản gốc" citation (UAT 1.1/1.3/2.1/6.5). |
| UAT-10.9 | Row "Gỡ" → dialog says "Sẽ rút 1 câu hỏi đáp đang phục vụ nhân viên." → Gỡ → "Đã thực hiện — rút 1…" → doc `archived`, FAQ not `published`. |
| UAT-10.10 | "Liên kết QMS" + "Chỉ lưu liên kết" → row shows "Chỉ có liên kết". |
| UAT-10.12/10.13 | **R-8**: two synthetic scanned PDFs (rendered page → JPEG → image-only PDF, no text layer) uploaded through the form → poll `ocr_review` → filter "Chờ duyệt OCR" → "Duyệt" ⇒ `ready`; "Bỏ" ⇒ `archived`. |
| UAT-Z | Soft-deletes every `KBUAT…` document still live (incl. older runs) through `PATCH status=archived` / `ocr-review decision=archived`; asserts none left. |

## 4. Exit gate — real output

`cd services/ui-v2 && npm run check:fe` → **exit 0** (lint · `check-fe-tokens` violations=0 · `tsc --noEmit` · `tsc -p tsconfig.e2e.json`).

`bash scripts/e2e-local.sh --only kb_uat,kb_admin` (run 3, `tmp/e2e-local/20261022-210652-62414`):
```
  kb_uat      PASS   15/15     14s
  kb_admin    FAIL   31/33     68s
  kb_uat: OCR rows R-8 = Không kiểm được on this cluster — unavailable: worker không giao được ảnh trang OCR cho model …
  kb-uat playwright: 15 passed (3 HR login setups + 12 tests), 1 skipped (UAT-10.12/10.13)
```
**kb_uat: green**, with R-8 reported as **skipped = Không kiểm được** on kind (see §5).

**kb_admin reds are not caused by this lane** — `bash scripts/e2e-local.sh --only kb_admin` alone (run 4,
`tmp/e2e-local/20261022-210828-63271`) fails the same way: `29/32`, reds W4-C3, W2-C4, W2-D5. The kb-admin specs,
`helpers/kb.ts` and `routes_auth.py` have zero diff vs `origin/ci`.
- **W4-C3, W2-D5 — login throttle inside the kb-admin lane itself.** Page shows "Đăng nhập sai quá nhiều lần. Đợi khoảng
  một phút rồi thử lại." Core allows **10 logins/min per username, successes included** (`routes_auth._LOGIN_PER_USERNAME_RPM = 10`).
  kb-admin logs in `finance.lead` in `beforeEach` of 10 wave-4 tests + the `kb-auth` setup (11/min), and `hr.lead` in
  ~13 wave-2 tests. In run 3 kb-uat logged `finance.lead` in 0 times and `hr.lead` once, yet W4-C3 still hit it.
  (Run 2, before kb-uat used storageState, kb-uat's 4 extra hr.lead logins pushed W2-D5 over too — fixed by `kb-uat-hr.setup.ts`.)
- **W2-C4 — real-model chat behaviour**: follow-up turn answered from unrelated docs (Macbook / chấm công BO) instead of
  staying on topic or asking back. Retrieval/chat behaviour on the kind KB data; not in this lane's scope. Not proven on an
  `origin/ci` build (no redeploy allowed) — the orchestrator should decide whether to redeploy origin/ci to confirm.

Secret scan (`scripts/secret-scan.sh` on all 7 files): **BLOCK=0 WARN=0 INFO=2 CLEAN** (the 2 INFO are pre-existing Makefile
local-dev DSN comments, not mine).

## 5. Open issue — OCR cannot run on kind (evidence)

Probe upload of an image-only PDF through the BFF (job `kb-ingest-40f8b5a067bc4c3f`, failed, **no document row created**):
```
agentos.knowledge.source_parse | WARNING | kb ocr unavailable for probe-scan.pdf (image_undelivered): Ảnh trang 1/1 không
giao được cho model (URL không phải https, host ngoài AGENTOS_IMAGE_HOST_ALLOWLIST, hoặc ảnh vượt AGENTOS_IMAGE_MAX_BYTES: 63801 byte)
```
Worker config: `AGENTOS_S3_ENDPOINT=http://minio.agentos-infra…:9000`, no `AGENTOS_S3_EXTERNAL_URL` / `AGENTOS_IMAGE_HOST_ALLOWLIST`
in `agentos-worker-config`; allowlist code default `.fptcloud.com`. So on kind every scanned PDF is refused (fail-loud, by
design of `can_deliver_image`), and no flow can create an `ocr_review` document without writing DB rows. The OCR test is
complete and runs as soon as the cluster can deliver page images (or on a cluster that can); until then the lane reports it
as skipped with the reason. Not a product bug — deployment config of kind. **Proposed TD (P2, infra/kind):** make OCR
exercisable on kind (an https object-store host for presigned page images in `values-local.yaml` + allowlist), so R-8's
kind E2E is green instead of "Không kiểm được".

## 6. Autonomous decisions

- AD-uat-1: rows already automated in lanes `kb` / `kb-admin` are mapped to those tests, not duplicated in `kb-uat` (§13 no
  duplication); `kb-uat` covers the v3 admin rows + R-8/R-9/R-10 and adds chat checks on its own published FAQ.
- AD-uat-2: HR roles log in once (`kb-uat-hr.setup.ts`, storageState) — required by the 10/min/user login throttle; follows
  the `kb-auth` storageState pattern without editing `auth.setup.ts` (outside my file list).
- AD-uat-3: OCR precondition is decided by the product's own rule run inside the worker pod (no copy of the rule in the lane);
  "unavailable" ⇒ `test.skip` with reason (= "Không kiểm được"), never a pass; unknown ⇒ test mandatory.
- AD-uat-4: 10.8 (`no_self_edit` blocks) is manual on kind: the three stages are shared platform defaults (409
  `STAGE_IS_SHARED`); flipping them would change the chain for every other lane. Behaviour is pinned by pytest
  (`test_kb_faq_lifecycle_doors.py`, `test_kb_approval_chain_category.py`, 403 `FORBIDDEN_SELF_APPROVAL`).
- AD-uat-5: synthetic data only (marker `KBUAT…`); cleanup via UI "Gỡ" (10.9) + sweep `UAT-Z` through the product endpoints.
- Credentials: seed users from `infra/keycloak/realm-export.json`; dev password via the existing `helpers/kb.ts` (`E2E_PASS`
  or `demo`). `.env.ci` not read.

## 7. Guide paragraphs

No `services/ui-v2` screen changed in this task → no user-guide edit needed. Optional link line for
`docs/guide/user-guide.html` (VN), KB admin section: "Bộ kiểm thử nghiệp vụ cho HR: `docs/guides/kb-uat-pack.html` (54 việc,
ba ô Đạt / Không đạt / Không kiểm được)." EN (`agentops-user-guide.html`): "Business acceptance checklist for HR:
`docs/guides/kb-uat-pack.html` (54 rows; Pass / Fail / Could not check)."

## 8. Proposed TD entries (orchestrator assigns ids)

1. **P2 · infra/kind** — OCR not exercisable on kind (§5).
2. **P2 · test (e2e)** — lane `kb-admin` trips the core login throttle (10/min/user) on its own: W4-C3, W2-D5 red with
   "Đăng nhập sai quá nhiều lần". Fix: storageState per role (as `kb-uat-hr.setup.ts`) instead of `loginAs` in `beforeEach`.
3. **P2 · kb chat** — W2-C4 follow-up turn answers from unrelated documents on kind (needs proof on an origin/ci build).
4. **P3 · test** — UAT 6.4 (request changes) and 8.2 (thumbs-down reason) only have vitest coverage; add cluster tests.
