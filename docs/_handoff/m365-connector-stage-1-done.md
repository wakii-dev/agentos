# m365-connector — stage 1 done

Spec: docs/specs/m365-connector.html · Branch: feat/m365-connector (từ origin/ci)

## File đổi
- services/runtime/m365_connector/{__init__,models,connector,mock_adapter,graph_adapter,graph_paths,http_transport,token_provider,metrics,factory}.py
- services/api/config_integrations.py (+ cờ AGENTOS_M365_LIVE/TIMEOUT_S/RETRY_ATTEMPTS/MAX_RESPONSE_BYTES)
- scripts/m365_probe.py
- services/tests/test_m365_{core_isolation,factory_flag,graph_adapter,mock_adapter,models,probe_script,transport}.py

## Hợp đồng
- Connector: list_messages, get_message, send_message(dry_run=True mặc định), list_events, create_event(dry_run=True mặc định), get_schedule.
- Factory: cờ OFF -> Mock; ON thiếu TokenProvider -> lỗi config (fail-closed).
- Lõi stdlib-only; chỉ http_transport.py và factory.py import services.* (lazy).
- sendMail không retry; create_event chỉ retry khi có transaction_id.

## Kết quả
- 297 passed (7 file m365 + test_config_sot_p5_clean, test_sot_guard, test_config_import_order), Python 3.13, PG pgvector:pg16 local.
- lint-guardrails --staged ALL CLEAN; secret-scan CLEAN; ruff sạch.
- Đỏ có sẵn trên ci: test_admin_tenant_flags::test_resolver_override_keys_are_registered_flags (cp1258, Windows); qua với PYTHONUTF8=1.

## Chưa làm
- Senior review (G8), E2E kind, chạy --live (cần Entra client_id, OQ-1).
- Tích hợp live_resolver / đọc token từ vault.
- Retry-After chưa hỗ trợ.
