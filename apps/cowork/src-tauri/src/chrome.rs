//! Starting Google Chrome — the one place this host launches a browser.
//!
//! Three callers, one launcher:
//!
//! * recording: bring the person's Chrome forward so the extension connects
//!   (`crate::recording::launch_chrome`), no URL;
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

/// The program and arguments for `launch` on this OS (pure, so it is tested).
///
/// macOS: `open -a "Google Chrome"` for the default profile (`open` hands a URL
/// to the running instance); `open -n` for an isolated one — `-n` starts a NEW
/// instance, which is what makes Chrome honour `--user-data-dir` while the
/// person's own Chrome is running (an instance already running on that directory
/// takes the URL over and the new one exits). `--user-data-dir` comes FIRST so a
/// relay can read it back out of `ps` (`crate::profiles`).
pub fn command_line(launch: &Launch) -> Result<(String, Vec<String>), &'static str> {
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
        args.extend(["-a".to_string(), "Google Chrome".to_string()]);
        if let Some(url) = &launch.url {
            args.push(url.clone());
        }
        if !flags.is_empty() {
            args.push("--args".into());
            args.extend(flags);
        }
        Ok(("open".into(), args))
    } else if cfg!(target_os = "windows") {
        // `start` through `cmd` re-parses its arguments: a URL with `&` in it
        // would be a second command. Until the Windows host lands (DE O-7), only
        // the argument-free launch recording needs is allowed there.
        if launch.url.is_some() || launch.user_data_dir.is_some() {
            return Err(CHROME_LAUNCH_UNSUPPORTED);
        }
        Ok((
            "cmd".into(),
            vec!["/C".into(), "start".into(), String::new(), "chrome".into()],
        ))
    } else {
        flags.extend(launch.url.iter().cloned());
        Ok(("google-chrome".into(), flags))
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

/// Launches Chrome. On Linux the browser is spawned and left running (its own
/// first instance does not return); elsewhere the launcher returns at once.
pub async fn launch(launch: Launch) -> Result<(), String> {
    tokio::task::spawn_blocking(move || launch_blocking(&launch))
        .await
        .map_err(|_| "join".to_string())?
}

fn launch_blocking(launch: &Launch) -> Result<(), String> {
    let (program, args) = command_line(launch).map_err(str::to_string)?;
    let mut command = std::process::Command::new(program);
    command
        .args(args)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null());
    if cfg!(not(any(target_os = "macos", target_os = "windows"))) {
        return command
            .spawn()
            .map(|_| ())
            .map_err(|err| err.kind().to_string());
    }
    let status = command.status().map_err(|err| err.kind().to_string())?;
    if status.success() {
        Ok(())
    } else {
        Err(format!("exit:{}", status.code().unwrap_or(-1)))
    }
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
        assert_eq!(command_line(&launch), Err("chrome_url_scheme"));
    }

    #[test]
    fn a_profile_path_with_a_control_character_is_refused() {
        let launch = Launch {
            user_data_dir: Some(PathBuf::from("/tmp/a\nb")),
            url: None,
        };
        assert_eq!(command_line(&launch), Err("chrome_profile_path"));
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
        let (program, args) = command_line(&launch).expect("launch");
        assert_eq!(program, "open");
        assert_eq!(args[0], "-n");
        let flags = args.iter().position(|a| a == "--args").expect("--args");
        assert_eq!(
            args[flags + 1],
            "--user-data-dir=/Users/an/Library/Application Support/x/p"
        );
        assert!(args[..flags].contains(&"https://portal.test/login".to_string()));
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn the_default_profile_opens_in_the_running_chrome() {
        let launch = Launch {
            user_data_dir: None,
            url: Some("https://portal.test/login".into()),
        };
        let (_, args) = command_line(&launch).expect("launch");
        assert_eq!(args, ["-a", "Google Chrome", "https://portal.test/login"]);
    }
}
