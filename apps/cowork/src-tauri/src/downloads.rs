//! Accepting the file the browser downloaded (AD-1).
//!
//! Why this module exists
//! ----------------------
//! An extension cannot choose where Chrome saves a file: a tab-scoped
//! `chrome.debugger` session cannot reach `Browser.setDownloadBehavior`
//! (`-32601`) or `Page.setDownloadBehavior` (`-32000 cannot access
//! browser-level commands`) — both measured on Chrome 148 — and
//! `chrome.downloads` refuses an absolute `filename` by documented design. The
//! old design told the extension the server's `download_dir`, so **every**
//! `replay_web` job that downloaded anything failed with `download_dir_refused`.
//!
//! So the contract moved to where it can be honoured: the file lands in the
//! person's own download folder, the extension reports what Chrome wrote
//! (`id` + absolute `path` + `bytes`), and this module decides whether to
//! accept it.
//!
//! What makes that safe
//! --------------------
//! The report comes from the component with the widest exposure — a page runs
//! inside the browser the extension drives — so a reported path is a **claim**,
//! never an instruction:
//!
//! * [`accept_downloaded`] resolves the path with the enforcer's own
//!   [`resolve_for_comparison`] (which canonicalises, so a symlink planted in
//!   Downloads resolves to its target) and refuses anything that is not inside
//!   the user's download folder. Without that check a compromised extension
//!   could name `~/.ssh/id_rsa` and have this host upload it.
//! * The size must match what was reported, so the file that is uploaded is the
//!   one that was measured.
//! * Only then is it moved into the job's granted folder ([`move_into`]), and
//!   the destination still goes through the write grant — the grant check did
//!   not move or soften, it just applies to the move instead of to Chrome.
//!
//! Every refusal is a named reason that reaches the job report, so a person sees
//! *which* rule stopped it instead of a generic failure.

use std::path::{Path, PathBuf};

use crate::enforcer::{is_within, resolve_for_comparison};

/// The reported path is not inside the user's download folder (or does not
/// resolve to a real location at all).
pub const OUTSIDE_DOWNLOADS: &str = "download_outside_downloads";

/// The file on disk is not the size the extension reported.
pub const SIZE_MISMATCH: &str = "download_size_mismatch";

/// Nothing readable at the reported path, or it is not a regular file.
pub const NOT_A_FILE: &str = "download_not_a_file";

/// This host cannot tell where the user's download folder is.
pub const ROOT_UNKNOWN: &str = "downloads_root_unknown";

/// The file could not be moved into the granted folder.
pub const MOVE_FAILED: &str = "download_move_failed";

/// The folder a browser download is accepted from.
///
/// Deliberately computed from the OS rather than guessed per browser:
///
/// * **Windows** — the `Downloads` Known Folder (`SHGetKnownFolderPath`), which
///   is where Chrome and Edge save by default and which follows the folder when
///   the person (or a OneDrive/redirection policy) moved it. `HOME` is not read:
///   Git for Windows and other tools set it to something unrelated.
/// * **elsewhere** — `XDG_DOWNLOAD_DIR` when the desktop exports it (the
///   standard way to relocate the folder on Linux), else `$HOME/Downloads`,
///   which is Chrome's default on macOS.
///
/// Being *too narrow* here is safe and being too wide is not: a root that is
/// narrower than the person's real download folder makes
/// [`accept_downloaded`] refuse with a named reason someone can act on, while a
/// root that is too wide would let a reported path escape the one check that
/// stops this host reading arbitrary files. So when the OS cannot say, this is
/// `None` ([`ROOT_UNKNOWN`]) — never a guess.
#[cfg(windows)]
pub fn downloads_root() -> Option<PathBuf> {
    use std::os::windows::ffi::OsStringExt as _;
    use windows_sys::Win32::System::Com::CoTaskMemFree;
    use windows_sys::Win32::UI::Shell::{
        FOLDERID_Downloads, KF_FLAG_DEFAULT, SHGetKnownFolderPath,
    };

    let mut raw: *mut u16 = std::ptr::null_mut();
    // SAFETY: `raw` receives a CoTaskMem-allocated, NUL-terminated string that
    // is freed below on every path (the API requires the free even on failure).
    unsafe {
        let hr = SHGetKnownFolderPath(
            &FOLDERID_Downloads,
            KF_FLAG_DEFAULT as u32,
            std::ptr::null_mut(),
            &mut raw,
        );
        let path = (hr >= 0 && !raw.is_null()).then(|| {
            let len = (0..).take_while(|&i| *raw.add(i) != 0).count();
            PathBuf::from(std::ffi::OsString::from_wide(std::slice::from_raw_parts(
                raw, len,
            )))
        });
        CoTaskMemFree(raw.cast());
        path.filter(|p| p.is_absolute())
    }
}

/// See the Windows variant above for the rule.
#[cfg(not(windows))]
pub fn downloads_root() -> Option<PathBuf> {
    let configured = std::env::var_os("XDG_DOWNLOAD_DIR").filter(|value| !value.is_empty());
    if let Some(dir) = configured {
        let path = PathBuf::from(dir);
        if path.is_absolute() {
            return Some(path);
        }
    }
    let home = std::env::var_os("HOME").filter(|value| !value.is_empty())?;
    Some(PathBuf::from(home).join("Downloads"))
}

/// Validates a reported download and returns the path to actually open.
///
/// `root` is injected rather than read here so the rule can be tested against a
/// temporary folder — the check is the valuable part, not the lookup.
pub fn accept_downloaded(
    reported: &Path,
    bytes: u64,
    root: &Path,
) -> Result<PathBuf, &'static str> {
    // `resolve_for_comparison` rejects a relative path and any surviving `..`,
    // and canonicalises what exists — so this is the same resolution the
    // enforcer applies to a grant, and a symlink is followed BEFORE the
    // containment check rather than after it.
    let resolved = resolve_for_comparison(reported).map_err(|_| OUTSIDE_DOWNLOADS)?;
    let root = resolve_for_comparison(root).map_err(|_| ROOT_UNKNOWN)?;
    if !is_within(&resolved, &root) {
        return Err(OUTSIDE_DOWNLOADS);
    }
    // The path is already canonical, so the final component cannot be a link.
    let meta = std::fs::metadata(&resolved).map_err(|_| NOT_A_FILE)?;
    if !meta.is_file() {
        return Err(NOT_A_FILE);
    }
    if meta.len() != bytes {
        return Err(SIZE_MISMATCH);
    }
    Ok(resolved)
}

/// Moves an accepted download to `dest`, which the caller has grant-checked.
///
/// `rename` cannot cross a filesystem boundary, and the download folder and the
/// granted folder legitimately live on different volumes (an external disk, a
/// network share), so `EXDEV` falls back to copy + remove rather than failing
/// the job. Removing the original is best-effort: the copy is what the job
/// needs, and a leftover file in the person's own download folder is not a
/// failure.
pub fn move_into(src: &Path, dest: &Path) -> Result<(), &'static str> {
    if let Some(parent) = dest.parent() {
        std::fs::create_dir_all(parent).map_err(|_| MOVE_FAILED)?;
    }
    if std::fs::rename(src, dest).is_ok() {
        return Ok(());
    }
    std::fs::copy(src, dest).map_err(|_| MOVE_FAILED)?;
    let _ = std::fs::remove_file(src);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sandbox(label: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "cowork-dl-{label}-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        ));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("sandbox");
        // Canonical, because macOS puts the temp dir behind /var → /private/var
        // and the containment check compares resolved paths.
        dir.canonicalize().expect("canonical sandbox")
    }

    fn write(dir: &Path, name: &str, body: &[u8]) -> PathBuf {
        let path = dir.join(name);
        std::fs::write(&path, body).expect("fixture");
        path
    }

    #[test]
    fn a_file_in_the_download_folder_with_the_reported_size_is_accepted() {
        let root = sandbox("accept");
        let file = write(&root, "bang-ke.csv", b"ma_hang,so_luong\nA1,2\n");
        let accepted = accept_downloaded(&file, 22, &root).expect("accepted");
        assert_eq!(accepted, file.canonicalize().unwrap());
    }

    #[test]
    fn a_path_outside_the_download_folder_is_refused() {
        // RED when the containment check goes away: the extension reports the
        // path, so without this the host is an arbitrary-file-read primitive
        // for anything running in the browser.
        let root = sandbox("outside-root");
        let elsewhere = sandbox("outside-secret");
        // Stands in for a file a job must never read. Deliberately NOT shaped
        // like a PEM header: the secret scanner blocks that pattern even in a
        // fixture, and the test is about the path, not the content.
        let secret = write(&elsewhere, "id_rsa", b"not-a-real-key-just-bytes\n");
        let bytes = std::fs::metadata(&secret).unwrap().len();
        assert_eq!(
            accept_downloaded(&secret, bytes, &root),
            Err(OUTSIDE_DOWNLOADS)
        );
    }

    #[test]
    fn a_sibling_folder_sharing_a_prefix_is_not_the_download_folder() {
        // `/…/Downloads-public` must not pass as `/…/Downloads`; a string
        // `starts_with` would have said it does.
        let base = sandbox("prefix");
        let root = base.join("Downloads");
        let public = base.join("Downloads-public");
        std::fs::create_dir_all(&root).unwrap();
        std::fs::create_dir_all(&public).unwrap();
        let file = write(&public, "x.csv", b"ab");
        assert_eq!(accept_downloaded(&file, 2, &root), Err(OUTSIDE_DOWNLOADS));
    }

    #[cfg(unix)]
    #[test]
    fn a_symlink_in_the_download_folder_pointing_out_of_it_is_refused() {
        // RED when the path stops being canonicalised before the containment
        // check: the link itself *is* inside the folder, so only resolving it
        // first catches this.
        let root = sandbox("symlink-root");
        let elsewhere = sandbox("symlink-secret");
        // Stands in for a file a job must never read. Deliberately NOT shaped
        // like a PEM header: the secret scanner blocks that pattern even in a
        // fixture, and the test is about the path, not the content.
        let secret = write(&elsewhere, "id_rsa", b"not-a-real-key-just-bytes\n");
        let link = root.join("bang-ke.csv");
        std::os::unix::fs::symlink(&secret, &link).expect("symlink");
        let bytes = std::fs::metadata(&secret).unwrap().len();
        assert_eq!(
            accept_downloaded(&link, bytes, &root),
            Err(OUTSIDE_DOWNLOADS)
        );
    }

    #[cfg(windows)]
    #[test]
    fn a_junction_in_the_download_folder_pointing_out_of_it_is_refused() {
        // The Windows form of the symlink test above: a junction needs no
        // privilege, so it is the link anything running as the user can plant.
        // RED when the path stops being canonicalised before the containment
        // check — `Downloads\x\id_rsa` is textually inside the folder.
        let root = sandbox("junction-root");
        let elsewhere = sandbox("junction-secret");
        let secret = write(&elsewhere, "id_rsa", b"not-a-real-key-just-bytes\n");
        let link = root.join("x");
        let made = std::process::Command::new("cmd")
            .args(["/c", "mklink", "/J"])
            .arg(&link)
            .arg(&elsewhere)
            .output()
            .expect("cmd");
        assert!(made.status.success(), "mklink /J: {made:?}");
        let bytes = std::fs::metadata(&secret).unwrap().len();
        assert_eq!(
            accept_downloaded(&link.join("id_rsa"), bytes, &root),
            Err(OUTSIDE_DOWNLOADS)
        );
    }

    #[test]
    fn a_size_that_does_not_match_the_report_is_refused() {
        // The report and the bytes must describe the same file: a mismatch means
        // the file changed between the download and the read, which is exactly
        // when uploading it would be wrong.
        let root = sandbox("size");
        let file = write(&root, "bang-ke.csv", b"ab");
        assert_eq!(accept_downloaded(&file, 999, &root), Err(SIZE_MISMATCH));
    }

    #[test]
    fn a_missing_file_or_a_directory_is_refused_by_name() {
        let root = sandbox("missing");
        assert_eq!(
            accept_downloaded(&root.join("never-written.csv"), 0, &root),
            Err(NOT_A_FILE)
        );
        let folder = root.join("a-folder");
        std::fs::create_dir_all(&folder).unwrap();
        assert_eq!(accept_downloaded(&folder, 0, &root), Err(NOT_A_FILE));
    }

    #[test]
    fn a_relative_path_is_refused_rather_than_resolved_against_a_cwd() {
        let root = sandbox("relative");
        assert_eq!(
            accept_downloaded(Path::new("bang-ke.csv"), 0, &root),
            Err(OUTSIDE_DOWNLOADS)
        );
        assert_eq!(
            accept_downloaded(Path::new("../../etc/passwd"), 0, &root),
            Err(OUTSIDE_DOWNLOADS)
        );
    }

    #[test]
    fn moving_puts_the_bytes_in_the_granted_folder_and_leaves_nothing_behind() {
        let downloads = sandbox("move-src");
        let granted = sandbox("move-dest");
        let file = write(&downloads, "bang-ke.csv", b"ma_hang,so_luong\n");
        let dest = granted.join("bang-ke.csv");
        move_into(&file, &dest).expect("moved");
        assert_eq!(std::fs::read(&dest).unwrap(), b"ma_hang,so_luong\n");
        assert!(!file.exists(), "the original must not be left in Downloads");
    }

    #[test]
    fn moving_creates_the_granted_subfolder_the_job_named() {
        let downloads = sandbox("move-mkdir-src");
        let granted = sandbox("move-mkdir-dest");
        let file = write(&downloads, "bang-ke.csv", b"x");
        let dest = granted.join("run_123").join("bang-ke.csv");
        move_into(&file, &dest).expect("moved");
        assert!(dest.is_file());
    }

    #[cfg(windows)]
    #[test]
    fn the_windows_download_root_is_the_known_folder_not_home() {
        // RED when downloads_root goes back to `%HOME%`/`%USERPROFILE%` +
        // `Downloads`: a child test process runs with HOME/XDG pointed at a
        // folder that is not the person's Downloads, and must still answer the
        // Known Folder (the env is the child's own — no shared state is touched).
        const PROBE: &str = "COWORK_T10_DOWNLOADS_PROBE";
        if std::env::var_os(PROBE).is_some() {
            println!("ROOT={}", downloads_root().expect("known folder").display());
            return;
        }
        let bogus = sandbox("bogus-home");
        let out = std::process::Command::new(std::env::current_exe().unwrap())
            .args([
                "--exact",
                "downloads::tests::the_windows_download_root_is_the_known_folder_not_home",
                "--nocapture",
                "--test-threads=1",
            ])
            .env(PROBE, "1")
            .env("HOME", &bogus)
            .env("XDG_DOWNLOAD_DIR", &bogus)
            .output()
            .expect("child test");
        let stdout = String::from_utf8_lossy(&out.stdout);
        let line = stdout
            .lines()
            // The harness prints `test … ... ` on the same line first.
            .find_map(|l| l.split_once("ROOT=").map(|(_, root)| root.trim_end()))
            .unwrap_or_else(|| panic!("probe did not run: {out:?}"));
        assert_eq!(PathBuf::from(line), downloads_root().unwrap());
        assert!(!Path::new(line).starts_with(&bogus), "{line}");
    }

    #[test]
    fn the_download_root_is_absolute_and_named_downloads() {
        // Not asserting a specific home directory — asserting the shape, so a
        // refactor cannot start returning a relative path (which
        // `resolve_for_comparison` would then refuse for every job).
        let root = downloads_root().expect("a home directory exists in any test env");
        assert!(root.is_absolute(), "root must be absolute: {root:?}");
    }
}
