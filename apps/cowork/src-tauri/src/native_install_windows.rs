//! Windows half of [`crate::native_install`]: the real registry, the Known
//! Folders and the elevation check. All `unsafe` Win32 of registration lives
//! here.

use std::ffi::OsString;
use std::os::windows::ffi::{OsStrExt as _, OsStringExt as _};
use std::path::PathBuf;
use std::ptr::{null, null_mut};

use windows_sys::Win32::Foundation::{
    CloseHandle, ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND, ERROR_SUCCESS, HANDLE,
};
use windows_sys::Win32::Security::{
    GetTokenInformation, TOKEN_ELEVATION, TOKEN_QUERY, TokenElevation,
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
