//! The host ⇄ extension channel, and why it needs a bridge.
//!
//! Chrome will only talk to a native host **it launched**, over that process's
//! stdin/stdout. But the process that holds the device channel, the bearer and
//! the policy pack is the running Cowork app — not the short-lived process
//! Chrome spawns. So the same binary has two modes:
//!
//! ```text
//!  Chrome ──stdio──▶ cowork (bridge mode, launched by Chrome)
//!                        │  per-user socket
//!                        ▼
//!                    cowork (the app: device channel, policy, bearer)
//! ```
//!
//! [`native_host_invocation`] is what tells them apart: Chrome passes the
//! calling extension's origin as the first argument, which no normal launch
//! does. In bridge mode the process does nothing but relay frames — no window,
//! no token, no network — so the attack surface Chrome can reach is one socket
//! and one frame validator.
//!
//! **The wire format is Chrome's**: each message is a 4-byte length in *native*
//! byte order followed by UTF-8 JSON. Both caps below are Chrome's own limits,
//! enforced here so a malformed length can never make the host allocate wildly.
//!
//! **The envelope is the extension's** (`apps/cowork-extension/src/native.ts`):
//! `{v, id, type, …body}`, unknown type rejected, version mismatch rejected.
//! The two sides are pinned against each other by
//! `tests/native_bridge.rs::the_two_sides_agree_on_the_envelope`.

use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};

/// Envelope version. Must equal `ENVELOPE_VERSION` in `native.ts`.
pub const ENVELOPE_VERSION: u64 = 1;

/// Registered native-messaging host name. Must equal `NATIVE_HOST_NAME` in
/// `native.ts` and the `name` in `native-messaging/vn.frt.raicowork.host.json`.
pub const NATIVE_HOST_NAME: &str = "vn.frt.raicowork.host";

/// Frames the host sends to the extension.
pub const HOST_MESSAGE_TYPES: &[&str] = &[
    "replay.start",
    "replay.cancel",
    "replay.resume",
    "record.start",
    "record.stop",
    "probe.start",
    "replay.continue",
];

/// Frames the extension sends back.
pub const EXTENSION_MESSAGE_TYPES: &[&str] = &[
    "replay.event",
    "replay.done",
    "record.event",
    "record.done",
    "probe.done",
    // Appended last (H12 §2): one slice of a page read with `capture: "native"`
    // (`jobs::native_capture`). The order is pinned against `native.ts`.
    "replay.chunk",
];

/// Chrome's cap on a message **to** the extension (1 MB). Also applied to
/// inbound frames: a recording of real steps is tens of kilobytes, the result
/// of a job travels as a file reference, and a page read natively comes as
/// `replay.chunk` slices of at most 700 KiB before base64 (H12 §3) — never one
/// frame over this cap.
pub const MAX_FRAME_BYTES: usize = 1024 * 1024;

/// Environment variable that overrides the pinned extension — **sandbox builds
/// only** (`cfg(cowork_sandbox)`, the `local` release channel). Every other
/// build pins the ids of its release channel
/// ([`crate::release_channel::EXTENSION_IDS`]) and ignores the environment: a
/// shipped host whose pin a process environment can move is not pinned.
pub const EXTENSION_ORIGIN_ENV: &str = "AGENTOS_COWORK_EXTENSION_ID";

/// The internal frame a bridge sends the app first, on the bridge → app hop
/// only (spec `cowork-windows` §Design 2, R-12). It never reaches the extension
/// and does not change the Chrome ⇄ extension envelope.
pub const BRIDGE_HELLO: &str = "bridge.hello";

/// Failures of this channel. Never carries page content or a file path.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum NativeError {
    #[error("native_frame_too_large:{0}")]
    TooLarge(usize),
    #[error("native_frame_invalid:{0}")]
    Invalid(String),
    #[error("native_origin_rejected:{0}")]
    Origin(String),
    #[error("native_transport:{0}")]
    Transport(String),
    /// The app is not running, so there is nothing to bridge to.
    #[error("native_app_not_running")]
    AppNotRunning,
}

impl NativeError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::TooLarge(_) => "native_frame_too_large",
            Self::Invalid(_) => "native_frame_invalid",
            Self::Origin(_) => "native_origin_rejected",
            Self::Transport(_) => "native_transport",
            Self::AppNotRunning => "native_app_not_running",
        }
    }
}

/// A validated frame from the extension.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExtensionFrame {
    pub id: String,
    pub kind: String,
    pub body: serde_json::Map<String, serde_json::Value>,
}

impl ExtensionFrame {
    /// A body member, if present.
    pub fn get(&self, key: &str) -> Option<&serde_json::Value> {
        self.body.get(key)
    }

    pub fn str_field(&self, key: &str) -> Option<&str> {
        self.body.get(key).and_then(|v| v.as_str())
    }
}

/// Builds an outbound frame with the envelope applied last, so a body member
/// can never overwrite `v`, `id` or `type`.
pub fn host_frame(
    kind: &str,
    id: &str,
    body: serde_json::Map<String, serde_json::Value>,
) -> Result<serde_json::Value, NativeError> {
    if !HOST_MESSAGE_TYPES.contains(&kind) {
        return Err(NativeError::Invalid(format!("host_type:{kind}")));
    }
    if id.is_empty() {
        return Err(NativeError::Invalid("id_empty".into()));
    }
    let mut frame = body;
    for reserved in ["v", "id", "type"] {
        frame.remove(reserved);
    }
    frame.insert("v".into(), serde_json::json!(ENVELOPE_VERSION));
    frame.insert("id".into(), serde_json::json!(id));
    frame.insert("type".into(), serde_json::json!(kind));
    Ok(serde_json::Value::Object(frame))
}

/// Validates an inbound frame.
///
/// Fails rather than returning `None` for an unknown type: a silently dropped
/// frame leaves the job waiting for a result that never arrives, which is the
/// "degrade to something nobody can resolve" failure the design forbids.
pub fn parse_extension_frame(raw: &serde_json::Value) -> Result<ExtensionFrame, NativeError> {
    let object = raw
        .as_object()
        .ok_or_else(|| NativeError::Invalid("not_object".into()))?;
    match object.get("v").and_then(|v| v.as_u64()) {
        Some(ENVELOPE_VERSION) => {}
        other => {
            return Err(NativeError::Invalid(format!(
                "version:{}",
                other.map(|v| v.to_string()).unwrap_or("missing".into())
            )));
        }
    }
    let id = object
        .get("id")
        .and_then(|v| v.as_str())
        .filter(|s| !s.is_empty())
        .ok_or_else(|| NativeError::Invalid("id_missing".into()))?
        .to_string();
    let kind = object
        .get("type")
        .and_then(|v| v.as_str())
        .ok_or_else(|| NativeError::Invalid("type_missing".into()))?;
    if !EXTENSION_MESSAGE_TYPES.contains(&kind) {
        return Err(NativeError::Invalid(format!("extension_type:{kind}")));
    }
    let mut body = object.clone();
    for reserved in ["v", "id", "type"] {
        body.remove(reserved);
    }
    Ok(ExtensionFrame {
        id,
        kind: kind.to_string(),
        body,
    })
}

/// Chrome's framing: 4-byte native-endian length, then UTF-8 JSON.
pub fn encode_frame(value: &serde_json::Value) -> Result<Vec<u8>, NativeError> {
    let body = serde_json::to_vec(value).map_err(|e| NativeError::Invalid(e.to_string()))?;
    if body.len() > MAX_FRAME_BYTES {
        return Err(NativeError::TooLarge(body.len()));
    }
    let mut out = Vec::with_capacity(4 + body.len());
    out.extend_from_slice(&(body.len() as u32).to_ne_bytes());
    out.extend_from_slice(&body);
    Ok(out)
}

/// Reads one frame. `Ok(None)` at a clean end of stream.
pub async fn read_frame<R>(reader: &mut R) -> Result<Option<serde_json::Value>, NativeError>
where
    R: tokio::io::AsyncRead + Unpin,
{
    let mut header = [0u8; 4];
    match reader.read_exact(&mut header).await {
        Ok(_) => {}
        Err(err) if err.kind() == std::io::ErrorKind::UnexpectedEof => return Ok(None),
        Err(err) => return Err(NativeError::Transport(err.kind().to_string())),
    }
    let length = u32::from_ne_bytes(header) as usize;
    // Checked BEFORE allocating: a hostile or corrupt length must not be able to
    // ask this process for gigabytes.
    if length > MAX_FRAME_BYTES {
        return Err(NativeError::TooLarge(length));
    }
    let mut body = vec![0u8; length];
    reader
        .read_exact(&mut body)
        .await
        .map_err(|err| NativeError::Transport(err.kind().to_string()))?;
    let value = serde_json::from_slice(&body)
        .map_err(|e| NativeError::Invalid(format!("json:{}", e.classify_short())))?;
    Ok(Some(value))
}

/// Writes one frame and flushes it — Chrome reads a message at a time.
pub async fn write_frame<W>(writer: &mut W, value: &serde_json::Value) -> Result<(), NativeError>
where
    W: tokio::io::AsyncWrite + Unpin,
{
    let encoded = encode_frame(value)?;
    writer
        .write_all(&encoded)
        .await
        .map_err(|err| NativeError::Transport(err.kind().to_string()))?;
    writer
        .flush()
        .await
        .map_err(|err| NativeError::Transport(err.kind().to_string()))
}

/// Short description of a JSON error — the full message can echo payload bytes.
trait ClassifyShort {
    fn classify_short(&self) -> &'static str;
}

impl ClassifyShort for serde_json::Error {
    fn classify_short(&self) -> &'static str {
        match self.classify() {
            serde_json::error::Category::Io => "io",
            serde_json::error::Category::Syntax => "syntax",
            serde_json::error::Category::Data => "data",
            serde_json::error::Category::Eof => "eof",
        }
    }
}

/// The extension origin Chrome passed, when this process was launched as a
/// native messaging host.
///
/// Chrome's contract: `argv[1]` is the calling extension's origin
/// (`chrome-extension://<id>/`). A normal launch never has that, so this is also
/// what keeps bridge mode from hijacking an ordinary start.
pub fn native_host_invocation(args: &[String]) -> Option<String> {
    args.iter()
        .skip(1)
        .find(|arg| arg.starts_with("chrome-extension://"))
        .cloned()
}

/// Checks the origin against one pinned extension id.
///
/// The pinned value may be written either way — a bare id
/// (`abcdefghijklmnopabcdefghijklmnop`) or the whole origin
/// (`chrome-extension://abcdefghijklmnopabcdefghijklmnop/`) — so both sides are
/// reduced to the bare id and compared for **equality**. It used to ask whether
/// the pinned string *ended with* the id, which is a different question: a short
/// id that happens to be a suffix of the pinned one would have passed. Chrome's
/// own ids are a fixed 32 characters, so the two agreed in practice — but this
/// check also guards the bridge binary, which any local process can start with
/// an origin of its choosing, and that is exactly where the difference bites.
pub fn check_origin(origin: &str, expected: Option<&str>) -> Result<(), NativeError> {
    let id = extension_id(origin)?;
    match expected {
        None => Ok(()),
        // The pinned value is operator configuration, so it is normalised the
        // same way rather than being required in one shape.
        Some(pinned) => {
            let pinned = pinned
                .trim()
                .trim_start_matches("chrome-extension://")
                .trim_end_matches('/');
            if pinned == id {
                Ok(())
            } else {
                Err(NativeError::Origin("not_pinned".into()))
            }
        }
    }
}

/// The extension id inside a `chrome-extension://<id>/` origin.
fn extension_id(origin: &str) -> Result<&str, NativeError> {
    let rest = origin
        .strip_prefix("chrome-extension://")
        .ok_or_else(|| NativeError::Origin("scheme".into()))?;
    let id = rest.trim_end_matches('/');
    if id.is_empty() || !id.chars().all(|c| c.is_ascii_lowercase()) {
        return Err(NativeError::Origin("id_shape".into()));
    }
    Ok(id)
}

/// The extension id of `origin`, if this build lets that extension connect.
///
/// The pin is the release channel's id list
/// ([`crate::release_channel::is_allowed_extension`]) — the same ids the host
/// manifest's `allowed_origins` is written from, so the bridge refuses even
/// when the binary is started by hand with an origin of the caller's choosing.
/// A sandbox build may override it with [`EXTENSION_ORIGIN_ENV`].
pub fn admit_origin(origin: &str) -> Result<&str, NativeError> {
    #[cfg(cowork_sandbox)]
    if let Some(pinned) = pinned_origin() {
        check_origin(origin, Some(&pinned))?;
        return extension_id(origin);
    }
    let id = extension_id(origin)?;
    if crate::release_channel::is_allowed_extension(id) {
        Ok(id)
    } else {
        Err(NativeError::Origin("not_pinned".into()))
    }
}

/// The `bridge.hello` frame — ONE frame for both things the app must know
/// before it serves a relay (spec `cowork-windows` AD-20):
///
/// * `browser` / `extension_id` — which browser launched the bridge
///   (`unknown` when it could not tell) and which extension it relays for (R-12);
/// * `launcher_read` / `user_data_dir` — the launching browser's
///   `--user-data-dir` ([`crate::profiles::launcher_user_data_dir`]): `Ok(None)`
///   is the person's own profile, `Err` means the command line could not be
///   read (teach-recorded-workflow-e2e R-20, [`crate::profiles::hello_slot`]).
///
/// A directory that is not UTF-8 cannot be named in JSON, so it is reported as
/// unread rather than as `null` — which would mean the default profile.
pub fn bridge_hello(
    browser: Option<crate::release_channel::Browser>,
    extension_id: &str,
    launcher: Result<Option<&std::path::Path>, &str>,
) -> serde_json::Value {
    let user_data_dir = match launcher {
        Ok(None) => Ok(None),
        Ok(Some(dir)) => dir.to_str().map(Some).ok_or(()),
        Err(_) => Err(()),
    };
    serde_json::json!({
        "v": ENVELOPE_VERSION,
        "id": "hello",
        "type": BRIDGE_HELLO,
        "browser": browser.map_or("unknown", |b| b.as_str()),
        "extension_id": extension_id,
        "launcher_read": user_data_dir.is_ok(),
        "user_data_dir": user_data_dir.ok().flatten(),
    })
}

/// Reads the first frame of a bridge connection, which must be `bridge.hello`.
/// Returns the browser it names (`None` for `unknown`).
///
/// Anything else is an error, and the app closes the connection: a bridge
/// that does not introduce itself is not one this host built.
pub fn parse_bridge_hello(
    raw: &serde_json::Value,
) -> Result<Option<crate::release_channel::Browser>, NativeError> {
    use crate::release_channel::Browser;
    let invalid = |why: &str| NativeError::Invalid(format!("bridge_hello:{why}"));
    let object = raw.as_object().ok_or_else(|| invalid("not_object"))?;
    if object.get("type").and_then(|v| v.as_str()) != Some(BRIDGE_HELLO) {
        return Err(invalid("missing"));
    }
    let id = object
        .get("extension_id")
        .and_then(|v| v.as_str())
        .ok_or_else(|| invalid("extension_id"))?;
    extension_id(&format!("chrome-extension://{id}/")).map_err(|_| invalid("extension_id"))?;
    match object.get("browser").and_then(|v| v.as_str()) {
        Some("chrome") => Ok(Some(Browser::Chrome)),
        Some("edge") => Ok(Some(Browser::Edge)),
        Some("unknown") => Ok(None),
        _ => Err(invalid("browser")),
    }
}

/// Reads the pinned extension id from the environment (sandbox builds only).
#[cfg(cowork_sandbox)]
pub fn pinned_origin() -> Option<String> {
    std::env::var(EXTENSION_ORIGIN_ENV)
        .ok()
        .map(|v| v.trim().to_string())
        .filter(|v| !v.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_outbound_frame_carries_the_envelope_and_the_body_cannot_forge_it() {
        let mut body = serde_json::Map::new();
        body.insert("job_id".into(), serde_json::json!("ej_9f1c2d3e"));
        // A body that tries to claim another type must not win.
        body.insert("type".into(), serde_json::json!("record.stop"));
        let frame = host_frame("replay.start", "nm_1", body).unwrap();
        assert_eq!(frame["v"], serde_json::json!(1));
        assert_eq!(frame["id"], serde_json::json!("nm_1"));
        assert_eq!(frame["type"], serde_json::json!("replay.start"));
        assert_eq!(frame["job_id"], serde_json::json!("ej_9f1c2d3e"));
    }

    #[test]
    fn an_unknown_outbound_type_is_refused_before_it_is_sent() {
        let err = host_frame("desktop.click", "nm_1", serde_json::Map::new()).unwrap_err();
        assert_eq!(err.code(), "native_frame_invalid");
        assert_eq!(
            host_frame("replay.start", "", serde_json::Map::new())
                .unwrap_err()
                .to_string(),
            "native_frame_invalid:id_empty"
        );
    }

    #[test]
    fn an_inbound_frame_is_validated_and_its_body_preserved() {
        let raw = serde_json::json!({
            "v": 1, "id": "nm_7", "type": "record.done",
            "status": "success",
            "steps": [{ "seq": 0, "action": "navigate", "url": "https://example.test/" }],
        });
        let frame = parse_extension_frame(&raw).unwrap();
        assert_eq!(frame.id, "nm_7");
        assert_eq!(frame.kind, "record.done");
        assert_eq!(frame.str_field("status"), Some("success"));
        assert!(frame.get("steps").is_some());
        // The envelope members are not part of the body.
        assert!(frame.get("v").is_none() && frame.get("type").is_none());
    }

    #[test]
    fn a_frame_the_host_does_not_understand_fails_loud() {
        for (raw, expected) in [
            (
                serde_json::json!("string"),
                "native_frame_invalid:not_object",
            ),
            (
                serde_json::json!({ "v": 2, "id": "nm_1", "type": "replay.done" }),
                "native_frame_invalid:version:2",
            ),
            (
                serde_json::json!({ "v": 1, "type": "replay.done" }),
                "native_frame_invalid:id_missing",
            ),
            (
                serde_json::json!({ "v": 1, "id": "nm_1" }),
                "native_frame_invalid:type_missing",
            ),
            (
                // An extension must not be able to claim a HOST frame type and
                // have the host treat it as its own instruction.
                serde_json::json!({ "v": 1, "id": "nm_1", "type": "replay.start" }),
                "native_frame_invalid:extension_type:replay.start",
            ),
        ] {
            assert_eq!(
                parse_extension_frame(&raw).unwrap_err().to_string(),
                expected
            );
        }
    }

    #[tokio::test]
    async fn a_frame_round_trips_through_chromes_framing() {
        let value =
            serde_json::json!({ "v": 1, "id": "nm_1", "type": "record.done", "vi": "xin chào" });
        let encoded = encode_frame(&value).unwrap();
        // 4-byte length header, native byte order, then the JSON bytes.
        let length = u32::from_ne_bytes(encoded[..4].try_into().unwrap()) as usize;
        assert_eq!(length, encoded.len() - 4);

        let mut cursor = std::io::Cursor::new(encoded);
        let decoded = read_frame(&mut cursor).await.unwrap().expect("one frame");
        assert_eq!(decoded, value);
        // Clean end of stream is not an error.
        assert_eq!(read_frame(&mut cursor).await.unwrap(), None);
    }

    #[tokio::test]
    async fn a_declared_length_over_the_cap_is_refused_without_allocating() {
        // RED when the cap moves below the allocation: a 4-byte header could ask
        // this process for 4 GB.
        let mut hostile = Vec::new();
        hostile.extend_from_slice(&(u32::MAX).to_ne_bytes());
        hostile.extend_from_slice(b"{}");
        let mut cursor = std::io::Cursor::new(hostile);
        let err = read_frame(&mut cursor).await.unwrap_err();
        assert_eq!(err.code(), "native_frame_too_large");
    }

    #[tokio::test]
    async fn a_truncated_frame_is_a_transport_error_not_a_silent_drop() {
        let mut truncated = Vec::new();
        truncated.extend_from_slice(&10u32.to_ne_bytes());
        truncated.extend_from_slice(b"{}");
        let mut cursor = std::io::Cursor::new(truncated);
        assert_eq!(
            read_frame(&mut cursor).await.unwrap_err().code(),
            "native_transport"
        );
    }

    #[tokio::test]
    async fn a_body_that_is_not_json_names_the_category_not_the_bytes() {
        let mut bad = Vec::new();
        let payload = b"{not json, secret-cookie=abc}";
        bad.extend_from_slice(&(payload.len() as u32).to_ne_bytes());
        bad.extend_from_slice(payload);
        let mut cursor = std::io::Cursor::new(bad);
        let err = read_frame(&mut cursor).await.unwrap_err();
        assert_eq!(err.to_string(), "native_frame_invalid:json:syntax");
        assert!(!err.to_string().contains("cookie"));
    }

    #[tokio::test]
    async fn writing_a_frame_emits_exactly_the_encoded_bytes() {
        let value = serde_json::json!({ "v": 1, "id": "nm_1", "type": "replay.cancel" });
        let mut sink: Vec<u8> = Vec::new();
        write_frame(&mut sink, &value).await.unwrap();
        assert_eq!(sink, encode_frame(&value).unwrap());
    }

    #[test]
    fn bridge_mode_is_recognised_only_from_chromes_own_argument() {
        let argv = |args: &[&str]| args.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(
            native_host_invocation(&argv(&[
                "/Applications/RAI Cowork.app/Contents/MacOS/cowork",
                "chrome-extension://abcdefghijklmnopabcdefghijklmnop/",
                "--parent-window=0",
            ])),
            Some("chrome-extension://abcdefghijklmnopabcdefghijklmnop/".to_string())
        );
        // An ordinary launch, and a deep-link launch, must NOT enter bridge mode.
        assert_eq!(native_host_invocation(&argv(&["cowork"])), None);
        assert_eq!(
            native_host_invocation(&argv(&["cowork", "rai-cowork://pair?code=X"])),
            None
        );
        // argv[0] is never treated as the origin.
        assert_eq!(
            native_host_invocation(&argv(&["chrome-extension://abc/"])),
            None
        );
    }

    #[test]
    fn the_origin_is_checked_and_pinned_when_configured() {
        let good = "chrome-extension://abcdefghijklmnopabcdefghijklmnop/";
        assert!(check_origin(good, None).is_ok());
        assert!(check_origin(good, Some("abcdefghijklmnopabcdefghijklmnop")).is_ok());
        // The pin may be written as the whole origin, which is what the install
        // steps copy out of chrome://extensions.
        assert!(
            check_origin(
                good,
                Some("chrome-extension://abcdefghijklmnopabcdefghijklmnop/")
            )
            .is_ok()
        );
        assert_eq!(
            check_origin(good, Some("otherextensionidotherextensionid"))
                .unwrap_err()
                .code(),
            "native_origin_rejected"
        );
        // RED when the comparison goes back to `pinned.ends_with(id)`: a SUFFIX
        // of the pinned id is not the pinned extension. Chrome's own ids are a
        // fixed 32 characters so the two agreed there, but this same check
        // guards the bridge binary, which any local process may start with an
        // origin of its choosing.
        for suffix in ["p", "nop", "jklmnopabcdefghijklmnop"] {
            let err = check_origin(
                &format!("chrome-extension://{suffix}/"),
                Some("abcdefghijklmnopabcdefghijklmnop"),
            )
            .expect_err(&format!("{suffix:?} is not the pinned extension"));
            assert_eq!(err.to_string(), "native_origin_rejected:not_pinned");
        }
        for hostile in [
            "https://evil.example/",
            "chrome-extension://",
            "chrome-extension://UPPERCASE/",
            "chrome-extension://has-dash/",
        ] {
            assert_eq!(
                check_origin(hostile, None).unwrap_err().code(),
                "native_origin_rejected",
                "{hostile}"
            );
        }
    }

    #[test]
    fn chromes_windows_argv_is_recognised_wherever_the_origin_sits() {
        // On Windows Chrome adds `--parent-window=<hwnd>`; the order of the two
        // arguments is not a contract, so the origin is found anywhere after
        // argv[0] (spec cowork-windows §Design 8).
        let argv = |args: &[&str]| args.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        let origin = "chrome-extension://ljgmklfooocbibfinifilbonbheiopkh/";
        let exe = r"C:\Users\an\AppData\Local\RAI Cowork\cowork.exe";
        for args in [
            argv(&[exe, origin, "--parent-window=6620"]),
            argv(&[exe, "--parent-window=6620", origin]),
        ] {
            assert_eq!(native_host_invocation(&args), Some(origin.to_string()));
        }
        assert_eq!(
            native_host_invocation(&argv(&[exe, "--parent-window=6620"])),
            None
        );
    }

    #[test]
    fn only_the_release_channels_extensions_are_admitted() {
        // RED when the pin goes back to "any chrome-extension:// origin".
        let pinned = crate::release_channel::EXTENSION_IDS[0].id;
        #[cfg(not(cowork_sandbox))]
        assert_eq!(
            admit_origin(&format!("chrome-extension://{pinned}/")).unwrap(),
            pinned
        );
        #[cfg(cowork_sandbox)]
        if pinned_origin().is_none() {
            assert_eq!(
                admit_origin(&format!("chrome-extension://{pinned}/")).unwrap(),
                pinned
            );
        }
        let stranger = "chrome-extension://abcdefghijklmnopabcdefghijklmnop/";
        assert!(!crate::release_channel::is_allowed_extension(
            "abcdefghijklmnopabcdefghijklmnop"
        ));
        assert_eq!(
            admit_origin(stranger).unwrap_err().to_string(),
            "native_origin_rejected:not_pinned"
        );
        assert_eq!(
            admit_origin("https://evil.example/").unwrap_err().code(),
            "native_origin_rejected"
        );
    }

    #[test]
    fn the_bridge_hello_round_trips_and_anything_else_is_refused() {
        use crate::release_channel::Browser;
        let id = "ljgmklfooocbibfinifilbonbheiopkh";
        for browser in [Some(Browser::Chrome), Some(Browser::Edge), None] {
            assert_eq!(
                parse_bridge_hello(&bridge_hello(browser, id, Ok(None))),
                Ok(browser)
            );
        }
        assert_eq!(
            bridge_hello(None, id, Ok(None)),
            serde_json::json!({
                "v": 1, "id": "hello", "type": "bridge.hello", "browser": "unknown",
                "extension_id": id, "launcher_read": true, "user_data_dir": null,
            })
        );
        for (raw, why) in [
            (
                // An extension frame arriving first: the bridge did not say hello.
                serde_json::json!({ "v": 1, "id": "nm_1", "type": "record.done" }),
                "missing",
            ),
            (
                serde_json::json!({ "type": "bridge.hello", "browser": "firefox", "extension_id": id }),
                "browser",
            ),
            (
                serde_json::json!({ "type": "bridge.hello", "browser": "chrome" }),
                "extension_id",
            ),
            (
                serde_json::json!({ "type": "bridge.hello", "browser": "chrome", "extension_id": "../x" }),
                "extension_id",
            ),
            (serde_json::json!([]), "not_object"),
        ] {
            assert_eq!(
                parse_bridge_hello(&raw).unwrap_err().to_string(),
                format!("native_frame_invalid:bridge_hello:{why}")
            );
        }
    }

    #[test]
    fn one_hello_carries_both_the_browser_and_the_profile() {
        // AD-20: ONE frame for R-12 (browser) and R-20 (profile). RED when either
        // half is dropped from the builder or no longer read by the app side.
        use crate::profiles::{ProfileSlot, ProfileStore, hello_slot};
        use crate::release_channel::Browser;
        let id = "ljgmklfooocbibfinifilbonbheiopkh";
        let key = "3b1f8d2c4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e";
        let root = std::env::temp_dir().join(format!("cowork-hello-{}", std::process::id()));
        let store = ProfileStore::new(root.clone());
        store.ensure(key).expect("profile dir");
        let dir = root.join(key);

        let hello = bridge_hello(Some(Browser::Edge), id, Ok(Some(dir.as_path())));
        assert_eq!(
            hello["user_data_dir"],
            serde_json::json!(dir.to_str().unwrap())
        );
        assert_eq!(parse_bridge_hello(&hello), Ok(Some(Browser::Edge)));
        assert_eq!(
            hello_slot(Some(&store), &hello),
            ProfileSlot::Isolated(key.into())
        );
        // The person's own profile; and a command line that could not be read is
        // never mistaken for it.
        let own = bridge_hello(Some(Browser::Chrome), id, Ok(None));
        assert_eq!(hello_slot(Some(&store), &own), ProfileSlot::Default);
        let unread = bridge_hello(Some(Browser::Chrome), id, Err("unreadable"));
        assert_eq!(unread["launcher_read"], serde_json::json!(false));
        assert_eq!(hello_slot(Some(&store), &unread), ProfileSlot::Unidentified);
        let _ = std::fs::remove_dir_all(root);
    }

    #[cfg(unix)]
    #[test]
    fn a_profile_directory_json_cannot_name_is_reported_unread_not_default() {
        use std::os::unix::ffi::OsStrExt as _;
        let dir = std::path::Path::new(std::ffi::OsStr::from_bytes(b"/tmp/\xff-profile"));
        let hello = bridge_hello(None, "ljgmklfooocbibfinifilbonbheiopkh", Ok(Some(dir)));
        assert_eq!(hello["launcher_read"], serde_json::json!(false));
        assert_eq!(hello["user_data_dir"], serde_json::Value::Null);
    }
}
