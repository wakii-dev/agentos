# Live FPTShop Tax E2E — Feasibility Report

**Status: FEASIBLE WITH CONSTRAINTS**

## What Works

- **Session capture**: User-assisted browser login captures cookies/localStorage securely via BrowserWorker.
- **Vault storage**: Encrypted session storage with TTL, actor audit, revoke, and metadata sidecar.
- **Mock fetch**: FetchAgent downloads CQT + BI sources using saved session (verified in mock mode).
- **Evidence bundle**: DOM snapshots and fetch metadata attached as run artifacts.
- **Approval gate**: Existing approval workflow gates resubmit actions with role-based authorization.
- **Guard-based live mode**: Template supports `live_mode` toggle; upload-first fallback always available.

## Constraints

- **Real portal requires user-assisted login**: OTP/CAPTCHA on CQT portal (`hoadondientu.gdt.gov.vn`) and BI portal require human interaction. The system captures the session *after* the user completes the challenge.
- **Session TTL means periodic re-login**: Sessions expire (configurable TTL, default 4h). Users must re-authenticate when sessions expire. The system detects expiry and prompts re-login.
- **Portal DOM stability unknown**: CQT and BI portals may change their DOM structure without notice. Fetch selectors may need periodic maintenance.

## Blockers for Full Automation

| Blocker | Impact | Mitigation |
|---------|--------|------------|
| CAPTCHA bypass | Cannot auto-login | Not in scope — user-assisted model accepted |
| OTP delivery | Cannot intercept SMS/email OTP | User enters OTP manually in controlled browser |
| Portal DOM changes | Fetch selectors may break | Monitor + alert; connector pattern allows quick adapter updates |
| Rate limiting | Portal may throttle automated requests | Respect delays; batch during off-peak hours |

## Recommendation

1. **Proceed with user-assisted login model for FPTShop** — the current architecture supports this cleanly with session capture, vault TTL, and evidence bundling.
2. **Reuse connector pattern for Long Châu** — the BrowserWorker → FetchAgent → resolve_inputs pipeline is generic. Long Châu AF reconciliation can plug in with a new adapter (different URLs, same session/fetch/evidence contract).
3. **Next steps**: Production pilot with 1 tax lead user, monitor session TTL adequacy, validate CQT DOM selectors against real portal.
