//! Windows half of [`crate::transport`]: a per-user named pipe (spec
//! `cowork-windows` §Design 2, R-1). All `unsafe` Win32 of the bridge lives
//! here.
//!
//! * **Name** — `\\.\pipe\vn.frt.raicowork.native.<SID>`. The pipe namespace
//!   is machine-wide, so the SID keeps two users of one machine apart; the
//!   permission itself is the security descriptor, not the name.
//! * **Security descriptor** — `D:P(A;;GA;;;<SID>)`: a protected DACL with
//!   exactly one ACE, for the user this app runs as. Applied to EVERY instance
//!   of the accept loop, not only the first (a later instance created with the
//!   default descriptor would be open to whatever the default grants). Not
//!   `OW`: the default owner of an elevated administrator's objects can be the
//!   Administrators group.
//! * **First instance** — the app creates the name with
//!   `FILE_FLAG_FIRST_PIPE_INSTANCE`; a name someone already holds is
//!   `native_transport:pipe_taken`, never silently shared.
//! * **Remote clients** — rejected (`PIPE_REJECT_REMOTE_CLIENTS`).
//! * **Both ends check the other** — the bridge checks the SID of the process
//!   serving the pipe, the app checks the SID of the client; a mismatch, or a
//!   process/token that cannot be opened, is `native_transport:
//!   pipe_foreign_owner` (fail-closed).

use std::ffi::{OsString, c_void};
use std::os::windows::io::AsRawHandle;
use std::ptr::null_mut;
use std::time::Duration;

use tokio::net::windows::named_pipe::{
    ClientOptions, NamedPipeClient, NamedPipeServer, ServerOptions,
};
use windows_sys::Win32::Foundation::{CloseHandle, ERROR_PIPE_BUSY, HANDLE, LocalFree};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1,
};
use windows_sys::Win32::Security::{
    GetTokenInformation, PSECURITY_DESCRIPTOR, PSID, SECURITY_ATTRIBUTES, TOKEN_QUERY, TOKEN_USER,
    TokenUser,
};
use windows_sys::Win32::System::Pipes::{GetNamedPipeClientProcessId, GetNamedPipeServerProcessId};
use windows_sys::Win32::System::Threading::{
    GetCurrentProcessId, OpenProcess, OpenProcessToken, PROCESS_QUERY_LIMITED_INFORMATION,
};

use crate::native::NativeError;

/// Everything before the SID in the pipe name.
const PIPE_PREFIX: &str = r"\\.\pipe\vn.frt.raicowork.native.";

/// How often a bridge retries a pipe whose instances are all busy. Short and
/// bounded: the accept loop creates the next instance before it hands off the
/// current one, so "busy" is a race of milliseconds, not a state.
const BUSY_RETRIES: u32 = 40;
const BUSY_PAUSE: Duration = Duration::from_millis(25);

/// `pipe_foreign_owner`: the process on the other end is not this user.
fn foreign_owner() -> NativeError {
    NativeError::Transport("pipe_foreign_owner".into())
}

/// The pipe name of this user, with an optional test suffix (D-8).
pub(super) fn pipe_name(suffix: Option<&str>) -> Result<OsString, NativeError> {
    let sid = current_user_sid()?;
    let mut name = format!("{PIPE_PREFIX}{sid}");
    if let Some(suffix) = suffix {
        let safe: String = suffix
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
            .take(64)
            .collect();
        name.push('.');
        name.push_str(&safe);
    }
    Ok(name.into())
}

/// The app's accept loop. Returns only on a failure to listen.
pub(super) async fn listen<F>(name: OsString, mut on_conn: F) -> Result<(), NativeError>
where
    F: FnMut(NamedPipeServer),
{
    let own_sid = current_user_sid()?;
    let descriptor = OwnedDescriptor::granting_only(&own_sid)?;
    let mut server = create_instance(&name, &descriptor, true)?;
    loop {
        server
            .connect()
            .await
            .map_err(|e| NativeError::Transport(e.kind().to_string()))?;
        // The next instance exists BEFORE this one is handed off: a bridge
        // arriving in between finds a pipe to open instead of `NotFound`, which
        // it would report as "app not running".
        let next = create_instance(&name, &descriptor, false)?;
        let connected = std::mem::replace(&mut server, next);
        match peer_pid(&connected, GetNamedPipeClientProcessId)
            .and_then(|pid| verify_peer(pid, &own_sid))
        {
            Ok(()) => on_conn(connected),
            // Dropping the instance disconnects that client; the loop goes on
            // serving this user's bridges.
            Err(err) => eprintln!("agentos_cowork_native connection_refused={err}"),
        }
    }
}

/// The bridge's side: open the app's pipe and check who serves it.
pub(super) async fn connect(name: &OsString) -> Result<NamedPipeClient, NativeError> {
    let mut attempts = 0;
    let client = loop {
        match ClientOptions::new().open(name) {
            Ok(client) => break client,
            Err(err)
                if err.raw_os_error() == Some(ERROR_PIPE_BUSY as i32)
                    && attempts < BUSY_RETRIES =>
            {
                attempts += 1;
                tokio::time::sleep(BUSY_PAUSE).await;
            }
            // The DACL of a pipe of this name refuses this user: whoever holds
            // the name is not our app.
            Err(err) if err.kind() == std::io::ErrorKind::PermissionDenied => {
                return Err(foreign_owner());
            }
            Err(_) => return Err(NativeError::AppNotRunning),
        }
    };
    let own_sid = current_user_sid()?;
    peer_pid(&client, GetNamedPipeServerProcessId).and_then(|pid| verify_peer(pid, &own_sid))?;
    Ok(client)
}

fn create_instance(
    name: &OsString,
    descriptor: &OwnedDescriptor,
    first: bool,
) -> Result<NamedPipeServer, NativeError> {
    let mut attributes = SECURITY_ATTRIBUTES {
        nLength: std::mem::size_of::<SECURITY_ATTRIBUTES>() as u32,
        lpSecurityDescriptor: descriptor.0,
        bInheritHandle: 0,
    };
    let mut options = ServerOptions::new();
    options
        .first_pipe_instance(first)
        .reject_remote_clients(true);
    // SAFETY: `attributes` is a valid SECURITY_ATTRIBUTES for the duration of
    // the call, and its descriptor is owned by `descriptor`, which outlives it;
    // CreateNamedPipeW copies the descriptor into the kernel object.
    let created = unsafe {
        options.create_with_security_attributes_raw(
            name,
            (&mut attributes as *mut SECURITY_ATTRIBUTES).cast::<c_void>(),
        )
    };
    created.map_err(|err| {
        if first && err.kind() == std::io::ErrorKind::PermissionDenied {
            NativeError::Transport("pipe_taken".into())
        } else {
            NativeError::Transport(err.kind().to_string())
        }
    })
}

/// The process id on the other end of a pipe handle.
fn peer_pid(
    pipe: &impl AsRawHandle,
    query: unsafe extern "system" fn(HANDLE, *mut u32) -> windows_sys::core::BOOL,
) -> Result<u32, NativeError> {
    let mut pid = 0u32;
    // SAFETY: the handle is a live pipe handle borrowed for the call.
    if unsafe { query(pipe.as_raw_handle() as HANDLE, &mut pid) } == 0 {
        return Err(foreign_owner());
    }
    Ok(pid)
}

/// Fail-closed: the peer must run as `own_sid`, and an unreadable identity is a
/// refusal, not a pass.
fn verify_peer(pid: u32, own_sid: &str) -> Result<(), NativeError> {
    match process_user_sid(pid) {
        Ok(sid) if sid == own_sid => Ok(()),
        _ => Err(foreign_owner()),
    }
}

fn current_user_sid() -> Result<String, NativeError> {
    // SAFETY: no preconditions.
    let pid = unsafe { GetCurrentProcessId() };
    process_user_sid(pid).map_err(|_| NativeError::Transport("user_sid".into()))
}

/// The string SID of the user a process runs as.
fn process_user_sid(pid: u32) -> Result<String, NativeError> {
    let failed = || NativeError::Transport("process_identity".into());
    // SAFETY: every handle opened here is closed by `OwnedHandle`; buffers are
    // sized by the first GetTokenInformation call and 8-byte aligned.
    unsafe {
        let process = OwnedHandle(OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid));
        if process.0.is_null() {
            return Err(failed());
        }
        let mut token: HANDLE = null_mut();
        if OpenProcessToken(process.0, TOKEN_QUERY, &mut token) == 0 {
            return Err(failed());
        }
        let token = OwnedHandle(token);
        let mut needed = 0u32;
        GetTokenInformation(token.0, TokenUser, null_mut(), 0, &mut needed);
        if needed == 0 {
            return Err(failed());
        }
        let mut buffer = vec![0u64; (needed as usize).div_ceil(8)];
        if GetTokenInformation(
            token.0,
            TokenUser,
            buffer.as_mut_ptr().cast(),
            needed,
            &mut needed,
        ) == 0
        {
            return Err(failed());
        }
        let user = &*(buffer.as_ptr() as *const TOKEN_USER);
        sid_to_string(user.User.Sid).ok_or_else(failed)
    }
}

/// `S-1-5-21-…` for a SID pointer.
///
/// # Safety
/// `sid` must point at a valid SID.
unsafe fn sid_to_string(sid: PSID) -> Option<String> {
    let mut wide: *mut u16 = null_mut();
    // SAFETY: caller guarantees `sid`; `wide` is freed with LocalFree below.
    unsafe {
        if ConvertSidToStringSidW(sid, &mut wide) == 0 || wide.is_null() {
            return None;
        }
        let mut len = 0;
        while *wide.add(len) != 0 {
            len += 1;
        }
        let text = String::from_utf16(std::slice::from_raw_parts(wide, len)).ok();
        LocalFree(wide.cast());
        text
    }
}

/// A process or token handle, closed on drop.
struct OwnedHandle(HANDLE);

impl Drop for OwnedHandle {
    fn drop(&mut self) {
        if !self.0.is_null() {
            // SAFETY: the handle was opened by this module and is closed once.
            unsafe { CloseHandle(self.0) };
        }
    }
}

/// A self-relative security descriptor from
/// `ConvertStringSecurityDescriptorToSecurityDescriptorW`, freed with
/// `LocalFree` on drop.
struct OwnedDescriptor(PSECURITY_DESCRIPTOR);

// SAFETY: the descriptor is an immutable heap block owned by this value; it is
// only read (by CreateNamedPipeW), so moving it across threads is sound. The
// accept loop runs on the async runtime and must be `Send`.
unsafe impl Send for OwnedDescriptor {}

impl OwnedDescriptor {
    /// `D:P(A;;GA;;;<sid>)`: protected DACL, one ACE, this user only.
    fn granting_only(sid: &str) -> Result<Self, NativeError> {
        let sddl: Vec<u16> = format!("D:P(A;;GA;;;{sid})")
            .encode_utf16()
            .chain(std::iter::once(0))
            .collect();
        let mut descriptor: PSECURITY_DESCRIPTOR = null_mut();
        // SAFETY: `sddl` is NUL-terminated and outlives the call.
        let ok = unsafe {
            ConvertStringSecurityDescriptorToSecurityDescriptorW(
                sddl.as_ptr(),
                SDDL_REVISION_1,
                &mut descriptor,
                null_mut(),
            )
        };
        if ok == 0 || descriptor.is_null() {
            return Err(NativeError::Transport("pipe_security_descriptor".into()));
        }
        Ok(Self(descriptor))
    }
}

impl Drop for OwnedDescriptor {
    fn drop(&mut self) {
        // SAFETY: allocated by ConvertStringSecurityDescriptorToSecurityDescriptorW.
        unsafe { LocalFree(self.0) };
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{Arc, Mutex};
    use windows_sys::Win32::Security::Authorization::{GetSecurityInfo, SE_KERNEL_OBJECT};
    use windows_sys::Win32::Security::{
        ACCESS_ALLOWED_ACE, ACL, ACL_SIZE_INFORMATION, AclSizeInformation,
        DACL_SECURITY_INFORMATION, GetAce, GetAclInformation,
    };

    /// `ACCESS_ALLOWED_ACE_TYPE` (winnt.h); its windows-sys home is a feature
    /// this crate does not otherwise need.
    const ACCESS_ALLOWED_ACE_TYPE: u8 = 0;

    fn test_pipe(tag: &str) -> OsString {
        pipe_name(Some(&format!("test-{}-{tag}", std::process::id()))).unwrap()
    }

    #[test]
    fn the_pipe_name_carries_this_users_sid() {
        let name = pipe_name(None).unwrap().into_string().unwrap();
        let sid = current_user_sid().unwrap();
        assert!(sid.starts_with("S-1-"), "{sid}");
        assert_eq!(name, format!(r"\\.\pipe\vn.frt.raicowork.native.{sid}"));
        // A test suffix is appended and sanitised, never replaces the SID.
        let suffixed = pipe_name(Some("t/../x 1")).unwrap().into_string().unwrap();
        assert_eq!(suffixed, format!("{name}.tx1"));
    }

    #[tokio::test]
    async fn a_second_server_on_the_same_name_is_refused_as_pipe_taken() {
        // RED when `first_pipe_instance(true)` is dropped (a squatter's pipe
        // would be silently shared) or the PermissionDenied mapping is lost.
        let name = test_pipe("taken");
        let own = current_user_sid().unwrap();
        let descriptor = OwnedDescriptor::granting_only(&own).unwrap();
        let _holder = create_instance(&name, &descriptor, true).expect("first instance");
        let err = listen(name, |_| {}).await.unwrap_err();
        assert_eq!(err.to_string(), "native_transport:pipe_taken");
    }

    #[tokio::test]
    async fn every_instance_grants_exactly_this_user() {
        // RED when the descriptor is applied to the first instance only, or
        // when the SDDL grows a second ACE: read back the DACL of the instance
        // behind each of N connections.
        const N: usize = 3;
        let name = test_pipe("dacl");
        let accepted = Arc::new(Mutex::new(Vec::new()));
        let listening = {
            let name = name.clone();
            let accepted = accepted.clone();
            tokio::spawn(
                async move { listen(name, move |c| accepted.lock().unwrap().push(c)).await },
            )
        };
        let own = current_user_sid().unwrap();
        let mut clients = Vec::new();
        for _ in 0..N {
            let mut client = None;
            for _ in 0..100 {
                if let Ok(c) = connect(&name).await {
                    client = Some(c);
                    break;
                }
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
            clients.push(client.expect("the app must be listening"));
        }
        for client in &clients {
            assert_eq!(dacl_of(client), vec![own.clone()]);
        }
        listening.abort();
    }

    /// The SIDs of the ACCESS_ALLOWED ACEs of the pipe behind `pipe`; panics on
    /// any other ACE type.
    fn dacl_of(pipe: &impl AsRawHandle) -> Vec<String> {
        // SAFETY: test-only reads of a descriptor returned by GetSecurityInfo,
        // freed with LocalFree.
        unsafe {
            let mut dacl: *mut ACL = null_mut();
            let mut descriptor: PSECURITY_DESCRIPTOR = null_mut();
            let status = GetSecurityInfo(
                pipe.as_raw_handle() as HANDLE,
                SE_KERNEL_OBJECT,
                DACL_SECURITY_INFORMATION,
                null_mut(),
                null_mut(),
                &mut dacl,
                null_mut(),
                &mut descriptor,
            );
            assert_eq!(status, 0, "GetSecurityInfo");
            assert!(!dacl.is_null(), "a NULL DACL grants everyone");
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
            let mut sids = Vec::new();
            for index in 0..info.AceCount {
                let mut ace: *mut c_void = null_mut();
                assert_ne!(GetAce(dacl, index, &mut ace), 0);
                let ace = &*(ace as *const ACCESS_ALLOWED_ACE);
                assert_eq!(ace.Header.AceType, ACCESS_ALLOWED_ACE_TYPE);
                let sid = (&ace.SidStart as *const u32).cast_mut().cast::<c_void>();
                sids.push(sid_to_string(sid).unwrap());
            }
            LocalFree(descriptor);
            sids
        }
    }

    #[test]
    fn a_peer_of_another_identity_or_unreadable_is_refused() {
        // RED when `verify_peer` passes on a failure to read the identity
        // (fail-open) or stops comparing the SID.
        let own = current_user_sid().unwrap();
        let me = unsafe { GetCurrentProcessId() };
        assert!(verify_peer(me, &own).is_ok());
        // Same process, but the pipe is expected to belong to LocalSystem.
        assert_eq!(
            verify_peer(me, "S-1-5-18").unwrap_err().to_string(),
            "native_transport:pipe_foreign_owner"
        );
        // pid 0 (System Idle) can never be opened: an unreadable peer.
        assert_eq!(
            verify_peer(0, &own).unwrap_err().to_string(),
            "native_transport:pipe_foreign_owner"
        );
    }

    #[tokio::test]
    async fn no_app_listening_is_app_not_running() {
        let err = connect(&test_pipe("nobody")).await.unwrap_err();
        assert_eq!(err.code(), "native_app_not_running");
    }
}
