//! Which browser launched this bridge process (R-12, the `bridge.hello` frame).
//!
//! The Chrome ⇄ extension envelope does not say which browser it comes from,
//! and changing it would touch a contract both sides own. The bridge process
//! can tell on its own, though: it is a child of the browser that launched it
//! as a native host. So it walks its parent chain — at most [`MAX_DEPTH`]
//! levels, because Chrome may start the host through `cmd.exe` on Windows
//! (unverified, so a direct parent is not assumed) — and names the first
//! ancestor it recognises.
//!
//! Anything it does not recognise is `None` ("unknown"), never a guess: the
//! caller falls back to the release channel's browser order.

use crate::release_channel::Browser;

/// Ancestors examined, starting with the direct parent.
pub const MAX_DEPTH: usize = 3;

/// One process as the walk needs it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProcessInfo {
    /// Executable name or full path.
    pub exe: String,
    /// Parent process id, when the OS reports one.
    pub parent: Option<u32>,
}

/// The browser this process was launched by, if it is one this host knows.
pub fn detect() -> Option<Browser> {
    platform::detect()
}

/// Recognises a browser from an executable name or path, on any OS.
///
/// Windows: `chrome.exe` / `msedge.exe` (case-insensitive). macOS: the bundle
/// executables `Google Chrome…` / `Microsoft Edge…` (which also covers the
/// Beta/Canary/Dev channels of the same browser).
pub fn classify(exe: &str) -> Option<Browser> {
    let name = exe.rsplit(['/', '\\']).next().unwrap_or(exe);
    if name.eq_ignore_ascii_case("chrome.exe") || name.starts_with("Google Chrome") {
        Some(Browser::Chrome)
    } else if name.eq_ignore_ascii_case("msedge.exe") || name.starts_with("Microsoft Edge") {
        Some(Browser::Edge)
    } else {
        None
    }
}

/// Walks up from `parent` (the direct parent of this process) through at most
/// [`MAX_DEPTH`] processes and returns the first browser found.
pub fn walk(parent: u32, lookup: impl Fn(u32) -> Option<ProcessInfo>) -> Option<Browser> {
    let mut pid = parent;
    for _ in 0..MAX_DEPTH {
        // pid 0 is no process (Windows: System Idle; macOS: kernel_task).
        if pid == 0 {
            return None;
        }
        let info = lookup(pid)?;
        if let Some(browser) = classify(&info.exe) {
            return Some(browser);
        }
        pid = info.parent?;
    }
    None
}

#[cfg(windows)]
mod platform {
    use super::{ProcessInfo, walk};
    use crate::release_channel::Browser;
    use std::collections::HashMap;
    use windows_sys::Win32::Foundation::{CloseHandle, INVALID_HANDLE_VALUE};
    use windows_sys::Win32::System::Diagnostics::ToolHelp::{
        CreateToolhelp32Snapshot, PROCESSENTRY32W, Process32FirstW, Process32NextW,
        TH32CS_SNAPPROCESS,
    };
    use windows_sys::Win32::System::Threading::GetCurrentProcessId;

    pub(super) fn detect() -> Option<Browser> {
        let table = snapshot()?;
        // SAFETY: no preconditions.
        let me = unsafe { GetCurrentProcessId() };
        let parent = table.get(&me)?.parent?;
        walk(parent, |pid| table.get(&pid).cloned())
    }

    /// One Toolhelp snapshot of every process: pid → (exe, parent).
    fn snapshot() -> Option<HashMap<u32, ProcessInfo>> {
        // SAFETY: the snapshot handle is closed below; PROCESSENTRY32W is sized
        // through `dwSize` as the API requires.
        unsafe {
            let handle = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
            if handle == INVALID_HANDLE_VALUE || handle.is_null() {
                return None;
            }
            let mut table = HashMap::new();
            let mut entry: PROCESSENTRY32W = std::mem::zeroed();
            entry.dwSize = std::mem::size_of::<PROCESSENTRY32W>() as u32;
            let mut more = Process32FirstW(handle, &mut entry) != 0;
            while more {
                let len = entry
                    .szExeFile
                    .iter()
                    .position(|c| *c == 0)
                    .unwrap_or(entry.szExeFile.len());
                table.insert(
                    entry.th32ProcessID,
                    ProcessInfo {
                        exe: String::from_utf16_lossy(&entry.szExeFile[..len]),
                        parent: Some(entry.th32ParentProcessID),
                    },
                );
                more = Process32NextW(handle, &mut entry) != 0;
            }
            CloseHandle(handle);
            Some(table)
        }
    }
}

#[cfg(target_os = "macos")]
mod platform {
    use super::{ProcessInfo, walk};
    use crate::release_channel::Browser;

    pub(super) fn detect() -> Option<Browser> {
        // SAFETY: no preconditions.
        let parent = unsafe { libc::getppid() };
        walk(u32::try_from(parent).ok()?, lookup)
    }

    fn lookup(pid: u32) -> Option<ProcessInfo> {
        let pid = libc::c_int::try_from(pid).ok()?;
        let mut path = vec![0u8; libc::PROC_PIDPATHINFO_MAXSIZE as usize];
        // SAFETY: both buffers are owned here and passed with their real sizes.
        unsafe {
            let len = libc::proc_pidpath(pid, path.as_mut_ptr().cast(), path.len() as u32);
            if len <= 0 {
                return None;
            }
            path.truncate(len as usize);
            let mut info: libc::proc_bsdinfo = std::mem::zeroed();
            let size = std::mem::size_of::<libc::proc_bsdinfo>() as libc::c_int;
            let read = libc::proc_pidinfo(
                pid,
                libc::PROC_PIDTBSDINFO,
                0,
                (&mut info as *mut libc::proc_bsdinfo).cast(),
                size,
            );
            Some(ProcessInfo {
                exe: String::from_utf8_lossy(&path).into_owned(),
                parent: (read == size).then_some(info.pbi_ppid),
            })
        }
    }
}

#[cfg(not(any(windows, target_os = "macos")))]
mod platform {
    use crate::release_channel::Browser;

    /// No browser detection on this OS: `unknown`, and the caller falls back
    /// to the channel's browser order.
    pub(super) fn detect() -> Option<Browser> {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;

    #[test]
    fn browsers_are_recognised_by_their_own_executable_only() {
        for (exe, expected) in [
            (
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                Some(Browser::Chrome),
            ),
            ("CHROME.EXE", Some(Browser::Chrome)),
            (
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                Some(Browser::Edge),
            ),
            (
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                Some(Browser::Chrome),
            ),
            (
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                Some(Browser::Edge),
            ),
            // Never a guess: a lookalike, another Chromium or a shell is unknown.
            (r"C:\Windows\System32\cmd.exe", None),
            ("chromium", None),
            ("brave.exe", None),
            ("notchrome.exe", None),
            ("/usr/bin/cargo", None),
        ] {
            assert_eq!(classify(exe), expected, "{exe}");
        }
    }

    fn table(rows: &[(u32, &str, u32)]) -> HashMap<u32, ProcessInfo> {
        rows.iter()
            .map(|(pid, exe, parent)| {
                (
                    *pid,
                    ProcessInfo {
                        exe: exe.to_string(),
                        parent: Some(*parent),
                    },
                )
            })
            .collect()
    }

    #[test]
    fn the_walk_looks_through_a_shell_but_no_further_than_three_levels() {
        // Chrome → cmd.exe → bridge: found at depth 2.
        let chain = table(&[
            (20, "cmd.exe", 10),
            (10, "chrome.exe", 1),
            (1, "explorer.exe", 0),
        ]);
        assert_eq!(
            walk(20, |pid| chain.get(&pid).cloned()),
            Some(Browser::Chrome)
        );
        // Edge three levels up is still found.
        let chain = table(&[(30, "a.exe", 20), (20, "b.exe", 10), (10, "msedge.exe", 1)]);
        assert_eq!(
            walk(30, |pid| chain.get(&pid).cloned()),
            Some(Browser::Edge)
        );
        // RED when MAX_DEPTH is lifted: a browser four levels up launched
        // something else, not this host.
        let chain = table(&[
            (40, "a.exe", 30),
            (30, "b.exe", 20),
            (20, "c.exe", 10),
            (10, "chrome.exe", 1),
        ]);
        assert_eq!(walk(40, |pid| chain.get(&pid).cloned()), None);
    }

    #[test]
    fn a_broken_chain_is_unknown_not_a_guess() {
        let chain = table(&[(20, "cmd.exe", 99)]);
        assert_eq!(walk(20, |pid| chain.get(&pid).cloned()), None);
        assert_eq!(walk(0, |_| panic!("pid 0 is never looked up")), None);
        // A cycle ends at the depth bound.
        let chain = table(&[(5, "a.exe", 6), (6, "b.exe", 5)]);
        assert_eq!(walk(5, |pid| chain.get(&pid).cloned()), None);
    }
}
