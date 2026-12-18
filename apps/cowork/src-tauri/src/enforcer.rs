//! The local enforcer: what this machine will do, and what it refuses.
//!
//! Called **before** any job touches the filesystem, the browser or the desktop.
//! It is deny-by-default in the strongest sense: with no pack in force there is
//! no allow path at all, and every rule below can only ever subtract.
//!
//! | Check | Denied with |
//! |---|---|
//! | no pack / lapsed pack | `policy_invalid` |
//! | job's delegation level above `max_level` | `level_exceeded` |
//! | … except a confirmable form submit (R-13: up to `max_level + 1`, and it ALWAYS pauses for a signed reference) | → [`Decision::Confirm`] |
//! | a path outside every grant (or a symlink that escapes one) | `grant_miss` |
//! | a write into a `read` grant | `grant_miss` |
//! | a folder job (`file_list`, `file_upload`, `file_move`) outside its picked folder or its declared host | `crate::folder_scope` |
//! | a web origin or desktop app outside the allowlist (every replayed navigate; `read_origins` for read jobs only — `crate::web_scope`) | `allowlist_miss` |
//! | a write/delete/send effect when `approval.write_effects = "deny"` | `write_denied` |
//! | a **write** when it is `"grant"` | → [`Decision::Allow`] |
//! | any other write/delete/send effect | → [`Decision::Ask`] |
//!
//! `write_effects = "grant"` is the only way a write proceeds with nobody at
//! the machine, and it loosens none of the checks above it. By the time that
//! field is read, **every** write path has already resolved inside a
//! `read_write` grant — a folder that exists only because a person picked it in
//! a native dialog and the server then signed it. A path outside the grants
//! never reaches this line: it was already `grant_miss`. And `grant` authorises
//! nothing wider than that word: a `delete` or a `send_external` effect still
//! asks a person, exactly as it does under `"ask"`, and `"deny"` still refuses
//! every effect. So there is still no value that approves an effect the grants
//! do not already cover.
//!
//! Paths are compared **after** resolution, not as strings: `canonicalize`
//! resolves `..`, symlinks and macOS firmlinks, so a grant on
//! `/Users/an/Downloads` cannot be escaped by a link inside it. For a file that
//! does not exist yet (a write target) the deepest existing ancestor is resolved
//! and the remaining names are checked for `..`, empty and dot-prefixed
//! components before being re-appended.

use std::path::{Component, Path, PathBuf};

use sha2::Digest as _;

use crate::contracts::schemas::PolicyPackApprovalWriteEffects as WriteEffects;
use crate::contracts::{
    EdgeFrameEffect, EdgeJobKind, PolicyPack, PolicyPackGrant, PolicyPackGrantMode,
};
use crate::policy::{PolicyError, canonical_json};
pub use crate::web_scope::origin_allowed;

/// What the enforcer decided. `Ask` carries what the person will be shown.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Decision {
    Allow,
    Ask {
        effect: EdgeFrameEffect,
        summary: String,
    },
    Deny {
        reason: &'static str,
    },
    /// R-13: a confirmable form submit at `max_level + 1`. Never [`Decision::is_allowed`]:
    /// its commit step runs only on a reference verified here (`crate::write_confirm`).
    Confirm,
}

impl Decision {
    pub fn is_allowed(&self) -> bool {
        matches!(self, Self::Allow)
    }

    /// The `degrade_reason` to report when this decision stops a job.
    pub fn deny_reason(&self) -> Option<&'static str> {
        match self {
            Self::Deny { reason } => Some(reason),
            _ => None,
        }
    }
}

/// Deny reasons. Stable strings: they travel to the server as
/// `EdgeJob.degrade_reason` and a person reads them in the shift timeline.
pub const GRANT_MISS: &str = "grant_miss";
pub const ALLOWLIST_MISS: &str = "allowlist_miss";
pub const LEVEL_EXCEEDED: &str = "level_exceeded";
pub const WRITE_DENIED: &str = "write_denied";

/// What a job wants to do, in the vocabulary the pack is written in.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JobRequest {
    pub kind: EdgeJobKind,
    /// Delegation level of the step (L0–L5).
    pub level: u8,
    /// Files or folders the job would read.
    pub reads: Vec<PathBuf>,
    /// Files or folders the job would create or modify.
    pub writes: Vec<PathBuf>,
    /// Web origin for a browser job, scheme included.
    pub origin: Option<String>,
    /// Target application for a desktop job.
    pub app_id: Option<String>,
    /// R-13: `payload.confirm` parsed and hash-checked (`write_confirm::read_confirm`).
    pub write_confirm: bool,
    /// R-13: `payload.confirm` present but unreadable (always denied).
    pub confirm_invalid: bool,
    /// H9: replayed navigates + read effect ([`crate::web_scope`]).
    pub web: crate::web_scope::WebScope,
    pub folder: Option<crate::folder_scope::FolderScope>,
}

impl JobRequest {
    /// A read-only request of one kind — the common case in tests and for
    /// `replay_web` jobs that only download into a granted folder.
    pub fn new(kind: EdgeJobKind, level: u8) -> Self {
        Self {
            kind,
            level,
            reads: Vec::new(),
            writes: Vec::new(),
            origin: None,
            app_id: None,
            write_confirm: false,
            confirm_invalid: false,
            web: Default::default(),
            folder: None,
        }
    }

    /// The effect class: anything that leaves a mark is a write.
    pub fn effect(&self) -> EdgeFrameEffect {
        if self.writes.is_empty() {
            EdgeFrameEffect::Read
        } else {
            EdgeFrameEffect::Write
        }
    }

    /// Every path the job touches, reads first.
    pub fn paths(&self) -> Vec<&PathBuf> {
        self.reads.iter().chain(self.writes.iter()).collect()
    }
}

/// Hash of the decision input, written into evidence so a decision can be
/// replayed against the rules that were actually in force.
///
/// Covers the request **and** the pack version: approving a job under version 3
/// must not silently authorise the same job after the rules changed.
pub fn decision_hash(request: &JobRequest, policy_version: u64) -> String {
    let mut input = serde_json::json!({
        "kind": serde_json::to_value(request.kind).unwrap_or(serde_json::Value::Null),
        "level": request.level,
        "reads": request.reads.iter().map(|p| p.to_string_lossy()).collect::<Vec<_>>(),
        "writes": request.writes.iter().map(|p| p.to_string_lossy()).collect::<Vec<_>>(),
        "origin": request.origin,
        "app_id": request.app_id,
        "policy_version": policy_version,
    });
    if let Some(folder) = request.folder.as_ref() {
        input["folder"] = folder.for_hash(); // absent on the other kinds: their hash is unchanged
    }
    let digest = sha2::Sha256::digest(canonical_json(&input).as_bytes());
    digest.iter().map(|b| format!("{b:02x}")).collect()
}

/// The decision. `pack` is `None` when there is none in force — which denies.
pub fn decide(pack: Option<&PolicyPack>, request: &JobRequest) -> Decision {
    let Some(pack) = pack else {
        return Decision::Deny {
            reason: PolicyError::DEGRADE_REASON,
        };
    };

    let lifted = match crate::write_confirm::level_gate(pack.max_level.0.max(0) as u64, request) {
        Ok(lifted) => lifted,
        Err(reason) => return Decision::Deny { reason },
    };
    match decide_in_bounds(pack, request) {
        Decision::Allow if lifted || request.write_confirm => Decision::Confirm,
        decided => decided,
    }
}

/// [`decide`] once the level is settled: where, which files, what effect.
fn decide_in_bounds(pack: &PolicyPack, request: &JobRequest) -> Decision {
    use EdgeJobKind as K;
    if crate::folder_scope::is_folder_kind(request.kind) {
        return crate::folder_scope::decide(pack, request.kind, request.folder.as_ref());
    }
    // Where the job may act.
    match request.kind {
        K::ReplayWeb | K::RecordWeb | K::ReplayTest | K::SessionProbe | K::OpenLogin => {
            let Some(origin) = request.origin.as_deref() else {
                // A browser job with no origin cannot be checked against the
                // allowlist, so it cannot be allowed.
                return Decision::Deny {
                    reason: ALLOWLIST_MISS,
                };
            };
            if !crate::web_scope::allowed(pack, origin, request) {
                return Decision::Deny {
                    reason: ALLOWLIST_MISS,
                };
            }
        }
        EdgeJobKind::DesktopAction => {
            let allowed = request
                .app_id
                .as_deref()
                .is_some_and(|app| pack.allowlist.apps.iter().any(|a| a.as_str() == app));
            if !allowed {
                return Decision::Deny {
                    reason: ALLOWLIST_MISS,
                };
            }
        }
        K::FileRead | K::FileWrite | K::FileList | K::FileUpload | K::FileMove => {}
    }

    // Which files it may touch.
    for path in &request.reads {
        if resolve_in_grant(path, &pack.grants, PolicyPackGrantMode::Read).is_err() {
            return Decision::Deny { reason: GRANT_MISS };
        }
    }
    for path in &request.writes {
        if resolve_in_grant(path, &pack.grants, PolicyPackGrantMode::ReadWrite).is_err() {
            return Decision::Deny { reason: GRANT_MISS };
        }
    }

    let effect = request.effect();
    if effect == EdgeFrameEffect::Read {
        return Decision::Allow;
    }
    decide_effect(request, pack.approval.write_effects, effect)
}

/// What a non-read effect resolves to under the pack's `write_effects`.
///
/// Reached only after every path in the request has been resolved and found
/// inside a grant of the access it needs, which is what makes the `Grant` arm
/// safe: it does not decide *where* a job may write, it decides whether the
/// folders a person already handed over count as the approval for writing
/// there.
///
/// Split out from [`decide`] so the arm that has no route through
/// [`JobRequest`] today can still be asserted. `JobRequest::effect()` only ever
/// produces `Read` or `Write`, so `Delete` and `SendExternal` — both already in
/// the frame contract — cannot be reached from `decide` yet; "grant does not
/// cover them" has to be provable *before* the day `effect()` learns to produce
/// them, not after.
fn decide_effect(request: &JobRequest, policy: WriteEffects, effect: EdgeFrameEffect) -> Decision {
    match (policy, effect) {
        // The off switch, whatever the effect is.
        (WriteEffects::Deny, _) => Decision::Deny {
            reason: WRITE_DENIED,
        },
        // Writing into a folder the person granted: nothing is left for a
        // prompt to add, so a scheduled job runs with nobody at the machine.
        (WriteEffects::Grant, EdgeFrameEffect::Write) => Decision::Allow,
        // `grant` says one thing, about writes. Deleting a file or sending data
        // outward is not that thing, so it keeps asking a person — the same
        // answer `ask` gives, which is why these two arms share a body.
        (WriteEffects::Grant | WriteEffects::Ask, _) => Decision::Ask {
            effect,
            summary: summarise(request),
        },
    }
}

/// Resolves `path` and returns the grant that covers it, or why none does.
///
/// `need` is the access the caller wants: a `read` grant never satisfies a
/// write.
///
/// A **read** may name just the file (`bang-ke.xlsx`): the folder is the
/// grant's, not the step's, which is what lets a process declare
/// `"path": "${file_name}"` without a workflow ever carrying somebody's home
/// directory (`services/runtime/workforce_seed/packs/device-sample.json`). Such a
/// name can only ever land INSIDE a grant — it is joined onto each granted root
/// and re-resolved, so a symlink that escapes the root still misses — and it must
/// be exactly one path segment: a separator, a `..` or a dot-prefixed name is
/// refused rather than normalised, because "navigate from the grant" is precisely
/// what a grant exists to prevent. Writes keep requiring an absolute path: a
/// relative download folder would also have to mean something to the browser the
/// host hands it to, and it does not.
pub fn resolve_in_grant<'g>(
    path: &Path,
    grants: &'g [PolicyPackGrant],
    need: PolicyPackGrantMode,
) -> Result<(PathBuf, &'g PolicyPackGrant), &'static str> {
    if path.is_relative() {
        if need != PolicyPackGrantMode::Read {
            return Err(GRANT_MISS);
        }
        return resolve_name_in_grant(bare_name(path)?, grants);
    }
    let resolved = resolve_for_comparison(path)?;
    for grant in grants {
        if need == PolicyPackGrantMode::ReadWrite && grant.mode == PolicyPackGrantMode::Read {
            continue;
        }
        let Ok(root) = resolve_for_comparison(Path::new(grant.root.as_str())) else {
            // A grant whose root does not exist cannot contain anything; skip it
            // rather than failing the whole decision (the user may have unplugged
            // a drive).
            continue;
        };
        if !is_within(&resolved, &root) {
            continue;
        }
        if !patterns_match(grant, &resolved) {
            continue;
        }
        return Ok((resolved, grant));
    }
    Err(GRANT_MISS)
}

/// The single file name in a relative path, or `grant_miss`.
///
/// Exactly one `Normal` component. Everything else — `a/b`, `..`, `.`, `.ssh`,
/// a Windows drive-relative `C:x` — is refused by name, so there is no way to
/// walk out of the folder the person granted.
fn bare_name(path: &Path) -> Result<&std::ffi::OsStr, &'static str> {
    let mut components = path.components();
    let (Some(Component::Normal(name)), None) = (components.next(), components.next()) else {
        return Err(GRANT_MISS);
    };
    if name.to_string_lossy().starts_with('.') {
        return Err(GRANT_MISS);
    }
    Ok(name)
}

/// Finds `name` inside the granted read folders, in the order they were granted.
///
/// The join is re-resolved through [`resolve_for_comparison`] and re-checked with
/// [`is_within`], so the file this returns is the one under the root even when
/// the name happens to be a symlink pointing elsewhere (it then misses, which is
/// the same answer an absolute path to the same link gets).
fn resolve_name_in_grant<'g>(
    name: &std::ffi::OsStr,
    grants: &'g [PolicyPackGrant],
) -> Result<(PathBuf, &'g PolicyPackGrant), &'static str> {
    for grant in grants {
        let Ok(root) = resolve_for_comparison(Path::new(grant.root.as_str())) else {
            continue;
        };
        let Ok(resolved) = resolve_for_comparison(&root.join(name)) else {
            continue;
        };
        if !is_within(&resolved, &root) {
            continue;
        }
        if !patterns_match(grant, &resolved) {
            continue;
        }
        return Ok((resolved, grant));
    }
    Err(GRANT_MISS)
}

/// Canonicalises as much of `path` as exists, keeping the rest verbatim.
///
/// Rejects a relative path (there is no working directory a job may lean on),
/// and rejects `..`, empty and dot-prefixed names in the part that does not
/// exist yet — those are exactly the components that would let a write target
/// climb out of a grant after the resolvable prefix was checked.
pub fn resolve_for_comparison(path: &Path) -> Result<PathBuf, &'static str> {
    if !path.is_absolute() {
        return Err(GRANT_MISS);
    }
    let mut existing = path.to_path_buf();
    let mut tail: Vec<std::ffi::OsString> = Vec::new();
    while !existing.exists() {
        let Some(name) = existing.file_name().map(|n| n.to_os_string()) else {
            // Walked off the top without finding anything that exists.
            return Err(GRANT_MISS);
        };
        let rendered = name.to_string_lossy();
        if rendered.is_empty() || rendered == ".." || rendered.starts_with('.') {
            return Err(GRANT_MISS);
        }
        tail.push(name);
        if !existing.pop() {
            return Err(GRANT_MISS);
        }
    }
    let mut resolved = existing.canonicalize().map_err(|_| GRANT_MISS)?;
    // Any `..` left in the request must not be honoured against the resolved
    // prefix; the loop above already refused it, so this is only re-appending.
    for name in tail.into_iter().rev() {
        resolved.push(name);
    }
    // A component that is still `..` after resolution would mean the loop above
    // missed it; fail rather than normalise silently.
    if resolved
        .components()
        .any(|c| matches!(c, Component::ParentDir))
    {
        return Err(GRANT_MISS);
    }
    Ok(resolved)
}

/// `true` when `path` is `root` itself or sits under it.
///
/// Compared component-by-component, so `/Users/an/Downloads-public` is not
/// inside `/Users/an/Downloads` (a `starts_with` on strings would say it is).
/// Case-insensitive on macOS and Windows, which is what their filesystems do —
/// a case-sensitive compare there would let `/users/an/…` miss the grant.
pub fn is_within(path: &Path, root: &Path) -> bool {
    let fold = |p: &Path| -> Vec<String> {
        p.components()
            .map(|c| {
                let raw = c.as_os_str().to_string_lossy().to_string();
                if cfg!(any(target_os = "macos", target_os = "windows")) {
                    raw.to_lowercase()
                } else {
                    raw
                }
            })
            .collect()
    };
    let (path, root) = (fold(path), fold(root));
    path.len() >= root.len() && path[..root.len()] == root[..]
}

/// `true` when the grant's `patterns` (if any) accept this file name.
fn patterns_match(grant: &PolicyPackGrant, resolved: &Path) -> bool {
    if grant.patterns.is_empty() {
        return true;
    }
    let name = resolved
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_default();
    grant
        .patterns
        .iter()
        .any(|pattern| glob_match(pattern.as_str(), &name))
}

/// Minimal glob over one file name: `*` (any run, including empty) and `?` (one
/// character). Deliberately not a dependency and deliberately not regex — the
/// schema's example is `*.xlsx`, and a pattern language this small has no
/// catastrophic-backtracking surface.
pub fn glob_match(pattern: &str, name: &str) -> bool {
    let pattern: Vec<char> = pattern.to_lowercase().chars().collect();
    let name: Vec<char> = name.to_lowercase().chars().collect();
    // Iterative two-pointer walk with a backtrack point for the last `*`.
    let (mut p, mut n) = (0usize, 0usize);
    let (mut star, mut mark) = (None, 0usize);
    while n < name.len() {
        if p < pattern.len() && (pattern[p] == '?' || pattern[p] == name[n]) {
            p += 1;
            n += 1;
        } else if p < pattern.len() && pattern[p] == '*' {
            star = Some(p);
            p += 1;
            mark = n;
        } else if let Some(at) = star {
            p = at + 1;
            mark += 1;
            n = mark;
        } else {
            return false;
        }
    }
    while p < pattern.len() && pattern[p] == '*' {
        p += 1;
    }
    p == pattern.len()
}

/// Plain-language line shown in the approval window. Redacted by construction:
/// it names the kind, the effect and file names — never page content.
fn summarise(request: &JobRequest) -> String {
    let names: Vec<String> = request
        .writes
        .iter()
        .filter_map(|p| p.file_name().map(|n| n.to_string_lossy().to_string()))
        .collect();
    let kind = match request.kind {
        EdgeJobKind::ReplayWeb => "chạy lại thao tác trên trình duyệt",
        EdgeJobKind::RecordWeb => "ghi thao tác trên trình duyệt",
        EdgeJobKind::FileRead => "đọc tệp trên máy",
        EdgeJobKind::FileWrite => "ghi tệp trên máy",
        EdgeJobKind::DesktopAction => "thao tác trên ứng dụng máy tính",
        EdgeJobKind::ReplayTest => "chạy thử thao tác trên trình duyệt",
        EdgeJobKind::SessionProbe | EdgeJobKind::OpenLogin => "mở trang đăng nhập",
        kind => crate::folder_scope::label(kind),
    };
    if names.is_empty() {
        format!("Cho phép {kind}?")
    } else {
        format!("Cho phép {kind} — ghi: {}?", names.join(", "))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::policy::fixtures::{far_future, now, pack_body, sign, signing_key};
    use crate::policy::verify_pack;

    /// A verified pack whose body was tweaked by `edit` first.
    fn pack_with(edit: impl FnOnce(&mut serde_json::Value)) -> PolicyPack {
        let mut body = pack_body(1, far_future());
        edit(&mut body);
        verify_pack(&sign(&body), &signing_key().verifying_key(), now()).expect("fixture pack")
    }

    fn temp_dir(label: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("cowork-enforcer-{label}-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("temp dir");
        dir.canonicalize().expect("canonical temp dir")
    }

    #[test]
    fn with_no_pack_everything_is_denied() {
        // RED when the `None` arm is dropped: a machine that has not received a
        // policy yet would run jobs under no rules at all.
        let request = JobRequest::new(EdgeJobKind::FileRead, 0);
        assert_eq!(
            decide(None, &request),
            Decision::Deny {
                reason: "policy_invalid"
            }
        );
    }

    #[test]
    fn a_level_above_the_ceiling_is_denied() {
        let pack = pack_with(|p| p["max_level"] = serde_json::json!(2));
        let mut request = JobRequest::new(EdgeJobKind::FileRead, 3);
        request.reads.push(temp_dir("level"));
        assert_eq!(
            decide(Some(&pack), &request),
            Decision::Deny {
                reason: LEVEL_EXCEEDED
            }
        );
    }

    #[test]
    fn a_read_inside_a_grant_is_allowed_and_outside_is_not() {
        let root = temp_dir("reads");
        let inside = root.join("sao-ke.xlsx");
        std::fs::write(&inside, b"x").expect("fixture file");
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read" }
            ]);
        });

        let mut allowed = JobRequest::new(EdgeJobKind::FileRead, 0);
        allowed.reads.push(inside.clone());
        assert_eq!(decide(Some(&pack), &allowed), Decision::Allow);

        let mut outside = JobRequest::new(EdgeJobKind::FileRead, 0);
        outside
            .reads
            .push(std::env::temp_dir().join("elsewhere.xlsx"));
        assert_eq!(
            decide(Some(&pack), &outside),
            Decision::Deny { reason: GRANT_MISS }
        );
    }

    #[test]
    fn a_step_may_name_just_the_file_and_the_folder_comes_from_the_grant() {
        // RED when resolve_in_grant stops resolving a relative read: the shipped
        // reference process declares `"path": "${file_name}"` (device-sample.json)
        // precisely so a workflow never carries somebody's home directory, and
        // every such step would degrade `grant_miss` forever.
        let root = temp_dir("bare-name");
        std::fs::write(root.join("bang-ke.xlsx"), b"x").expect("fixture file");
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read" }
            ]);
        });

        let (resolved, grant) = resolve_in_grant(
            Path::new("bang-ke.xlsx"),
            &pack.grants,
            PolicyPackGrantMode::Read,
        )
        .expect("a granted folder contains the named file");
        assert_eq!(resolved, root.join("bang-ke.xlsx"));
        assert_eq!(grant.id.as_str(), "g1");

        let mut request = JobRequest::new(EdgeJobKind::FileRead, 0);
        request.reads.push(PathBuf::from("bang-ke.xlsx"));
        assert_eq!(decide(Some(&pack), &request), Decision::Allow);
    }

    #[test]
    fn a_relative_name_may_not_navigate_out_of_the_grant() {
        // RED when bare_name() stops being exactly one Normal component: a
        // "file name" is how a step names its input, so `../.ssh/id_ed25519`
        // must be refused by NAME, before any path is touched.
        let root = temp_dir("bare-escape");
        std::fs::write(root.join("ok.csv"), b"x").expect("fixture file");
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read" }
            ]);
        });
        for name in ["../ok.csv", "sub/ok.csv", "..", ".", ".ssh", ""] {
            assert_eq!(
                resolve_in_grant(Path::new(name), &pack.grants, PolicyPackGrantMode::Read).err(),
                Some(GRANT_MISS),
                "relative name {name:?} must miss every grant"
            );
        }
    }

    #[cfg(unix)]
    #[test]
    fn a_relative_name_whose_file_is_a_symlink_out_of_the_grant_misses() {
        // RED when the join stops being re-resolved + re-checked with is_within:
        // a link inside a granted folder would read the file it points at.
        let base = temp_dir("bare-symlink");
        let root = base.join("granted");
        std::fs::create_dir_all(&root).unwrap();
        let secret = base.join("secret.txt");
        std::fs::write(&secret, b"s").unwrap();
        let link = root.join("link.txt");
        let _ = std::fs::remove_file(&link);
        std::os::unix::fs::symlink(&secret, &link).unwrap();
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read" }
            ]);
        });
        assert_eq!(
            resolve_in_grant(
                Path::new("link.txt"),
                &pack.grants,
                PolicyPackGrantMode::Read
            )
            .err(),
            Some(GRANT_MISS)
        );
    }

    #[test]
    fn a_relative_write_target_is_refused_outright() {
        // RED when relative resolution leaks into writes: a download folder has
        // to mean something to the browser the host hands it to, and a relative
        // one does not — so it must not pass the enforcer either.
        let root = temp_dir("bare-write");
        std::fs::create_dir_all(root.join("out")).unwrap();
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read_write" }
            ]);
        });
        assert_eq!(
            resolve_in_grant(
                Path::new("out"),
                &pack.grants,
                PolicyPackGrantMode::ReadWrite
            )
            .err(),
            Some(GRANT_MISS)
        );
    }

    #[test]
    fn a_sibling_whose_name_merely_starts_with_the_root_is_outside() {
        // RED when is_within() goes back to a string starts_with: a grant on
        // `…/Downloads` would silently cover `…/Downloads-public`.
        let base = temp_dir("sibling");
        let root = base.join("Downloads");
        let sibling = base.join("Downloads-public");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::create_dir_all(&sibling).unwrap();
        assert!(is_within(&root.join("a.csv"), &root));
        assert!(!is_within(&sibling.join("a.csv"), &root));
    }

    #[test]
    fn a_symlink_that_escapes_the_grant_is_refused() {
        // The one check a string comparison cannot do. Unix-only: creating a
        // symlink on Windows needs a privilege the test runner may not have.
        #[cfg(unix)]
        {
            let base = temp_dir("symlink");
            let root = base.join("granted");
            let secret_dir = base.join("secrets");
            std::fs::create_dir_all(&root).unwrap();
            std::fs::create_dir_all(&secret_dir).unwrap();
            let secret = secret_dir.join("salary.xlsx");
            std::fs::write(&secret, b"x").unwrap();
            let link = root.join("link.xlsx");
            let _ = std::fs::remove_file(&link);
            std::os::unix::fs::symlink(&secret, &link).unwrap();

            let grants = vec![
                serde_json::from_value::<PolicyPackGrant>(serde_json::json!({
                    "id": "g1", "root": root.to_string_lossy(), "mode": "read"
                }))
                .unwrap(),
            ];
            assert!(
                resolve_in_grant(&link, &grants, PolicyPackGrantMode::Read).is_err(),
                "a link pointing outside the grant must not be readable"
            );
        }
    }

    #[test]
    fn a_traversal_in_a_write_target_is_refused() {
        let root = temp_dir("traversal");
        let grants = vec![
            serde_json::from_value::<PolicyPackGrant>(serde_json::json!({
                "id": "g1", "root": root.to_string_lossy(), "mode": "read_write"
            }))
            .unwrap(),
        ];
        // The file does not exist yet, so the check runs on the unresolved tail.
        for hostile in ["../escape.csv", "sub/../../escape.csv", ".hidden"] {
            let target = root.join(hostile);
            assert!(
                resolve_in_grant(&target, &grants, PolicyPackGrantMode::ReadWrite).is_err(),
                "{hostile} must be refused"
            );
        }
        // A plain new file inside the grant is fine.
        assert!(
            resolve_in_grant(
                &root.join("new.csv"),
                &grants,
                PolicyPackGrantMode::ReadWrite
            )
            .is_ok()
        );
    }

    #[test]
    fn a_relative_path_is_never_resolved() {
        assert!(resolve_for_comparison(Path::new("relative/file.csv")).is_err());
        assert!(resolve_for_comparison(Path::new("")).is_err());
    }

    #[test]
    fn a_write_into_a_read_only_grant_is_denied() {
        let root = temp_dir("readonly");
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read" }
            ]);
        });
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(root.join("out.csv"));
        assert_eq!(
            decide(Some(&pack), &request),
            Decision::Deny { reason: GRANT_MISS }
        );
    }

    #[test]
    fn a_write_asks_a_person_and_never_self_approves() {
        // `ask` keeps exactly the meaning it had: O-2 added a third value, it
        // did not redefine this one. RED when the `Ask` arm goes — which would
        // make the native approval window unreachable code, and with it the
        // only answer available for an effect the grants do not cover.
        let root = temp_dir("asks");
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read_write" }
            ]);
            p["approval"] = serde_json::json!({ "write_effects": "ask" });
        });
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(root.join("bao-cao.xlsx"));
        match decide(Some(&pack), &request) {
            Decision::Ask { effect, summary } => {
                assert_eq!(effect, EdgeFrameEffect::Write);
                assert!(summary.contains("bao-cao.xlsx"), "{summary}");
                // Redacted: a summary must name files, never page content.
                assert!(!summary.contains(&root.to_string_lossy().to_string()));
            }
            other => panic!("a write must ask a person, got {other:?}"),
        }
    }

    #[test]
    fn a_write_under_a_deny_policy_is_refused_outright() {
        let root = temp_dir("writedeny");
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read_write" }
            ]);
            p["approval"] = serde_json::json!({ "write_effects": "deny" });
        });
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(root.join("out.csv"));
        assert_eq!(
            decide(Some(&pack), &request),
            Decision::Deny {
                reason: WRITE_DENIED
            }
        );
    }

    /// A pack of the shape the server signs for a machine that holds
    /// `file.write`: one `read_write` grant, `write_effects = "grant"`.
    ///
    /// The `approval` object carries all three members
    /// `services/runtime/devices/policy_pack.py::build_pack` emits, not just
    /// the one under test — a fixture that is narrower than the real pack is
    /// how a missing-member bug survives a green suite.
    fn granting_pack(root: &Path) -> PolicyPack {
        pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read_write" }
            ]);
            p["approval"] = server_approval("grant");
        })
    }

    /// `build_pack`'s `approval` object, member for member.
    fn server_approval(write_effects: &str) -> serde_json::Value {
        serde_json::json!({
            "write_effects": write_effects,
            "allow_vision_fallback": false,
            "overlay_timeout_s": 120,
        })
    }

    #[test]
    fn a_write_into_a_granted_folder_runs_when_the_pack_says_grant() {
        // RED when the `Grant` arm goes: every downloading job degrades at the
        // write gate again (senior review F-1 / TD-0499), which is what made a
        // scheduled download impossible — nobody is at the machine at 2am to
        // answer a prompt about a folder they already picked.
        let root = temp_dir("grant-allows");
        let pack = granting_pack(&root);
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(root.join("bang-ke.xlsx"));
        assert_eq!(decide(Some(&pack), &request), Decision::Allow);

        // The same answer for the job this exists for: a browser replay whose
        // download lands in the granted folder.
        let mut download = JobRequest::new(EdgeJobKind::ReplayWeb, 1);
        download.origin = Some("https://hoadondientu.gdt.gov.vn".into());
        download.writes.push(root.clone());
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read_write" }
            ]);
            p["approval"] = server_approval("grant");
            p["allowlist"] =
                serde_json::json!({ "origins": ["https://hoadondientu.gdt.gov.vn"], "apps": [] });
        });
        assert_eq!(decide(Some(&pack), &download), Decision::Allow);
    }

    #[test]
    fn grant_authorises_the_granted_folders_and_not_a_path_outside_them() {
        // RED when `grant` is read before the grant check instead of after it:
        // the whole safety argument is the ORDER — a write outside every grant
        // never reaches the `write_effects` arm, so the new value cannot widen
        // where a job may write, only who has to approve writing there.
        let root = temp_dir("grant-outside");
        let pack = granting_pack(&root);

        let mut outside = JobRequest::new(EdgeJobKind::FileWrite, 0);
        outside
            .writes
            .push(std::env::temp_dir().join("cowork-not-granted/out.csv"));
        assert_eq!(
            decide(Some(&pack), &outside),
            Decision::Deny { reason: GRANT_MISS }
        );

        // A traversal out of the granted root is refused by name, as before.
        let mut escaping = JobRequest::new(EdgeJobKind::FileWrite, 0);
        escaping.writes.push(root.join("../escape.csv"));
        assert_eq!(
            decide(Some(&pack), &escaping),
            Decision::Deny { reason: GRANT_MISS }
        );

        // A read-only grant is still read-only: `grant` says what to do with an
        // authorised write, not which folders are writable.
        let read_only = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read" }
            ]);
            p["approval"] = server_approval("grant");
        });
        let mut into_read_only = JobRequest::new(EdgeJobKind::FileWrite, 0);
        into_read_only.writes.push(root.join("out.csv"));
        assert_eq!(
            decide(Some(&read_only), &into_read_only),
            Decision::Deny { reason: GRANT_MISS }
        );
    }

    #[cfg(unix)]
    #[test]
    fn a_symlink_out_of_a_granted_folder_is_still_refused_under_grant() {
        // RED when resolution stops happening before the grant comparison: a
        // link planted inside the granted folder would write to whatever it
        // points at — and under `grant` that write would no longer even stop at
        // a prompt, so this check is the one carrying the weight.
        let base = temp_dir("grant-symlink");
        let root = base.join("granted");
        let elsewhere = base.join("elsewhere");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::create_dir_all(&elsewhere).unwrap();
        let link = root.join("out");
        let _ = std::fs::remove_file(&link);
        std::os::unix::fs::symlink(&elsewhere, &link).unwrap();

        let pack = granting_pack(&root);
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(link.join("stolen.csv"));
        assert_eq!(
            decide(Some(&pack), &request),
            Decision::Deny { reason: GRANT_MISS }
        );
    }

    #[test]
    fn grant_covers_writing_and_nothing_else() {
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(PathBuf::from("/tmp/out.csv"));
        assert_eq!(
            decide_effect(&request, WriteEffects::Grant, EdgeFrameEffect::Write),
            Decision::Allow
        );
        // RED when the `Grant` arm stops naming `Write`. `effect()` cannot
        // produce these two today, and the day it does, "a person granted a
        // folder" must not silently answer "so delete files in it and send them
        // out of the building".
        for effect in [EdgeFrameEffect::Delete, EdgeFrameEffect::SendExternal] {
            assert!(
                matches!(
                    decide_effect(&request, WriteEffects::Grant, effect),
                    Decision::Ask { .. }
                ),
                "{effect} under `grant` must still ask a person"
            );
            assert!(matches!(
                decide_effect(&request, WriteEffects::Ask, effect),
                Decision::Ask { .. }
            ));
            assert_eq!(
                decide_effect(&request, WriteEffects::Deny, effect),
                Decision::Deny {
                    reason: WRITE_DENIED
                }
            );
        }
    }

    #[test]
    fn a_write_effect_this_host_does_not_know_refuses_the_whole_pack() {
        // The other half of widening a contract enum, and the half that is easy
        // to forget: what an OLDER host does with a NEWER pack. `verify_pack`
        // is shape-first, so a value it cannot parse fails there; the host then
        // holds no pack, and no pack denies everything. Fail-closed, never
        // half-applied — which is exactly what the binaries shipped before this
        // change do when they meet `write_effects: "grant"`. It is also why the
        // Cowork app has to be updated BEFORE a tenant's packs start saying
        // `grant`: an old app refuses the pack outright and stops running every
        // job, not just writes.
        let mut body = pack_body(1, far_future());
        body["approval"] = serde_json::json!({ "write_effects": "grant_but_newer" });
        let outcome = verify_pack(&sign(&body), &signing_key().verifying_key(), now());
        assert!(
            matches!(outcome, Err(PolicyError::Shape(_))),
            "an unknown write_effects must be refused as a shape error, got {outcome:?}"
        );
        assert_eq!(
            decide(None, &JobRequest::new(EdgeJobKind::FileRead, 0)),
            Decision::Deny {
                reason: PolicyError::DEGRADE_REASON
            },
            "a host that could not read its pack must deny, not loosen"
        );
    }

    #[test]
    fn every_write_effect_the_contract_admits_has_an_answer_here() {
        // Driven by the contract FILE, like `contracts.rs::tests`, so the two
        // ways this can drift are both red here instead of at runtime on
        // somebody's laptop: a value the contract admits that the generated
        // enum has not learnt (nobody ran `make contracts-gen`), and a value
        // the enum has learnt that nothing here decides the meaning of.
        let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../../contracts/schemas/policy-pack.schema.json");
        let raw = std::fs::read_to_string(&path)
            .unwrap_or_else(|e| panic!("cannot read {}: {e}", path.display()));
        let doc: serde_json::Value = serde_json::from_str(&raw).expect("the contract is JSON");
        let declared = doc["$defs"]["PolicyPackApproval"]["properties"]["write_effects"]["enum"]
            .as_array()
            .expect("write_effects is declared as an enum")
            .iter()
            .map(|v| v.as_str().expect("an enum of strings").to_string())
            .collect::<Vec<_>>();

        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(PathBuf::from("/tmp/out.csv"));
        for value in &declared {
            let policy: WriteEffects = serde_json::from_value(serde_json::json!(value))
                .unwrap_or_else(|_| {
                    panic!("the generated enum does not admit {value:?} — run `make contracts-gen`")
                });
            let expected = match value.as_str() {
                "deny" => Decision::Deny {
                    reason: WRITE_DENIED,
                },
                "grant" => Decision::Allow,
                "ask" => Decision::Ask {
                    effect: EdgeFrameEffect::Write,
                    summary: summarise(&request),
                },
                other => panic!(
                    "the contract grew write_effects={other:?} and nothing in \
                     decide_effect decides what it means"
                ),
            };
            assert_eq!(
                decide_effect(&request, policy, EdgeFrameEffect::Write),
                expected,
                "write_effects={value:?}"
            );
        }
        assert_eq!(
            declared.len(),
            3,
            "a new write_effects value needs an arm in decide_effect and a line here"
        );
    }

    #[test]
    fn a_browser_job_needs_an_allowlisted_origin() {
        let pack = pack_with(|p| {
            p["allowlist"] =
                serde_json::json!({ "origins": ["https://hoadondientu.gdt.gov.vn"], "apps": [] });
        });
        let mut ok = JobRequest::new(EdgeJobKind::ReplayWeb, 0);
        ok.origin = Some("https://hoadondientu.gdt.gov.vn".into());
        assert_eq!(decide(Some(&pack), &ok), Decision::Allow);

        for hostile in [
            // Near-misses a suffix check would admit.
            "https://hoadondientu.gdt.gov.vn.attacker.tld",
            "https://evil.hoadondientu.gdt.gov.vn",
            // Right host, wrong scheme.
            "http://hoadondientu.gdt.gov.vn",
        ] {
            let mut request = JobRequest::new(EdgeJobKind::ReplayWeb, 0);
            request.origin = Some(hostile.into());
            assert_eq!(
                decide(Some(&pack), &request),
                Decision::Deny {
                    reason: ALLOWLIST_MISS
                },
                "{hostile}"
            );
        }

        // No origin at all cannot be checked, so it cannot be allowed.
        assert_eq!(
            decide(Some(&pack), &JobRequest::new(EdgeJobKind::ReplayWeb, 0)),
            Decision::Deny {
                reason: ALLOWLIST_MISS
            }
        );
    }

    #[test]
    fn a_trailing_slash_or_case_does_not_change_an_origin() {
        let pack = pack_with(|p| {
            p["allowlist"] =
                serde_json::json!({ "origins": ["https://Report.FRT.vn"], "apps": [] });
        });
        assert!(origin_allowed(&pack, "https://report.frt.vn"));
        assert!(origin_allowed(&pack, "https://report.frt.vn/"));
        assert!(!origin_allowed(&pack, "https://report.frt.vn:8443"));
    }

    #[test]
    fn a_desktop_job_needs_an_allowlisted_app() {
        let pack = pack_with(|p| {
            p["allowlist"] = serde_json::json!({ "origins": [], "apps": ["com.microsoft.Excel"] });
        });
        let mut ok = JobRequest::new(EdgeJobKind::DesktopAction, 0);
        ok.app_id = Some("com.microsoft.Excel".into());
        assert_eq!(decide(Some(&pack), &ok), Decision::Allow);

        let mut other = JobRequest::new(EdgeJobKind::DesktopAction, 0);
        other.app_id = Some("com.apple.Terminal".into());
        assert_eq!(
            decide(Some(&pack), &other),
            Decision::Deny {
                reason: ALLOWLIST_MISS
            }
        );
    }

    #[test]
    fn grant_patterns_narrow_the_files_inside_a_root() {
        let root = temp_dir("patterns");
        let xlsx = root.join("sao-ke.xlsx");
        let pdf = root.join("hop-dong.pdf");
        std::fs::write(&xlsx, b"x").unwrap();
        std::fs::write(&pdf, b"x").unwrap();
        let grants = vec![
            serde_json::from_value::<PolicyPackGrant>(serde_json::json!({
                "id": "g1", "root": root.to_string_lossy(), "mode": "read",
                "patterns": ["*.xlsx"]
            }))
            .unwrap(),
        ];
        assert!(resolve_in_grant(&xlsx, &grants, PolicyPackGrantMode::Read).is_ok());
        assert!(resolve_in_grant(&pdf, &grants, PolicyPackGrantMode::Read).is_err());
    }

    #[test]
    fn glob_match_handles_the_shapes_a_grant_uses() {
        assert!(glob_match("*.xlsx", "sao-ke.xlsx"));
        assert!(glob_match("*.XLSX", "sao-ke.xlsx"));
        assert!(glob_match("sao-ke-??.csv", "sao-ke-01.csv"));
        assert!(glob_match("*", "anything"));
        assert!(glob_match("*ke*", "sao-ke.xlsx"));
        assert!(!glob_match("*.xlsx", "sao-ke.xlsx.exe"));
        assert!(!glob_match("sao-ke-??.csv", "sao-ke-1.csv"));
        assert!(!glob_match("report.csv", "report.csv.bak"));
        // No backtracking blowup on a pathological pattern.
        assert!(!glob_match("*a*a*a*a*b", &"a".repeat(64)));
    }

    #[test]
    fn the_decision_hash_covers_the_request_and_the_policy_version() {
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 1);
        request.writes.push(PathBuf::from("/tmp/out.csv"));
        let a = decision_hash(&request, 3);
        assert_eq!(a.len(), 64);
        assert!(
            a.chars()
                .all(|c| c.is_ascii_hexdigit() && !c.is_uppercase())
        );
        // Same input, same hash.
        assert_eq!(a, decision_hash(&request, 3));
        // RED when policy_version leaves the hash: an approval taken under the
        // old rules would silently authorise the job under the new ones.
        assert_ne!(a, decision_hash(&request, 4));
        let mut wider = request.clone();
        wider.writes.push(PathBuf::from("/tmp/other.csv"));
        assert_ne!(a, decision_hash(&wider, 3));
    }

    /// A directory junction at `link` → `target`. The Windows link anything
    /// running as the user can plant (a symlink needs a privilege, a junction
    /// does not), so it is the form the symlink tests above take on Windows.
    #[cfg(windows)]
    fn junction(link: &Path, target: &Path) {
        let _ = std::fs::remove_dir(link);
        let made = std::process::Command::new("cmd")
            .args(["/c", "mklink", "/J"])
            .arg(link)
            .arg(target)
            .output()
            .expect("cmd");
        assert!(made.status.success(), "mklink /J: {made:?}");
    }

    #[cfg(windows)]
    #[test]
    fn a_relative_name_whose_folder_is_a_junction_out_of_the_grant_misses() {
        // Windows twin of a_relative_name_whose_file_is_a_symlink_out_of_the_grant_misses.
        // RED when the join stops being re-resolved + re-checked with is_within.
        let base = temp_dir("bare-junction");
        let root = base.join("granted");
        let elsewhere = base.join("elsewhere");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::create_dir_all(&elsewhere).unwrap();
        junction(&root.join("link"), &elsewhere);
        let pack = pack_with(|p| {
            p["grants"] = serde_json::json!([
                { "id": "g1", "root": root.to_string_lossy(), "mode": "read" }
            ]);
        });
        assert_eq!(
            resolve_in_grant(Path::new("link"), &pack.grants, PolicyPackGrantMode::Read).err(),
            Some(GRANT_MISS)
        );
    }

    #[cfg(windows)]
    #[test]
    fn a_junction_that_escapes_the_grant_is_refused() {
        // Windows twin of a_symlink_that_escapes_the_grant_is_refused: the file
        // is textually under the grant, but the junction it sits behind is not.
        let base = temp_dir("junction");
        let root = base.join("granted");
        let secret_dir = base.join("secrets");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::create_dir_all(&secret_dir).unwrap();
        std::fs::write(secret_dir.join("salary.xlsx"), b"x").unwrap();
        junction(&root.join("link"), &secret_dir);
        let grants = vec![
            serde_json::from_value::<PolicyPackGrant>(serde_json::json!({
                "id": "g1", "root": root.to_string_lossy(), "mode": "read"
            }))
            .unwrap(),
        ];
        assert_eq!(
            resolve_in_grant(
                &root.join("link").join("salary.xlsx"),
                &grants,
                PolicyPackGrantMode::Read
            )
            .err(),
            Some(GRANT_MISS),
            "a file behind a junction pointing outside the grant must not be readable"
        );
    }

    #[cfg(windows)]
    #[test]
    fn a_junction_out_of_a_granted_folder_is_still_refused_under_grant() {
        // Windows twin of a_symlink_out_of_a_granted_folder_is_still_refused_under_grant.
        let base = temp_dir("grant-junction");
        let root = base.join("granted");
        let elsewhere = base.join("elsewhere");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::create_dir_all(&elsewhere).unwrap();
        junction(&root.join("out"), &elsewhere);
        let pack = granting_pack(&root);
        let mut request = JobRequest::new(EdgeJobKind::FileWrite, 0);
        request.writes.push(root.join("out").join("stolen.csv"));
        assert_eq!(
            decide(Some(&pack), &request),
            Decision::Deny { reason: GRANT_MISS }
        );
    }

    #[cfg(windows)]
    #[test]
    fn a_verbatim_and_a_plain_spelling_of_one_path_resolve_alike() {
        // Pins the audit row "canonicalize answers \\?\C:\…": a grant written
        // `C:\…` (what a person types) and a request in the verbatim form (what
        // canonicalize produces), or the other way round, in any case, are the
        // same place — because BOTH sides go through resolve_for_comparison.
        // RED if either side ever skips it: is_within compares components, and
        // the prefixes `\\?\C:` and `C:` are different components.
        let root = temp_dir("verbatim");
        std::fs::write(root.join("a.csv"), b"x").unwrap();
        let verbatim = root.clone();
        let rendered = verbatim.to_string_lossy().to_string();
        assert!(rendered.starts_with(r"\\?\"), "{rendered}");
        let plain = PathBuf::from(rendered.trim_start_matches(r"\\?\"));
        let upper = PathBuf::from(plain.to_string_lossy().to_uppercase());
        for grant in [&verbatim, &plain, &upper] {
            let grant = resolve_for_comparison(grant).expect("grant resolves");
            assert_eq!(grant, verbatim);
            for request in [&verbatim, &plain, &upper] {
                let file = resolve_for_comparison(&request.join("a.csv")).unwrap();
                assert!(is_within(&file, &grant), "{file:?} in {grant:?}");
                // A not-yet-existing write target keeps the verbatim prefix too.
                let new = resolve_for_comparison(&request.join("out").join("b.csv")).unwrap();
                assert!(is_within(&new, &grant), "{new:?} in {grant:?}");
            }
        }
        // Unresolved, the two spellings are NOT comparable — which is why the
        // rule is "both sides through one function", not "compare strings".
        assert!(!is_within(&plain.join("a.csv"), &verbatim));
    }
}
