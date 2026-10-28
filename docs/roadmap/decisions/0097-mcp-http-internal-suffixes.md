# ADR-0097 — Cho phép MCP `base_url` dùng `http` với hậu tố nội bộ do vận hành cấu hình (`.frt.local` trên CI)

**Status:** Accepted
**Date:** 2026-10-27
**Decider:** B (Builder) — quyết định trong phiên sửa "xem nghỉ phép qua aegis" trên CI, 2026-10-27
**BMAD Delegation Level:** L2 (nới một luật bảo mật bằng cấu hình, mặc định không đổi)
**Affected pillars / streams:** Security (`tools/mcp_credentials_url.py`) · MCP Client Hub
**Related:** ADR-0095 (MCP nội bộ qua aegis) · spec `mcp-enabler` R-12 · spec `mcp-aegis-inside` R-6/R-10 · runbook `docs/devops-deployment/ci-leave-request-aegis-steps.md`

---

## Context

`assert_safe_mcp_base_url` chỉ cho `http` với host `*.svc.cluster.local`; mọi host khác phải `https`, vì request MCP mang Bearer của nhân viên (`token_strategy=user`) hoặc PAT của chủ sở hữu. Trên CI, `AGENTOS_MCP_AEGIS_BASE_URL=http://ci-aegis.frt.local`, nên pack-sync từ chối server `lc-leave` (`insecure_scheme`) và tenant `long_chau` không có tool xem nghỉ phép. Aegis CI có `https` nhưng cert tự ký, cần mount CA (`AGENTOS_MCP_CA_BUNDLE`).

## Decision

- Thêm cấu hình `AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES` (danh sách hậu tố, phân tách bằng dấu phẩy) trong `services/api/config_integrations.py::get_mcp_http_internal_suffixes`. Host kết thúc bằng một hậu tố trong danh sách được dùng `http`, giống `*.svc.cluster.local`.
- **Mặc định rỗng** ⇒ hành vi cũ (chỉ `*.svc.cluster.local`). Không hardcode `.frt.local` trong code.
- Mỗi hậu tố phải bắt đầu bằng `.` và có ít nhất hai nhãn (`.frt.local`, không phải `.local`/`frt.local`); sai định dạng ⇒ `ValueError` (fail loud).
- Các kiểm tra khác giữ nguyên: không `user:pass@`, không IP loopback/private/metadata dạng literal, không host dạng số, không tên loopback/metadata.
- CI đặt `AGENTOS_MCP_HTTP_INTERNAL_SUFFIXES=.frt.local` trong `env.ci` (api + worker). Prod **không** đặt.

## Consequences

- **Rủi ro còn lại (chấp nhận trên CI):** Bearer SSO của nhân viên đi dạng chữ thường qua LAN công ty tới aegis (ra khỏi mạng overlay của cụm). Ai nghe được đoạn mạng đó có thể mạo danh nhân viên gọi Inside trong thời hạn token.
- Lối thoát: chuyển CI sang `https://ci-aegis.frt.local` + `AGENTOS_MCP_CA_BUNDLE` rồi bỏ biến này; không cần đổi code.
- Test: `services/tests/test_mcp_credentials_url.py::test_http_internal_suffix_is_opt_in`, `::test_http_internal_suffix_must_be_specific`.
