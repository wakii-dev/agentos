# ADR-0108 — Nguồn dữ liệu live `portal_session_api`: đọc API của một cổng web bằng phiên đăng nhập đã lưu

**Status:** Accepted — B ký 2026-11-19 ("ký và deploy đi", chat với M)
**Date:** 2026-11-19
**Decider:** B (Builder). Spec `docs/specs/hr-07b-econtract-signing-reminder.html` (R-1…R-5) đã được B duyệt ngày 2026-11-19; ADR này ghi lại cách truy cập mới mà spec đó cần.
**Affected pillars / streams:** Tool (nguồn live mới) · Security (phiên đăng nhập của người, ghi lại phiên từ runtime) · Orchestration (gắn phiên khi bắt đầu lượt, cổng kiểm phiên)
**Related plan(s):** `docs/_handoff/hr-07b-econtract-signing-reminder.md`, GitLab #2319, spec `docs/specs/v3-teach-byot.html` (O-5, BYOT), `docs/specs/recording-session-auth-model.html`

---

## Context

HR-07b phải đọc danh sách hồ sơ chờ ký trên eContract (`econtract.fpt.com`) mỗi ngày. eContract chưa có API hay MCP cho service, nên AgentOS không gọi được qua aegis như Inside. HR chỉ có tài khoản đăng nhập web. Trang web của eContract tự gọi các API JSON của chính nó, xác thực bằng cookie `access_token` (JWT, sống khoảng 30 phút) và `refresh_token` (JWT, khoảng 7 ngày).

AgentOS đã có các mảnh rời:
- phiên đăng nhập web lưu trong vault (`session_vault.py`), chọn theo đúng người chạy (BYOT, `session_runner_gate.py`), và dừng chờ đăng nhập khi phiên không dùng được (`session_resume.py`);
- sổ nguồn live (`specs/live_capabilities.py`) cùng bộ nối `activities/live_resolver.py` đã nằm trong `run_skill_spec`;
- lối gọi HTTP ra ngoài duy nhất (`tools/http_gateway.py`) và trình duyệt dùng chung (`browser_pool_client.acquire_browser`).

Nhưng chưa có bước nào gọi API của một cổng bằng phiên đã lưu. Tiền lệ duy nhất là các client viết riêng cho từng cổng thuế (`domain/tax_reconciliation/cqt_client.py`, `activities/live_fetch.py`). Runtime cũng chỉ đọc được phiên, không ghi lại được.

## Decision

- Thêm **một** nguồn live dùng chung `portal_session_api` vào `LIVE_CAPABILITIES`, có `needs_session=True`, `session_role="fetch.portal_api"`, `generic_resolvable=True` và `allow_empty=True`. Cổng nào cũng dùng được bằng cách khai tham số trong pack. Không viết client riêng cho eContract.
- **Giới hạn bắt buộc của nguồn này:**
  - Chỉ GET. Không có tham số khai method khác.
  - URL gọi và `refresh_url` phải **cùng origin** với `login_url` của cổng trong `portal_catalog` của tenant. Đi qua `http_gateway.fetch` với `allowed_hosts = {host của cổng}` và `redirect="reject"`.
  - Phiên dùng là phiên của **đúng người chạy** (chạy tay là người bấm, chạy theo lịch là người đặt lịch). Không có phiên của người đó thì dừng `awaiting_login`. Không bao giờ dùng phiên của người khác.
  - Cookie và token chỉ ở trong cluster: runtime đọc qua endpoint service principal có sẵn. Không ghi cookie, token hay dữ liệu cá nhân vào log, artifact, audit hay biên nhận; audit chỉ ghi số đếm.
  - Có giới hạn số trang, số dòng và dung lượng. Vượt giới hạn thì fail loud, không cắt ngầm.
- **Làm mới phiên:** mỗi lượt kiểm claim `exp` của cookie token khai trong pack. Hết hạn thì mở `refresh_url` trong trình duyệt dùng chung với phiên đã lưu, để chính trang web dùng `refresh_token` đổi token mới, rồi chụp lại phiên. Không gõ cứng endpoint làm mới token của từng cổng.
- **Runtime ghi lại phiên** qua endpoint mới `PUT /runtime/sessions/{key}/storage-state`, chỉ cho service principal. Endpoint dùng cùng 3 cổng kiểm của lệnh đọc (tenant theo claim `chain`, phiên gắn với worker, `on_behalf_of` là chủ phiên), chỉ nhận cookie của đúng host cổng, và chỉ ghi khi `credential_generation` chưa đổi (không ghi đè lên lần đăng nhập mới hơn của người). Mỗi lần ghi có audit `session.refreshed`.
- **MCP vẫn là đường ưu tiên.** Khi hệ thống có API hoặc MCP cho service (qua aegis), dùng MCP. `portal_session_api` chỉ dành cho hệ thống chỉ có đăng nhập web.

## Consequences

### Positive
- HR-07b chạy được ngay, không phải chờ eContract mở API.
- Một cơ chế chung cho mọi cổng chỉ có đăng nhập web. Không có thêm client viết riêng.
- Nhờ làm mới và ghi lại phiên, HR ít phải đăng nhập lại (nếu cổng gia hạn `refresh_token` khi làm mới).

### Negative
- Phụ thuộc vào API nội bộ của trang web cổng. Cổng đổi đường dẫn hoặc cấu trúc JSON thì quy trình dừng (fail loud) cho tới khi sửa tham số pack.
- Runtime có thêm quyền **ghi** phiên đăng nhập của người. Quyền này bị giới hạn bởi 3 cổng kiểm + kiểm host cookie + kiểm generation, nhưng vẫn là một bề mặt bảo mật mới cần review.
- Nếu cổng không gia hạn `refresh_token`, HR vẫn phải đăng nhập lại sau thời hạn đó (eContract: khoảng 7 ngày).
- Mỗi lần làm mới tốn một lần mở trình duyệt trong browser pool.

### Neutral
- Các nguồn live khác, phiên của luồng thuế, và đường phát lại bản ghi `browser_recording` không đổi hành vi.
- Gỡ bỏ: xoá capability khỏi `LIVE_CAPABILITIES` thì mọi op dùng nó fail loud khi chạy (capability không đăng ký). Endpoint ghi phiên tắt được bằng cách gỡ route.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Client viết riêng cho eContract (khuôn `cqt_client.py`) | Mở đường thứ hai cạnh đường chung (G4.1.3); mỗi cổng mới lại một client. |
| A2 | Lấy cookie của phiên ra máy rồi gọi API từ ngoài cluster | Đưa cookie đăng nhập của người ra khỏi cluster, đi vòng lớp bảo vệ BYOT. |
| A3 | Chờ eContract mở API / MCP qua aegis | Đúng chuẩn nhất nhưng chưa có lịch; BU cần nhắc ký ngay. Vẫn là đường ưu tiên khi có. |
| A4 | Dạy việc: phát lại bản ghi mở danh sách rồi bấm xuất Excel | Phụ thuộc nút xuất và giao diện, dễ gãy; không lấy được các trường chỉ có trong JSON. |
| A5 | Làm mới bằng cách gọi thẳng endpoint refresh token của cổng | Mỗi cổng khác nhau và không được công bố; phải gõ cứng theo cổng. |

## Implementation Tasks

### Backend (`services/runtime/`, `services/api/`)
- `services/runtime/specs/live_capabilities.py`: capability `portal_session_api`, kiểu tham số `object`.
- `services/runtime/activities/portal_session_api.py`, `portal_session_refresh.py`: activity đọc, kiểm token, làm mới.
- `services/api/routes_runtime_sessions.py`: lệnh đọc (chuyển sang) và lệnh ghi phiên; `services/runtime/runtime_session_client.py::write_session`; `SessionVault.put_if_generation`.
- `services/runtime/session_requirements.py`, `session_binding_resolver.py`, `workers/bootstrap_finance.py`, `api/_run_start_service.py`, cổng kiểm phiên: gắn phiên theo cổng khai trong op.

### Tests
- `services/tests/test_portal_session_api.py`, `test_runtime_session_write.py`, `test_portal_session_requirements.py`.

### Documentation
- `docs/specs/hr-07b-econtract-signing-reminder.html` §Design (AD-5…AD-10) trỏ tới ADR này.

## References

- Spec: `docs/specs/hr-07b-econtract-signing-reminder.html`.
- Rules: `.kiro/steering/rules.md` G0, G4.1.3, G4.1.7, G5 (security by default), G6, P1.5.
- Code: `services/runtime/specs/live_capabilities.py`, `services/runtime/activities/live_resolver.py`, `services/runtime/tools/http_gateway.py`, `services/runtime/session_vault.py`, `services/runtime/session_runner_gate.py`, `services/runtime/session_resume.py`, `services/api/routes_portal_catalog.py` (`runtime_read_session`).
- Related ADRs: `0105-hr-07a-merge-before-rai-signature.md`.
