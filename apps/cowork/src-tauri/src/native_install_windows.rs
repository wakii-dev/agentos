//! Windows half of [`crate::native_install`]: the real registry, the Known
//! Folders and the elevation check. All `unsafe` Win32 of registration lives
//! here.

use std::ffi::OsString;
use std::os::windows::ffi::{OsStrExt as _, OsStringExt as _};
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};

use windows_sys::Win32::Foundation::{
    CloseHandle, ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND, ERROR_SUCCESS, HANDLE, LocalFree,
};
use windows_sys::Win32::Security::Authorization::{
    ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1, SE_FILE_OBJECT,
    SetNamedSecurityInfoW,
};
use windows_sys::Win32::Security::{
    ACL, DACL_SECURITY_INFORMATION, GetSecurityDescriptorDacl, GetSecurityDescriptorOwner,
    GetTokenInformation, OWNER_SECURITY_INFORMATION, PROTECTED_DACL_SECURITY_INFORMATION,
    PSECURITY_DESCRIPTOR, PSID, TOKEN_ELEVATION, TOKEN_QUERY, TokenElevation,
};
use windows_sys::Win32::System::Com::CoTaskMemFree;
use windows_sys::Win32::System::Registry::{
    HKEY, HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, KEY_SET_VALUE, KEY_WOW64_64KEY,
    REG_OPTION_NON_VOLATILE, REG_SZ, RRF_RT_REG_DWORD, RRF_RT_REG_SZ, RegCloseKey, RegCreateKeyExW,
    RegDeleteTreeW, RegGetValueW, RegSetValueExW,
};
use windows_sys::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};
use windows_sys::Win32::UI::Shell::{
    FOLDERID_LocalAppData, FOLDERID_ProgramData, KF_FLAG_DEFAULT, SHGetKnownFolderPath,
};
use windows_sys::core::{GUID, PWSTR};

use super::{Hive, InstallError, Registry};

fn wide(text: &str) -> Vec<u16> {
    std::ffi::OsStr::new(text)
        .encode_wide()
        .chain(Some(0))
        .collect()
}

fn missing(code: u32) -> bool {
    code == ERROR_FILE_NOT_FOUND || code == ERROR_PATH_NOT_FOUND
}

/// The registry, either the real hives or — for the Windows-only test that
/// proves this backend — a throwaway root under HKCU that stands in for both.
pub struct WinRegistry {
    /// `Some(r"Software\RaiCoworkTest\<n>")`: every key of either hive is
    /// mapped to `HKCU\<root>\{HKCU,HKLM}\<key>`.
    test_root: Option<String>,
}

impl WinRegistry {
    pub fn system() -> Self {
        Self { test_root: None }
    }

    /// A backend that only ever touches `HKCU\<root>`.
    pub fn under_test_root(root: &str) -> Self {
        Self {
            test_root: Some(root.to_string()),
        }
    }

    /// Deletes the whole test root (tests' cleanup).
    pub fn remove_test_root(&self) -> Result<(), InstallError> {
        match &self.test_root {
            Some(root) => delete_tree(HKEY_CURRENT_USER, root),
            None => Ok(()),
        }
    }

    fn locate(&self, hive: Hive, key: &str) -> (HKEY, String) {
        match (&self.test_root, hive) {
            (Some(root), Hive::CurrentUser) => (HKEY_CURRENT_USER, format!(r"{root}\HKCU\{key}")),
            (Some(root), Hive::LocalMachine) => (HKEY_CURRENT_USER, format!(r"{root}\HKLM\{key}")),
            (None, Hive::CurrentUser) => (HKEY_CURRENT_USER, key.to_string()),
            (None, Hive::LocalMachine) => (HKEY_LOCAL_MACHINE, key.to_string()),
        }
    }
}

fn delete_tree(root: HKEY, key: &str) -> Result<(), InstallError> {
    let wkey = wide(key);
    // SAFETY: `wkey` is a NUL-terminated UTF-16 string that outlives the call.
    let code = unsafe { RegDeleteTreeW(root, wkey.as_ptr()) };
    if code == ERROR_SUCCESS || missing(code) {
        Ok(())
    } else {
        Err(InstallError::Registry {
            op: "delete",
            key: key.to_string(),
            code,
        })
    }
}

impl Registry for WinRegistry {
    fn get_dword(&self, hive: Hive, key: &str, name: &str) -> Result<Option<u32>, InstallError> {
        let (root, key) = self.locate(hive, key);
        let (wkey, wname) = (wide(&key), wide(name));
        let mut value = 0u32;
        let mut size = std::mem::size_of::<u32>() as u32;
        // SAFETY: pointers are valid for the call; `size` matches the buffer.
        let code = unsafe {
            RegGetValueW(
                root,
                wkey.as_ptr(),
                wname.as_ptr(),
                RRF_RT_REG_DWORD,
                null_mut(),
                (&mut value as *mut u32).cast(),
                &mut size,
            )
        };
        match code {
            ERROR_SUCCESS => Ok(Some(value)),
            c if missing(c) => Ok(None),
            code => Err(InstallError::Registry {
                op: "read",
                key,
                code,
            }),
        }
    }

    fn get_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
    ) -> Result<Option<String>, InstallError> {
        let (root, key) = self.locate(hive, key);
        let wkey = wide(&key);
        let wname = name.map(wide);
        let name_ptr = wname.as_ref().map_or(null(), |w| w.as_ptr());
        let mut size = 0u32;
        // SAFETY: a NULL buffer asks for the size only.
        let code = unsafe {
            RegGetValueW(
                root,
                wkey.as_ptr(),
                name_ptr,
                RRF_RT_REG_SZ,
                null_mut(),
                null_mut(),
                &mut size,
            )
        };
        if missing(code) {
            return Ok(None);
        }
        if code != ERROR_SUCCESS {
            return Err(InstallError::Registry {
                op: "read",
                key,
                code,
            });
        }
        let mut buf = vec![0u16; (size as usize).div_ceil(2)];
        // SAFETY: `buf` holds `size` bytes.
        let code = unsafe {
            RegGetValueW(
                root,
                wkey.as_ptr(),
                name_ptr,
                RRF_RT_REG_SZ,
                null_mut(),
                buf.as_mut_ptr().cast(),
                &mut size,
            )
        };
        if code != ERROR_SUCCESS {
            return Err(InstallError::Registry {
                op: "read",
                key,
                code,
            });
        }
        let len = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
        Ok(Some(String::from_utf16_lossy(&buf[..len])))
    }

    fn set_string(
        &self,
        hive: Hive,
        key: &str,
        name: Option<&str>,
        value: &str,
    ) -> Result<(), InstallError> {
        let (root, key) = self.locate(hive, key);
        let wkey = wide(&key);
        let mut handle: HKEY = null_mut();
        // SAFETY: valid pointers; the handle is closed below.
        let code = unsafe {
            RegCreateKeyExW(
                root,
                wkey.as_ptr(),
                0,
                null(),
                REG_OPTION_NON_VOLATILE,
                KEY_SET_VALUE | KEY_WOW64_64KEY,
                null(),
                &mut handle,
                null_mut(),
            )
        };
        if code != ERROR_SUCCESS {
            return Err(InstallError::Registry {
                op: "create",
                key,
                code,
            });
        }
        let wname = name.map(wide);
        let data = wide(value);
        // SAFETY: `handle` is open; `data` is `len * 2` bytes incl. the NUL.
        let code = unsafe {
            RegSetValueExW(
                handle,
                wname.as_ref().map_or(null(), |w| w.as_ptr()),
                0,
                REG_SZ,
                data.as_ptr().cast(),
                (data.len() * 2) as u32,
            )
        };
        // SAFETY: closes the handle opened above.
        unsafe { RegCloseKey(handle) };
        if code != ERROR_SUCCESS {
            return Err(InstallError::Registry {
                op: "write",
                key,
                code,
            });
        }
        Ok(())
    }

    fn delete_key(&self, hive: Hive, key: &str) -> Result<(), InstallError> {
        let (root, key) = self.locate(hive, key);
        delete_tree(root, &key)
    }

    /// The real machine scope is locked down; a test root stands in for
    /// both hives in HKCU and its "ProgramData" is a temp dir, left alone.
    fn secure_machine_dir(&self, dir: &Path) -> Result<(), InstallError> {
        match self.test_root {
            Some(_) => Ok(()),
            None => secure_machine_dir(dir),
        }
    }
}

/// `%ProgramData%\RAI Cowork[\native-messaging]` (R-10): owned by
/// Administrators, a protected DACL — SYSTEM and Administrators full control,
/// Users read — so nothing ProgramData grants Users (create files/folders in
/// every subfolder) is inherited. The browser launches whatever the HKLM
/// manifest names, for every user of the machine; a manifest a standard user
/// could replace would run that user's program in everyone else's session.
const MACHINE_DIR_SDDL: &str = "O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)";

/// Creates `dir` if needed and applies [`MACHINE_DIR_SDDL`], taking the owner
/// back from whoever created it first. Needs an elevated process. A reparse
/// point (junction/symlink) is refused: re-securing its target would rewrite
/// the permissions of some other folder.
pub fn secure_machine_dir(dir: &Path) -> Result<(), InstallError> {
    let failed = |code: u32| InstallError::MachineDir {
        path: dir.to_path_buf(),
        code,
    };
    std::fs::create_dir_all(dir).map_err(|source| InstallError::Io {
        op: "mkdir",
        path: dir.to_path_buf(),
        source,
    })?;
    let meta = std::fs::symlink_metadata(dir).map_err(|source| InstallError::Io {
        op: "stat",
        path: dir.to_path_buf(),
        source,
    })?;
    if meta.file_type().is_symlink() || !meta.is_dir() {
        return Err(InstallError::MachineDirNotADirectory(dir.to_path_buf()));
    }
    let sddl: Vec<u16> = MACHINE_DIR_SDDL.encode_utf16().chain(Some(0)).collect();
    let wdir: Vec<u16> = dir.as_os_str().encode_wide().chain(Some(0)).collect();
    let mut descriptor: PSECURITY_DESCRIPTOR = null_mut();
    // SAFETY: `sddl` / `wdir` are NUL-terminated and outlive the calls; the
    // owner SID and DACL point INTO `descriptor`, which is freed with
    // LocalFree only after SetNamedSecurityInfoW has copied them.
    unsafe {
        if ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            SDDL_REVISION_1,
            &mut descriptor,
            null_mut(),
        ) == 0
        {
            return Err(failed(windows_sys::Win32::Foundation::GetLastError()));
        }
        let (mut owner, mut dacl): (PSID, *mut ACL) = (null_mut(), null_mut());
        let (mut defaulted, mut present) = (0, 0);
        let parts_ok = GetSecurityDescriptorOwner(descriptor, &mut owner, &mut defaulted) != 0
            && GetSecurityDescriptorDacl(descriptor, &mut present, &mut dacl, &mut defaulted) != 0
            && present != 0;
        let code = if parts_ok {
            SetNamedSecurityInfoW(
                wdir.as_ptr(),
                SE_FILE_OBJECT,
                OWNER_SECURITY_INFORMATION
                    | DACL_SECURITY_INFORMATION
                    | PROTECTED_DACL_SECURITY_INFORMATION,
                owner,
                null_mut(),
                dacl,
                null(),
            )
        } else {
            windows_sys::Win32::Foundation::GetLastError()
        };
        LocalFree(descriptor);
        if code != ERROR_SUCCESS {
            return Err(failed(code));
        }
    }
    Ok(())
}

fn known_folder(id: &GUID, name: &'static str) -> Result<PathBuf, InstallError> {
    let mut raw: PWSTR = null_mut();
    // SAFETY: the shell allocates `raw`; it is freed with CoTaskMemFree below
    // whatever the result (the documented contract).
    let hr = unsafe { SHGetKnownFolderPath(id, KF_FLAG_DEFAULT as u32, null_mut(), &mut raw) };
    let path = if hr >= 0 && !raw.is_null() {
        // SAFETY: on success `raw` is a NUL-terminated wide string.
        let len = (0..).take_while(|&i| unsafe { *raw.add(i) } != 0).count();
        // SAFETY: `len` elements were just read.
        let slice = unsafe { std::slice::from_raw_parts(raw, len) };
        Some(PathBuf::from(OsString::from_wide(slice)))
    } else {
        None
    };
    // SAFETY: freeing NULL is allowed.
    unsafe { CoTaskMemFree(raw.cast()) };
    path.ok_or(InstallError::KnownFolder(name))
}

/// `%LOCALAPPDATA%` through the Known Folder API (not the environment).
pub fn known_folder_local_app_data() -> Result<PathBuf, InstallError> {
    known_folder(&FOLDERID_LocalAppData, "LocalAppData")
}

/// `%ProgramData%` through the Known Folder API.
pub fn known_folder_program_data() -> Result<PathBuf, InstallError> {
    known_folder(&FOLDERID_ProgramData, "ProgramData")
}

/// `true` when this process runs with an elevated (full administrator) token.
/// Any failure to tell is "not elevated" — the safe answer, which leads to a
/// named exit 3 instead of a write that would fail.
pub fn is_elevated() -> bool {
    let mut token: HANDLE = null_mut();
    // SAFETY: pseudo-handle of this process; `token` closed below.
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return false;
    }
    let mut elevation = TOKEN_ELEVATION { TokenIsElevated: 0 };
    let mut size = 0u32;
    // SAFETY: the buffer is a TOKEN_ELEVATION of the stated size.
    let ok = unsafe {
        GetTokenInformation(
            token,
            TokenElevation,
            (&mut elevation as *mut TOKEN_ELEVATION).cast(),
            std::mem::size_of::<TOKEN_ELEVATION>() as u32,
            &mut size,
        )
    };
    // SAFETY: closes the token opened above.
    unsafe { CloseHandle(token) };
    ok != 0 && elevation.TokenIsElevated != 0
}

#[cfg(test)]
mod tests {
    use super::*;
    use windows_sys::Win32::Security::Authorization::{
        ConvertSidToStringSidW, GetNamedSecurityInfoW,
    };
    use windows_sys::Win32::Security::{
        ACCESS_ALLOWED_ACE, ACL_SIZE_INFORMATION, AclSizeInformation, GetAce, GetAclInformation,
        GetSecurityDescriptorControl, INHERITED_ACE, SE_DACL_PROTECTED,
    };

    unsafe fn sid_text(sid: PSID) -> String {
        let mut text: *mut u16 = null_mut();
        // SAFETY: test-only; `sid` is a valid SID inside a live descriptor.
        unsafe {
            assert_ne!(ConvertSidToStringSidW(sid, &mut text), 0);
            let len = (0..).take_while(|&i| *text.add(i) != 0).count();
            let out = String::from_utf16(std::slice::from_raw_parts(text, len)).unwrap();
            LocalFree(text.cast());
            out
        }
    }

    /// (owner SID, DACL protected?, [(ACE SID, inherited?)]) of `dir`.
    fn security_of(dir: &Path) -> (String, bool, Vec<(String, bool)>) {
        let wdir: Vec<u16> = dir.as_os_str().encode_wide().chain(Some(0)).collect();
        // SAFETY: test-only reads of the descriptor GetNamedSecurityInfoW
        // returns, freed with LocalFree.
        unsafe {
            let (mut owner, mut dacl): (PSID, *mut ACL) = (null_mut(), null_mut());
            let mut descriptor: PSECURITY_DESCRIPTOR = null_mut();
            let status = GetNamedSecurityInfoW(
                wdir.as_ptr(),
                SE_FILE_OBJECT,
                OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
                &mut owner,
                null_mut(),
                &mut dacl,
                null_mut(),
                &mut descriptor,
            );
            assert_eq!(status, 0, "GetNamedSecurityInfoW");
            let (mut control, mut revision) = (0u16, 0u32);
            assert_ne!(
                GetSecurityDescriptorControl(descriptor, &mut control, &mut revision),
                0
            );
            let mut info = ACL_SIZE_INFORMATION::default();
            assert_ne!(
                GetAclInformation(
                    dacl,
                    (&mut info as *mut ACL_SIZE_INFORMATION).cast(),
                    std::mem::size_of::<ACL_SIZE_INFORMATION>() as u32,
                    AclSizeInformation,
                ),
                0
            );
            let mut aces = Vec::new();
            for index in 0..info.AceCount {
                let mut ace: *mut std::ffi::c_void = null_mut();
                assert_ne!(GetAce(dacl, index, &mut ace), 0);
                let ace = &*(ace as *const ACCESS_ALLOWED_ACE);
                let sid = (&ace.SidStart as *const u32).cast_mut().cast();
                aces.push((
                    sid_text(sid),
                    ace.Header.AceFlags & INHERITED_ACE as u8 != 0,
                ));
            }
            let out = (sid_text(owner), control & SE_DACL_PROTECTED != 0, aces);
            LocalFree(descriptor);
            out
        }
    }

    #[test]
    fn a_machine_dir_is_owned_by_administrators_and_closed_to_users() {
        // RED when secure_machine_dir stops taking the owner back or stops
        // replacing the inherited DACL: a folder a standard user created
        // first (ProgramData lets Users create subfolders) would stay theirs.
        let base = std::env::temp_dir().join(format!("cowork-machine-dir-{}", std::process::id()));
        let dir = base.join("RAI Cowork").join("native-messaging");
        let result = secure_machine_dir(&dir);
        if !is_elevated() {
            // Taking ownership for Administrators needs the elevated token.
            assert!(
                matches!(result, Err(InstallError::MachineDir { .. })),
                "{result:?}"
            );
            let _ = std::fs::remove_dir_all(&base);
            return;
        }
        result.expect("elevated: secured");
        let (owner, protected, aces) = security_of(&dir);
        assert_eq!(owner, "S-1-5-32-544", "owner = Administrators");
        assert!(protected, "nothing inherited from the parent");
        let mut sids: Vec<_> = aces.iter().map(|(sid, _)| sid.as_str()).collect();
        sids.sort_unstable();
        assert_eq!(sids, ["S-1-5-18", "S-1-5-32-544", "S-1-5-32-545"]);
        assert!(aces.iter().all(|(_, inherited)| !inherited), "{aces:?}");
        // Idempotent on an existing, already secured folder.
        secure_machine_dir(&dir).expect("again");
        std::fs::remove_dir_all(&base).expect("Administrators keep full control");
    }

    #[test]
    fn a_junction_in_place_of_the_machine_dir_is_refused() {
        // Re-securing a junction would rewrite the target folder's DACL.
        let base = std::env::temp_dir().join(format!("cowork-machine-jn-{}", std::process::id()));
        let target = base.join("elsewhere");
        std::fs::create_dir_all(&target).unwrap();
        let link = base.join("RAI Cowork");
        let made = std::process::Command::new("cmd")
            .args(["/c", "mklink", "/J"])
            .arg(&link)
            .arg(&target)
            .output()
            .expect("cmd");
        assert!(made.status.success(), "mklink /J: {made:?}");
        let err = secure_machine_dir(&link).unwrap_err();
        assert_eq!(err.code(), "machine_dir_not_a_directory");
        let _ = std::fs::remove_dir(&link);
        let _ = std::fs::remove_dir_all(&base);
    }
}
