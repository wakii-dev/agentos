//! Turning a core `application/problem+json` body into one user-readable line.
//!
//! Split out of [`crate::http`] so that file stays the outbound-door surface and
//! this holds the error-reason projection ([`crate::http::CoreClient::send`]
//! calls [`problem_summary`] on a non-2xx problem body). The rule it enforces is
//! a security one: only the fields the server *designed* to show a person are
//! forwarded — never the raw body, which could carry data the webview may not
//! see (same posture as the rest of `http.rs`).

/// Longest error detail the host passes to the webview. A ProblemDetail is
/// written for a person, but a composer can list many issues; cap so one bad
/// response cannot flood the UI (and never allocate past it).
pub const MAX_PROBLEM_DETAIL: usize = 500;

/// Most `errors[].detail` lines folded into one summary — enough to name the
/// gates that failed without turning into a wall of text.
pub const MAX_PROBLEM_ISSUES: usize = 5;

/// Builds a one-line, user-readable summary from an `application/problem+json`
/// body — and ONLY from the fields the server designed to be shown to a person.
///
/// Reads `code`, `detail`, `resolution.detail`, and up to [`MAX_PROBLEM_ISSUES`]
/// `errors[].detail` (`error_handlers.build_problem_dict`). Never forwards the
/// raw body: a response could carry fields the webview is not allowed to see, so
/// this is a strict allowlist. Returns `None` when the value is not a problem
/// object or carries no readable text — the caller then keeps the reason phrase.
///
/// Control characters are stripped (a detail is plain prose; a CR/LF in the
/// error string could confuse a log line or the UI) and the result is truncated
/// to [`MAX_PROBLEM_DETAIL`] on a char boundary.
pub fn problem_summary(body: &serde_json::Value) -> Option<String> {
    let obj = body.as_object()?;
    let text = |v: Option<&serde_json::Value>| -> Option<String> {
        v.and_then(|x| x.as_str())
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(|s| s.to_string())
    };

    let mut parts: Vec<String> = Vec::new();
    if let Some(detail) = text(obj.get("detail")) {
        parts.push(detail);
    }
    // `resolution` is `{detail, detail_en, …}`; take the (localized) detail only.
    if let Some(resolution) = obj.get("resolution").and_then(|r| r.as_object())
        && let Some(res_detail) = text(resolution.get("detail"))
    {
        parts.push(res_detail);
    }
    // Per-issue details (e.g. each failed contract gate), bounded.
    if let Some(errors) = obj.get("errors").and_then(|e| e.as_array()) {
        for issue in errors.iter().take(MAX_PROBLEM_ISSUES) {
            if let Some(d) = text(issue.get("detail")) {
                parts.push(d);
            }
        }
    }
    // The canonical code is a useful anchor when there is no prose at all.
    if parts.is_empty()
        && let Some(code) = text(obj.get("code"))
    {
        parts.push(code);
    }
    if parts.is_empty() {
        return None;
    }

    let joined = parts.join(" — ");
    // Drop control characters (keep ordinary printable + non-ASCII Vietnamese).
    let cleaned: String = joined.chars().filter(|c| !c.is_control()).collect();
    let cleaned = cleaned.trim();
    if cleaned.is_empty() {
        return None;
    }
    // Truncate on a char boundary.
    let capped = if cleaned.chars().count() > MAX_PROBLEM_DETAIL {
        cleaned.chars().take(MAX_PROBLEM_DETAIL).collect::<String>()
    } else {
        cleaned.to_string()
    };
    Some(capped)
}

/// Builds the [`crate::http::HttpError::Status`] for a non-2xx response: the
/// server's user-readable reason when the body is `application/problem+json`,
/// else the HTTP reason phrase. The `status_{N}:` prefix comes from the error's
/// own `Display`, so webview branches on `includes("status_4xx")` do not change.
pub async fn status_error(response: reqwest::Response, max_bytes: usize) -> crate::http::HttpError {
    let status = response.status();
    let fallback = status.canonical_reason().unwrap_or("error");
    let detail = error_detail(response, fallback, max_bytes).await;
    crate::http::HttpError::Status {
        status: status.as_u16(),
        detail,
    }
}

/// The detail for a non-2xx: the server's user-readable reason when the body is
/// `application/problem+json` and small enough, else `fallback`.
///
/// Reads the body ONLY in the error path. Bounded by `max_bytes` — an oversized
/// or non-problem body falls back rather than being buffered whole or forwarded.
/// A parse failure / missing fields also fall back.
async fn error_detail(response: reqwest::Response, fallback: &str, max_bytes: usize) -> String {
    let content_type = response
        .headers()
        .get(reqwest::header::CONTENT_TYPE)
        .and_then(|v| v.to_str().ok())
        .unwrap_or_default()
        .to_owned();
    let is_problem = content_type.starts_with("application/problem+json");
    // Legacy `HTTPException` bodies (`{"detail": …}`, plain JSON — error_handlers'
    // legacy handler) carry the refusal code the webview needs, e.g.
    // `device_unavailable` / `download_grant_missing` (TD-1136); only a code-shaped
    // detail is taken, never prose.
    let is_legacy = !is_problem && content_type.starts_with("application/json");
    if !is_problem && !is_legacy {
        return fallback.to_string();
    }
    if let Some(len) = response.content_length()
        && len as usize > max_bytes
    {
        return fallback.to_string();
    }
    let Ok(bytes) = response.bytes().await else {
        return fallback.to_string();
    };
    if bytes.len() > max_bytes {
        return fallback.to_string();
    }
    match serde_json::from_slice::<serde_json::Value>(&bytes) {
        Ok(value) if is_problem => problem_summary(&value).unwrap_or_else(|| fallback.to_string()),
        Ok(value) => legacy_code(&value).unwrap_or_else(|| fallback.to_string()),
        Err(_) => fallback.to_string(),
    }
}

/// A legacy `{"detail": "<code>"}` body's detail when it is one code-shaped token
/// (`[A-Za-z0-9_.:-]`, at most 64 chars); prose, lists and anything else ⇒ `None`.
fn legacy_code(body: &serde_json::Value) -> Option<String> {
    let detail = body.get("detail")?.as_str()?;
    let shaped = !detail.is_empty()
        && detail.len() <= 64
        && detail
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | ':' | '-'));
    shaped.then(|| detail.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_legacy_detail_passes_only_when_it_is_a_code() {
        // RED when the legacy branch goes: the webview saw `status_409:Conflict`
        // for `device_unavailable` (TD-1136).
        let code = |v: serde_json::Value| legacy_code(&v);
        assert_eq!(
            code(serde_json::json!({"detail": "device_unavailable"})).as_deref(),
            Some("device_unavailable")
        );
        assert_eq!(
            code(serde_json::json!({"detail": "download_grant_missing"})).as_deref(),
            Some("download_grant_missing")
        );
        for prose in [
            serde_json::json!({"detail": "run not found"}),
            serde_json::json!({"detail": [{"msg": "x"}]}),
            serde_json::json!({"code": "X"}),
        ] {
            assert_eq!(
                code(prose.clone()),
                None,
                "{prose} must not reach the webview"
            );
        }
    }

    #[test]
    fn folds_the_user_safe_fields_in_order() {
        let body = serde_json::json!({
            "code": "WORKFLOW_CONTRACT_INVALID",
            "detail": "Chưa có sơ đồ quy trình để kích hoạt.",
            "resolution": { "detail": "Hoàn tất bước Đề xuất đội.", "detail_en": "Complete propose." },
            "errors": [
                { "code": "A", "detail": "Bước 1 thiếu nguồn." },
                { "code": "B", "detail": "Bước 2 chưa có đầu ra." },
            ],
        });
        let summary = problem_summary(&body).expect("has prose");
        assert_eq!(
            summary,
            "Chưa có sơ đồ quy trình để kích hoạt. — Hoàn tất bước Đề xuất đội. — Bước 1 thiếu nguồn. — Bước 2 chưa có đầu ra.",
        );
    }

    #[test]
    fn caps_the_number_of_issues() {
        let errors: Vec<_> = (0..10)
            .map(|i| serde_json::json!({ "detail": format!("issue {i}") }))
            .collect();
        let body = serde_json::json!({ "errors": errors });
        let summary = problem_summary(&body).expect("has issues");
        // No `detail`/`resolution`, so the summary is only the first 5 issues.
        assert_eq!(summary, "issue 0 — issue 1 — issue 2 — issue 3 — issue 4");
    }

    #[test]
    fn falls_back_to_the_code_when_there_is_no_prose() {
        let body = serde_json::json!({ "code": "LLM_UNAVAILABLE" });
        assert_eq!(problem_summary(&body).as_deref(), Some("LLM_UNAVAILABLE"));
    }

    #[test]
    fn is_none_for_a_body_with_nothing_readable() {
        // Not an object, or an object with no user-safe field → None (the caller
        // keeps the HTTP reason phrase; a 409 still reads "status_409:Conflict").
        assert_eq!(
            problem_summary(&serde_json::json!("Unprocessable Entity")),
            None
        );
        assert_eq!(problem_summary(&serde_json::json!(["x"])), None);
        assert_eq!(
            problem_summary(&serde_json::json!({ "trace_id": "t1" })),
            None
        );
        assert_eq!(
            problem_summary(&serde_json::json!({ "detail": "   " })),
            None
        );
    }

    #[test]
    fn strips_control_chars_and_caps_length() {
        let body = serde_json::json!({ "detail": "dòng một\r\ndòng hai\tba" });
        assert_eq!(
            problem_summary(&body).as_deref(),
            Some("dòng mộtdòng haiba"),
            "control chars removed, prose preserved"
        );
        // Over-long detail is truncated to MAX_PROBLEM_DETAIL CHARACTERS.
        let long = "ố".repeat(MAX_PROBLEM_DETAIL + 50);
        let capped = problem_summary(&serde_json::json!({ "detail": long })).unwrap();
        assert_eq!(capped.chars().count(), MAX_PROBLEM_DETAIL);
    }
}
