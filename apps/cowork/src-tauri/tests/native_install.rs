//! Native-host registration (spec `cowork-windows` R-2, R-10, R-11; T-8):
//! every rule against an in-memory registry and a throwaway folder, plus —
//! on Windows — the real registry under a throwaway HKCU root.

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};

use cowork::native_install::{
    Action, EXIT_NEEDS_MACHINE, Hive, InstallError, Installer, MemoryRegistry, Registry, Roots,
    allowed_origins, update_url,
};
use cowork::release_channel::{Browser, EXTENSION_IDS, ExtensionId, IdSource};

const CHROME_HOST: &str = r"SOFTWARE\Google\Chrome\NativeMessagingHosts\vn.frt.raicowork.host";
const EDGE_HOST: &str = r"SOFTWARE\Microsoft\Edge\NativeMessagingHosts\vn.frt.raicowork.host";
const CHROME_POLICY: &str = r"SOFTWARE\Policies\Google\Chrome";
const EDGE_POLICY: &str = r"SOFTWARE\Policies\Microsoft\Edge";
const POLICY: &str = "NativeMessagingUserLevelHosts";

const UNPACKED: &str = "ljgmklfooocbibfinifilbonbheiopkh";
const CHROME_STORE: &str = "abcdefghijklmnopabcdefghijklmnop";
const EDGE_STORE: &str = "ponmlkjihgfedcbaponmlkjihgfedcba";

/// A channel with store items in both browsers (no real channel has one yet —
/// AD-2 — so R-11 is proven with this injected one).
static STORE_CHANNEL: [ExtensionId; 3] = [
    ExtensionId {
        id: CHROME_STORE,
        browser: Some(Browser::Chrome),
        source: IdSource::Store,
    },
    ExtensionId {
        id: EDGE_STORE,
        browser: Some(Browser::Edge),
        source: IdSource::Store,
    },
    ExtensionId {
        id: UNPACKED,
        browser: None,
        source: IdSource::Unpacked,
    },
];

static UNPACKED_ONLY: [ExtensionId; 1] = [ExtensionId {
    id: UNPACKED,
    browser: None,
    source: IdSource::Unpacked,
}];

/// A fresh folder per test (no tempfile crate in this workspace), removed
/// when the guard drops.
struct Scratch(PathBuf);

impl std::ops::Deref for Scratch {
    type Target = PathBuf;
    fn deref(&self) -> &PathBuf {
        &self.0
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn scratch(tag: &str) -> Scratch {
    static NEXT: AtomicU32 = AtomicU32::new(0);
    let dir = std::env::temp_dir().join(format!(
        "cowork-native-install-{}-{}-{tag}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    Scratch(dir)
}

/// A Windows layout rooted in `dir`; the exe sits in a Vietnamese-named,
/// space-containing folder so the manifest must escape and encode it.
fn windows(
    dir: &Path,
    registry: MemoryRegistry,
    elevated: bool,
    ids: &'static [ExtensionId],
) -> Installer<MemoryRegistry> {
    Installer {
        registry,
        roots: Roots::Windows {
            local_app_data: dir.join("Local"),
            program_data: dir.join("ProgramData"),
        },
        exe: PathBuf::from(r"C:\Users\Nguyễn Văn Á\AppData\Local\RAI Cowork\cowork.exe"),
        elevated,
        extension_ids: ids,
    }
}

fn manifest_files(dir: &Path) -> Vec<PathBuf> {
    fn walk(dir: &Path, out: &mut Vec<PathBuf>) {
        for entry in std::fs::read_dir(dir).into_iter().flatten().flatten() {
            let path = entry.path();
            if path.is_dir() {
                walk(&path, out);
            } else {
                out.push(path);
            }
        }
    }
    let mut out = Vec::new();
    walk(dir, &mut out);
    out
}

fn host_value(installer: &Installer<MemoryRegistry>, hive: Hive, key: &str) -> Option<String> {
    installer.registry.get_string(hive, key, None).unwrap()
}

#[test]
fn per_user_registration_writes_both_browsers_and_a_bom_free_manifest() {
    let dir = scratch("user");
    let installer = windows(&dir, MemoryRegistry::default(), false, &UNPACKED_ONLY);
    installer.register(false).expect("per-user registration");

    let manifest = dir
        .join("Local")
        .join("RAI Cowork")
        .join("native-messaging")
        .join("vn.frt.raicowork.host.json");
    for key in [CHROME_HOST, EDGE_HOST] {
        assert_eq!(
            host_value(&installer, Hive::CurrentUser, key).as_deref(),
            Some(manifest.to_str().unwrap()),
            "{key}"
        );
        assert_eq!(host_value(&installer, Hive::LocalMachine, key), None);
    }
    let bytes = std::fs::read(&manifest).unwrap();
    assert_ne!(
        &bytes[..3],
        &[0xEF, 0xBB, 0xBF],
        "a BOM breaks Chrome's parser"
    );
    let parsed: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    // The Vietnamese path with backslashes survives the round trip exactly.
    assert_eq!(
        parsed["path"].as_str(),
        Some(r"C:\Users\Nguyễn Văn Á\AppData\Local\RAI Cowork\cowork.exe")
    );
    assert_eq!(parsed["name"], cowork::native::NATIVE_HOST_NAME);
    assert_eq!(parsed["type"], "stdio");
    assert_eq!(
        parsed["allowed_origins"],
        serde_json::json!([format!("chrome-extension://{UNPACKED}/")])
    );
    // No store item ⇒ no external-extension key (R-11, AD-2).
    assert!(
        installer
            .registry
            .keys()
            .iter()
            .all(|(_, key)| !key.contains(r"\extensions\")),
        "{:?}",
        installer.registry.keys()
    );
}

#[test]
fn allowed_origins_are_exactly_the_channel_ids_for_each_browser() {
    assert_eq!(
        allowed_origins(EXTENSION_IDS, Browser::Chrome),
        EXTENSION_IDS
            .iter()
            .filter(|e| e.browser.is_none_or(|b| b == Browser::Chrome))
            .map(|e| format!("chrome-extension://{}/", e.id))
            .collect::<Vec<_>>()
    );
    assert_eq!(
        allowed_origins(&STORE_CHANNEL, Browser::Edge),
        vec![
            format!("chrome-extension://{EDGE_STORE}/"),
            format!("chrome-extension://{UNPACKED}/"),
        ]
    );
}

#[test]
fn policy_zero_moves_that_browser_to_hklm_and_not_hkcu() {
    let dir = scratch("policy");
    let registry = MemoryRegistry::default();
    registry.set_dword(Hive::LocalMachine, CHROME_POLICY, POLICY, 0);
    registry.set_dword(Hive::LocalMachine, EDGE_POLICY, POLICY, 1);
    let installer = windows(&dir, registry, true, &UNPACKED_ONLY);
    let plan = installer
        .register(true)
        .expect("elevated machine registration");
    assert_eq!(plan.machine_browsers, vec![Browser::Chrome]);

    let machine_manifest = dir
        .join("ProgramData")
        .join("RAI Cowork")
        .join("native-messaging")
        .join("vn.frt.raicowork.host.json");
    assert_eq!(
        host_value(&installer, Hive::LocalMachine, CHROME_HOST).as_deref(),
        Some(machine_manifest.to_str().unwrap())
    );
    assert_eq!(host_value(&installer, Hive::CurrentUser, CHROME_HOST), None);
    // Policy = 1 (or absent) keeps the browser per user.
    assert!(host_value(&installer, Hive::CurrentUser, EDGE_HOST).is_some());
    assert_eq!(host_value(&installer, Hive::LocalMachine, EDGE_HOST), None);
    assert!(machine_manifest.is_file());
    // The installer's non-elevated check after the UAC re-run: already done.
    let user = Installer {
        elevated: false,
        ..installer
    };
    user.register(false)
        .expect("machine scope already right ⇒ success");
}

/// A [`MemoryRegistry`] that also records which folders it was asked to lock
/// down for the machine scope, and whether the manifest already existed then.
#[derive(Default)]
struct Securing {
    inner: MemoryRegistry,
    secured: std::sync::Mutex<Vec<(PathBuf, bool)>>,
}

impl Registry for Securing {
    fn get_dword(&self, hive: Hive, key: &str, name: &str) -> Result<Option<u32>, InstallError> {
        self.inner.get_dword(hive, key, name)
    }
    fn get_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
    ) -> Result<Option<String>, InstallError> {
        self.inner.get_string(hive, key, name)
    }
    fn set_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
        value: &str,
    ) -> Result<(), InstallError> {
        self.inner.set_string(hive, key, name, value)
    }
    fn delete_key(&self, hive: Hive, key: &str) -> Result<(), InstallError> {
        self.inner.delete_key(hive, key)
    }
    fn secure_machine_dir(&self, dir: &Path) -> Result<(), InstallError> {
        let manifest_there = dir.join("vn.frt.raicowork.host.json").exists();
        self.secured
            .lock()
            .unwrap()
            .push((dir.to_path_buf(), manifest_there));
        Ok(())
    }
}

#[test]
fn the_machine_manifest_folder_is_secured_before_the_manifest_is_written() {
    // RED when `apply` writes the %ProgramData% manifest without asking the
    // backend to lock the folder to administrators first (R-10): ProgramData
    // lets every user create subfolders, so a folder a standard user made
    // first would let them replace what the HKLM key points the browser at.
    let dir = scratch("secure");
    let registry = Securing::default();
    registry
        .inner
        .set_dword(Hive::LocalMachine, CHROME_POLICY, POLICY, 0);
    let installer = Installer {
        registry,
        roots: Roots::Windows {
            local_app_data: dir.join("Local"),
            program_data: dir.join("ProgramData"),
        },
        exe: PathBuf::from(r"C:\Users\a\AppData\Local\RAI Cowork\cowork.exe"),
        elevated: true,
        extension_ids: &UNPACKED_ONLY,
    };
    installer.register(true).expect("elevated registration");
    let product = dir.join("ProgramData").join("RAI Cowork");
    assert_eq!(
        *installer.registry.secured.lock().unwrap(),
        vec![
            (product.clone(), false),
            (product.join("native-messaging"), false)
        ],
        "both folders, before the write, and nothing for the per-user scope"
    );
}

/// A staged name planted as a link must be replaced, not written through.
#[cfg(unix)]
#[test]
fn a_planted_staged_file_is_replaced_not_written_through() {
    // RED when write_file goes back to `fs::write(staged)`: the write follows
    // the planted link into someone else's file and the manifest becomes
    // that link after the rename.
    let dir = scratch("staged");
    let installer = windows(&dir, MemoryRegistry::default(), false, &UNPACKED_ONLY);
    let folder = dir
        .join("Local")
        .join("RAI Cowork")
        .join("native-messaging");
    std::fs::create_dir_all(&folder).unwrap();
    let victim = dir.join("victim.txt");
    std::fs::write(&victim, b"untouched").unwrap();
    std::os::unix::fs::symlink(&victim, folder.join("vn.frt.raicowork.host.json.tmp")).unwrap();
    installer.register(false).expect("per-user registration");
    assert_eq!(std::fs::read(&victim).unwrap(), b"untouched");
    let manifest = folder.join("vn.frt.raicowork.host.json");
    let meta = std::fs::symlink_metadata(&manifest).unwrap();
    assert!(
        meta.file_type().is_file(),
        "a real file, not the planted link"
    );
}

#[test]
fn policy_zero_without_elevation_exits_3_and_still_registers_the_other_browser() {
    let dir = scratch("needs-machine");
    let registry = MemoryRegistry::default();
    registry.set_dword(Hive::LocalMachine, EDGE_POLICY, POLICY, 0);
    let installer = windows(&dir, registry, false, &UNPACKED_ONLY);
    let err = installer.register(false).unwrap_err();
    assert!(matches!(&err, InstallError::NeedsMachine(b) if b == &[Browser::Edge]));
    assert_eq!(err.exit_code(), EXIT_NEEDS_MACHINE);
    assert_eq!(EXIT_NEEDS_MACHINE, 3);
    assert_eq!(err.code(), "needs_machine_registration");
    assert!(err.to_string().starts_with("needs_machine_registration"));
    // Nothing written to HKLM, nothing under ProgramData; Chrome works per user.
    assert_eq!(host_value(&installer, Hive::LocalMachine, EDGE_HOST), None);
    assert_eq!(host_value(&installer, Hive::CurrentUser, EDGE_HOST), None);
    assert!(host_value(&installer, Hive::CurrentUser, CHROME_HOST).is_some());
    assert!(!dir.join("ProgramData").exists());
    // `--machine` without elevation is the same named failure.
    let err = windows(&dir, MemoryRegistry::default(), false, &UNPACKED_ONLY)
        .register(true)
        .unwrap_err();
    assert_eq!(err.exit_code(), 3);
}

#[test]
fn external_extension_keys_only_for_a_channel_with_store_ids() {
    let dir = scratch("external");
    let installer = windows(&dir, MemoryRegistry::default(), false, &STORE_CHANNEL);
    installer.register(false).unwrap();
    for (browser, key) in [
        (
            Browser::Chrome,
            format!(r"SOFTWARE\Google\Chrome\Extensions\{CHROME_STORE}"),
        ),
        (
            Browser::Edge,
            format!(r"SOFTWARE\Microsoft\Edge\Extensions\{EDGE_STORE}"),
        ),
    ] {
        assert_eq!(
            installer
                .registry
                .get_string(Hive::CurrentUser, &key, Some("update_url"))
                .unwrap()
                .as_deref(),
            Some(update_url(browser))
        );
    }
    assert_eq!(
        update_url(Browser::Chrome),
        "https://clients2.google.com/service/update2/crx"
    );
    assert_eq!(
        update_url(Browser::Edge),
        "https://edge.microsoft.com/extensionwebstorebase/v1/crx"
    );
    // Per-browser origins differ ⇒ one manifest per browser.
    let files = manifest_files(&dir);
    assert_eq!(files.len(), 2, "{files:?}");
    installer.unregister(false).unwrap();
    assert!(installer.registry.keys().is_empty());
}

#[test]
fn unregister_leaves_zero_keys_and_zero_manifests() {
    let dir = scratch("unregister");
    let registry = MemoryRegistry::default();
    registry.set_dword(Hive::LocalMachine, CHROME_POLICY, POLICY, 0);
    let installer = windows(&dir, registry, true, &STORE_CHANNEL);
    installer.register(true).unwrap();
    assert!(!manifest_files(&dir).is_empty());
    installer.unregister(false).unwrap();
    let keys: Vec<_> = installer
        .registry
        .keys()
        .into_iter()
        .filter(|(_, key)| !key.starts_with(r"software\policies"))
        .collect();
    assert!(keys.is_empty(), "{keys:?}");
    assert!(
        manifest_files(&dir).is_empty(),
        "{:?}",
        manifest_files(&dir)
    );
}

#[test]
fn unregister_without_elevation_reports_what_stays_in_hklm() {
    let dir = scratch("left-behind");
    let registry = MemoryRegistry::default();
    registry.set_dword(Hive::LocalMachine, CHROME_POLICY, POLICY, 0);
    let elevated = windows(&dir, registry, true, &UNPACKED_ONLY);
    elevated.register(true).unwrap();
    let user = Installer {
        elevated: false,
        ..elevated
    };
    let err = user.unregister(false).unwrap_err();
    assert_eq!(err.exit_code(), 3);
    assert!(err.to_string().contains(CHROME_HOST), "{err}");
    // The per-user part is gone anyway.
    assert_eq!(host_value(&user, Hive::CurrentUser, EDGE_HOST), None);
    assert!(host_value(&user, Hive::LocalMachine, CHROME_HOST).is_some());
}

#[test]
fn heal_rewrites_user_drift_and_only_reports_machine_drift() {
    let dir = scratch("heal");
    let registry = MemoryRegistry::default();
    registry.set_dword(Hive::LocalMachine, EDGE_POLICY, POLICY, 0);
    let installer = windows(&dir, registry, false, &UNPACKED_ONLY);
    let _ = installer.register(false);
    // The user scope is already right; HKLM was never written.
    let heal = installer.heal().unwrap();
    assert!(!heal.repaired);
    assert!(heal.machine_drift);
    assert_eq!(host_value(&installer, Hive::LocalMachine, EDGE_HOST), None);

    // Someone pointed Chrome's key elsewhere: repaired.
    installer
        .registry
        .set_string(Hive::CurrentUser, CHROME_HOST, None, r"C:\other.json")
        .unwrap();
    let heal = installer.heal().unwrap();
    assert!(heal.repaired);
    assert!(
        installer.heal().unwrap()
            == cowork::native_install::Heal {
                repaired: false,
                machine_drift: true,
            }
    );
}

#[test]
fn macos_writes_the_per_user_folder_of_chrome_and_edge() {
    let home = scratch("mac");
    let installer = Installer {
        registry: MemoryRegistry::default(),
        roots: Roots::MacOs {
            home: home.to_path_buf(),
        },
        exe: PathBuf::from("/Applications/RAI Cowork.app/Contents/MacOS/cowork"),
        elevated: false,
        extension_ids: &UNPACKED_ONLY,
    };
    let plan = installer.register(false).unwrap();
    let paths: Vec<_> = plan
        .actions
        .iter()
        .map(|a| match a {
            Action::File { path, .. } => path.clone(),
            other => panic!("macOS writes files only: {other:?}"),
        })
        .collect();
    assert_eq!(
        paths,
        vec![
            home.join("Library/Application Support/Google/Chrome/NativeMessagingHosts/vn.frt.raicowork.host.json"),
            home.join("Library/Application Support/Microsoft Edge/NativeMessagingHosts/vn.frt.raicowork.host.json"),
        ]
    );
    assert!(paths.iter().all(|p| p.is_file()));
    installer.unregister(false).unwrap();
    assert!(paths.iter().all(|p| !p.exists()));
    assert!(installer.registry.keys().is_empty());
}

#[test]
fn the_flags_are_ignored_unless_present() {
    assert_eq!(
        cowork::native_install::cli(&["cowork".into(), "chrome-extension://x/".into()]),
        None
    );
}

/// The real Win32 backend, against a throwaway HKCU root standing in for both
/// hives (no HKLM write, no policy touched).
#[cfg(windows)]
#[test]
fn the_real_registry_backend_round_trips_under_a_throwaway_root() {
    use cowork::native_install::WinRegistry;

    let root = format!(
        r"Software\RaiCoworkTest\{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    );
    let dir = scratch("win-real");
    let registry = WinRegistry::under_test_root(&root);
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        let installer = Installer {
            registry: WinRegistry::under_test_root(&root),
            roots: Roots::Windows {
                local_app_data: dir.join("Local"),
                program_data: dir.join("ProgramData"),
            },
            exe: PathBuf::from(r"C:\Users\Nguyễn Văn Á\AppData\Local\RAI Cowork\cowork.exe"),
            elevated: false,
            extension_ids: &STORE_CHANNEL,
        };
        assert_eq!(
            installer
                .registry
                .get_dword(Hive::LocalMachine, CHROME_POLICY, POLICY)
                .unwrap(),
            None
        );
        installer.register(false).unwrap();
        let value = installer
            .registry
            .get_string(Hive::CurrentUser, CHROME_HOST, None)
            .unwrap()
            .expect("default value written");
        assert!(
            value.ends_with("vn.frt.raicowork.host.chrome.json"),
            "{value}"
        );
        assert!(value.contains("native-messaging"));
        assert_eq!(
            installer
                .registry
                .get_string(
                    Hive::CurrentUser,
                    &format!(r"SOFTWARE\Google\Chrome\Extensions\{CHROME_STORE}"),
                    Some("update_url"),
                )
                .unwrap()
                .as_deref(),
            Some(update_url(Browser::Chrome))
        );
        installer.unregister(false).unwrap();
        for key in [CHROME_HOST, EDGE_HOST] {
            assert_eq!(
                installer
                    .registry
                    .get_string(Hive::CurrentUser, key, None)
                    .unwrap(),
                None
            );
        }
        assert!(manifest_files(&dir).is_empty());
    }));
    registry.remove_test_root().unwrap();
    drop(dir);
    if let Err(panic) = result {
        std::panic::resume_unwind(panic);
    }
}
