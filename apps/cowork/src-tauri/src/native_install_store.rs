//! Where registration writes, for [`super`]: the registry abstraction (with
//! the in-memory implementation tests and macOS use), the key and folder
//! layout, the manifest text and files, and resolving all of it for the
//! machine this process runs on.

use std::path::{Path, PathBuf};
use std::sync::Mutex;

use super::{DESCRIPTION, InstallError, Installer, PRODUCT_DIR, Roots};
use crate::native::NATIVE_HOST_NAME;
use crate::release_channel::{Browser, EXTENSION_IDS, ExtensionId, IdSource};

/// Which registry hive a value lives in.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Hive {
    CurrentUser,
    LocalMachine,
}

/// The registry operations registration needs. Missing keys/values are
/// `Ok(None)` / `Ok(())`, never an error.
pub trait Registry {
    fn get_dword(&self, hive: Hive, key: &str, name: &str) -> Result<Option<u32>, InstallError>;
    /// `name = None` is the key's default value.
    fn get_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
    ) -> Result<Option<String>, InstallError>;
    fn set_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
        value: &str,
    ) -> Result<(), InstallError>;
    /// Deletes the key with its values and subkeys; a missing key is `Ok`.
    fn delete_key(&self, hive: Hive, key: &str) -> Result<(), InstallError>;
    /// Creates a per-machine manifest folder writable by administrators
    /// only (R-10) — part of the machine scope this backend writes into.
    /// Default: nothing to secure (no machine scope, or a test backend).
    fn secure_machine_dir(&self, _dir: &Path) -> Result<(), InstallError> {
        Ok(())
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
enum Data {
    Dword(u32),
    Text(String),
}

/// In-memory [`Registry`] — for tests, and for code paths on a platform
/// without a registry.
#[derive(Default)]
pub struct MemoryRegistry {
    values: Mutex<std::collections::BTreeMap<(Hive, String, String), Data>>,
}

impl MemoryRegistry {
    fn slot(hive: Hive, key: &str, name: Option<&str>) -> (Hive, String, String) {
        (
            hive,
            key.to_ascii_lowercase(),
            name.unwrap_or_default().to_ascii_lowercase(),
        )
    }

    /// Sets a DWORD (how a test plants a policy).
    pub fn set_dword(&self, hive: Hive, key: &str, name: &str, value: u32) {
        self.values
            .lock()
            .expect("registry poisoned")
            .insert(Self::slot(hive, key, Some(name)), Data::Dword(value));
    }

    /// Every key holding at least one value, as `(hive, lower-cased path)`.
    pub fn keys(&self) -> Vec<(Hive, String)> {
        let values = self.values.lock().expect("registry poisoned");
        let mut keys: Vec<_> = values.keys().map(|(h, k, _)| (*h, k.clone())).collect();
        keys.dedup();
        keys
    }
}

impl Registry for MemoryRegistry {
    fn get_dword(&self, hive: Hive, key: &str, name: &str) -> Result<Option<u32>, InstallError> {
        let values = self.values.lock().expect("registry poisoned");
        Ok(match values.get(&Self::slot(hive, key, Some(name))) {
            Some(Data::Dword(v)) => Some(*v),
            _ => None,
        })
    }

    fn get_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
    ) -> Result<Option<String>, InstallError> {
        let values = self.values.lock().expect("registry poisoned");
        Ok(match values.get(&Self::slot(hive, key, name)) {
            Some(Data::Text(v)) => Some(v.clone()),
            _ => None,
        })
    }

    fn set_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
        value: &str,
    ) -> Result<(), InstallError> {
        self.values
            .lock()
            .expect("registry poisoned")
            .insert(Self::slot(hive, key, name), Data::Text(value.to_string()));
        Ok(())
    }

    fn delete_key(&self, hive: Hive, key: &str) -> Result<(), InstallError> {
        let key = key.to_ascii_lowercase();
        let prefix = format!("{key}\\");
        self.values
            .lock()
            .expect("registry poisoned")
            .retain(|(h, k, _), _| !(*h == hive && (*k == key || k.starts_with(&prefix))));
        Ok(())
    }
}

fn io(op: &'static str, path: &Path) -> impl FnOnce(std::io::Error) -> InstallError {
    let path = path.to_path_buf();
    move |source| InstallError::Io { op, path, source }
}

/// Writes one manifest. A machine-scope one (under `%ProgramData%`) goes into
/// folders the backend has first locked to administrators (R-10): the HKLM key
/// makes every user's browser launch what that manifest names.
pub(super) fn write_manifest<R: Registry>(
    registry: &R,
    roots: &Roots,
    path: &Path,
    contents: &str,
) -> Result<(), InstallError> {
    if let Roots::Windows { program_data, .. } = roots
        && path.starts_with(program_data)
    {
        let product = program_data.join(PRODUCT_DIR);
        registry.secure_machine_dir(&product)?;
        registry.secure_machine_dir(&product.join(super::MANIFEST_DIR))?;
    }
    write_file(path, contents)
}

/// Write-then-rename: a browser never reads a half-written manifest.
fn write_file(path: &Path, contents: &str) -> Result<(), InstallError> {
    let dir = path.parent().ok_or_else(|| InstallError::Io {
        op: "write",
        path: path.to_path_buf(),
        source: std::io::Error::other("no parent"),
    })?;
    std::fs::create_dir_all(dir).map_err(io("mkdir", dir))?;
    let staged = path.with_extension("json.tmp");
    // Never write THROUGH a staged name someone left behind: a planted file
    // keeps its owner (and a planted link its target) across the rename, so
    // the manifest would end up theirs. Remove it, then create a new file.
    remove_file(&staged)?;
    let mut file = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&staged)
        .map_err(io("write", &staged))?;
    std::io::Write::write_all(&mut file, contents.as_bytes()).map_err(io("write", &staged))?;
    drop(file);
    std::fs::rename(&staged, path).map_err(io("rename", path))
}

pub(super) fn remove_file(path: &Path) -> Result<(), InstallError> {
    match std::fs::remove_file(path) {
        Err(err) if err.kind() != std::io::ErrorKind::NotFound => Err(io("remove", path)(err)),
        _ => Ok(()),
    }
}

/// Every manifest path registration may ever have written in `dir`.
pub(super) fn windows_manifests(dir: &Path) -> Vec<PathBuf> {
    let mut paths = vec![dir.join(format!("{NATIVE_HOST_NAME}.json"))];
    for browser in super::BROWSERS {
        paths.push(dir.join(format!("{NATIVE_HOST_NAME}.{}.json", browser.as_str())));
    }
    paths
}

/// Best effort: a folder that still holds something else stays.
pub(super) fn remove_empty_dir(dir: &Path) {
    let _ = std::fs::remove_dir(dir);
}

/// The vendor path of a browser under `SOFTWARE\` (and `Policies\`).
fn vendor(browser: Browser) -> &'static str {
    match browser {
        Browser::Chrome => r"Google\Chrome",
        Browser::Edge => r"Microsoft\Edge",
    }
}

pub(super) fn host_key(browser: Browser) -> String {
    format!(
        r"SOFTWARE\{}\NativeMessagingHosts\{NATIVE_HOST_NAME}",
        vendor(browser)
    )
}

pub(super) fn policy_key(browser: Browser) -> String {
    format!(r"SOFTWARE\Policies\{}", vendor(browser))
}

pub(super) fn external_key(browser: Browser, id: &str) -> String {
    format!(r"SOFTWARE\{}\Extensions\{id}", vendor(browser))
}

/// The store update URL an external-extension key points at (R-11).
pub fn update_url(browser: Browser) -> &'static str {
    match browser {
        Browser::Chrome => "https://clients2.google.com/service/update2/crx",
        Browser::Edge => "https://edge.microsoft.com/extensionwebstorebase/v1/crx",
    }
}

/// [`crate::release_channel::store_id`] over an injected ID list (same rule;
/// pinned against it by a test).
pub fn store_id_in(ids: &[ExtensionId], browser: Browser) -> Option<&'static str> {
    ids.iter()
        .find(|e| e.source == IdSource::Store && e.browser.is_none_or(|only| only == browser))
        .map(|e| e.id)
}

/// `chrome-extension://<id>/` for every ID valid in `browser`.
pub fn allowed_origins(ids: &[ExtensionId], browser: Browser) -> Vec<String> {
    let mut origins: Vec<String> = ids
        .iter()
        .filter(|e| e.browser.is_none_or(|only| only == browser))
        .map(|e| format!("chrome-extension://{}/", e.id))
        .collect();
    origins.dedup();
    origins
}

#[derive(serde::Serialize)]
struct Manifest<'a> {
    name: &'a str,
    description: &'a str,
    path: &'a str,
    #[serde(rename = "type")]
    kind: &'a str,
    allowed_origins: Vec<String>,
}

/// The manifest text: serde_json, so UTF-8 without BOM and every `\` and
/// non-ASCII character of the path escaped/encoded correctly.
pub fn manifest_json(exe: &str, origins: Vec<String>) -> String {
    let manifest = Manifest {
        name: NATIVE_HOST_NAME,
        description: DESCRIPTION,
        path: exe,
        kind: "stdio",
        allowed_origins: origins,
    };
    let mut text = serde_json::to_string_pretty(&manifest).expect("a manifest always serializes");
    text.push('\n');
    text
}

/// Per-user `NativeMessagingHosts` folder of a browser on macOS.
pub fn macos_dir(home: &Path, browser: Browser) -> PathBuf {
    let vendor = match browser {
        Browser::Chrome => "Google/Chrome",
        Browser::Edge => "Microsoft Edge",
    };
    home.join("Library/Application Support")
        .join(vendor)
        .join("NativeMessagingHosts")
}

/// The installer for this process: real registry, Known Folders, elevation
/// and this build's channel.
#[cfg(windows)]
pub fn this_machine() -> Result<Installer<super::WinRegistry>, InstallError> {
    Ok(Installer {
        registry: super::WinRegistry::system(),
        roots: Roots::Windows {
            local_app_data: super::windows::known_folder_local_app_data()?,
            program_data: super::windows::known_folder_program_data()?,
        },
        exe: current_exe()?,
        elevated: super::windows::is_elevated(),
        extension_ids: EXTENSION_IDS,
    })
}

#[cfg(target_os = "macos")]
pub fn this_machine() -> Result<Installer<MemoryRegistry>, InstallError> {
    Ok(Installer {
        registry: MemoryRegistry::default(),
        roots: Roots::MacOs {
            home: std::env::home_dir().ok_or(InstallError::KnownFolder("home"))?,
        },
        exe: current_exe()?,
        elevated: false,
        extension_ids: EXTENSION_IDS,
    })
}

#[cfg(not(any(windows, target_os = "macos")))]
pub fn this_machine() -> Result<Installer<MemoryRegistry>, InstallError> {
    let _ = EXTENSION_IDS;
    Err(InstallError::Unsupported)
}

// Only the Windows and macOS `this_machine` call it; on other targets it would be dead code.
#[cfg(any(windows, target_os = "macos"))]
fn current_exe() -> Result<PathBuf, InstallError> {
    std::env::current_exe().map_err(|source| InstallError::Io {
        op: "current_exe",
        path: PathBuf::new(),
        source,
    })
}

/// `true` when `exe` is an installed copy (not `cargo run` / a dev build):
/// Windows under `%LOCALAPPDATA%\RAI Cowork\`, macOS under `/Applications` or
/// `~/Applications`.
pub fn is_installed_copy(exe: &Path, roots: &Roots) -> bool {
    match roots {
        Roots::Windows { local_app_data, .. } => exe.starts_with(local_app_data.join(PRODUCT_DIR)),
        Roots::MacOs { home } => {
            exe.starts_with("/Applications") || exe.starts_with(home.join("Applications"))
        }
    }
}
