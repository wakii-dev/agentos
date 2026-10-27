//! Registers this binary as the browser extension's native-messaging host
//! (spec `cowork-windows` §Design 3 + 4, R-2, R-10, R-11, ADR-0083).
//!
//! One code path for every way the host gets registered: the NSIS installer
//! calls `cowork --register-native-host` (and `--unregister-native-host` on
//! uninstall), IT runs `cowork --register-native-host --machine` elevated, a
//! developer runs `scripts/cowork/install-native-host.sh`, and an installed
//! release build repairs drift on every start ([`self_heal`]). The installer
//! never writes registry values or JSON itself: NSIS writes files in the ANSI
//! codepage, which breaks a Vietnamese path, and two writers drift.
//!
//! What gets written, per browser (Chrome and Edge, R-12):
//!
//! * **Windows, per user** — the manifest in
//!   `%LOCALAPPDATA%\RAI Cowork\native-messaging\` and
//!   `HKCU\Software\{Google\Chrome,Microsoft\Edge}\NativeMessagingHosts\<host>`
//!   whose default value is the manifest path.
//! * **Windows, per machine (R-10)** — when
//!   `HKLM\SOFTWARE\Policies\…\NativeMessagingUserLevelHosts` is `0` for a
//!   browser, that browser ignores HKCU hosts, so the host goes to
//!   `HKLM\SOFTWARE\…\NativeMessagingHosts\<host>` with the manifest in
//!   `%ProgramData%\RAI Cowork\native-messaging\` — and NOT to HKCU. That needs
//!   an elevated process; without one the command exits
//!   [`EXIT_NEEDS_MACHINE`] with `needs_machine_registration`.
//! * **Windows, external extension (R-11)** — only for a browser whose channel
//!   has a store ID: `HKCU\Software\…\Extensions\<id>` with `update_url` = the
//!   store's update URL. A channel without a store item writes nothing, so no
//!   key points at an item that does not exist.
//! * **macOS** — the manifest in the per-user `NativeMessagingHosts` folder of
//!   Chrome and of Edge. No policy equivalent is known (OQ-11).
//!
//! Registry, folders, elevation and the channel's extension IDs are all
//! injected ([`Installer`]), so every rule above is tested without touching
//! the machine; the real Win32 backend lives in `native_install_windows.rs`.

use std::path::{Path, PathBuf};

use crate::native::NATIVE_HOST_NAME;
use crate::release_channel::{Browser, ExtensionId};

#[path = "native_install_store.rs"]
mod store;
pub use store::{
    Hive, MemoryRegistry, Registry, allowed_origins, is_installed_copy, macos_dir, manifest_json,
    store_id_in, this_machine, update_url,
};
use store::{
    external_key, host_key, policy_key, remove_empty_dir, remove_file, windows_manifests,
    write_manifest,
};

#[cfg(windows)]
#[path = "native_install_windows.rs"]
mod windows;
#[cfg(windows)]
pub use windows::WinRegistry;

/// `cowork --register-native-host [--machine]`.
pub const REGISTER_FLAG: &str = "--register-native-host";
/// `cowork --unregister-native-host [--machine]`.
pub const UNREGISTER_FLAG: &str = "--unregister-native-host";
/// Also handle the per-machine (HKLM) registration; requires elevation.
pub const MACHINE_FLAG: &str = "--machine";

/// Exit code: the policy requires HKLM and this process is not elevated
/// (R-10). The installer re-runs elevated; IT re-runs with `--machine`.
pub const EXIT_NEEDS_MACHINE: i32 = 3;
/// Exit code: any other failure (named on stderr).
pub const EXIT_FAILED: i32 = 1;

/// Folder under `%LOCALAPPDATA%` / `%ProgramData%` (= `productName`, which is
/// also the NSIS per-user install folder).
pub const PRODUCT_DIR: &str = "RAI Cowork";
const MANIFEST_DIR: &str = "native-messaging";
const POLICY_VALUE: &str = "NativeMessagingUserLevelHosts";
const DESCRIPTION: &str = "RAI Cowork host — native messaging bridge for the browser extension";

/// Why registration did not complete. `code()` is what stderr and the
/// device status carry.
#[derive(Debug, thiserror::Error)]
pub enum InstallError {
    #[error("needs_machine_registration: {}", browsers(.0))]
    NeedsMachine(Vec<Browser>),
    /// Unregistration could not remove these per-machine entries.
    #[error("needs_machine_registration: left behind {}", .0.join(", "))]
    MachineLeftBehind(Vec<String>),
    #[error("registry_{op}_failed: {key} (win32 error {code})")]
    Registry {
        op: &'static str,
        key: String,
        code: u32,
    },
    #[error("manifest_{op}_failed: {}: {source}", path.display())]
    Io {
        op: &'static str,
        path: PathBuf,
        source: std::io::Error,
    },
    #[error("exe_path_not_utf8: {}", .0.display())]
    ExePath(PathBuf),
    #[error("known_folder_failed: {0}")]
    KnownFolder(&'static str),
    #[error("machine_dir_security_failed: {} (win32 error {code})", path.display())]
    MachineDir { path: PathBuf, code: u32 },
    #[error("machine_dir_not_a_directory: {}", .0.display())]
    MachineDirNotADirectory(PathBuf),
    #[error("unsupported_platform")]
    Unsupported,
}

impl InstallError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::NeedsMachine(_) | Self::MachineLeftBehind(_) => "needs_machine_registration",
            Self::Registry { .. } => "registry_failed",
            Self::Io { .. } => "manifest_io_failed",
            Self::ExePath(_) => "exe_path_not_utf8",
            Self::KnownFolder(_) => "known_folder_failed",
            Self::MachineDir { .. } => "machine_dir_security_failed",
            Self::MachineDirNotADirectory(_) => "machine_dir_not_a_directory",
            Self::Unsupported => "unsupported_platform",
        }
    }

    pub fn exit_code(&self) -> i32 {
        match self {
            Self::NeedsMachine(_) | Self::MachineLeftBehind(_) => EXIT_NEEDS_MACHINE,
            _ => EXIT_FAILED,
        }
    }
}

fn browsers(list: &[Browser]) -> String {
    list.iter()
        .map(|b| b.as_str())
        .collect::<Vec<_>>()
        .join(",")
}

/// Where manifests go.
#[derive(Clone, Debug)]
pub enum Roots {
    /// `local_app_data` / `program_data` are the Known Folders themselves.
    Windows {
        local_app_data: PathBuf,
        program_data: PathBuf,
    },
    MacOs {
        home: PathBuf,
    },
}

/// One thing registration writes.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Action {
    File {
        path: PathBuf,
        contents: String,
    },
    Value {
        hive: Hive,
        key: String,
        name: Option<&'static str>,
        data: String,
    },
}

impl Action {
    fn is_machine(&self) -> bool {
        matches!(
            self,
            Self::Value {
                hive: Hive::LocalMachine,
                ..
            }
        )
    }
}

/// What registration would write: the user-scope actions, the machine-scope
/// actions, and the browsers whose policy demands the machine scope.
#[derive(Debug, Default)]
pub struct Plan {
    pub actions: Vec<Action>,
    pub machine_browsers: Vec<Browser>,
}

/// The outcome of [`Installer::heal`].
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Heal {
    /// User-scope state was re-written.
    pub repaired: bool,
    /// Machine-scope state differs; never repaired here (no elevation).
    pub machine_drift: bool,
}

const BROWSERS: [Browser; 2] = [Browser::Chrome, Browser::Edge];

/// Registration against injected registry, folders, elevation and channel.
pub struct Installer<R: Registry> {
    pub registry: R,
    pub roots: Roots,
    /// The binary the browser will launch.
    pub exe: PathBuf,
    pub elevated: bool,
    pub extension_ids: &'static [ExtensionId],
}

impl<R: Registry> Installer<R> {
    fn exe_str(&self) -> Result<&str, InstallError> {
        self.exe
            .to_str()
            .ok_or_else(|| InstallError::ExePath(self.exe.clone()))
    }

    /// The manifest file for `browser` in `dir`. Windows shares one file
    /// between the browsers while their origin lists agree (always, until a
    /// channel has per-browser store IDs); otherwise one file per browser.
    fn windows_manifest(&self, dir: &Path, browser: Browser) -> PathBuf {
        let shared = allowed_origins(self.extension_ids, Browser::Chrome)
            == allowed_origins(self.extension_ids, Browser::Edge);
        if shared {
            dir.join(format!("{NATIVE_HOST_NAME}.json"))
        } else {
            dir.join(format!("{NATIVE_HOST_NAME}.{}.json", browser.as_str()))
        }
    }

    /// What registration writes, reading the policy now.
    pub fn plan(&self) -> Result<Plan, InstallError> {
        let exe = self.exe_str()?;
        let mut plan = Plan::default();
        match &self.roots {
            Roots::MacOs { home } => {
                for browser in BROWSERS {
                    let contents = manifest_json(exe, allowed_origins(self.extension_ids, browser));
                    plan.actions.push(Action::File {
                        path: macos_dir(home, browser).join(format!("{NATIVE_HOST_NAME}.json")),
                        contents,
                    });
                }
            }
            Roots::Windows {
                local_app_data,
                program_data,
            } => {
                for browser in BROWSERS {
                    let machine = self.registry.get_dword(
                        Hive::LocalMachine,
                        &policy_key(browser),
                        POLICY_VALUE,
                    )? == Some(0);
                    let (hive, base) = if machine {
                        plan.machine_browsers.push(browser);
                        (Hive::LocalMachine, program_data)
                    } else {
                        (Hive::CurrentUser, local_app_data)
                    };
                    let dir = base.join(PRODUCT_DIR).join(MANIFEST_DIR);
                    let path = self.windows_manifest(&dir, browser);
                    let file = Action::File {
                        path: path.clone(),
                        contents: manifest_json(exe, allowed_origins(self.extension_ids, browser)),
                    };
                    if !plan.actions.contains(&file) {
                        plan.actions.push(file);
                    }
                    plan.actions.push(Action::Value {
                        hive,
                        key: host_key(browser),
                        name: None,
                        data: path.to_string_lossy().into_owned(),
                    });
                    if let Some(id) = store_id_in(self.extension_ids, browser) {
                        plan.actions.push(Action::Value {
                            hive: Hive::CurrentUser,
                            key: external_key(browser, id),
                            name: Some("update_url"),
                            data: update_url(browser).to_string(),
                        });
                    }
                }
            }
        }
        Ok(plan)
    }

    /// A machine-scope file is one under `%ProgramData%`.
    fn is_machine_action(&self, action: &Action) -> bool {
        match (action, &self.roots) {
            (Action::File { path, .. }, Roots::Windows { program_data, .. }) => {
                path.starts_with(program_data)
            }
            _ => action.is_machine(),
        }
    }

    fn apply(&self, action: &Action) -> Result<(), InstallError> {
        match action {
            Action::File { path, contents } => {
                write_manifest(&self.registry, &self.roots, path, contents)
            }
            Action::Value {
                hive,
                key,
                name,
                data,
            } => self.registry.set_string(*hive, key, *name, data),
        }
    }

    fn matches(&self, action: &Action) -> Result<bool, InstallError> {
        Ok(match action {
            Action::File { path, contents } => {
                std::fs::read(path).is_ok_and(|bytes| bytes == contents.as_bytes())
            }
            Action::Value {
                hive,
                key,
                name,
                data,
            } => self.registry.get_string(*hive, key, *name)?.as_deref() == Some(data),
        })
    }

    /// `--register-native-host [--machine]`. User-scope entries are written
    /// even when the machine scope cannot be, so a browser without the policy
    /// works either way; a missing machine scope without elevation (or
    /// `--machine` without elevation) is `NeedsMachine` (exit 3).
    pub fn register(&self, machine: bool) -> Result<Plan, InstallError> {
        let plan = self.plan()?;
        let mut machine_missing = false;
        for action in &plan.actions {
            if !self.is_machine_action(action) || self.elevated {
                self.apply(action)?;
            } else if !self.matches(action)? {
                machine_missing = true;
            }
        }
        // Not elevated: fine only if an elevated run (the installer's UAC
        // re-run, or IT) already wrote exactly this machine scope.
        if !self.elevated && (machine || machine_missing) {
            return Err(InstallError::NeedsMachine(plan.machine_browsers));
        }
        Ok(plan)
    }

    /// Startup repair: re-writes drifted user-scope entries; machine-scope
    /// drift is only reported (this never elevates).
    pub fn heal(&self) -> Result<Heal, InstallError> {
        let plan = self.plan()?;
        let mut heal = Heal::default();
        for action in &plan.actions {
            if self.matches(action)? {
                continue;
            }
            if self.is_machine_action(action) {
                heal.machine_drift = true;
            } else {
                self.apply(action)?;
                heal.repaired = true;
            }
        }
        Ok(heal)
    }

    /// `--unregister-native-host [--machine]`: removes everything
    /// registration could have written; HKLM and `%ProgramData%` only when
    /// elevated, and what stays is reported.
    pub fn unregister(&self, machine: bool) -> Result<(), InstallError> {
        let mut left_behind = Vec::new();
        match &self.roots {
            Roots::MacOs { home } => {
                for browser in BROWSERS {
                    remove_file(
                        &macos_dir(home, browser).join(format!("{NATIVE_HOST_NAME}.json")),
                    )?;
                }
            }
            Roots::Windows {
                local_app_data,
                program_data,
            } => {
                let user_dir = local_app_data.join(PRODUCT_DIR).join(MANIFEST_DIR);
                let machine_dir = program_data.join(PRODUCT_DIR).join(MANIFEST_DIR);
                for browser in BROWSERS {
                    self.registry
                        .delete_key(Hive::CurrentUser, &host_key(browser))?;
                    if let Some(id) = store_id_in(self.extension_ids, browser) {
                        self.registry
                            .delete_key(Hive::CurrentUser, &external_key(browser, id))?;
                    }
                    if self.elevated {
                        self.registry
                            .delete_key(Hive::LocalMachine, &host_key(browser))?;
                    } else if self
                        .registry
                        .get_string(Hive::LocalMachine, &host_key(browser), None)?
                        .is_some()
                    {
                        left_behind.push(format!(r"HKLM\{}", host_key(browser)));
                    }
                }
                for path in windows_manifests(&user_dir) {
                    remove_file(&path)?;
                }
                remove_empty_dir(&user_dir);
                for path in windows_manifests(&machine_dir) {
                    if self.elevated {
                        remove_file(&path)?;
                    } else if path.exists() {
                        left_behind.push(path.display().to_string());
                    }
                }
                if self.elevated {
                    remove_empty_dir(&machine_dir);
                }
            }
        }
        if !left_behind.is_empty() {
            return Err(InstallError::MachineLeftBehind(left_behind));
        }
        if machine && !self.elevated {
            return Err(InstallError::NeedsMachine(Vec::new()));
        }
        Ok(())
    }
}

/// Handles the registration flags. `None` = not a registration invocation;
/// `Some(code)` = the process exit code.
pub fn cli(args: &[String]) -> Option<i32> {
    let register = args.iter().any(|a| a == REGISTER_FLAG);
    let unregister = args.iter().any(|a| a == UNREGISTER_FLAG);
    if !register && !unregister {
        return None;
    }
    let machine = args.iter().any(|a| a == MACHINE_FLAG);
    let result = this_machine().and_then(|installer| {
        if register {
            installer.register(machine).map(|plan| {
                format!(
                    "registered machine_browsers=[{}]",
                    browsers(&plan.machine_browsers)
                )
            })
        } else {
            installer
                .unregister(machine)
                .map(|_| "unregistered".to_string())
        }
    });
    Some(match result {
        Ok(summary) => {
            println!("agentos_cowork_native {summary}");
            0
        }
        Err(err) => {
            eprintln!("agentos_cowork_native {err}");
            err.exit_code()
        }
    })
}

/// Startup self-heal (release builds of an installed copy only). Drift of the
/// machine scope goes to `DeviceStatus.last_error`; nothing elevates.
pub fn self_heal(device: &crate::runtime::DeviceRuntime) {
    crate::extension_setup::heal_on_start(); // ~/RAI/Extension (spec cowork-extension-assist D-6)
    #[cfg(not(debug_assertions))]
    {
        let installer = match this_machine() {
            Ok(installer) => installer,
            Err(err) => {
                eprintln!("agentos_cowork_native heal_failed={}", err.code());
                return;
            }
        };
        if !is_installed_copy(&installer.exe, &installer.roots) {
            return;
        }
        match installer.heal() {
            Ok(heal) => {
                if heal.repaired {
                    eprintln!("agentos_cowork_native host_repaired");
                }
                if heal.machine_drift {
                    device.set_error(Some("native_host_machine_drift".to_string()));
                }
            }
            Err(err) => {
                eprintln!("agentos_cowork_native heal_failed={}", err.code());
                device.set_error(Some(format!("native_host_{}", err.code())));
            }
        }
    }
    #[cfg(debug_assertions)]
    let _ = device;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn store_id_in_agrees_with_the_channel() {
        for browser in BROWSERS {
            assert_eq!(
                store_id_in(crate::release_channel::EXTENSION_IDS, browser),
                crate::release_channel::store_id(browser)
            );
        }
    }

    #[test]
    fn keys_are_the_documented_paths() {
        assert_eq!(
            host_key(Browser::Edge),
            r"SOFTWARE\Microsoft\Edge\NativeMessagingHosts\vn.frt.raicowork.host"
        );
        assert_eq!(
            policy_key(Browser::Chrome),
            r"SOFTWARE\Policies\Google\Chrome"
        );
        assert_eq!(
            external_key(Browser::Chrome, "x"),
            r"SOFTWARE\Google\Chrome\Extensions\x"
        );
    }

    #[test]
    fn installed_copy_is_recognised_only_inside_the_install_dir() {
        let roots = Roots::Windows {
            local_app_data: PathBuf::from(r"C:\Users\a\AppData\Local"),
            program_data: PathBuf::from(r"C:\ProgramData"),
        };
        let mac = Roots::MacOs {
            home: PathBuf::from("/Users/a"),
        };
        assert!(is_installed_copy(
            Path::new("/Applications/RAI Cowork.app/Contents/MacOS/cowork"),
            &mac
        ));
        assert!(is_installed_copy(
            Path::new("/Users/a/Applications/RAI Cowork.app/Contents/MacOS/cowork"),
            &mac
        ));
        assert!(!is_installed_copy(
            Path::new("/Users/a/src/target/debug/cowork"),
            &mac
        ));
        #[cfg(windows)]
        {
            assert!(is_installed_copy(
                Path::new(r"C:\Users\a\AppData\Local\RAI Cowork\cowork.exe"),
                &roots
            ));
            assert!(!is_installed_copy(
                Path::new(r"C:\build\target\debug\cowork.exe"),
                &roots
            ));
        }
        let _ = roots;
    }
}
