//! The app ⇄ bridge transport: the one place that knows what the per-user
//! channel between the running app and the bridge process Chrome launched *is*
//! on each OS (spec `cowork-windows` §Design 2, R-1).
//!
//! * **Unix** — a socket in a `0700`, owner-checked directory under the
//!   per-user runtime directory.
//! * **Windows** — a named pipe whose name carries the user's SID and whose
//!   security descriptor grants exactly that SID; both ends verify the identity
//!   of the process on the other side ([`windows`]).
//!
//! Deliberately not a TCP port on either OS: a loopback port is reachable by
//! every process *and* every page in a browser, while these are reachable by
//! this user only.
//!
//! Exactly three things are exported — [`bridge_endpoint`], [`listen`] and
//! [`connect`] — and every connection is a plain `AsyncRead + AsyncWrite +
//! Unpin`, so the frame router (`bridge::serve_connection`) and the relay
//! (`bridge::run_bridge`) are one implementation for every OS.

use crate::native::NativeError;

#[cfg(windows)]
#[path = "transport_windows.rs"]
mod windows;

/// Where the app listens: a socket path on Unix, a pipe name on Windows.
#[cfg(unix)]
pub type Endpoint = std::path::PathBuf;
#[cfg(windows)]
pub type Endpoint = std::ffi::OsString;

/// One accepted connection, app side.
#[cfg(unix)]
pub type ServerConn = tokio::net::UnixStream;
#[cfg(windows)]
pub type ServerConn = tokio::net::windows::named_pipe::NamedPipeServer;

/// The bridge's connection to the app.
#[cfg(unix)]
pub type ClientConn = tokio::net::UnixStream;
#[cfg(windows)]
pub type ClientConn = tokio::net::windows::named_pipe::NamedPipeClient;

/// Test hook (Windows): a suffix appended to the pipe name so a test never
/// touches the pipe of the RUNNING app (D-8). Read only in sandbox builds; the
/// Unix tests get the same isolation through `TMPDIR` + `USER`.
#[cfg(cowork_sandbox)]
pub const PIPE_SUFFIX_ENV: &str = "AGENTOS_COWORK_BRIDGE_PIPE_SUFFIX";

/// How long the accept loop pauses after a failed `accept()` / `connect()`, so
/// an error that repeats at once (out of descriptors: EMFILE/ENFILE) cannot spin
/// it. Short: a client is never kept waiting longer than this.
const ACCEPT_ERROR_PAUSE: std::time::Duration = std::time::Duration::from_millis(50);

/// The endpoint of this user's app.
///
/// Fallible because on Windows the name carries the user's SID, read from the
/// process token; a failure there is reported, never replaced by a guess.
#[cfg(unix)]
pub fn bridge_endpoint() -> Result<Endpoint, NativeError> {
    let user = std::env::var("USER").unwrap_or_else(|_| "user".to_string());
    Ok(socket_path_in(
        &socket_base(
            std::env::var("XDG_RUNTIME_DIR").ok(),
            std::env::var("TMPDIR").ok(),
        ),
        &user,
    ))
}

#[cfg(windows)]
pub fn bridge_endpoint() -> Result<Endpoint, NativeError> {
    #[cfg(cowork_sandbox)]
    let suffix = std::env::var(PIPE_SUFFIX_ENV)
        .ok()
        .filter(|v| !v.trim().is_empty());
    #[cfg(not(cowork_sandbox))]
    let suffix: Option<String> = None;
    windows::pipe_name(suffix.as_deref())
}

/// The endpoint of a test (sandbox builds, Windows): the app's pipe name with
/// `suffix` appended, exactly as a child started with [`PIPE_SUFFIX_ENV`]
/// computes it.
#[cfg(all(windows, cowork_sandbox))]
pub fn endpoint_with_suffix(suffix: &str) -> Result<Endpoint, NativeError> {
    windows::pipe_name(Some(suffix))
}

/// The app's accept loop. Calls `on_conn` once per accepted connection and only
/// returns on a failure to listen (bind). A failed `accept()` ends that one
/// connection, never the loop.
///
/// On Windows `on_conn` must be `Fn + Send + Sync + 'static`: a client is
/// admitted on a task of its own once its identity is read.
#[cfg(unix)]
pub async fn listen<F>(endpoint: Endpoint, mut on_conn: F) -> Result<(), NativeError>
where
    F: FnMut(ServerConn),
{
    prepare_socket_dir(&endpoint)?;
    // A stale socket from a previous run would make bind fail with EADDRINUSE;
    // removing it is safe because the directory is owner-only.
    let _ = std::fs::remove_file(&endpoint);
    let listener = tokio::net::UnixListener::bind(&endpoint)
        .map_err(|e| NativeError::Transport(e.kind().to_string()))?;
    loop {
        if let Some(pause) = accepted(listener.accept().await.map(|(s, _)| s), &mut on_conn) {
            tokio::time::sleep(pause).await;
        }
    }
}

/// One `accept()` outcome: a connection goes to `on_conn`; an error is logged
/// and answered with the pause to take before the next `accept()`.
#[cfg(unix)]
fn accepted<F>(outcome: std::io::Result<ServerConn>, on_conn: &mut F) -> Option<std::time::Duration>
where
    F: FnMut(ServerConn),
{
    match outcome {
        Ok(stream) => {
            on_conn(stream);
            None
        }
        Err(err) => {
            eprintln!("agentos_cowork_native accept_failed={err}");
            Some(ACCEPT_ERROR_PAUSE)
        }
    }
}

#[cfg(windows)]
pub async fn listen<F>(endpoint: Endpoint, on_conn: F) -> Result<(), NativeError>
where
    F: Fn(ServerConn) + Send + Sync + 'static,
{
    windows::listen(endpoint, on_conn).await
}

/// The bridge's side: connect to the app. `AppNotRunning` when nobody listens.
#[cfg(unix)]
pub async fn connect(endpoint: &Endpoint) -> Result<ClientConn, NativeError> {
    tokio::net::UnixStream::connect(endpoint)
        .await
        .map_err(|_| NativeError::AppNotRunning)
}

#[cfg(windows)]
pub async fn connect(endpoint: &Endpoint) -> Result<ClientConn, NativeError> {
    windows::connect(endpoint).await
}

/// An endpoint private to one test (D-8), never the running app's: a socket in
/// a temporary directory on Unix, the app's pipe name plus a test suffix on
/// Windows.
#[cfg(test)]
pub(crate) fn test_endpoint(tag: &str) -> Endpoint {
    let unique = format!("test-{}-{tag}", std::process::id());
    #[cfg(unix)]
    return std::env::temp_dir()
        .join(format!("cowork-bridge-{unique}"))
        .join("native.sock");
    #[cfg(windows)]
    return windows::pipe_name(Some(&unique)).expect("pipe name");
}

/// The runtime base directory: `XDG_RUNTIME_DIR`, then `TMPDIR`, then `/tmp`.
///
/// In the per-user runtime directory: `$XDG_RUNTIME_DIR` when the session has
/// one (Linux: `/run/user/<uid>`, owner-only and wiped at logout), else the
/// per-user temporary directory (`$TMPDIR`, private on macOS: `/var/folders/…`),
/// else `/tmp`. The `cowork-<user>` directory is created `0700` and its owner is
/// checked before binding (`prepare_socket_dir`), because under a shared `/tmp`
/// another local user could pre-create it.
///
/// Only an absolute value counts; a relative or empty variable would put the
/// socket wherever the process happens to be started.
#[cfg(unix)]
fn socket_base(xdg_runtime_dir: Option<String>, tmpdir: Option<String>) -> std::path::PathBuf {
    [xdg_runtime_dir, tmpdir]
        .into_iter()
        .flatten()
        .map(|v| std::path::PathBuf::from(v.trim()))
        .find(|p| p.is_absolute())
        .unwrap_or_else(|| std::path::PathBuf::from("/tmp"))
}

#[cfg(unix)]
fn socket_path_in(base: &std::path::Path, user: &str) -> std::path::PathBuf {
    let safe_user: String = user
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
        .take(32)
        .collect();
    base.join(format!("cowork-{safe_user}")).join("native.sock")
}

/// Creates the socket's parent directory with owner-only permissions, and
/// refuses one this user does not own.
///
/// The directory may already exist — under a shared `/tmp` another local user
/// can create `cowork-<user>` first and then read every frame. So it must be a
/// real directory (not a symlink) owned by the uid this process writes files
/// as. That uid is read from a probe file created inside the directory, which
/// needs no `libc`; creating the probe fails outright in a directory someone
/// else made private.
#[cfg(unix)]
fn prepare_socket_dir(path: &std::path::Path) -> Result<(), NativeError> {
    use std::os::unix::fs::{MetadataExt as _, PermissionsExt as _};
    let Some(dir) = path.parent() else {
        return Err(NativeError::Transport("socket_path".into()));
    };
    let io = |e: std::io::Error| NativeError::Transport(e.kind().to_string());
    std::fs::create_dir_all(dir).map_err(io)?;
    let meta = std::fs::symlink_metadata(dir).map_err(io)?;
    if !meta.file_type().is_dir() {
        return Err(NativeError::Transport("socket_dir_not_a_directory".into()));
    }
    let probe = dir.join(format!(".owner-probe-{}", std::process::id()));
    let _ = std::fs::remove_file(&probe);
    let probe_uid = std::fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&probe)
        .and_then(|f| f.metadata())
        .map(|m| m.uid());
    let _ = std::fs::remove_file(&probe);
    if probe_uid.map_err(io)? != meta.uid() {
        return Err(NativeError::Transport("socket_dir_foreign_owner".into()));
    }
    std::fs::set_permissions(dir, std::fs::Permissions::from_mode(0o700)).map_err(io)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    #[cfg(unix)]
    use super::*;
    #[cfg(unix)]
    use std::path::PathBuf;

    #[test]
    #[cfg(unix)]
    fn the_bridge_socket_lives_in_a_private_per_user_directory() {
        let path = bridge_endpoint().unwrap();
        assert_eq!(path.file_name().unwrap(), "native.sock");
        let dir = path.parent().unwrap();
        assert!(
            dir.to_string_lossy().contains("cowork-"),
            "{}",
            dir.display()
        );
        prepare_socket_dir(&path).expect("create the socket directory");
        use std::os::unix::fs::PermissionsExt as _;
        let mode = std::fs::metadata(dir).unwrap().permissions().mode() & 0o777;
        // RED when the directory is created with default permissions: another
        // local user could then connect to the bridge.
        assert_eq!(mode, 0o700, "socket dir must be owner-only");
    }

    #[test]
    #[cfg(unix)]
    fn the_runtime_dir_wins_over_tmp_and_only_absolute_values_count() {
        // RED when the base ignores XDG_RUNTIME_DIR (TD-0517).
        assert_eq!(
            socket_base(Some("/run/user/501".into()), Some("/var/tmp".into())),
            PathBuf::from("/run/user/501")
        );
        assert_eq!(
            socket_base(None, Some("/var/folders/x/T/".into())),
            PathBuf::from("/var/folders/x/T/")
        );
        assert_eq!(
            socket_base(Some("relative".into()), Some("".into())),
            PathBuf::from("/tmp")
        );
        assert_eq!(
            socket_path_in(std::path::Path::new("/run/user/501"), "an/../na"),
            PathBuf::from("/run/user/501/cowork-anna/native.sock")
        );
    }

    #[tokio::test]
    #[cfg(unix)]
    async fn a_failed_accept_ends_that_connection_not_the_loop() {
        // RED when an `accept()` error ends the listener again (the old
        // `listener.accept().await…?`), or when it is retried with no pause
        // (EMFILE repeats at once and would spin the loop).
        let mut served = 0;
        let emfile = std::io::Error::from_raw_os_error(24);
        let pause = accepted(Err(emfile), &mut |_| served += 1);
        assert_eq!(pause, Some(ACCEPT_ERROR_PAUSE));
        assert!(!ACCEPT_ERROR_PAUSE.is_zero());
        let (a, _b) = tokio::net::UnixStream::pair().unwrap();
        assert_eq!(accepted(Ok(a), &mut |_| served += 1), None);
        assert_eq!(served, 1);
    }

    #[test]
    #[cfg(unix)]
    fn a_socket_dir_that_is_a_symlink_is_refused() {
        // Someone else's `cowork-<user>` would be a symlink or a foreign-owned
        // directory; RED when `prepare_socket_dir` follows it blindly.
        let base = std::env::temp_dir().join(format!("cowork-td0517-{}", std::process::id()));
        let target = base.join("real");
        let link = base.join("cowork-someone");
        std::fs::create_dir_all(&target).unwrap();
        let _ = std::fs::remove_file(&link);
        std::os::unix::fs::symlink(&target, &link).unwrap();
        let err = prepare_socket_dir(&link.join("native.sock")).unwrap_err();
        assert_eq!(err.code(), "native_transport");
        assert!(
            err.to_string().contains("socket_dir_not_a_directory"),
            "{err}"
        );
        // A directory this process owns passes, and leaves no probe behind.
        prepare_socket_dir(&target.join("native.sock")).unwrap();
        assert_eq!(std::fs::read_dir(&target).unwrap().count(), 0);
        std::fs::remove_dir_all(&base).unwrap();
    }
}
