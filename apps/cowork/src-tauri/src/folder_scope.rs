//! What a folder job may touch, decided from the signed pack alone (spec
//! cowork-folder-transfer R-1, R-3, R-4; ADR-0113).
//!
//! The server names a folder by its **grant id**, never by a path, and a file by
//! its bare name. Both are resolved here, against the pack in force:
//!
//! | Rule | Refused with |
//! |---|---|
//! | the grant id is not a `read_write` folder of this pack | `grant_miss` |
//! | a file name that is not one plain segment, or a link out of the folder | `grant_miss` |
//! | an upload link whose host is not in the pack's `upload_hosts` | `upload_host_miss` |
//! | `write_effects = "deny"` (upload, move) | `write_denied` |
//!
//! ADR-0113: a declared host, plus a folder a person picked, plus an approved
//! step upstream, is the approval of an upload. `"grant"` therefore allows it
//! and no question per file is raised; `"ask"` and `"deny"` still stop it.

use std::path::{Path, PathBuf};

use url::Url;

use crate::contracts::schemas::{
    EdgeJobFileList, EdgeJobFileMove, EdgeJobFileUpload, PolicyPackApprovalWriteEffects as Effects,
};
use crate::contracts::{EdgeJob, EdgeJobKind, PolicyPack, PolicyPackGrant, PolicyPackGrantMode};
use crate::enforcer::{Decision, GRANT_MISS, WRITE_DENIED, resolve_for_comparison};

/// Deny reason: the link points at a host nobody declared.
pub const UPLOAD_HOST_MISS: &str = "upload_host_miss";
/// Deny reason: the payload is not the shape the contract gives this kind.
pub const PAYLOAD_INVALID: &str = "payload_invalid";

/// The folder side of a job request (`JobRequest::folder`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FolderScope {
    pub grant_id: String,
    /// The one file an upload or a move names.
    pub name: Option<String>,
    /// `host[:port]` an upload goes to.
    pub upload_host: Option<String>,
}

impl FolderScope {
    /// What a decision hash covers of a folder job.
    pub fn for_hash(&self) -> serde_json::Value {
        serde_json::json!({
            "grant_id": self.grant_id, "name": self.name, "upload_host": self.upload_host,
        })
    }
}

/// The words the approval window uses for a folder job.
pub fn label(kind: EdgeJobKind) -> &'static str {
    match kind {
        EdgeJobKind::FileList => "liệt kê tệp trong thư mục",
        EdgeJobKind::FileUpload => "gửi tệp trên máy",
        EdgeJobKind::FileMove => "chuyển tệp đã gửi",
        _ => "việc trên máy",
    }
}

pub fn is_folder_kind(kind: EdgeJobKind) -> bool {
    matches!(
        kind,
        EdgeJobKind::FileList | EdgeJobKind::FileUpload | EdgeJobKind::FileMove
    )
}

/// The contract's payload type of a folder job, or [`PAYLOAD_INVALID`].
pub fn read_payload<T: serde::de::DeserializeOwned>(job: &EdgeJob) -> Result<T, &'static str> {
    serde_json::to_value(&job.payload)
        .ok()
        .and_then(|value| serde_json::from_value(value).ok())
        .ok_or(PAYLOAD_INVALID)
}

/// The scope a folder job asks for; `None` when its payload does not read, which
/// [`decide`] then refuses.
pub fn scope_of(job: &EdgeJob) -> Option<FolderScope> {
    match job.kind {
        EdgeJobKind::FileList => {
            let p: EdgeJobFileList = read_payload(job).ok()?;
            Some(FolderScope {
                grant_id: p.grant_id.to_string(),
                name: None,
                upload_host: None,
            })
        }
        EdgeJobKind::FileUpload => {
            let p: EdgeJobFileUpload = read_payload(job).ok()?;
            let url = Url::parse(p.external_upload.url.as_str()).ok()?;
            Some(FolderScope {
                grant_id: p.grant_id.to_string(),
                name: Some(p.name.to_string()),
                // An unusable link has no host, so it misses the list.
                upload_host: Some(host_of(&url).unwrap_or_default()),
            })
        }
        EdgeJobKind::FileMove => {
            let p: EdgeJobFileMove = read_payload(job).ok()?;
            Some(FolderScope {
                grant_id: p.grant_id.to_string(),
                name: Some(p.name.to_string()),
                upload_host: None,
            })
        }
        _ => None,
    }
}

/// `host[:port]` as `upload_hosts` writes it (lower case, default port dropped).
/// `None` for anything but a plain https link: no user-info, no other scheme.
pub fn host_of(url: &Url) -> Option<String> {
    if url.scheme() != "https" || !url.username().is_empty() || url.password().is_some() {
        return None;
    }
    let host = url.host_str()?.to_ascii_lowercase();
    Some(match url.port() {
        Some(port) => format!("{host}:{port}"),
        None => host,
    })
}

/// The enforcer's answer for a folder kind. Only ever subtracts.
pub fn decide(pack: &PolicyPack, kind: EdgeJobKind, scope: Option<&FolderScope>) -> Decision {
    let deny = |reason| Decision::Deny { reason };
    let Some(scope) = scope else {
        return deny(PAYLOAD_INVALID);
    };
    let Ok((root, _)) = granted_root(pack, &scope.grant_id) else {
        return deny(GRANT_MISS);
    };
    if let Some(name) = scope.name.as_deref()
        && file_in(&root, name).is_err()
    {
        return deny(GRANT_MISS);
    }
    if kind == EdgeJobKind::FileList {
        return Decision::Allow;
    }
    if let Some(host) = scope.upload_host.as_deref()
        && !pack
            .allowlist
            .upload_hosts
            .iter()
            .any(|h| h.as_str() == host)
    {
        return deny(UPLOAD_HOST_MISS);
    }
    match pack.approval.write_effects {
        Effects::Grant => Decision::Allow,
        // Nobody is asked per file, and nothing runs unasked: the pack must say
        // `grant`, which it does exactly when the machine may write.
        Effects::Ask | Effects::Deny => deny(WRITE_DENIED),
    }
}

/// The real folder behind a grant id, and its grant. Read-write only: the folder
/// is picked to be emptied into its done subfolder.
pub fn granted_root<'p>(
    pack: &'p PolicyPack,
    grant_id: &str,
) -> Result<(PathBuf, &'p PolicyPackGrant), &'static str> {
    let grant = pack
        .grants
        .iter()
        .find(|g| g.id.as_str() == grant_id && g.mode == PolicyPackGrantMode::ReadWrite)
        .ok_or(GRANT_MISS)?;
    let root = resolve_for_comparison(Path::new(grant.root.as_str()))?;
    if root.is_dir() {
        Ok((root, grant))
    } else {
        Err(GRANT_MISS)
    }
}

/// `root/name` for one plain file name. A link is refused, not followed: the
/// file sent must be the one the person saw in the folder they picked.
pub fn file_in(root: &Path, name: &str) -> Result<PathBuf, &'static str> {
    let path = root.join(plain_name(name)?);
    match std::fs::symlink_metadata(&path) {
        Ok(meta) if !meta.is_file() => Err(GRANT_MISS),
        // Missing is not a refusal: the job says `file_changed` / already moved.
        _ => Ok(path),
    }
}

/// One path segment that cannot navigate, hide, or name a Windows stream. Elsewhere `:` is
/// an ordinary character: the Finder stores the `/` a person types in a name as one.
pub fn plain_name(name: &str) -> Result<&str, &'static str> {
    let bad = name.is_empty()
        || name.starts_with('.')
        || name
            .chars()
            .any(|c| matches!(c, '/' | '\\') || (cfg!(windows) && c == ':') || c.is_control());
    if bad { Err(GRANT_MISS) } else { Ok(name) }
}
