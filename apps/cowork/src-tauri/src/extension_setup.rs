//! "Cài tiện ích" — guided install of the browser extension (spec
//! cowork-extension-assist R-2).
//!
//! Chrome and Edge never let another program install an extension that is not
//! on their store, so this does the parts a program may do and leaves two
//! clicks to the person: it lays the extension this build embeds
//! (`build_extension.rs`) out in `~/RAI/Extension`, and opens the browser's
//! extensions page, where the person turns on developer mode and loads that
//! folder. The native host the extension talks to is already registered by
//! [`crate::native_install::self_heal`] for this channel's unpacked ID, so the
//! extension connects as soon as it is loaded.
//!
//! `~/RAI` is Cowork's folder in the person's home (B 2026-10-27, spec D-5):
//! visible in Finder / Explorer and in every folder picker's sidebar, and on
//! macOS outside the folders the OS asks permission for. Cowork owns only its
//! sub-folders there; files the person keeps in `~/RAI` are never touched.
//! No secret and no host state lives there — that stays in the app's data
//! directory.
//!
//! Anything in the home folder can be changed by any program of the user, so
//! [`heal`] runs at every start: a laid-out extension that no longer matches
//! the one this build embeds is laid out again (spec D-6).
//!
//! The webview names nothing: no folder, no browser, no URL (B-P0-5, D-3).

use std::path::{Path, PathBuf};

use serde::Serialize;
use tauri::Manager as _;

use crate::ipc::IpcError;
use crate::release_channel::{self, IdSource};

include!(concat!(env!("OUT_DIR"), "/extension_bundle_gen.rs"));

/// The build carries no extension (a debug build made without
/// `apps/cowork-extension/dist`): laying out an empty folder would look like
/// success and load nothing.
pub const EXTENSION_NOT_BUNDLED: &str = "extension_not_bundled";

/// Cowork's folder in the person's home. Not the app's data directory: on
/// macOS that is inside `~/Library`, which Finder and the folder pickers hide,
/// so people could not find the extension there (B 2026-10-27).
pub const WORKSPACE: &str = "RAI";

/// The sub-folder the extension is laid out in; Cowork replaces it whole.
pub const EXTENSION_DIR: &str = "Extension";

/// `~/RAI/Extension` for this `home`.
pub fn extension_dir(home: &Path) -> PathBuf {
    home.join(WORKSPACE).join(EXTENSION_DIR)
}

/// What "Cài tiện ích" did — shown in the Máy này tab.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ExtensionSetup {
    /// The folder to choose in "Load unpacked".
    pub path: String,
    /// The browser whose extensions page was opened (`chrome` / `edge`).
    pub browser: Option<String>,
    /// Why no extensions page could be opened, as a stable code. The folder is
    /// laid out either way, so the person can still follow the steps.
    pub open_error: Option<String>,
    /// The ID the loaded extension will get — this channel's unpacked ID.
    pub extension_id: Option<String>,
}

/// Writes `files` into `dest`, replacing what was there: written next to it
/// first and renamed over it, so a failure halfway leaves the previous folder
/// (or none) — never a half-written one (D-4).
pub fn lay_out(dest: &Path, files: &[(&str, &[u8])]) -> Result<(), String> {
    if !files.iter().any(|(name, _)| *name == "manifest.json") {
        return Err(EXTENSION_NOT_BUNDLED.into());
    }
    let parent = dest.parent().ok_or("extension_folder_parent")?;
    std::fs::create_dir_all(parent).map_err(|e| format!("extension_folder:{}", e.kind()))?;
    // Dot-prefixed so the half-written copy stays out of sight in Finder.
    let name = dest
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("extension");
    let staging = parent.join(format!(".{name}.new-{}", std::process::id()));
    let result = write_all(&staging, files).and_then(|()| replace(&staging, dest));
    if result.is_err() {
        let _ = std::fs::remove_dir_all(&staging);
    }
    result
}

fn write_all(dir: &Path, files: &[(&str, &[u8])]) -> Result<(), String> {
    if dir.exists() {
        std::fs::remove_dir_all(dir).map_err(|e| format!("extension_staging:{}", e.kind()))?;
    }
    for (name, bytes) in files {
        // Names come from build.rs (the dist tree), never from a caller; still,
        // nothing may climb out of the folder.
        if name
            .split('/')
            .any(|part| part.is_empty() || part == "." || part == "..")
        {
            return Err("extension_file_name".into());
        }
        let path = dir.join(name);
        if let Some(parent) = path.parent() {
            std::fs::create_dir_all(parent)
                .map_err(|e| format!("extension_staging:{}", e.kind()))?;
        }
        std::fs::write(&path, bytes).map_err(|e| format!("extension_write:{}", e.kind()))?;
    }
    Ok(())
}

fn replace(staging: &Path, dest: &Path) -> Result<(), String> {
    if dest.exists() {
        std::fs::remove_dir_all(dest).map_err(|e| format!("extension_replace:{}", e.kind()))?;
    }
    std::fs::rename(staging, dest).map_err(|e| format!("extension_replace:{}", e.kind()))
}

/// `true` when `dest` holds exactly `files`: the same names (hidden files such
/// as Finder's `.DS_Store` aside) with the same bytes.
pub fn is_intact(dest: &Path, files: &[(&str, &[u8])]) -> bool {
    let mut on_disk = Vec::new();
    if list(dest, dest, &mut on_disk).is_err() {
        return false;
    }
    on_disk.sort();
    let mut expected: Vec<&str> = files.iter().map(|(name, _)| *name).collect();
    expected.sort_unstable();
    on_disk == expected
        && files
            .iter()
            .all(|(name, bytes)| std::fs::read(dest.join(name)).is_ok_and(|b| b == *bytes))
}

fn list(root: &Path, dir: &Path, out: &mut Vec<String>) -> std::io::Result<()> {
    for entry in std::fs::read_dir(dir)? {
        let path = entry?.path();
        let hidden = path
            .file_name()
            .and_then(|n| n.to_str())
            .is_some_and(|n| n.starts_with('.'));
        if hidden {
            continue;
        }
        if path.is_dir() {
            list(root, &path, out)?;
        } else if let Ok(relative) = path.strip_prefix(root) {
            let parts: Vec<String> = relative
                .components()
                .map(|c| c.as_os_str().to_string_lossy().into_owned())
                .collect();
            out.push(parts.join("/"));
        }
    }
    Ok(())
}

/// What [`heal`] found.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Heal {
    /// Never laid out (the person has not pressed "Cài tiện ích"): nothing is
    /// created uninvited.
    Absent,
    /// Matches this build.
    Intact,
    /// Changed on disk, or from an older build: laid out again.
    Repaired,
}

/// Start-up check (D-6): a laid-out extension that differs from the one this
/// build embeds is replaced. A build without an embedded extension leaves the
/// folder alone.
pub fn heal(dest: &Path, files: &[(&str, &[u8])]) -> Result<Heal, String> {
    if files.is_empty() || !dest.exists() {
        return Ok(Heal::Absent);
    }
    if is_intact(dest, files) {
        return Ok(Heal::Intact);
    }
    lay_out(dest, files).map(|()| Heal::Repaired)
}

/// [`heal`] for this user, at start-up, off the main thread. Called from
/// [`crate::native_install::self_heal`], next to the native-host repair; the
/// home folder is resolved the way that module resolves it.
pub fn heal_on_start() {
    let Some(home) = std::env::home_dir() else {
        crate::edge::observe("extension_heal", "home_unknown");
        return;
    };
    std::thread::spawn(move || {
        let detail = match heal(&extension_dir(&home), EXTENSION_FILES) {
            Ok(Heal::Absent) => return,
            Ok(Heal::Intact) => "intact".to_string(),
            Ok(Heal::Repaired) => "repaired".to_string(),
            Err(reason) => reason,
        };
        crate::edge::observe("extension_heal", &detail);
    });
}

/// This channel's unpacked extension ID (the one the native host allows).
fn unpacked_id() -> Option<String> {
    release_channel::EXTENSION_IDS
        .iter()
        .find(|ext| ext.source == IdSource::Unpacked)
        .map(|ext| ext.id.to_string())
}

/// `extension_setup` — "Cài tiện ích" in the Máy này tab.
#[tauri::command]
pub async fn extension_setup(app: tauri::AppHandle) -> Result<ExtensionSetup, IpcError> {
    let dest: PathBuf = app
        .path()
        .home_dir()
        .map_err(|_| IpcError::Host("extension_folder_unknown".into()))
        .map(|home| extension_dir(&home))?;
    let target = dest.clone();
    tokio::task::spawn_blocking(move || lay_out(&target, EXTENSION_FILES))
        .await
        .map_err(|_| IpcError::Host("join".into()))?
        .map_err(IpcError::Host)?;
    let candidates = crate::recording::launch_order(None, release_channel::BROWSER_ORDER);
    let opened = tokio::task::spawn_blocking(move || {
        crate::recording::open_first(&candidates, crate::chrome::open_extensions_page)
    })
    .await
    .map_err(|_| IpcError::Host("join".into()))?;
    let (browser, open_error) = match opened {
        Ok(browser) => (Some(browser.as_str().to_string()), None),
        Err(reason) => (None, Some(reason)),
    };
    crate::edge::observe(
        "extension_setup",
        browser.as_deref().or(open_error.as_deref()).unwrap_or("-"),
    );
    Ok(ExtensionSetup {
        path: dest.to_string_lossy().into_owned(),
        browser,
        open_error,
        extension_id: unpacked_id(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_root(tag: &str) -> PathBuf {
        let root = std::env::temp_dir().join(format!("cowork-ext-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        root
    }

    #[test]
    fn the_folder_holds_every_file_and_a_second_run_replaces_it() {
        let root = temp_root("replace");
        let dest = extension_dir(&root);
        lay_out(&dest, &[("manifest.json", b"{}"), ("old.js", b"1")]).expect("first");
        lay_out(
            &dest,
            &[("manifest.json", b"{\"v\":2}"), ("lib/sw.js", b"2")],
        )
        .expect("second");
        assert_eq!(
            std::fs::read(dest.join("manifest.json")).unwrap(),
            b"{\"v\":2}"
        );
        assert_eq!(std::fs::read(dest.join("lib/sw.js")).unwrap(), b"2");
        // RED when the folder is written over in place: a file the new build
        // dropped would stay and be loaded.
        assert!(!dest.join("old.js").exists());
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn a_build_without_the_extension_lays_out_nothing() {
        let root = temp_root("empty");
        let dest = extension_dir(&root);
        assert_eq!(lay_out(&dest, &[]), Err(EXTENSION_NOT_BUNDLED.to_string()));
        assert!(!dest.exists());
    }

    #[test]
    fn a_name_that_climbs_out_is_refused_and_the_previous_folder_stays() {
        let root = temp_root("climb");
        let dest = extension_dir(&root);
        lay_out(&dest, &[("manifest.json", b"{}")]).expect("first");
        let err = lay_out(&dest, &[("manifest.json", b"{}"), ("../x.js", b"!")]);
        assert_eq!(err, Err("extension_file_name".to_string()));
        assert!(dest.join("manifest.json").exists());
        assert!(!root.join("x.js").exists());
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn the_extension_lives_in_rai_extension_under_home() {
        assert_eq!(
            extension_dir(Path::new("/Users/an")),
            PathBuf::from("/Users/an/RAI/Extension")
        );
    }

    #[test]
    fn heal_repairs_a_changed_file_and_an_added_one() {
        let root = temp_root("heal");
        let dest = extension_dir(&root);
        let files: &[(&str, &[u8])] = &[("manifest.json", b"{}"), ("sw.js", b"ok")];
        assert_eq!(heal(&dest, files), Ok(Heal::Absent));
        assert!(!dest.exists(), "nothing is created before the person asks");
        lay_out(&dest, files).expect("lay out");
        std::fs::write(dest.join(".DS_Store"), b"finder").unwrap();
        assert_eq!(heal(&dest, files), Ok(Heal::Intact));
        // RED when heal only checks names: changed code would keep loading.
        std::fs::write(dest.join("sw.js"), b"tampered").unwrap();
        assert_eq!(heal(&dest, files), Ok(Heal::Repaired));
        assert_eq!(std::fs::read(dest.join("sw.js")).unwrap(), b"ok");
        // RED when heal ignores extra files: a planted script would stay.
        std::fs::write(dest.join("extra.js"), b"x").unwrap();
        assert_eq!(heal(&dest, files), Ok(Heal::Repaired));
        assert!(!dest.join("extra.js").exists());
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn the_person_s_own_files_in_rai_are_never_touched() {
        let root = temp_root("own");
        std::fs::create_dir_all(root.join(WORKSPACE)).unwrap();
        std::fs::write(root.join(WORKSPACE).join("notes.txt"), b"mine").unwrap();
        let dest = extension_dir(&root);
        lay_out(&dest, &[("manifest.json", b"{}")]).expect("first");
        lay_out(&dest, &[("manifest.json", b"{\"v\":2}")]).expect("again");
        assert_eq!(
            std::fs::read(root.join(WORKSPACE).join("notes.txt")).unwrap(),
            b"mine"
        );
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn the_id_offered_is_the_channel_s_unpacked_one() {
        let id = unpacked_id().expect("every channel lists an unpacked id");
        assert!(release_channel::is_allowed_extension(&id));
    }
}
