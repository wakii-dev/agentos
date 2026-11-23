//! The two sides of a boundary, compared in one place.
//!
//! Three contracts this host shares with code it does not compile:
//!
//! 1. **The native-messaging envelope** — `apps/cowork-extension/src/native.ts`.
//!    A frame type one side knows and the other does not is not a compile
//!    error anywhere; it is a job that waits for an answer that was rejected as
//!    `unknown_type`.
//! 2. **The recorded-step format** —
//!    `services/runtime/skill_types/_schemas.py::RECORDED_STEP_SCHEMA`. The host
//!    refuses to persist a recording the server would reject, which only works
//!    while the two lists are the same list.
//! 3. **The native host name** — the extension connects by it and the OS
//!    resolves the host by it, so the sample manifest must carry the same
//!    string.
//!
//! These are textual comparisons against the real source files on purpose: a
//! generated binding would make them agree by construction, and there is no
//! generator for either of these two surfaces (the job `payload` is
//! `additionalProperties: true`, and the recorded-step schema lives in Python).

use std::fs;
use std::path::PathBuf;

fn repo_root() -> PathBuf {
    // CARGO_MANIFEST_DIR = apps/cowork/src-tauri
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../..")
        .canonicalize()
        .expect("repo root")
}

fn read(relative: &str) -> String {
    let path = repo_root().join(relative);
    fs::read_to_string(&path).unwrap_or_else(|e| panic!("read {}: {e}", path.display()))
}

/// The same source with comment-only lines dropped.
///
/// Needed for the "this call must NOT exist" pins: these modules *document* the
/// commands they deliberately do not send (that is the whole explanation of
/// AD-1), so a plain `contains` would match the explanation and report the
/// opposite of the truth. Line-granular on purpose — enough to tell prose from
/// code, with no TypeScript parser in a Rust test.
fn code_only(source: &str) -> String {
    source
        .lines()
        .filter(|line| {
            let trimmed = line.trim_start();
            !(trimmed.starts_with("//") || trimmed.starts_with("/*") || trimmed.starts_with('*'))
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// Pulls `["a", "b"]` out of a `const X = [...] as const;` in TypeScript.
fn ts_list(source: &str, name: &str) -> Vec<String> {
    let declaration = source
        .find(&format!("const {name} = ["))
        .unwrap_or_else(|| panic!("{name} must exist in native.ts"));
    let open = source[declaration..].find('[').expect("list opens") + declaration;
    let close = source[open..].find(']').expect("list closes") + open;
    split_quoted(&source[open + 1..close])
}

/// Pulls `["a", "b"]` out of a Python schema `"enum": [...]`.
fn py_enum_after(source: &str, anchor: &str) -> Vec<String> {
    let start = source
        .find(anchor)
        .unwrap_or_else(|| panic!("{anchor} must exist in _schemas.py"));
    let open = source[start..].find('[').expect("enum opens") + start;
    let close = source[open..].find(']').expect("enum closes") + open;
    split_quoted(&source[open + 1..close])
}

fn split_quoted(body: &str) -> Vec<String> {
    body.split(',')
        .map(|part| part.trim().trim_matches('"').trim().to_string())
        .filter(|part| !part.is_empty())
        .collect()
}

#[test]
fn the_two_sides_agree_on_the_envelope() {
    let extension = read("apps/cowork-extension/src/native.ts");

    assert_eq!(
        ts_list(&extension, "HOST_MESSAGE_TYPES"),
        cowork::native::HOST_MESSAGE_TYPES
            .iter()
            .map(|t| t.to_string())
            .collect::<Vec<_>>(),
        "the host sends frame types the extension does not accept"
    );
    assert_eq!(
        ts_list(&extension, "EXTENSION_MESSAGE_TYPES"),
        cowork::native::EXTENSION_MESSAGE_TYPES
            .iter()
            .map(|t| t.to_string())
            .collect::<Vec<_>>(),
        "the extension answers with frame types the host rejects"
    );
    assert!(
        extension.contains(&format!(
            "export const ENVELOPE_VERSION = {};",
            cowork::native::ENVELOPE_VERSION
        )),
        "envelope version drifted"
    );
    assert!(
        extension.contains(&format!(
            "export const NATIVE_HOST_NAME = \"{}\";",
            cowork::native::NATIVE_HOST_NAME
        )),
        "native host name drifted"
    );
}

#[test]
fn the_sample_host_manifest_registers_the_name_the_extension_connects_by() {
    let manifest: serde_json::Value = serde_json::from_str(&read(
        "apps/cowork-extension/native-messaging/vn.frt.raicowork.host.json",
    ))
    .expect("the sample manifest must be valid JSON");
    assert_eq!(
        manifest["name"].as_str(),
        Some(cowork::native::NATIVE_HOST_NAME)
    );
    assert_eq!(manifest["type"].as_str(), Some("stdio"));
}

#[test]
fn the_recorded_step_format_is_the_servers() {
    let schema = read("services/runtime/skill_types/_schemas.py");

    // RED when either side adds an action alone: a recording the host accepted
    // would be refused by the server's jsonschema after the upload, with the
    // job already reported as succeeded.
    assert_eq!(
        py_enum_after(&schema, "\"action\""),
        cowork::jobs::RECORDED_ACTIONS
            .iter()
            .map(|a| a.to_string())
            .collect::<Vec<_>>(),
    );
    assert_eq!(
        py_enum_after(&schema, "\"strategy\""),
        cowork::jobs::SELECTOR_STRATEGIES
            .iter()
            .map(|s| s.to_string())
            .collect::<Vec<_>>(),
    );
    // H1 `capture_page`: the saved page's `filename` cap is the schema's, so a
    // name the host accepts is one the server stores.
    assert!(
        schema.contains(&format!(
            "\"filename\": {{\"type\": \"string\", \"minLength\": 1, \"maxLength\": {},",
            cowork::jobs::capture::FILENAME_MAX_CHARS
        )),
        "RECORDED_STEP_SCHEMA.filename and jobs::capture::FILENAME_MAX_CHARS drifted"
    );
    // And the extension works from the same list, not a third copy.
    let steps = read("apps/cowork-extension/src/steps.ts");
    assert_eq!(
        ts_list(&steps, "RECORDED_ACTIONS"),
        cowork::jobs::RECORDED_ACTIONS
            .iter()
            .map(|a| a.to_string())
            .collect::<Vec<_>>(),
    );
    assert_eq!(
        ts_list(&steps, "SELECTOR_STRATEGIES"),
        cowork::jobs::SELECTOR_STRATEGIES
            .iter()
            .map(|s| s.to_string())
            .collect::<Vec<_>>(),
    );
}

#[test]
fn the_extension_reads_the_payload_keys_the_host_forwards() {
    // The job `payload` is `additionalProperties: true` by design, so there is
    // no schema to generate from: this is the pin that the key the host sends
    // is the key the extension looks for.
    // The host-message handlers span the service worker and the replay job
    // module it delegates `replay.*` to (split for size, R-13).
    let worker =
        read("apps/cowork-extension/src/sw.ts") + &read("apps/cowork-extension/src/replay-job.ts");
    for key in cowork::jobs::EXTENSION_PAYLOAD_KEYS {
        // `origin` and `recording_id` are forwarded for the extension's own
        // bookkeeping and may be unread; the ones that change behaviour must
        // be read, or the step runs with a default nobody chose.
        if matches!(*key, "steps" | "dynamic_params") {
            assert!(
                worker.contains(&format!("message.{key}")),
                "the extension must read payload.{key}"
            );
        }
    }
    assert!(
        worker.contains("message.start_url"),
        "record.start needs it"
    );
    // R-13: the pause the host relies on before a form submit.
    assert!(
        code_only(&worker).contains("message.stop_before_seq"),
        "replay.start must read stop_before_seq, or a confirmed submit runs unpaused"
    );
    // R-6 (spec cowork-sheet-row-enrich): the host forwards `tab` only as the
    // one value both sides spell the same way; a mismatch would make every
    // dedicated job `invalid_tab` in the extension.
    assert!(
        code_only(&worker).contains(&format!("message.{}", cowork::jobs::payload::TAB)),
        "replay.start must read tab, or a 200-row run takes over the person's tab"
    );
    let host_input = read("apps/cowork-extension/src/host-input.ts");
    assert!(
        host_input.contains(&format!(
            "export const DEDICATED_TAB = \"{}\";",
            cowork::jobs::pace::DEDICATED_TAB
        )),
        "jobs::pace::DEDICATED_TAB and host-input.ts::DEDICATED_TAB drifted"
    );
    // `pace` is the host's own business (it spaces the jobs): never forwarded,
    // so the extension must not look for it.
    assert!(
        !cowork::jobs::EXTENSION_PAYLOAD_KEYS.contains(&cowork::jobs::payload::PACE),
        "the host must not forward pace"
    );
    assert!(
        !code_only(&worker).contains("message.pace"),
        "the extension must not read a key the host keeps"
    );
    // The inverse direction, which is the half that broke (AD-1): a key the
    // host does NOT forward must not be read either, or the extension silently
    // runs on `undefined`. `download_dir` is the case — the host kept sending a
    // folder no extension can honour, so both sides now agree it is absent.
    assert!(
        !cowork::jobs::EXTENSION_PAYLOAD_KEYS.contains(&"download_dir"),
        "the host must not forward a folder the extension cannot write to"
    );
    assert!(
        !code_only(&worker).contains("message.download_dir"),
        "sw.ts must not read a key the host no longer sends"
    );
    let replay = read("apps/cowork-extension/src/replay.ts");
    assert!(
        !code_only(&replay).contains("setDownloadBehavior"),
        "neither CDP download-folder command is reachable from a tab-scoped \
         debugger session; calling one failed every downloading job"
    );
    // And the extension must not look for the upload grant, which never leaves
    // this host. Comment-blind for the same reason as above: `sw.ts` explains
    // that it holds no presigned URL, and the explanation must not satisfy the
    // check.
    assert!(
        !code_only(&worker).contains("message.upload"),
        "no presigned URL in the extension"
    );
}

#[test]
fn the_extension_outcome_the_host_reads_is_the_one_the_extension_sends() {
    // The shapes `jobs::read_extension_outcome` branches on, as the service
    // worker actually sends them (`src/sw.ts`, `src/replay.ts`).
    let worker = read("apps/cowork-extension/src/sw.ts");
    let replay = read("apps/cowork-extension/src/replay.ts");

    for status in ["success", "login_required", "failed"] {
        assert!(
            replay.contains(&format!("status: \"{status}\"")),
            "the replayer must be able to report {status}"
        );
    }
    // A recording comes back as `steps`, which is what makes the host treat it
    // as a recording rather than a plain success.
    assert!(worker.contains("status: \"success\", steps"));
    // And the host's two body members for the non-success cases exist.
    assert!(
        replay.contains("system:"),
        "login_required names the system"
    );
    assert!(replay.contains("reason:"), "a failure carries a reason");
}

/// The download report, pinned member-by-member on both sides (AD-1).
///
/// This is the seam the old design broke at: the host asked for a folder and
/// read back a bare *name*, the extension could do neither, and every unit test
/// on both sides stayed green. So the three members are listed **once** here,
/// then used to (a) build a body the host's real parser must accept and
/// (b) assert the extension's own type declares them. Rename a member on either
/// side and this fails.
#[test]
fn the_download_report_members_are_the_same_on_both_sides() {
    const MEMBERS: [&str; 3] = ["id", "path", "bytes"];

    // (a) the host's parser accepts exactly this object…
    let mut body = serde_json::Map::new();
    body.insert(MEMBERS[0].into(), serde_json::json!(7));
    body.insert(
        MEMBERS[1].into(),
        serde_json::json!("/Users/an/Downloads/bang-ke.csv"),
    );
    body.insert(MEMBERS[2].into(), serde_json::json!(40));
    let report = cowork::jobs::read_download_report(&serde_json::Value::Object(body))
        .expect("the host must parse the report the extension sends");
    assert_eq!(report.id, 7);
    assert_eq!(report.bytes, 40);
    assert_eq!(
        report.path,
        std::path::PathBuf::from("/Users/an/Downloads/bang-ke.csv")
    );

    // …(b) and the extension's type declares the same members.
    let downloads = read("apps/cowork-extension/src/downloads.ts");
    for member in MEMBERS {
        assert!(
            downloads.contains(&format!("readonly {member}:")),
            "CompletedDownload must declare `{member}`"
        );
    }
    // The path is absolute because it comes from `DownloadItem.filename`, and
    // the host's containment check depends on that: a relative path is refused
    // (`downloads::accept_downloaded`), so a change to a bare name here would
    // fail every job rather than fall back.
    assert!(
        downloads.contains("item.filename"),
        "the path must be Chrome's own absolute filename"
    );
    assert!(
        downloads.contains("item.fileSize"),
        "the size must be Chrome's own on-disk size, which the host verifies"
    );
}

/// The fourth contract: **the launch itself**.
///
/// Chrome talks only to a host *it* launched, and it launches this very binary
/// with the calling extension's origin in argv. Everything else in this file
/// pins the frames that travel once the channel exists; this pins that the
/// channel can exist at all.
///
/// RED when the dispatch in `src/main.rs` is removed: `run_bridge` then has no
/// caller, Chrome's process starts the whole Tauri app instead of relaying (so
/// it never exits and this fails on the deadline), and the extension waits on a
/// native port nobody holds. That is how it shipped in 0.1.8 — the bridge
/// listener was wired on the app side and nothing ever drove the Chrome side.
#[test]
fn chrome_launching_the_binary_relays_instead_of_starting_the_app() {
    // A pinned id that is deliberately NOT the origin passed in: `check_origin`
    // refuses before any socket is touched, so the result is the same whether
    // or not the real app happens to be running on this machine.
    let mut child = std::process::Command::new(env!("CARGO_BIN_EXE_cowork"))
        .arg("chrome-extension://abcdefghijklmnopabcdefghijklmnop/")
        .arg("--parent-window=0")
        .env(
            cowork::native::EXTENSION_ORIGIN_ENV,
            "otherextensionidotherextensionid",
        )
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .spawn()
        .expect("spawn the host binary");

    // Bounded: the failure under test is a process that does NOT return (an
    // event loop), which must not hang the suite.
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(20);
    let status = loop {
        match child.try_wait().expect("poll the host binary") {
            Some(status) => break status,
            None if std::time::Instant::now() >= deadline => {
                let _ = child.kill();
                panic!(
                    "a native-host invocation did not exit: it is running the app, not relaying"
                );
            }
            None => std::thread::sleep(std::time::Duration::from_millis(100)),
        }
    };
    let output = child.wait_with_output().expect("collect the host output");
    let stderr = String::from_utf8_lossy(&output.stderr);
    assert!(
        !status.success(),
        "a refused origin must not exit 0; stderr: {stderr}"
    );
    assert!(
        stderr.contains("native_origin_rejected"),
        "the reason must name the origin check; stderr: {stderr}"
    );
    // The diagnostic names WHICH host failed: a machine may have several
    // registered, and Chrome's log is where a human looks first.
    assert!(
        stderr.contains(cowork::native::NATIVE_HOST_NAME),
        "the diagnostic must name the host; stderr: {stderr}"
    );
    // stdout is Chrome's framed channel. Anything unframed on it corrupts the
    // very first message the extension reads.
    assert!(
        output.stdout.is_empty(),
        "bridge mode wrote {} unframed bytes to stdout",
        output.stdout.len()
    );
}

/// G-2 (spec `cowork-recording-reliability`): the relay Chrome launched must
/// **exit** when the app's endpoint closes — on every OS's transport (spec
/// `cowork-windows` R-1 (a)/(c)).
///
/// RED when `serve_native_host` lets its runtime drop normally: `run_bridge`
/// returns on the app's EOF, but tokio's stdin is a blocking read on a helper
/// thread that cannot be cancelled, and Chrome never closes the host's stdin —
/// so the runtime's shutdown waits for ever and the process lingers. A
/// lingering host keeps Chrome's port "connected" to nobody, so the extension
/// never reconnects to the restarted app (observed on the real Mac: the host
/// PID surviving app restarts).
///
/// Also pins the bridge's half of `bridge.hello` (R-12): the first frame the
/// app receives names the browser — `unknown` here, since the test harness is
/// not one — and the admitted extension.
///
/// On an endpoint of the test's own (D-8), so the running app's is never
/// touched: on Unix `bridge_endpoint` is derived from `TMPDIR` + `USER`, so the
/// child is pointed at a temporary directory; on Windows the pipe name takes a
/// suffix from `AGENTOS_COWORK_BRIDGE_PIPE_SUFFIX`, which only sandbox builds
/// read.
#[test]
#[cfg(any(unix, all(windows, cowork_sandbox)))]
fn the_relay_exits_when_the_app_socket_closes() {
    use std::time::{Duration, Instant};

    let pinned = cowork::release_channel::EXTENSION_IDS[0].id;
    let mut command = std::process::Command::new(env!("CARGO_BIN_EXE_cowork"));
    command
        .arg(format!("chrome-extension://{pinned}/"))
        .env_remove(cowork::native::EXTENSION_ORIGIN_ENV)
        // Chrome's side stays open for the whole test, as it does in Chrome.
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped());
    #[cfg(unix)]
    let (endpoint, tmp) = {
        let tmp = std::env::temp_dir().join(format!("cowork-relay-exit-{}", std::process::id()));
        let user = "relaytest";
        // XDG_RUNTIME_DIR wins over TMPDIR on Linux, so the child needs both pointed at `tmp`.
        command
            .env("TMPDIR", &tmp)
            .env("XDG_RUNTIME_DIR", &tmp)
            .env("USER", user);
        (tmp.join(format!("cowork-{user}")).join("native.sock"), tmp)
    };
    #[cfg(windows)]
    let endpoint = {
        let suffix = format!("relay-exit-{}", std::process::id());
        command.env(cowork::transport::PIPE_SUFFIX_ENV, &suffix);
        cowork::transport::endpoint_with_suffix(&suffix).expect("test pipe name")
    };

    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("runtime");
    let mut child = runtime.block_on(async {
        let (tx, mut accepted) = tokio::sync::mpsc::unbounded_channel();
        let listening = tokio::spawn(cowork::transport::listen(endpoint, move |conn| {
            let _ = tx.send(conn);
        }));
        // The listener binds / creates its first pipe instance on its first
        // poll, before it awaits a client.
        tokio::time::sleep(Duration::from_millis(100)).await;
        let mut child = command.spawn().expect("spawn the host binary");

        // The relay connects to "the app" and introduces itself.
        let Ok(Some(app_side)) =
            tokio::time::timeout(Duration::from_secs(20), accepted.recv()).await
        else {
            let _ = child.kill();
            panic!("the relay never connected to the app endpoint");
        };
        let (mut reader, writer) = tokio::io::split(app_side);
        let hello = tokio::time::timeout(
            Duration::from_secs(5),
            cowork::native::read_frame(&mut reader),
        )
        .await
        .expect("the hello arrives first")
        .expect("read")
        .expect("one frame");
        // The unified frame (AD-20): the browser half (the test runner is no
        // browser ⇒ `unknown`) and the profile half (its command line has no
        // `--user-data-dir` ⇒ the person's own profile).
        assert_eq!(hello, cowork::native::bridge_hello(None, pinned, Ok(None)));

        // Let the relay start reading Chrome's stdin before the app goes away —
        // that read is what used to keep the process alive.
        tokio::time::sleep(Duration::from_millis(300)).await;

        // The app quits.
        drop(reader);
        drop(writer);
        listening.abort();
        let _ = listening.await;
        child
    });

    let deadline = Instant::now() + Duration::from_secs(5);
    let status = loop {
        match child.try_wait().expect("poll the relay") {
            Some(status) => break status,
            None if Instant::now() >= deadline => {
                let _ = child.kill();
                panic!("the relay outlived the app: Chrome can never reconnect");
            }
            None => std::thread::sleep(Duration::from_millis(50)),
        }
    };
    let _stdin_kept_open_until_here = child.stdin.take();
    let stderr = child
        .stderr
        .take()
        .map(|mut e| {
            let mut text = String::new();
            let _ = std::io::Read::read_to_string(&mut e, &mut text);
            text
        })
        .unwrap_or_default();
    #[cfg(unix)]
    let _ = std::fs::remove_dir_all(&tmp);
    assert!(
        status.success(),
        "a closed app endpoint is a clean end: {status:?}; stderr: {stderr}"
    );
}

/// A relay Chrome launched, as the app sees it: the child, and Chrome's ends of
/// its stdio.
#[cfg(any(unix, all(windows, cowork_sandbox)))]
struct Relay {
    child: std::process::Child,
}

/// Starts the real binary in bridge mode against the test's own endpoint (D-8;
/// see [`the_relay_exits_when_the_app_socket_closes`]).
#[cfg(any(unix, all(windows, cowork_sandbox)))]
fn spawn_relay(endpoint_env: &[(&str, std::ffi::OsString)]) -> Relay {
    let pinned = cowork::release_channel::EXTENSION_IDS[0].id;
    let mut command = std::process::Command::new(env!("CARGO_BIN_EXE_cowork"));
    command
        .arg(format!("chrome-extension://{pinned}/"))
        .env_remove(cowork::native::EXTENSION_ORIGIN_ENV)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped());
    for (key, value) in endpoint_env {
        command.env(key, value);
    }
    Relay {
        child: command.spawn().expect("spawn the host binary"),
    }
}

/// Chrome's side of one frame from the relay's stdout (blocking).
#[cfg(any(unix, all(windows, cowork_sandbox)))]
fn read_stdout_frame(stdout: &mut std::process::ChildStdout) -> serde_json::Value {
    use std::io::Read as _;
    let mut header = [0u8; 4];
    stdout.read_exact(&mut header).expect("frame header");
    let mut body = vec![0u8; u32::from_ne_bytes(header) as usize];
    stdout.read_exact(&mut body).expect("frame body");
    serde_json::from_slice(&body).expect("frame json")
}

/// The stderr of a relay that has exited, for an assertion message.
#[cfg(any(unix, all(windows, cowork_sandbox)))]
fn stderr_of(child: &mut std::process::Child) -> String {
    let mut text = String::new();
    if let Some(mut err) = child.stderr.take() {
        let _ = std::io::Read::read_to_string(&mut err, &mut text);
    }
    text
}

/// One relay's whole life: it connects, carries one request and its reply in
/// both directions, then Chrome closes its stdin and the relay exits cleanly.
#[cfg(any(unix, all(windows, cowork_sandbox)))]
async fn one_relay_life(
    bridge: &std::sync::Arc<cowork::bridge::ExtensionBridge>,
    endpoint_env: &[(&str, std::ffi::OsString)],
    label: &str,
) {
    use std::io::Write as _;
    use std::time::Duration;

    let mut relay = spawn_relay(endpoint_env);
    let deadline = tokio::time::Instant::now() + Duration::from_secs(20);
    while !bridge.is_connected() {
        if let Ok(Some(status)) = relay.child.try_wait() {
            panic!(
                "{label}: the relay exited before it connected ({status:?}); stderr: {}",
                stderr_of(&mut relay.child)
            );
        }
        if tokio::time::Instant::now() >= deadline {
            let _ = relay.child.kill();
            panic!(
                "{label}: the relay never connected; stderr: {}",
                stderr_of(&mut relay.child)
            );
        }
        tokio::time::sleep(Duration::from_millis(20)).await;
    }

    let request = {
        let bridge = bridge.clone();
        tokio::spawn(async move { bridge.request("record.start", serde_json::Map::new()).await })
    };
    let mut stdout = relay.child.stdout.take().expect("stdout");
    let (frame, stdout) = tokio::time::timeout(
        Duration::from_secs(10),
        tokio::task::spawn_blocking(move || (read_stdout_frame(&mut stdout), stdout)),
    )
    .await
    .unwrap_or_else(|_| panic!("{label}: the request never reached Chrome's side"))
    .expect("reader");
    assert_eq!(frame["type"], serde_json::json!("record.start"), "{label}");
    let reply = serde_json::json!({
        "v": 1, "id": frame["id"], "type": "record.done", "status": "success", "steps": [],
    });
    let mut stdin = relay.child.stdin.take().expect("stdin");
    stdin
        .write_all(&cowork::native::encode_frame(&reply).expect("encode"))
        .expect("write the reply");
    stdin.flush().expect("flush");
    let done = tokio::time::timeout(Duration::from_secs(10), request)
        .await
        .unwrap_or_else(|_| panic!("{label}: the reply never reached the app"))
        .expect("task")
        .unwrap_or_else(|err| panic!("{label}: request failed: {err}"));
    assert_eq!(done.kind, "record.done", "{label}");

    // Chrome closes the port: the relay ends, and the app sees it go.
    drop(stdin);
    drop(stdout);
    let deadline = tokio::time::Instant::now() + Duration::from_secs(10);
    let status = loop {
        if let Some(status) = relay.child.try_wait().expect("poll the relay") {
            break status;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "{label}: the relay did not exit"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    };
    assert!(
        status.success(),
        "{label}: {status:?}; stderr: {}",
        stderr_of(&mut relay.child)
    );
    while bridge.is_connected() {
        assert!(
            tokio::time::Instant::now() < deadline,
            "{label}: the app never saw the relay go"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

/// A client that opens the endpoint and closes it without a word — the
/// lane's raw `NamedPipeClientStream` probe, or a bridge that dies at once.
#[cfg(any(unix, all(windows, cowork_sandbox)))]
async fn hello_less_client(endpoint: &cowork::transport::Endpoint) {
    #[cfg(unix)]
    let opened = tokio::net::UnixStream::connect(endpoint).await.map(drop);
    #[cfg(windows)]
    let opened = tokio::net::windows::named_pipe::ClientOptions::new()
        .open(endpoint)
        .map(drop);
    // A busy pipe is fine: what matters is that the app survives the ones that
    // did get through.
    let _ = opened;
}

/// The field failure on Windows 11 (0.x ci build): after a client that left
/// without a `bridge.hello` and a relay whose browser closed, EVERY later relay
/// failed — `exit=native_transport` — while the app stayed up.
///
/// The app's accept loop must outlive any one connection: hello-less clients
/// (several, back to back, so one lands on an instance before the loop has
/// started waiting on it), then a relay that lives and ends, then a second
/// relay, which must connect and carry frames both ways.
#[test]
#[cfg(any(unix, all(windows, cowork_sandbox)))]
fn a_new_relay_is_served_after_hello_less_clients_and_a_finished_relay() {
    use std::time::Duration;

    #[cfg(unix)]
    let (endpoint, env, tmp) = {
        let tmp = std::env::temp_dir().join(format!("cowork-relay-again-{}", std::process::id()));
        let user = "relayagain";
        let env = vec![
            ("TMPDIR", tmp.clone().into_os_string()),
            ("XDG_RUNTIME_DIR", tmp.clone().into_os_string()),
            ("USER", user.into()),
        ];
        (
            tmp.join(format!("cowork-{user}")).join("native.sock"),
            env,
            tmp,
        )
    };
    #[cfg(windows)]
    let (endpoint, env) = {
        let suffix = format!("relay-again-{}", std::process::id());
        let endpoint = cowork::transport::endpoint_with_suffix(&suffix).expect("test pipe name");
        (
            endpoint,
            vec![(cowork::transport::PIPE_SUFFIX_ENV, suffix.into())],
        )
    };

    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .expect("runtime");
    runtime.block_on(async {
        let bridge = std::sync::Arc::new(cowork::bridge::ExtensionBridge::new());
        let listening = tokio::spawn(cowork::bridge::listen_at(bridge.clone(), endpoint.clone()));
        tokio::time::sleep(Duration::from_millis(100)).await;

        for _ in 0..20 {
            hello_less_client(&endpoint).await;
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
        assert!(
            !listening.is_finished(),
            "the accept loop ended on a client: {:?}",
            listening.await
        );

        one_relay_life(&bridge, &env, "relay 1").await;
        one_relay_life(&bridge, &env, "relay 2 (after relay 1 ended)").await;
        for _ in 0..5 {
            hello_less_client(&endpoint).await;
        }
        one_relay_life(&bridge, &env, "relay 3").await;
        assert!(!listening.is_finished(), "the accept loop ended");
        listening.abort();
    });
    #[cfg(unix)]
    let _ = std::fs::remove_dir_all(&tmp);
}
