# edge-policy-pack-renewal — Execution Prompt
> Plan: docs/specs/edge-policy-pack-renewal.html (B duyệt 2026-10-29) · Stages: 3 · Deliverables: T-1..T-6

## TASK
Server tự ký lại gói chính sách máy (edge policy pack) khi còn dưới ½ TTL, lúc phát gói (hello + presence), để máy không còn nhận `policy_invalid:expired` sau 24 giờ.

## WORKING DIR
`/Users/koi/Documents/workspaces/agentos/tmp/wt-policy-renew`, nhánh `fix/edge-policy-pack-renewal` (tách từ `ci` c8456d41).

## CONTEXT
- CI 2026-10-29: 6/6 gói `active` hết hạn; gói chỉ được ký ở `policy_pack.publish` (ghép máy / đổi quyền), TTL 24 giờ.
- `_devices_internal.device_auth_material` + `device_presence` chỉ đọc `active_pack`.
- Gateway `outbound.rs::refresh_policy` đã đẩy gói khi `policy_version` đổi; Cowork nhận version lớn hơn, từ chối cùng version khác byte.
- Test PG: `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test`, mutex `/private/tmp/claude-501/pg5434-lock`.

## QUYẾT ĐỊNH B
- OQ-1: ký lại khi còn < ½ TTL. OQ-2: giữ TTL 24 giờ. OQ-3, OQ-4: ghi nợ riêng (không làm trong MR này).

## CONSTRAINTS
rules §0 (Governance/Security), §5 (PG-only), §6 (size budget: `policy_pack.py` 452/500 → logic mới ở module mới), §13 (đọc trước khi viết, không bịa, không vẽ vời). Không commit trong stage. Không đổi gateway/Cowork/schema DB. Không thêm cờ cấu hình.

## STAGES (DAG)
### Stage 1: implement — T-1, T-2, T-3 (một lát liền mạch, 1 agent)
| Agent | Deliverables | FILES TO WRITE | Khuôn |
|---|---|---|---|
| impl | T-1, T-2, T-3 | `services/runtime/devices/policy_renewal.py` (mới), `services/runtime/devices/policy_pack.py`, `services/runtime/devices/metrics.py`, `services/api/_devices_internal.py`, `services/tests/test_de_policy_renewal.py` (mới) | lock: `recording_live_store.py`; test: `test_de_enrolment.py`, `test_de_grants.py` |
- Exit gate: `pytest services/tests/test_de_policy_renewal.py services/tests/test_de_enrolment.py services/tests/test_de_grants.py services/tests/test_de_gateway_contract.py services/tests/test_de_channel_seq.py services/tests/test_device_site_grants.py` xanh; red-on-revert chứng minh; ruff sạch; LOC trong budget.
- Handoff: `docs/_handoff/edge-policy-pack-renewal-stage-1-done.md`

### Stage 2: E2E kind — T-4 (orchestrator)
- deploy-fast api; kéo `expires_at` của gói một máy test trên DB kind về quá khứ; xác nhận version mới được đẩy; lane `device1` PASS.
- Handoff: `docs/_handoff/edge-policy-pack-renewal-stage-2-done.md`

### Stage cuối: senior review → scan → tracker/ledger/§Tasks → commit → MR (T-5); T-6 sau deploy CI.

## ORCHESTRATOR
Đọc lại spec mỗi stage · verify exit gate bằng lệnh · lỗi ⇒ §13.3 · ghi handoff.

## FINAL EXIT
R-1..R-7 ✅ (R-7 sau deploy CI) · review 0 P0–P1 · scan CLEAN · MR.
