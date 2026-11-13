//! Starting a browser — the one place this host launches one.
//!
//! Three callers, one launcher ([`open`]):
//!
//! * recording: bring the person's browser forward so the extension connects
//!   ([`crate::recording::launch_browser`]: Chrome or Edge, the one the bridge
//!   last named first — spec cowork-windows R-12), no URL;
//! * `open_login` in the **default** profile: the sign-in page in the person's
//!   normal Chrome window (spec teach-recorded-workflow-e2e R-20c);
//! * an **isolated** profile: a separate Chrome instance on its own
//!   `--user-data-dir` (R-20b), optionally at a URL.
//!
//! A plain OS launch, not `tauri_plugin_opener`: the opener opens a URL with the
//! SYSTEM default browser, which need not be Chrome, and cannot pass a profile.
//! The URL is validated by the caller (http/https, on the job's allowlisted
//! origin) — this module only refuses a non-web scheme a second time, because
//! it is the last stop before a process is spawned.

use std::path::{Path, PathBuf};

use crate::release_channel::Browser;

/// What to launch.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Launch {
    /// `Some` ⇒ an isolated profile in this directory (Chrome's `--user-data-dir`).
    pub user_data_dir: Option<PathBuf>,
    /// `Some` ⇒ open this http(s) URL.
    pub url: Option<String>,
}

/// `launch` failed: why, as a stable code.
pub const CHROME_LAUNCH_UNSUPPORTED: &str = "chrome_launch_unsupported";

/// The launch failure when none of the candidate browsers is installed.
pub const BROWSER_NOT_INSTALLED: &str = "browser_not_installed";

/// Why one browser could not be opened.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum LaunchError {
    /// Not on this machine: a caller with a fallback tries the next browser.
    NotInstalled,
    /// Installed (or refused before spawning) but the launch failed: stop, with
    /// the reason.
    Failed(String),
}

/// The program and arguments that open `browser` as `launch` says, on this OS
/// (pure, so it is tested).
///
/// macOS: `open -a <app>` for the default profile (`open` hands a URL to the
/// running instance, and exits non-zero when Launch Services knows no such
/// application); `open -n` for an isolated one — `-n` starts a NEW instance,
/// which is what makes Chrome honour `--user-data-dir` while the person's own
/// Chrome is running (an instance already running on that directory takes the
/// URL over and the new one exits). `--user-data-dir` comes FIRST so a relay can
/// read it back out of `ps` (`crate::profiles`).
///
/// Windows: the browser's own executable name, resolved through `App Paths` and
/// started directly by [`open`] — no `cmd /C start`, so no console flashes and
/// nothing re-parses the arguments. Isolated profiles and URLs stay refused
/// there: the relay cannot read its parent's command line on Windows yet
/// (`crate::profiles::launcher_user_data_dir`), so an isolated Chrome's relay
/// would register as the person's default profile.
pub fn command_line(
    browser: Browser,
    launch: &Launch,
) -> Result<(String, Vec<String>), &'static str> {
    if launch
        .url
        .as_deref()
        .is_some_and(|url| !crate::jobs::is_navigable_url(url))
    {
        return Err("chrome_url_scheme");
    }
    let mut flags: Vec<String> = Vec::new();
    if let Some(dir) = &launch.user_data_dir {
        flags.push(format!("--user-data-dir={}", path_arg(dir)?));
        flags.push("--no-first-run".into());
        flags.push("--no-default-browser-check".into());
    }
    if cfg!(target_os = "macos") {
        let mut args: Vec<String> = Vec::new();
        if launch.user_data_dir.is_some() {
            args.push("-n".into());
        }
        let app = match browser {
            Browser::Chrome => "Google Chrome",
            Browser::Edge => "Microsoft Edge",
        };
        args.extend(["-a".to_string(), app.to_string()]);
        if let Some(url) = &launch.url {
            args.push(url.clone());
        }
        if !flags.is_empty() {
            args.push("--args".into());
            args.extend(flags);
        }
        Ok(("open".into(), args))
    } else if cfg!(target_os = "windows") {
        if launch.url.is_some() || launch.user_data_dir.is_some() {
            return Err(CHROME_LAUNCH_UNSUPPORTED);
        }
        let exe = match browser {
            Browser::Chrome => "chrome.exe",
            Browser::Edge => "msedge.exe",
        };
        Ok((exe.into(), Vec::new()))
    } else {
        let launcher = match browser {
            Browser::Chrome => "google-chrome",
            Browser::Edge => "microsoft-edge",
        };
        flags.extend(launch.url.iter().cloned());
        Ok((launcher.into(), flags))
    }
}

/// A directory as one argument, refusing a newline (it would split a `ps` line).
fn path_arg(dir: &Path) -> Result<String, &'static str> {
    let text = dir.to_str().ok_or("chrome_profile_path")?;
    if text.chars().any(char::is_control) {
        return Err("chrome_profile_path");
    }
    Ok(text.to_string())
}

/// The program and arguments that open `browser`'s own extensions page (spec
/// cowork-extension-assist D-2). The page is a constant of this host, never a
/// URL a caller names — which is why it does not go through [`command_line`],
/// whose rule (web schemes only) stays as it is.
///
/// macOS: `open -a <app> chrome://extensions` (checked 2026-10-27: Chrome opens
/// the page). Windows: the browser's executable with the page as its argument
/// (unverified; a failure leaves the in-app steps to the person).
pub fn extensions_page_command(browser: Browser) -> (String, Vec<String>) {
    let page = match browser {
        Browser::Chrome => "chrome://extensions",
        Browser::Edge => "edge://extensions",
    };
    if cfg!(target_os = "macos") {
        let app = match browser {
            Browser::Chrome => "Google Chrome",
            Browser::Edge => "Microsoft Edge",
        };
        ("open".into(), vec!["-a".into(), app.into(), page.into()])
    } else if cfg!(target_os = "windows") {
        let exe = match browser {
            Browser::Chrome => "chrome.exe",
            Browser::Edge => "msedge.exe",
        };
        (exe.into(), vec![page.into()])
    } else {
        let launcher = match browser {
            Browser::Chrome => "google-chrome",
            Browser::Edge => "microsoft-edge",
        };
        (launcher.into(), vec![page.into()])
    }
}

/// Opens `browser`'s extensions page through the one launcher ([`spawn`]).
pub fn open_extensions_page(browser: Browser) -> Result<(), LaunchError> {
    let (program, args) = extensions_page_command(browser);
    spawn(&program, &args)
}

/// Launches Chrome as `launch` says (the profile callers). Not installed ⇒
/// [`BROWSER_NOT_INSTALLED`].
pub async fn launch(launch: Launch) -> Result<(), String> {
    tokio::task::spawn_blocking(move || open(Browser::Chrome, &launch))
        .await
        .map_err(|_| "join".to_string())?
        .map_err(|err| match err {
            LaunchError::NotInstalled => BROWSER_NOT_INSTALLED.to_string(),
            LaunchError::Failed(reason) => reason,
        })
}

/// Opens `browser` as `launch` says — the ONE place a browser process is
/// started. Blocking (macOS `open` waits for Launch Services); on Linux and
/// Windows the browser is spawned and left running.
pub fn open(browser: Browser, launch: &Launch) -> Result<(), LaunchError> {
    let (program, args) =
        command_line(browser, launch).map_err(|why| LaunchError::Failed(why.into()))?;
    spawn(&program, &args)
}

/// macOS: `open`, which exits non-zero when the application is unknown — the
/// "not installed" answer.
#[cfg(target_os = "macos")]
fn spawn(program: &str, args: &[String]) -> Result<(), LaunchError> {
    let status = quiet(&mut std::process::Command::new(program))
        .args(args)
        .status()
        .map_err(|err| LaunchError::Failed(err.kind().to_string()))?;
    if status.success() {
        Ok(())
    } else {
        Err(LaunchError::NotInstalled)
    }
}

/// Windows: the executable `App Paths` registers, started directly with
/// `CREATE_NO_WINDOW`. Not registered, or registered at a file that is gone
/// (uninstalled) ⇒ not installed.
#[cfg(windows)]
fn spawn(exe: &str, args: &[String]) -> Result<(), LaunchError> {
    use std::os::windows::process::CommandExt as _;
    use windows_sys::Win32::System::Threading::CREATE_NO_WINDOW;
    let path = app_path(exe).ok_or(LaunchError::NotInstalled)?;
    quiet(&mut std::process::Command::new(path))
        .args(args)
        .creation_flags(CREATE_NO_WINDOW)
        .spawn()
        .map(drop)
        .map_err(|err| LaunchError::Failed(err.kind().to_string()))
}

/// Elsewhere: the launcher on `PATH`, spawned and left running; absent ⇒ not
/// installed.
#[cfg(not(any(target_os = "macos", windows)))]
fn spawn(program: &str, args: &[String]) -> Result<(), LaunchError> {
    match quiet(&mut std::process::Command::new(program))
        .args(args)
        .spawn()
    {
        Ok(_) => Ok(()),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => Err(LaunchError::NotInstalled),
        Err(err) => Err(LaunchError::Failed(err.kind().to_string())),
    }
}

/// No stdio is inherited: the browser is not this host's child to talk to.
fn quiet(command: &mut std::process::Command) -> &mut std::process::Command {
    command
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
}

/// `HKCU` then `HKLM` `…\CurrentVersion\App Paths\<exe>` (default value), when
/// it names an existing file.
#[cfg(windows)]
fn app_path(exe: &str) -> Option<std::path::PathBuf> {
    use std::os::windows::ffi::OsStringExt as _;
    use windows_sys::Win32::System::Registry::{
        HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, RRF_RT_REG_SZ, RegGetValueW,
    };
    let key: Vec<u16> = format!(r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}")
        .encode_utf16()
        .chain([0])
        .collect();
    for hive in [HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE] {
        let mut bytes = 0u32;
        let get = |data: *mut core::ffi::c_void, bytes: &mut u32| {
            // SAFETY: `key` is NUL-terminated; `data` is null (size query) or a
            // buffer of `bytes` bytes; a null value name reads the default.
            unsafe {
                RegGetValueW(
                    hive,
                    key.as_ptr(),
                    std::ptr::null(),
                    RRF_RT_REG_SZ,
                    std::ptr::null_mut(),
                    data,
                    bytes,
                )
            }
        };
        if get(std::ptr::null_mut(), &mut bytes) != 0 || bytes < 2 {
            continue;
        }
        let mut buffer = vec![0u16; (bytes as usize).div_ceil(2)];
        if get(buffer.as_mut_ptr().cast(), &mut bytes) != 0 {
            continue;
        }
        let len = buffer.iter().position(|&c| c == 0).unwrap_or(buffer.len());
        let path = std::path::PathBuf::from(std::ffi::OsString::from_wide(&buffer[..len]));
        if path.is_file() {
            return Some(path);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_non_web_url_is_refused_before_anything_is_spawned() {
        let launch = Launch {
            user_data_dir: None,
            url: Some("javascript:alert(1)".into()),
        };
        assert_eq!(
            command_line(Browser::Chrome, &launch),
            Err("chrome_url_scheme")
        );
    }

    #[test]
    fn a_profile_path_with_a_control_character_is_refused() {
        let launch = Launch {
            user_data_dir: Some(PathBuf::from("/tmp/a\nb")),
            url: None,
        };
        assert_eq!(
            command_line(Browser::Chrome, &launch),
            Err("chrome_profile_path")
        );
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn an_isolated_profile_is_a_new_instance_with_its_directory_first() {
        // RED when `-n` goes: `open` would hand the URL to the person's running
        // Chrome and the isolated directory would be ignored — the row would
        // sign in inside the default profile.
        let launch = Launch {
            user_data_dir: Some(PathBuf::from("/Users/an/Library/Application Support/x/p")),
            url: Some("https://portal.test/login".into()),
        };
        let (program, args) = command_line(Browser::Chrome, &launch).expect("launch");
        assert_eq!(program, "open");
        assert_eq!(args[0], "-n");
        let flags = args.iter().position(|a| a == "--args").expect("--args");
        assert_eq!(
            args[flags + 1],
            "--user-data-dir=/Users/an/Library/Application Support/x/p"
        );
        assert!(args[..flags].contains(&"https://portal.test/login".to_string()));
    }

    #[test]
    fn the_extensions_page_is_each_browser_s_own_constant() {
        // RED when the page drifts from the browser: Edge would be asked for a
        // chrome:// page it does not serve.
        let (_, chrome) = extensions_page_command(Browser::Chrome);
        let (_, edge) = extensions_page_command(Browser::Edge);
        assert_eq!(
            chrome.last().map(String::as_str),
            Some("chrome://extensions")
        );
        assert_eq!(edge.last().map(String::as_str), Some("edge://extensions"));
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn the_extensions_page_opens_in_the_running_browser_on_macos() {
        let (program, args) = extensions_page_command(Browser::Edge);
        assert_eq!(program, "open");
        assert_eq!(args, ["-a", "Microsoft Edge", "edge://extensions"]);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn the_default_profile_opens_in_the_running_chrome() {
        let launch = Launch {
            user_data_dir: None,
            url: Some("https://portal.test/login".into()),
        };
        let (_, args) = command_line(Browser::Chrome, &launch).expect("launch");
        assert_eq!(args, ["-a", "Google Chrome", "https://portal.test/login"]);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn edge_is_opened_by_its_own_application_name() {
        // R-12 through the one launcher: RED when the browser is ignored and
        // every launch opens Chrome.
        let (program, args) = command_line(Browser::Edge, &Launch::default()).expect("launch");
        assert_eq!(program, "open");
        assert_eq!(args, ["-a", "Microsoft Edge"]);
    }

    #[cfg(windows)]
    #[test]
    fn windows_starts_the_browser_executable_directly_never_through_cmd() {
        // RED when the launch goes back to `cmd /C start`: a console flashes and
        // `cmd` re-parses the arguments.
        for (browser, exe) in [
            (Browser::Chrome, "chrome.exe"),
            (Browser::Edge, "msedge.exe"),
        ] {
            let (program, args) = command_line(browser, &Launch::default()).expect("launch");
            assert_eq!((program.as_str(), args.len()), (exe, 0));
        }
        // An isolated profile's relay cannot be placed on Windows yet.
        let isolated = Launch {
            user_data_dir: Some(PathBuf::from(r"C:\p")),
            url: None,
        };
        assert_eq!(
            command_line(Browser::Chrome, &isolated),
            Err(CHROME_LAUNCH_UNSUPPORTED)
        );
    }
}
