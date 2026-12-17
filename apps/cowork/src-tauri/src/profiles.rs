//! Which Chrome profile a browser job runs in (spec teach-recorded-workflow-e2e
//! R-20, D-7, D-16, AD-4).
//!
//! | `job.profile` | Runs in | Missing extension |
//! |---|---|---|
//! | `{mode: default}` | the person's normal Chrome (the behaviour before R-20) | `extension_missing` (as before) |
//! | `{mode: isolated, key}` | a Cowork-managed `--user-data-dir` = `<app data>/chrome-profiles/<key>` (0700) | **`profile_unavailable`** — never the default profile |
//! | absent on a kind that needs one, isolated without a key, default WITH a key | — | **`profile_missing`** |
//!
//! `key` is `sha256(tenant, workflow_id, step_id, row_key)` computed by the
//! server — an opaque hash, never an account or branch name — and is checked
//! here again (64 lower-case hex) before it becomes a directory name, so it can
//! never name a path outside the profiles root. One directory per key: two rows
//! of a param set never share cookies. [`ProfileStore::delete`] removes one.
//!
//! ## How the host knows which profile a connected extension runs in
//!
//! The extension is the same build in every profile and cannot read its own
//! `--user-data-dir`. The **native-messaging host** can: Chrome launches it as a
//! child of the browser process, and that process's command line carries
//! `--user-data-dir=<dir>` when Cowork started it for an isolated profile
//! ([`crate::chrome::launch`]). So the relay process ([`crate::bridge::run_bridge`])
//! reads its parent's command line ([`launcher_user_data_dir`]) and registers
//! with the app (`bridge.hello {user_data_dir}`) before relaying anything. The
//! app maps that directory to a [`ProfileSlot`] ([`hello_slot`]): inside the
//! profiles root with a valid key ⇒ that isolated slot; no flag (the person's own
//! Chrome) ⇒ the default slot; anything the host cannot place — another
//! directory, a command line the relay could not read — ⇒
//! [`ProfileSlot::Unidentified`], which is never served and never takes over the
//! person's default connection (fail closed, review CW-2: a default job must not
//! run in a row's isolated account).
//! An extension frame can never forge the hello: the relay only forwards frames
//! that parse as extension frames, and `bridge.hello` is not one.
//!
//! "The extension is present in that profile" is therefore *observed*, not
//! assumed: a live bridge registered for that slot. Chrome 137+ ignores
//! `--load-extension` (S0A OQ-8), so Cowork cannot install it; an isolated
//! profile has it only by enterprise force-install or a one-time manual install.
//! Without it the job is refused `profile_unavailable` after a bounded wait —
//! fail-loud, never a fall back to the default profile (which would run the row
//! in the wrong account).

use std::path::{Path, PathBuf};

use crate::contracts::schemas::EdgeJobProfileMode;
use crate::contracts::{EdgeJob, EdgeJobKind};

/// The job names no usable profile (absent, isolated without a key, a key that
/// is not a hash, or a default profile with a key). A server defect, reported
/// `degraded` with this code (S1-D §1, [`crate::job_kinds`]) so the person sees it.
pub const PROFILE_MISSING: &str = "profile_missing";
/// The isolated profile has no Cowork extension (or no profiles root is known).
/// A person can resolve it (install the extension there): `degraded`.
pub const PROFILE_UNAVAILABLE: &str = "profile_unavailable";

/// Directory under the app data dir that holds the isolated profiles.
pub const PROFILES_DIR: &str = "chrome-profiles";

/// Where an extension connection, or a job, runs.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
pub enum ProfileSlot {
    /// The person's own Chrome.
    Default,
    /// A Cowork-managed profile; the key is the directory name.
    Isolated(String),
    /// A connection the host cannot place (unknown directory, unreadable command
    /// line). Held so its frames are accounted for, but no job ever names it.
    Unidentified,
}

/// What a job asked for, validated.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct JobProfile {
    pub slot: ProfileSlot,
    /// Row label for the sign-in notice (`Đăng nhập cho: <label>`), business data.
    pub label: Option<String>,
}

/// `true` for a profile key: exactly 64 lower-case hex characters.
pub fn is_profile_key(key: &str) -> bool {
    key.len() == 64
        && key
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// Kinds that run in a browser profile and so must name one (contract
/// `EdgeJob.profile`: "the server always sets it" on these).
pub fn needs_profile(kind: EdgeJobKind) -> bool {
    matches!(
        kind,
        EdgeJobKind::ReplayWeb
            | EdgeJobKind::ReplayTest
            | EdgeJobKind::SessionProbe
            | EdgeJobKind::OpenLogin
    )
}

/// The profile `job` runs in, or [`PROFILE_MISSING`]. Kinds that need no
/// profile (`record_web` records where the person is, files, desktop) answer
/// the default slot.
pub fn job_profile(job: &EdgeJob) -> Result<JobProfile, &'static str> {
    let Some(profile) = job.profile.as_ref() else {
        return if needs_profile(job.kind) {
            Err(PROFILE_MISSING)
        } else {
            Ok(JobProfile {
                slot: ProfileSlot::Default,
                label: None,
            })
        };
    };
    let label = profile
        .label
        .as_ref()
        .map(|l| l.trim().to_string())
        .filter(|l| !l.is_empty() && !l.chars().any(char::is_control));
    let slot = match (profile.mode, profile.key.as_ref()) {
        (EdgeJobProfileMode::Default, None) => ProfileSlot::Default,
        (EdgeJobProfileMode::Isolated, Some(key)) if is_profile_key(key) => {
            ProfileSlot::Isolated(key.to_string())
        }
        _ => return Err(PROFILE_MISSING),
    };
    Ok(JobProfile { slot, label })
}

/// Beside the profiles; not a profile key, so never taken for one.
const PERSON_FILE: &str = "person";

fn digest(person: &str) -> String {
    use base64::Engine as _;
    use sha2::Digest as _;
    crate::device::B64.encode(sha2::Sha256::digest(person.as_bytes()))
}

/// The isolated profiles on this machine: one owner-only directory per key.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProfileStore {
    root: PathBuf,
}

impl ProfileStore {
    pub fn new(root: PathBuf) -> Self {
        Self { root }
    }

    pub fn root(&self) -> &Path {
        &self.root
    }

    /// The directory of `key`, or [`PROFILE_MISSING`] for a key that is not one.
    pub fn dir_for(&self, key: &str) -> Result<PathBuf, &'static str> {
        if !is_profile_key(key) {
            return Err(PROFILE_MISSING);
        }
        Ok(self.root.join(key))
    }

    /// Creates the profile directory (and the root) owner-only, idempotently.
    ///
    /// Created 0700 from the start (no umask window), and a symlink in place of
    /// the root or the profile is refused rather than followed (review CW-8).
    pub fn ensure(&self, key: &str) -> Result<PathBuf, String> {
        let dir = self.dir_for(key).map_err(str::to_string)?;
        create_owner_only(&dir).map_err(|e| format!("profile_dir:{}", e.kind()))?;
        for path in [&self.root, &dir] {
            let meta =
                std::fs::symlink_metadata(path).map_err(|e| format!("profile_dir:{}", e.kind()))?;
            if !meta.is_dir() {
                return Err("profile_dir:not_a_directory".into());
            }
            owner_only(path)?;
        }
        Ok(dir)
    }

    /// Deletes one profile (cookies, history, the extension's state) — when its
    /// row or its workflow is deleted. A key with no directory is not an error.
    pub fn delete(&self, key: &str) -> Result<(), String> {
        let dir = self.dir_for(key).map_err(str::to_string)?;
        match std::fs::remove_dir_all(&dir) {
            Ok(()) => Ok(()),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
            Err(e) => Err(format!("profile_delete:{}", e.kind())),
        }
    }

    /// Writes down whose sign-ins these profiles hold (a digest, not the name): a profile
    /// is named by the work, so the next person's work would open it (#3346).
    pub fn belongs_to(&self, person: &str) {
        let written = create_owner_only(&self.root)
            .and_then(|()| std::fs::write(self.root.join(PERSON_FILE), digest(person)));
        if let Err(err) = written {
            // Nobody's, rather than still the person before.
            let _ = std::fs::remove_file(self.root.join(PERSON_FILE));
            crate::edge::observe("profiles_person_not_written", &err.kind().to_string());
        }
    }

    /// The profiles are known to be of somebody other than `person`.
    pub fn of_another(&self, person: &str) -> bool {
        std::fs::read_to_string(self.root.join(PERSON_FILE))
            .is_ok_and(|known| known != digest(person))
    }

    /// The keys that have a profile directory.
    pub fn keys(&self) -> Vec<String> {
        let Ok(entries) = std::fs::read_dir(&self.root) else {
            return Vec::new();
        };
        let mut keys: Vec<String> = entries
            .filter_map(Result::ok)
            .filter(|e| e.path().is_dir())
            .filter_map(|e| e.file_name().to_str().map(str::to_string))
            .filter(|name| is_profile_key(name))
            .collect();
        keys.sort();
        keys
    }

    /// The slot a browser started with `user_data_dir` serves (module docs).
    pub fn slot_of(&self, user_data_dir: Option<&Path>) -> ProfileSlot {
        let Some(dir) = user_data_dir else {
            return ProfileSlot::Default;
        };
        let canonical = |p: &Path| p.canonicalize().unwrap_or_else(|_| p.to_path_buf());
        let dir = canonical(dir);
        let (Some(parent), Some(name)) = (dir.parent(), dir.file_name().and_then(|n| n.to_str()))
        else {
            return ProfileSlot::Unidentified;
        };
        let root = canonical(&self.root);
        // Directly under the root (component-wise equality, both ways).
        let under_root =
            crate::enforcer::is_within(parent, &root) && crate::enforcer::is_within(&root, parent);
        if under_root && is_profile_key(name) {
            return ProfileSlot::Isolated(name.to_string());
        }
        ProfileSlot::Unidentified
    }
}

/// The slot a relay's `bridge.hello` registers (module docs). The relay says
/// whether it could read its browser's command line (`launcher_read`); a relay
/// that could not — or one that does not say (another build) — is
/// [`ProfileSlot::Unidentified`], never the person's default profile.
pub fn hello_slot(store: Option<&ProfileStore>, hello: &serde_json::Value) -> ProfileSlot {
    if hello
        .get("launcher_read")
        .and_then(serde_json::Value::as_bool)
        != Some(true)
    {
        return ProfileSlot::Unidentified;
    }
    let dir = hello
        .get("user_data_dir")
        .and_then(|v| v.as_str())
        .map(Path::new);
    match (store, dir) {
        (_, None) => ProfileSlot::Default,
        (Some(store), dir) => store.slot_of(dir),
        (None, Some(_)) => ProfileSlot::Unidentified,
    }
}

/// Launches a browser (tests swap in a fake; production is [`crate::chrome::launch`]).
pub type Launcher =
    std::sync::Arc<dyn Fn(crate::chrome::Launch) -> Result<(), String> + Send + Sync>;

/// How long an isolated profile's extension may take to connect after Cowork
/// started its Chrome — then the job is `profile_unavailable`.
pub const PROFILE_CONNECT_WAIT: std::time::Duration = std::time::Duration::from_secs(30);

/// The machine's isolated profiles at run time: where they live and how a
/// browser is started on one. Owned by [`crate::runtime::DeviceRuntime`].
pub struct ProfileHost {
    store: std::sync::Mutex<Option<ProfileStore>>,
    launcher: std::sync::Mutex<Option<Launcher>>,
    connect_wait: std::sync::Mutex<std::time::Duration>,
}

impl Default for ProfileHost {
    fn default() -> Self {
        Self {
            store: std::sync::Mutex::new(None),
            launcher: std::sync::Mutex::new(None),
            connect_wait: std::sync::Mutex::new(PROFILE_CONNECT_WAIT),
        }
    }
}

impl ProfileHost {
    /// Sets the profiles root (`<app data>/chrome-profiles`) here AND on the
    /// bridge, which maps registering connections to profiles with it.
    pub fn set_root(&self, root: PathBuf, bridge: &crate::bridge::ExtensionBridge) {
        let store = ProfileStore::new(root);
        bridge.set_profiles(store.clone());
        *self.store.lock().expect("profiles poisoned") = Some(store);
    }

    /// The store, once the root is known.
    pub fn store(&self) -> Option<ProfileStore> {
        self.store.lock().expect("profiles poisoned").clone()
    }

    /// Replaces the browser launcher (tests: nothing must start a real Chrome).
    pub fn set_launcher(&self, launcher: Launcher, connect_wait: std::time::Duration) {
        *self.launcher.lock().expect("profiles poisoned") = Some(launcher);
        *self.connect_wait.lock().expect("profiles poisoned") = connect_wait;
    }

    pub fn connect_wait(&self) -> std::time::Duration {
        *self.connect_wait.lock().expect("profiles poisoned")
    }

    /// Starts Chrome as `launch` says.
    pub async fn launch(&self, launch: crate::chrome::Launch) -> Result<(), String> {
        let fake = self.launcher.lock().expect("profiles poisoned").clone();
        match fake {
            Some(launcher) => launcher(launch),
            None => crate::chrome::launch(launch).await,
        }
    }
}

/// Why the relay could not say which browser launched it.
#[cfg(unix)]
const UNREADABLE: &str = "command_line_unreadable";

/// `create_dir_all` with mode 0700 on every directory it creates.
#[cfg(unix)]
fn create_owner_only(path: &Path) -> std::io::Result<()> {
    use std::os::unix::fs::DirBuilderExt as _;
    std::fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(path)
}

#[cfg(not(unix))]
fn create_owner_only(path: &Path) -> std::io::Result<()> {
    std::fs::create_dir_all(path)
}

#[cfg(unix)]
fn owner_only(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt as _;
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o700))
        .map_err(|e| format!("profile_mode:{}", e.kind()))
}

#[cfg(not(unix))]
fn owner_only(_path: &Path) -> Result<(), String> {
    // The app data directory is already per-user on Windows.
    Ok(())
}

/// `--user-data-dir` of the browser that launched THIS process, if it had one.
///
/// Called by the relay Chrome spawned (bridge mode): the parent is the browser
/// process. `Ok(None)` when it ran with its default directory — the person's own
/// Chrome. `Err` when the command line cannot be read: the relay says so in
/// its hello and the host does NOT guess the default profile ([`hello_slot`]).
#[cfg(unix)]
pub fn launcher_user_data_dir() -> Result<Option<PathBuf>, &'static str> {
    let parent = std::os::unix::process::parent_id();
    user_data_dir_of(parent)
}

/// No isolated profiles are launched off unix: every relay is the person's Chrome.
#[cfg(not(unix))]
pub fn launcher_user_data_dir() -> Result<Option<PathBuf>, &'static str> {
    Ok(None)
}

#[cfg(target_os = "linux")]
fn user_data_dir_of(pid: u32) -> Result<Option<PathBuf>, &'static str> {
    let raw = std::fs::read(format!("/proc/{pid}/cmdline")).map_err(|_| UNREADABLE)?;
    let argv: Vec<String> = raw
        .split(|b| *b == 0)
        .map(|a| String::from_utf8_lossy(a).into_owned())
        .collect();
    Ok(user_data_dir_from_argv(&argv))
}

#[cfg(all(unix, not(target_os = "linux")))]
fn user_data_dir_of(pid: u32) -> Result<Option<PathBuf>, &'static str> {
    // `ps -ww -o args=` prints the full command line (no truncation), space
    // joined; [`user_data_dir_from_command_line`] reads the flag back out.
    let out = std::process::Command::new("ps")
        .args(["-ww", "-o", "args=", "-p", &pid.to_string()])
        .stdin(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .output()
        .map_err(|_| UNREADABLE)?;
    let line = String::from_utf8_lossy(&out.stdout);
    if !out.status.success() || line.trim().is_empty() {
        return Err(UNREADABLE);
    }
    Ok(user_data_dir_from_command_line(&line))
}

/// The flag, from an exact argv (Linux `/proc/<pid>/cmdline`).
pub fn user_data_dir_from_argv(argv: &[String]) -> Option<PathBuf> {
    argv.iter()
        .find_map(|arg| arg.strip_prefix("--user-data-dir="))
        .filter(|v| !v.is_empty())
        .map(PathBuf::from)
}

/// The flag, from a space-joined command line (`ps`): the value runs to the next
/// ` --` (the next flag) or the end, so a directory with spaces in it
/// (`Application Support`) survives.
pub fn user_data_dir_from_command_line(line: &str) -> Option<PathBuf> {
    let start = line.find(" --user-data-dir=")? + " --user-data-dir=".len();
    let rest = &line[start..];
    let value = rest.find(" --").map_or(rest, |end| &rest[..end]).trim();
    (!value.is_empty()).then(|| PathBuf::from(value))
}

#[cfg(test)]
#[path = "profiles_tests.rs"]
pub(crate) mod tests;
