//! `GET /approvals`, one page at a time (#3409).
//!
//! An administrator sees every pending approval of the company. Read in one
//! answer, that list passed the host's response limit (4.9 MB against 4 MB,
//! measured 2026-12-19) and no approval could be opened. The core already cuts
//! the list (`limit` + `cursor` ⇒ `{items, next_cursor}`), so the host reads
//! pages and the limit stays what it is: a bound on one answer.

use std::collections::HashSet;

use serde_json::Value;

use crate::http::CoreClient;
use crate::ipc::IpcError;

/// The most the core accepts for `limit` (`APPROVALS_PAGE_MAX`).
const PAGE_LIMIT: &str = "50";

/// Far above any real inbox. Reaching it is an error, never a shortened list.
const MAX_PAGES: usize = 200;

/// Every approval in `status` the bearer may see, the ones about to expire first
/// (the order the core gives an unpaged list). A row that moved between two
/// reads is kept once.
pub async fn read_all(
    core: &CoreClient,
    bearer: &str,
    status: Option<&str>,
) -> Result<Value, IpcError> {
    let mut rows = Vec::new();
    let mut seen = HashSet::new();
    let mut cursor = None;
    for _ in 0..MAX_PAGES {
        let (items, next) = read_page(core, bearer, status, cursor.as_deref()).await?;
        rows.extend(items.into_iter().filter(|row| {
            row["approval_id"]
                .as_str()
                .is_none_or(|id| seen.insert(id.to_owned()))
        }));
        if next.is_none() {
            rows.sort_by_key(|row| row["expiring_soon"] != Value::Bool(true));
            return Ok(Value::Array(rows));
        }
        cursor = next;
    }
    Err(IpcError::Host("approvals_too_many_pages".into()))
}

/// The pending approval `approval_id`, or `None` once every page was read.
/// Stops at the page that has it. The first page is read again before saying
/// `None`: a card that comes back to the top during the read is there by then.
pub async fn find_pending(
    core: &CoreClient,
    bearer: &str,
    approval_id: &str,
) -> Result<Option<Value>, IpcError> {
    let pick = |items: Vec<Value>| {
        items
            .into_iter()
            .find(|row| row["approval_id"].as_str() == Some(approval_id))
    };
    let mut cursor = None;
    for _ in 0..MAX_PAGES {
        let (items, next) = read_page(core, bearer, Some("pending"), cursor.as_deref()).await?;
        let found = pick(items);
        if found.is_some() || (next.is_none() && cursor.is_none()) {
            return Ok(found);
        }
        if next.is_none() {
            let (first, _) = read_page(core, bearer, Some("pending"), None).await?;
            return Ok(pick(first));
        }
        cursor = next;
    }
    Err(IpcError::Host("approvals_too_many_pages".into()))
}

/// One page and the cursor of the next one. An answer that is not a page is an
/// error: read as "no rows", it would say an open approval is gone.
async fn read_page(
    core: &CoreClient,
    bearer: &str,
    status: Option<&str>,
    cursor: Option<&str>,
) -> Result<(Vec<Value>, Option<String>), IpcError> {
    // `sort=newest` is the default order with a tie-break, which a cursor needs.
    let mut query = vec![("limit", PAGE_LIMIT), ("sort", "newest")];
    query.extend(status.map(|value| ("status", value)));
    query.extend(cursor.map(|value| ("cursor", value)));
    let request = core
        .request(reqwest::Method::GET, &["approvals"], bearer, &[])?
        .query(&query);
    let mut body = core.json("approvals.page", request).await?;
    let Some(Value::Array(items)) = body.get_mut("items").map(Value::take) else {
        return Err(IpcError::Host("approvals_page_shape".into()));
    };
    let next = body["next_cursor"].as_str().map(str::to_owned);
    Ok((items, next))
}

#[cfg(test)]
#[path = "approval_pages_tests.rs"]
mod tests;
