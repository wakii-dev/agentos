//! Stored Cowork conversations and "Việc của tôi" (spec cowork-chat-sessions
//! R-5 – R-7, contract H1 §4): the reads and the two owner actions the main
//! window needs to list, reopen, rename and hide its own threads, and to list
//! its own runs and teach sessions.
//!
//! Same security properties as [`crate::ipc_teach_live`]:
//!
//! * the webview passes **ids and bounded values**, never paths or URLs; each
//!   one is validated here against the contract before it becomes a path
//!   segment, a query value or a body field;
//! * every call goes through the ONE authenticated core client with the bearer
//!   the host holds — no second HTTP client;
//! * none of these is a decision, so all five live in the main window's set and
//!   none in the approval window's.
//!
//! Ownership is the server's job (a foreign id is one `404`); the host checks
//! only the shape, so a malformed value never reaches the core at all.

use crate::HostState;
use crate::ipc::IpcError;

/// Highest `limit` the routes honour (the server clamps to the same bound).
pub const MAX_LIMIT: u32 = 200;
/// Longest search text the list route uses (`MAX_QUERY_CHARS`, server side).
pub const MAX_QUERY_CHARS: usize = 100;
/// Longest title a rename accepts (`CoworkConversationRename.title`).
pub const MAX_TITLE_CHARS: usize = 120;
/// Longest cursor accepted back from the webview. The server mints them as
/// URL-safe base64 of `[timestamp, key]`, far below this.
pub const MAX_CURSOR_LEN: usize = 512;
/// `filter` values `GET /cowork/my-work` accepts.
pub const MY_WORK_FILTERS: &[&str] = &["running", "needs_me", "done", "failed"];

/// A conversation id: `^conv_[0-9a-f]{12}$` (what `newConversationId` mints and
/// the store checks before any SQL).
pub fn validate_conversation_id(value: &str) -> Result<String, IpcError> {
    let hex = value.strip_prefix("conv_").unwrap_or_default();
    let ok = hex.len() == 12
        && hex
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b));
    if !ok {
        return Err(IpcError::InvalidRequest("conversation_id".into()));
    }
    Ok(value.to_string())
}

/// `limit` is optional; when given it is 1..=[`MAX_LIMIT`].
pub fn validate_limit(limit: Option<u32>) -> Result<Option<u32>, IpcError> {
    match limit {
        None => Ok(None),
        Some(n @ 1..=MAX_LIMIT) => Ok(Some(n)),
        Some(n) => Err(IpcError::InvalidRequest(format!("limit:{n}"))),
    }
}

/// `before` (the `seq` of the oldest turn in hand) is ≥ 1 when given.
pub fn validate_before(before: Option<u32>) -> Result<Option<u32>, IpcError> {
    match before {
        Some(0) => Err(IpcError::InvalidRequest("before:0".into())),
        other => Ok(other),
    }
}

/// A cursor is echoed back as the server minted it: URL-safe base64, bounded.
pub fn validate_cursor(cursor: Option<&str>) -> Result<Option<String>, IpcError> {
    let Some(cursor) = cursor else {
        return Ok(None);
    };
    let ok = !cursor.is_empty()
        && cursor.len() <= MAX_CURSOR_LEN
        && cursor
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'='));
    if !ok {
        return Err(IpcError::InvalidRequest("cursor".into()));
    }
    Ok(Some(cursor.to_string()))
}

/// Search text: trimmed, blank ⇒ none, ≤ [`MAX_QUERY_CHARS`] characters, no
/// control characters. Sent as a query value (reqwest encodes it).
pub fn validate_query(q: Option<&str>) -> Result<Option<String>, IpcError> {
    let Some(q) = q.map(str::trim).filter(|q| !q.is_empty()) else {
        return Ok(None);
    };
    if q.chars().count() > MAX_QUERY_CHARS || q.chars().any(char::is_control) {
        return Err(IpcError::InvalidRequest("q".into()));
    }
    Ok(Some(q.to_string()))
}

/// A new title: whitespace collapsed (as the server does), 1..=[`MAX_TITLE_CHARS`]
/// characters after collapsing.
pub fn validate_title(title: &str) -> Result<String, IpcError> {
    let collapsed = title.split_whitespace().collect::<Vec<_>>().join(" ");
    let len = collapsed.chars().count();
    if len == 0 || len > MAX_TITLE_CHARS {
        return Err(IpcError::InvalidRequest("title".into()));
    }
    Ok(collapsed)
}

/// `filter` is one of [`MY_WORK_FILTERS`] when given.
pub fn validate_filter(filter: Option<&str>) -> Result<Option<String>, IpcError> {
    match filter {
        None => Ok(None),
        Some(f) if MY_WORK_FILTERS.contains(&f) => Ok(Some(f.to_string())),
        Some(_) => Err(IpcError::InvalidRequest("filter".into())),
    }
}

/// Query pairs for the optional values that are set, in a stable order.
fn query_pairs(pairs: &[(&'static str, Option<String>)]) -> Vec<(&'static str, String)> {
    pairs
        .iter()
        .filter_map(|(k, v)| v.clone().map(|v| (*k, v)))
        .collect()
}

/// One authenticated JSON call to the core.
async fn call(
    state: &HostState,
    label: &str,
    method: reqwest::Method,
    segments: &[&str],
    query: &[(&'static str, String)],
    body: Option<serde_json::Value>,
) -> Result<serde_json::Value, IpcError> {
    let bearer = state.bearer().await?;
    let mut request = state.core().request(method, segments, &bearer, &[])?;
    if !query.is_empty() {
        request = request.query(query);
    }
    if let Some(body) = body {
        request = request.json(&body);
    }
    Ok(state.core().json(label, request).await?)
}

/// `cowork_conversations_list` — `GET /cowork/conversations` (CoworkConversationPage).
#[tauri::command]
pub async fn cowork_conversations_list(
    state: tauri::State<'_, HostState>,
    limit: Option<u32>,
    cursor: Option<String>,
    q: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let query = query_pairs(&[
        ("limit", validate_limit(limit)?.map(|n| n.to_string())),
        ("cursor", validate_cursor(cursor.as_deref())?),
        ("q", validate_query(q.as_deref())?),
    ]);
    let segs = ["cowork", "conversations"];
    call(
        &state,
        "cowork.conversations.list",
        reqwest::Method::GET,
        &segs,
        &query,
        None,
    )
    .await
}

/// `cowork_conversation_get` — `GET /cowork/conversations/{id}` (CoworkConversationDetail).
#[tauri::command]
pub async fn cowork_conversation_get(
    state: tauri::State<'_, HostState>,
    conversation_id: String,
    limit: Option<u32>,
    before: Option<u32>,
) -> Result<serde_json::Value, IpcError> {
    let id = validate_conversation_id(&conversation_id)?;
    let query = query_pairs(&[
        ("limit", validate_limit(limit)?.map(|n| n.to_string())),
        ("before", validate_before(before)?.map(|n| n.to_string())),
    ]);
    let segs = ["cowork", "conversations", id.as_str()];
    call(
        &state,
        "cowork.conversations.get",
        reqwest::Method::GET,
        &segs,
        &query,
        None,
    )
    .await
}

/// `cowork_conversation_rename` — `PATCH /cowork/conversations/{id}` (CoworkConversationRenamed).
#[tauri::command]
pub async fn cowork_conversation_rename(
    state: tauri::State<'_, HostState>,
    conversation_id: String,
    title: String,
) -> Result<serde_json::Value, IpcError> {
    let id = validate_conversation_id(&conversation_id)?;
    let body = serde_json::json!({ "title": validate_title(&title)? });
    let segs = ["cowork", "conversations", id.as_str()];
    let method = reqwest::Method::PATCH;
    call(
        &state,
        "cowork.conversations.rename",
        method,
        &segs,
        &[],
        Some(body),
    )
    .await
}

/// `cowork_conversation_hide` — `POST /cowork/conversations/{id}/hide` (CoworkConversationHidden).
#[tauri::command]
pub async fn cowork_conversation_hide(
    state: tauri::State<'_, HostState>,
    conversation_id: String,
) -> Result<serde_json::Value, IpcError> {
    let id = validate_conversation_id(&conversation_id)?;
    let segs = ["cowork", "conversations", id.as_str(), "hide"];
    let method = reqwest::Method::POST;
    call(
        &state,
        "cowork.conversations.hide",
        method,
        &segs,
        &[],
        None,
    )
    .await
}

/// `cowork_my_work_list` — `GET /cowork/my-work` (CoworkMyWorkPage).
#[tauri::command]
pub async fn cowork_my_work_list(
    state: tauri::State<'_, HostState>,
    filter: Option<String>,
    limit: Option<u32>,
    cursor: Option<String>,
) -> Result<serde_json::Value, IpcError> {
    let query = query_pairs(&[
        ("filter", validate_filter(filter.as_deref())?),
        ("limit", validate_limit(limit)?.map(|n| n.to_string())),
        ("cursor", validate_cursor(cursor.as_deref())?),
    ]);
    let segs = ["cowork", "my-work"];
    call(
        &state,
        "cowork.my_work.list",
        reqwest::Method::GET,
        &segs,
        &query,
        None,
    )
    .await
}

#[cfg(test)]
mod tests {
    use super::*;

    fn code(err: IpcError) -> String {
        err.to_string()
    }

    #[test]
    fn a_conversation_id_must_match_the_contract() {
        assert_eq!(
            validate_conversation_id("conv_0123456789ab").unwrap(),
            "conv_0123456789ab"
        );
        for bad in [
            "",
            "conv_",
            "conv_0123456789a",
            "conv_0123456789abc",
            "conv_0123456789AB",
            "kbc_0123456789ab",
            "conv_0123456789a/",
            "conv_../../runs",
        ] {
            assert_eq!(
                code(validate_conversation_id(bad).unwrap_err()),
                "invalid_request:conversation_id",
                "{bad}"
            );
        }
    }

    #[test]
    fn limit_and_before_are_bounded_and_optional() {
        assert_eq!(validate_limit(None).unwrap(), None);
        assert_eq!(validate_limit(Some(1)).unwrap(), Some(1));
        assert_eq!(validate_limit(Some(MAX_LIMIT)).unwrap(), Some(MAX_LIMIT));
        for bad in [0, MAX_LIMIT + 1] {
            assert_eq!(
                validate_limit(Some(bad)).unwrap_err().code(),
                "invalid_request"
            );
        }
        assert_eq!(validate_before(None).unwrap(), None);
        assert_eq!(validate_before(Some(3)).unwrap(), Some(3));
        assert_eq!(
            validate_before(Some(0)).unwrap_err().code(),
            "invalid_request"
        );
    }

    #[test]
    fn a_cursor_is_echoed_only_in_the_server_charset() {
        assert_eq!(validate_cursor(None).unwrap(), None);
        assert_eq!(
            validate_cursor(Some("WyIyMDI2LTEwLTI1IiwiY29udl8xIl0")).unwrap(),
            Some("WyIyMDI2LTEwLTI1IiwiY29udl8xIl0".into())
        );
        let long = "a".repeat(MAX_CURSOR_LEN + 1);
        for bad in ["", "a&page=2", "a b", "a/b", "a%2F", long.as_str()] {
            assert_eq!(
                code(validate_cursor(Some(bad)).unwrap_err()),
                "invalid_request:cursor"
            );
        }
    }

    #[test]
    fn search_text_is_trimmed_bounded_and_blank_means_none() {
        assert_eq!(validate_query(None).unwrap(), None);
        assert_eq!(validate_query(Some("   ")).unwrap(), None);
        assert_eq!(
            validate_query(Some("  tiktok đơn  ")).unwrap(),
            Some("tiktok đơn".into())
        );
        // Bounded by characters, not bytes: 100 Vietnamese letters pass.
        assert!(validate_query(Some(&"đ".repeat(MAX_QUERY_CHARS))).is_ok());
        for bad in [
            "đ".repeat(MAX_QUERY_CHARS + 1),
            "a\nb".into(),
            "a\u{0}b".into(),
        ] {
            assert_eq!(
                code(validate_query(Some(&bad)).unwrap_err()),
                "invalid_request:q"
            );
        }
    }

    #[test]
    fn a_title_is_collapsed_and_one_to_120_characters() {
        assert_eq!(validate_title("  Việc   TikTok\t").unwrap(), "Việc TikTok");
        assert!(validate_title(&"ệ".repeat(MAX_TITLE_CHARS)).is_ok());
        for bad in [
            "".to_string(),
            " \n ".into(),
            "ệ".repeat(MAX_TITLE_CHARS + 1),
        ] {
            assert_eq!(
                code(validate_title(&bad).unwrap_err()),
                "invalid_request:title"
            );
        }
    }

    #[test]
    fn the_filter_is_the_contract_enum() {
        assert_eq!(validate_filter(None).unwrap(), None);
        for ok in MY_WORK_FILTERS {
            assert_eq!(validate_filter(Some(ok)).unwrap().as_deref(), Some(*ok));
        }
        for bad in ["", "all", "Running", "needs-me"] {
            assert_eq!(
                code(validate_filter(Some(bad)).unwrap_err()),
                "invalid_request:filter"
            );
        }
    }

    #[test]
    fn only_set_values_become_query_pairs_in_order() {
        let pairs = query_pairs(&[
            ("limit", Some("50".into())),
            ("cursor", None),
            ("q", Some("x".into())),
        ]);
        assert_eq!(
            pairs,
            vec![("limit", "50".to_string()), ("q", "x".to_string())]
        );
    }

    #[test]
    fn every_command_is_a_main_window_read_never_an_approval_window_one() {
        for name in [
            "cowork_conversations_list",
            "cowork_conversation_get",
            "cowork_conversation_rename",
            "cowork_conversation_hide",
            "cowork_my_work_list",
        ] {
            assert!(crate::ipc::IPC_COMMANDS.contains(&name), "{name}");
            assert!(crate::ipc::MAIN_WINDOW_COMMANDS.contains(&name), "{name}");
            assert!(
                !crate::ipc::APPROVAL_WINDOW_COMMANDS.contains(&name),
                "{name}"
            );
        }
    }
}
