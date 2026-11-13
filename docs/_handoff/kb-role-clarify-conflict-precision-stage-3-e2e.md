# kb-role-clarify-conflict-precision — Stage 3: real E2E on local kind

> Spec: `docs/specs/kb-role-clarify-conflict-precision.html` (R-1, R-2, R-4, R-6) · Date: 2026-10-29
> Cluster: `kind-agentos`, ingress `https://agentos.test:8443`, branch image already deployed (api/worker pods
> carry `kb_branch.py` + `kb_verify_subject.py`, checked in-pod). No redeploy, no source edit.
> Script: `/private/tmp/claude-501/-Users-koi-Documents-workspaces-agentos/3b61444f-5af8-41ce-8387-4e0daf39a31a/scratchpad/e2e_role.py`
> (+ `metrics.sh`, `sql.sh`/`sql_ro.py` read-only SELECT in the api pod, `e2e_state.json` = raw turns).

## Path driven (real entry points)

- Login: BFF OIDC (`BffKbChatClient` from `kb_golden_transport_bff.py`) → cookies + CSRF; every call `/bff/api/*`.
- Upload: `POST /bff/api/kb/documents` as `hr.operator` (multipart, same fields as `kbApi.uploadDocument`:
  title, doc_code, effective_from=today, scope_ids=[2 "FPTShop · ICT"], owner_contact, category_id=1 `human-resources`).
- Wait: `GET /kb/jobs/{id}` → `ready`; `GET /kb/documents/{id}` → `processing.faq_total=4` each (AI FAQ derive done).
- **Serving gate**: docs are NOT answerable until every active FAQ is approved (`serving_gate._enters`). First run
  (11 questions) → all `abstained/T1_gate`, `kb_unanswered.reason=no_retrieval_hits` (docs `serving=false`). Then
  `hr.lead` (Cấp 2) approved the 20 FAQs (`POST /kb/approval/faq/{id}/approve`, = "Duyệt thẳng") → all 5 `serving=true`.
- Chat: `POST /bff/api/kb/chat` as `finance.lead`, fresh conversation each, `scope_id=2`; clarify follow-up = same
  conversation + `section_id` of the picked option (what `useKbChat.ts` sends on a click).

## Synthetic data (invented, no PII) — marker `10291321`

| doc id | doc_code | title | key amount |
|---|---|---|---|
| 770 | QD-E2E-ROLE-10291321-A1 | Thưởng giới thiệu ứng viên - Nhân viên bán hàng | 1.130.000 đ / ứng viên, 45 ngày |
| 772 | QD-E2E-ROLE-10291321-A2 | Thưởng giới thiệu ứng viên - Kỹ thuật viên | 1.740.000 đ, 60 ngày |
| 771 | QD-E2E-ROLE-10291321-A3 | Thưởng giới thiệu ứng viên - Cửa hàng trưởng | 2.960.000 đ, 90 ngày |
| 773 | QD-E2E-ROLE-10291321-B1 | Phụ cấp ca gãy - Nhân viên thu ngân | 47.000 đ / ca |
| 774 | QD-E2E-ROLE-10291321-B2 | Phụ cấp ca gãy - Nhân viên kho | 68.000 đ / ca |

## Results (run 2, docs serving)

Cited = doc_code suffix of every `done.citations[]` entry. "Other-role amount in text" checked by reading the reply.

### Role named (R-1) — expected `answered`, only that role's doc, no other role's amount

| # | Question | Want | Verdict / tier | Cited | Other-role amount? | Result |
|---|---|---|---|---|---|---|
| N1 | Thưởng giới thiệu ứng viên của nhân viên bán hàng là bao nhiêu? | A1 | answered / T2 | A1, A1 | no (1.130.000) | PASS |
| N2 | thuong gioi thieu ung vien cho ky thuat vien bao nhieu tien | A2 | answered / T2 | A2, A2 | no (1.740.000) | PASS |
| N3 | Cửa hàng trưởng giới thiệu ứng viên thành công được thưởng bao nhiêu? | A3 | answered / T2 | A3, A3 | no (2.960.000) | PASS |
| N4 | phu cap ca gay cua nhan vien thu ngan la bao nhieu | B1 | answered / T2 | B1, B1 | no (47.000) | PASS |
| N5 | Nhân viên kho làm ca gãy được phụ cấp bao nhiêu mỗi ca? | B2 | answered / T2 | B2, B2 | no (68.000) | PASS |
| N6 | Kỹ thuật viên giới thiệu ứng viên phải làm đủ bao nhiêu ngày mới được thưởng? | A2 | abstained / T2 | — | — | **FAIL** |

**Named pass rate: 5/6 = 83%** (spec target 100%). No wrong-role citation or amount in any named answer.

### Role not named (R-2) — expected `needs_clarify` ≥2 options, then answered from the picked role

| # | Question | Want (pick) | Turn 1 | Options (label → doc) | Turn 2 (after pick) | Result |
|---|---|---|---|---|---|---|
| U1 | Thưởng giới thiệu ứng viên là bao nhiêu? | ask | answered / **T1_faq**, cited A2, text = Kỹ thuật viên 1.740.000 | — | — | **FAIL** |
| U2 | gioi thieu ung vien thanh cong duoc thuong bao nhieu | ask (A3) | needs_clarify / T1_clarify | "Nhân bán hàng"→A1, "Cửa hàng trưởng"→A3, "Kỹ thuật"→A2, escape | answered / T2, cited A3 only, 2.960.000 | PASS |
| U3 | Mức thưởng khi giới thiệu người vào làm được tính thế nào? | ask | answered / T2, cited A1,A2,A3 — lists all three roles with their own amounts | — | — | **FAIL** (content correct, no ask-back) |
| U4 | Phụ cấp ca gãy là bao nhiêu một ca? | ask (B2) | needs_clarify / T1_clarify | "thu ngân Mức"→B1, "kho Mức"→B2, "kho kho Đối tượng áp dụng"→B2, escape | answered / T2, cited B2 only, 68.000 | PASS |
| U5 | phu cap ca gay tinh the nao | ask (B1) | needs_clarify / T1_clarify | "thu ngân"→B1, "kho"→B2, escape | answered / T2, cited B1 only, 47.000 | PASS |
| U6 | Giới thiệu được một ứng viên vào làm thì nhận bao nhiêu tiền thưởng? | ask | answered / T2, cited A1 only, text = Nhân viên bán hàng 1.130.000 | — | — | **FAIL** (picked one role silently) |
| U7 | chinh sach thuong gioi thieu ung vien quy dinh muc thuong ra sao | ask | answered / T2, cited A1 only, text = Nhân viên bán hàng 1.130.000 | — | — | **FAIL** (picked one role silently) |

**Unnamed pass rate: 3/7 = 43%** (spec target ≥ 90%). Every follow-up after a pick (3/3) answered from exactly the
picked role's document.

Off-topic questions: skipped — no other `serving=true` document exists on fptshop on this cluster (before upload:
9 `effective` + 1 legacy row, all `serving=false`).

## FAIL reasons

`kb_message.outcome_reason` is **NULL for every turn** (also the passes): per `kb_turn_outcome.py` it is only written
for infra-error / held-by-verify turns, none of which happened. Reasons below come from `kb_unanswered.reason`
(read-only SELECT) and the `done` frame.

| # | Source of reason | Reason |
|---|---|---|
| N6 | `kb_unanswered.reason=composer_no_answer` (stopped_at_tier T2) | Retrieval+narrowing reached T2 (metric `narrowed` counted it), composer returned no answer. Refusal topic phrase is "thuật viên giới thiệu ứng viên" (role word truncated). Not checked further. |
| U1 | `tier=T1_faq` | Published FAQ #7277-7280 of A2 has a role-free question ("Mức thưởng cho mỗi ứng viên giới thiệu thành công là bao nhiêu?", same text exists on A1). T1 FAQ answers before retrieval/`clarify.decide`, so R-2 never runs for T1. |
| U3 | answered T2, 3 docs cited | `clarify.decide` did not ask (no `cross_document` increment for this turn); composer enumerated all roles. Correct, non-misleading, but not the R-2 behaviour. |
| U6, U7 | answered T2, only A1 cited | Not narrowed (narrowed counter = 6 = N1..N6) and not asked: only A1 evidence reached the composer. Hypothesis (unverified): admission/top-k kept a single document, so the multi-document branch check saw one branch. Silent wrong-subject risk: an unnamed question got a single role's amount. |

## Other observations (no fix)

1. **Clarify option labels are degraded** (R-2 UX): "Nhân bán hàng" (word "viên" dropped), "Kỹ thuật",
   "thu ngân Mức", "kho Mức", and a duplicate option for the same doc "kho kho Đối tượng áp dụng" (B2 twice).
   The distinguishing-token extraction leaks section headings ("Mức", "Đối tượng áp dụng") and repeats tokens.
2. **R-5 fact conflicts still created between role docs**: FAQ publish opened 6 `kb_conflict` rows (ids 428–433,
   kind `value`) between these docs, e.g. `muc_thuong_cho_moi_ung_vien_gioi_thieu_thanh_cong` 1.740.000 vs
   2.960.000, `doi_tuong_ap_dung` role vs role, and `thoi_diem_chi_tra` "Chi cùng lương tháng." vs "cùng lương
   tháng" (normalisation does not equate them). All 5 docs share category `human-resources`, so rule R-5(b)
   "cùng danh mục" treats different-role docs as the same line. These conflicts did **not** block any turn
   (gate outcome `clear` ×12) and are still `open` after the docs were removed — left for the orchestrator.
3. First run without FAQ approval is a pure serving-gate refusal (expected platform behaviour, not a branch bug).

## Metrics (api pod `localhost:8000/metrics`, 1 replica; pod started just before the run)

Before (after run 1, prior to run 2): no line for any of the three counters (all 0).

| Counter | After | Delta |
|---|---|---|
| `agentos_kb_clarify_total{kind="narrowed"}` | 6 | +6 |
| `agentos_kb_clarify_total{kind="cross_document"}` | 3 | +3 |
| `agentos_kb_verify_offence_total{code="subject_mismatch"}` | absent | 0 |
| `agentos_kb_verify_offence_total{*}` | absent | 0 |
| `agentos_kb_conflict_gate_total{outcome="clear"}` | 12 | +12 |
| `agentos_kb_conflict_gate_total{outcome="blocked"}` / `not_in_evidence` | absent | 0 |

## Cleanup

- 5 docs removed via `POST /bff/api/kb/documents/{id}/remove` as `hr.lead` (200 each) → `lifecycle_status=removed`,
  `serving=false`; their 20 FAQs `retracted` (cascade).
- Left in DB for the orchestrator: `kb_conflict` 428–433 (`open`), `kb_unanswered` rows of both runs,
  conversations/messages of `finance.lead` (marker `10291321`).
