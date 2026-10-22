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
//! * **Both ends check the other** (fail-closed):
//!   * the app reads the CLIENT's identity by impersonating it
//!     ([`client_user_sid`], AD-19) — the client's own token, whatever its
//!     integrity level, so a same-user bridge of an elevated browser is
//!     admitted. Not the client's process token: a Medium app cannot open an
//!     elevated process's token, and refused every such bridge as
//!     `pipe_foreign_owner`;
//!   * the bridge reads the SERVER's process token (a client cannot
//!     impersonate a server). A token of another user is `pipe_foreign_owner`;
//!     a process or token it cannot open (an elevated app, a Medium bridge) is
//!     `pipe_peer_unreadable` — refused, but named for what it is.
//! * **Accept loop** — a failed `connect()` ends that instance only; only a
//!   failure to CREATE an instance ends the listener.

use std::ffi::{OsString, c_void};
use std::os::windows::io::AsRawHandle;
use std::ptr::null_mut;
use std::sync::Arc;
use std::time::Duration;

use tokio::net::windows::named_pipe::{
    ClientOptions, NamedPipeClient, NamedPipeServer, ServerOptions,
};
use windows_sys::Win32::Foundation::{CloseHandle, ERROR_PIPE_BUSY, HANDLE, LocalFree};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1,
};
use windows_sys::Win32::Security::{
    GetTokenInformation, PSECURITY_DESCRIPTOR, PSID, RevertToSelf, SECURITY_ATTRIBUTES,
    TOKEN_QUERY, TOKEN_USER, TokenUser,
};
use windows_sys::Win32::System::Pipes::{GetNamedPipeServerProcessId, ImpersonateNamedPipeClient};
use windows_sys::Win32::System::Threading::{
    GetCurrentProcessId, GetCurrentThread, OpenProcess, OpenProcessToken, OpenThreadToken,
    PROCESS_QUERY_LIMITED_INFORMATION,
};

use crate::native::NativeError;

/// Everything before the SID in the pipe name.
const PIPE_PREFIX: &str = r"\\.\pipe\vn.frt.raicowork.native.";

/// How often a bridge retries a pipe whose instances are all busy. Short and
/// bounded: the accept loop creates the next instance before it hands off the
/// current one, so "busy" is a race of milliseconds, not a state.
const BUSY_RETRIES: u32 = 40;
const BUSY_PAUSE: Duration = Duration::from_millis(25);

/// `pipe_foreign_owner`: the process on the other end is another user.
fn foreign_owner() -> NativeError {
    NativeError::Transport("pipe_foreign_owner".into())
}

/// `pipe_peer_unreadable`: the identity of the other end could not be read, so
/// it is refused (fail-closed) — distinct from a peer proven to be someone else.
fn peer_unreadable() -> NativeError {
    NativeError::Transport("pipe_peer_unreadable".into())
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

/// The app's accept loop. Returns only on a failure to create an instance.
///
/// `on_conn` runs on the task that admitted the connection, hence `Fn + Send +
/// Sync`: the client's identity can only be read once it has written (see
/// [`admit`]), and one silent client must not hold up the loop.
pub(super) async fn listen<F>(name: OsString, on_conn: F) -> Result<(), NativeError>
where
    F: Fn(NamedPipeServer) + Send + Sync + 'static,
{
    let own_sid: Arc<str> = current_user_sid()?.into();
    let on_conn = Arc::new(on_conn);
    let descriptor = OwnedDescriptor::granting_only(&own_sid)?;
    let mut server = create_instance(&name, &descriptor, true)?;
    loop {
        let outcome = server.connect().await;
        // The next instance exists BEFORE this one is handed off or dropped: a
        // bridge arriving in between finds a pipe to open instead of
        // `NotFound` ("app not running"), and the name never lapses for a
        // squatter to take.
        let next = create_instance(&name, &descriptor, false)?;
        let Some(connected) = handoff(outcome, &mut server, next) else {
            tokio::time::sleep(super::ACCEPT_ERROR_PAUSE).await;
            continue;
        };
        let own_sid = own_sid.clone();
        let on_conn = on_conn.clone();
        tokio::spawn(async move {
            match admit(connected, &own_sid).await {
                Ok(connected) => on_conn(connected),
                // Dropping the instance disconnects that client; the loop goes
                // on serving this user's bridges.
                Err(err) => eprintln!("agentos_cowork_native connection_refused={err}"),
            }
        });
    }
}

/// One turn of the accept loop once `connect()` has finished and `next` exists:
/// `server` becomes `next`, and the finished instance is returned to be served
/// — or, when its `connect()` failed, logged and dropped. A per-connection
/// failure ends that connection, never the listener.
fn handoff(
    outcome: std::io::Result<()>,
    server: &mut NamedPipeServer,
    next: NamedPipeServer,
) -> Option<NamedPipeServer> {
    let finished = std::mem::replace(server, next);
    match outcome {
        Ok(()) => Some(finished),
        Err(err) => {
            eprintln!("agentos_cowork_native connect_failed={err}");
            None
        }
    }
}

/// Admits a connected client only when it runs as `own_sid`.
///
/// `ImpersonateNamedPipeClient` needs data read from the pipe first
/// (`ERROR_CANNOT_IMPERSONATE`); the bridge writes `bridge.hello` at once, and
/// the pipe is readable when the runtime's read-ahead has taken it from the
/// kernel. The frame itself stays buffered for the frame router.
async fn admit(conn: NamedPipeServer, own_sid: &str) -> Result<NamedPipeServer, NativeError> {
    conn.readable()
        .await
        .map_err(|err| NativeError::Transport(err.to_string()))?;
    if client_user_sid(&conn)? == own_sid {
        Ok(conn)
    } else {
        Err(foreign_owner())
    }
}

/// The SID of the user the client of `pipe` runs as, from the client's own
/// token (impersonation, identification level is enough).
///
/// Synchronous on purpose: impersonation belongs to the calling OS thread, so
/// nothing may yield between `ImpersonateNamedPipeClient` and `RevertToSelf`
/// (an `.await` could resume this task on another thread and leave a runtime
/// thread impersonating). [`Reverting`] reverts on every path, and aborts the
/// process if it cannot.
fn client_user_sid(pipe: &NamedPipeServer) -> Result<String, NativeError> {
    // SAFETY: a live pipe handle borrowed for the call.
    if unsafe { ImpersonateNamedPipeClient(pipe.as_raw_handle() as HANDLE) } == 0 {
        return Err(peer_unreadable());
    }
    let _revert = Reverting;
    let mut token: HANDLE = null_mut();
    // SAFETY: OpenAsSelf = TRUE checks access as the process, not as the client
    // being impersonated; `token` is closed by `OwnedHandle` before the revert.
    if unsafe { OpenThreadToken(GetCurrentThread(), TOKEN_QUERY, 1, &mut token) } == 0 {
        return Err(peer_unreadable());
    }
    let token = OwnedHandle(token);
    // SAFETY: a live token handle opened with TOKEN_QUERY.
    unsafe { token_user_sid(token.0) }.ok_or_else(peer_unreadable)
}

/// Ends the impersonation of [`client_user_sid`] when dropped. A thread that
/// cannot revert would go on running the app's code as someone else's token:
/// the process aborts instead (fail-closed).
struct Reverting;

impl Drop for Reverting {
    fn drop(&mut self) {
        // SAFETY: no preconditions.
        if unsafe { RevertToSelf() } == 0 {
            eprintln!("agentos_cowork_native revert_to_self_failed");
            std::process::abort();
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
    verify_server(server_pid(&client)?, &current_user_sid()?)?;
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

/// The id of the process serving the pipe the bridge opened.
fn server_pid(pipe: &NamedPipeClient) -> Result<u32, NativeError> {
    let mut pid = 0u32;
    // SAFETY: the handle is a live pipe handle borrowed for the call.
    if unsafe { GetNamedPipeServerProcessId(pipe.as_raw_handle() as HANDLE, &mut pid) } == 0 {
        return Err(peer_unreadable());
    }
    Ok(pid)
}

/// Fail-closed: the server must run as `own_sid`. A token of another user is
/// `pipe_foreign_owner`; an identity that cannot be read is a refusal too
/// (`pipe_peer_unreadable`), never a pass.
fn verify_server(pid: u32, own_sid: &str) -> Result<(), NativeError> {
    match process_user_sid(pid) {
        Ok(sid) if sid == own_sid => Ok(()),
        Ok(_) => Err(foreign_owner()),
        Err(_) => Err(peer_unreadable()),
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
    // SAFETY: every handle opened here is closed by `OwnedHandle`.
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
        token_user_sid(token.0).ok_or_else(failed)
    }
}

/// `S-1-5-21-…` of the user of a token.
///
/// # Safety
/// `token` must be a live token handle opened with `TOKEN_QUERY`.
unsafe fn token_user_sid(token: HANDLE) -> Option<String> {
    // SAFETY: buffers are sized by the first GetTokenInformation call and
    // 8-byte aligned; the caller guarantees `token`.
    unsafe {
        let mut needed = 0u32;
        GetTokenInformation(token, TokenUser, null_mut(), 0, &mut needed);
        if needed == 0 {
            return None;
        }
        let mut buffer = vec![0u64; (needed as usize).div_ceil(8)];
        if GetTokenInformation(
            token,
            TokenUser,
            buffer.as_mut_ptr().cast(),
            needed,
            &mut needed,
        ) == 0
        {
            return None;
        }
        let user = &*(buffer.as_ptr() as *const TOKEN_USER);
        sid_to_string(user.User.Sid)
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
    fn a_server_of_another_identity_or_unreadable_is_refused() {
        // RED when `verify_server` passes on a failure to read the identity
        // (fail-open), stops comparing the SID, or names an unreadable peer a
        // foreign owner (the field case: a Medium bridge and an elevated app).
        let own = current_user_sid().unwrap();
        let me = unsafe { GetCurrentProcessId() };
        assert!(verify_server(me, &own).is_ok());
        // Same process, but the pipe is expected to belong to LocalSystem.
        assert_eq!(
            verify_server(me, "S-1-5-18").unwrap_err().to_string(),
            "native_transport:pipe_foreign_owner"
        );
        // pid 0 (System Idle) can never be opened: an unreadable peer.
        assert_eq!(
            verify_server(0, &own).unwrap_err().to_string(),
            "native_transport:pipe_peer_unreadable"
        );
    }

    /// `true` when the calling thread has an impersonation token.
    fn impersonating() -> bool {
        use windows_sys::Win32::Foundation::{ERROR_NO_TOKEN, GetLastError};
        let mut token: HANDLE = null_mut();
        // SAFETY: test-only query of the current thread.
        let opened = unsafe { OpenThreadToken(GetCurrentThread(), TOKEN_QUERY, 1, &mut token) };
        if opened != 0 {
            drop(OwnedHandle(token));
            return true;
        }
        assert_eq!(unsafe { GetLastError() }, ERROR_NO_TOKEN);
        false
    }

    #[tokio::test]
    async fn the_client_is_identified_from_its_own_token_and_the_thread_reverts() {
        // AD-19. RED when the client check goes back to the client's PROCESS
        // token (removed with this test's helpers: a Medium app cannot open an
        // elevated bridge's — manual evidence in the handoff), or when the
        // impersonation is not reverted on the success path.
        let name = test_pipe("impersonate");
        let own = current_user_sid().unwrap();
        let descriptor = OwnedDescriptor::granting_only(&own).unwrap();
        let server = create_instance(&name, &descriptor, true).unwrap();
        let mut client = ClientOptions::new().open(&name).unwrap();
        server.connect().await.unwrap();
        tokio::io::AsyncWriteExt::write_all(&mut client, b"x")
            .await
            .unwrap();
        server.readable().await.unwrap();
        assert!(!impersonating());
        assert_eq!(client_user_sid(&server).unwrap(), own);
        assert!(!impersonating(), "the thread must revert after the check");
        // And `admit` lets this user's client through with its data intact.
        let mut admitted = admit(server, &own).await.expect("same user");
        let mut byte = [0u8; 1];
        tokio::io::AsyncReadExt::read_exact(&mut admitted, &mut byte)
            .await
            .unwrap();
        assert_eq!(&byte, b"x");
        assert!(!impersonating());
    }

    #[tokio::test]
    async fn a_failed_connect_ends_that_instance_not_the_listener() {
        // RED when a per-connection `connect()` error ends the accept loop
        // again (the old `server.connect().await?`): the loop must go on with
        // the fresh instance, which serves the next client.
        let name = test_pipe("handoff");
        let own = current_user_sid().unwrap();
        let descriptor = OwnedDescriptor::granting_only(&own).unwrap();
        let mut server = create_instance(&name, &descriptor, true).unwrap();
        let next = create_instance(&name, &descriptor, false).unwrap();
        let next_handle = next.as_raw_handle();
        let injected = std::io::Error::from(std::io::ErrorKind::BrokenPipe);
        assert!(handoff(Err(injected), &mut server, next).is_none());
        assert_eq!(
            server.as_raw_handle(),
            next_handle,
            "serving the fresh instance"
        );
        let _client = ClientOptions::new()
            .open(&name)
            .expect("the name is still served");
        server.connect().await.expect("the fresh instance accepts");
        // A successful connect hands the finished instance out.
        let next = create_instance(&name, &descriptor, false).unwrap();
        assert!(handoff(Ok(()), &mut server, next).is_some());
    }

    #[tokio::test]
    async fn no_app_listening_is_app_not_running() {
        let err = connect(&test_pipe("nobody")).await.unwrap_err();
        assert_eq!(err.code(), "native_app_not_running");
    }
}
