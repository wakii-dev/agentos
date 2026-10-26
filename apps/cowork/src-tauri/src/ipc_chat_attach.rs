//! Chat attachments (spec cowork-sheet-row-enrich H8) — a spreadsheet the
//! person attaches to the chat, uploaded by the host.
//!
//! Same posture as the teach upload ([`crate::ipc_teach::teach_attach`]):
//!
//! * the webview passes a **broker token** and a conversation id, never a path
//!   ([`crate::files`]); the file entered the broker from the host-opened picker
//!   (`teach_pick_files` with the `table` filter — reused, not a second picker)
//!   or from an OS drop the host received;
//! * the host owns the request: `POST /uploads` multipart `file` +
//!   `conversation_id`, through the one [`CoreClient`] with the bearer attached;
//! * the answer is the server's `attachment_id`, which the webview then sends as
//!   a `{kind:"attachment"}` chat message (`ipc::validate_chat_body`).
//!
//! Failures are typed `{code, message}` so the webview can say, in plain
//! Vietnamese, which of the few things went wrong — without parsing prose, and
//! without a path or a response body in the message.
//!
//! The drop half lives here too: a drop arrives as one host-side window event
//! (`ipc_teach::on_window_event`) and carries its **point**, so the webview can
//! route it to the chat column or to "Dạy việc" — exactly one consumer per
//! token, because a token works once.

use serde::Serialize;

use crate::HostState;
use crate::files::{FileBroker, FileError, OfferedFile};
use crate::http::{CoreClient, HttpError, safe_id};
use crate::ipc::IpcError;

/// Spreadsheet extensions the chat accepts — the same set as the picker's
/// `table` filter (`ipc_teach::teach_pick_files`), checked again here because a
/// drop is not filtered by any dialog.
pub const CHAT_ATTACH_EXTENSIONS: &[&str] = &["xlsx", "xls", "csv"];

/// Host → main window: a drag is over the window (`{x, y}`, CSS px) or left it
/// (`null`) — what lights up the chat column as a drop target.
pub const DRAG_EVENT: &str = "cowork://files-drag";

/// What the webview learns about an uploaded attachment.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ChatAttachment {
    pub attachment_id: String,
    pub filename: String,
    pub bytes: u64,
}

/// A typed failure, serialized as `{code, message}`. `message` is a short,
/// body-free, path-free detail for the log; the webview owns the copy.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, thiserror::Error)]
#[error("{code}:{message}")]
pub struct ChatAttachError {
    pub code: &'static str,
    pub message: String,
}

impl ChatAttachError {
    fn new(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            code,
            message: message.into(),
        }
    }
}

impl From<FileError> for ChatAttachError {
    fn from(err: FileError) -> Self {
        let code = match err {
            // Unknown, used or expired all mean "pick the file again".
            FileError::UnknownToken => "token_expired",
            FileError::TooLarge(_) => "file_too_large",
            FileError::NameRejected | FileError::NotReadable | FileError::TooMany(_) => {
                "file_not_readable"
            }
        };
        Self::new(code, err.to_string())
    }
}

impl From<HttpError> for ChatAttachError {
    fn from(err: HttpError) -> Self {
        let code = match &err {
            HttpError::Status { status: 401, .. } => "not_authenticated",
            HttpError::Status { status: 413, .. } => "file_too_large",
            HttpError::Status {
                status: 400 | 415 | 422,
                detail,
            } if detail.to_ascii_uppercase().contains("UNSUPPORTED") => "unsupported_format",
            _ => "upload_failed",
        };
        Self::new(code, err.to_string())
    }
}

impl From<IpcError> for ChatAttachError {
    fn from(err: IpcError) -> Self {
        match err {
            IpcError::Http(inner) => inner.into(),
            IpcError::File(inner) => inner.into(),
            IpcError::NotAuthenticated | IpcError::Auth(_) | IpcError::Keychain(_) => {
                Self::new("not_authenticated", err.to_string())
            }
            other => Self::new("upload_failed", other.to_string()),
        }
    }
}

/// A file read out of the broker and checked, ready to upload.
#[derive(Debug)]
pub struct PreparedAttachment {
    pub conversation_id: String,
    pub filename: String,
    pub bytes: Vec<u8>,
}

/// `true` when `name` ends in one of [`CHAT_ATTACH_EXTENSIONS`] (any case).
pub fn is_spreadsheet(name: &str) -> bool {
    name.rsplit_once('.')
        .map(|(_, ext)| ext.to_ascii_lowercase())
        .is_some_and(|ext| CHAT_ATTACH_EXTENSIONS.contains(&ext.as_str()))
}

/// Validates the conversation id, consumes the token and checks the format.
///
/// The token is consumed even when the format is refused: a file the chat
/// cannot take will not become acceptable on a retry.
pub fn prepare(
    files: &FileBroker,
    token: &str,
    conversation_id: &str,
) -> Result<PreparedAttachment, ChatAttachError> {
    let conversation_id = safe_id("conversation_id", conversation_id)
        .map_err(|e| ChatAttachError::new("invalid_request", e.to_string()))?;
    let (filename, bytes) = files.take(token)?;
    if !is_spreadsheet(&filename) {
        return Err(ChatAttachError::new(
            "unsupported_format",
            format!("extension_not_allowed:{}", CHAT_ATTACH_EXTENSIONS.join("|")),
        ));
    }
    Ok(PreparedAttachment {
        conversation_id,
        filename,
        bytes,
    })
}

/// The multipart body of `POST /uploads` for a chat attachment.
pub fn upload_form(prepared: PreparedAttachment) -> reqwest::multipart::Form {
    reqwest::multipart::Form::new()
        .text("conversation_id", prepared.conversation_id)
        .part(
            "file",
            reqwest::multipart::Part::bytes(prepared.bytes).file_name(prepared.filename),
        )
}

/// Reads the server's answer. No `attachment_id` ⇒ fail loud: a core that
/// ignored `conversation_id` stored a plain upload the chat cannot refer to.
pub fn attachment_from_response(
    body: &serde_json::Value,
    filename: &str,
    size: u64,
) -> Result<ChatAttachment, ChatAttachError> {
    let attachment_id = body
        .get("attachment_id")
        .and_then(serde_json::Value::as_str)
        .ok_or_else(|| ChatAttachError::new("upload_failed", "attachment_id_missing"))?;
    let attachment_id = safe_id("attachment_id", attachment_id)
        .map_err(|e| ChatAttachError::new("upload_failed", e.to_string()))?;
    Ok(ChatAttachment {
        attachment_id,
        filename: body
            .get("filename")
            .and_then(serde_json::Value::as_str)
            .filter(|name| !name.is_empty())
            .unwrap_or(filename)
            .to_string(),
        bytes: body
            .get("size")
            .and_then(serde_json::Value::as_u64)
            .unwrap_or(size),
    })
}

/// Posts one prepared attachment to `POST /uploads`.
pub async fn upload(
    core: &CoreClient,
    bearer: &str,
    prepared: PreparedAttachment,
) -> Result<ChatAttachment, ChatAttachError> {
    let filename = prepared.filename.clone();
    let size = prepared.bytes.len() as u64;
    let request = core
        .request(reqwest::Method::POST, &["uploads"], bearer, &[])?
        .multipart(upload_form(prepared));
    let body = core.json("chat.attach", request).await?;
    attachment_from_response(&body, &filename, size)
}

/// `chat_attach` — upload one offered spreadsheet into a chat conversation.
///
/// The bearer is fetched BEFORE the token is consumed, so a lapsed session does
/// not cost the person their pick.
#[tauri::command]
pub async fn chat_attach(
    state: tauri::State<'_, HostState>,
    token: String,
    conversation_id: String,
) -> Result<ChatAttachment, ChatAttachError> {
    let bearer = state.bearer().await?;
    let prepared = prepare(state.files(), &token, &conversation_id)?;
    upload(state.core(), &bearer, prepared).await
}

/// A window point in CSS px (the webview's `elementFromPoint` space).
pub fn css_point(position: tauri::PhysicalPosition<f64>, scale_factor: f64) -> serde_json::Value {
    let scale = if scale_factor.is_finite() && scale_factor > 0.0 {
        scale_factor
    } else {
        1.0
    };
    serde_json::json!({ "x": position.x / scale, "y": position.y / scale })
}

/// The `cowork://files-dropped` payload: the offered files (or the broker's
/// refusal) plus WHERE they were dropped, so the webview routes them to one
/// consumer.
pub fn drop_payload(
    offered: Result<Vec<OfferedFile>, FileError>,
    point: serde_json::Value,
) -> serde_json::Value {
    let mut payload = match offered {
        Ok(files) => serde_json::json!({ "files": files }),
        Err(err) => serde_json::json!({ "error": err.code() }),
    };
    if let (Some(target), Some(at)) = (payload.as_object_mut(), point.as_object()) {
        for (key, value) in at {
            target.insert(key.clone(), value.clone());
        }
    }
    payload
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::{Path, PathBuf};

    fn temp_dir(label: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("cowork-chat-attach-{label}-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("temp dir");
        dir
    }

    fn offer(broker: &FileBroker, dir: &Path, name: &str, body: &[u8]) -> OfferedFile {
        let path = dir.join(name);
        std::fs::write(&path, body).expect("fixture");
        broker.offer(&[path]).expect("offer").remove(0)
    }

    /// A one-shot core on the loopback: answers `status` + `body` and hands back
    /// the request head and body.
    async fn fake_core(
        status: u16,
        body: &'static str,
    ) -> (u16, tokio::task::JoinHandle<Option<(String, Vec<u8>)>>) {
        use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = listener.local_addr().unwrap().port();
        let handle = tokio::spawn(async move {
            let (mut stream, _) =
                tokio::time::timeout(std::time::Duration::from_secs(5), listener.accept())
                    .await
                    .ok()?
                    .ok()?;
            let mut raw = Vec::new();
            let mut chunk = [0u8; 8192];
            let head_end = loop {
                let n = stream.read(&mut chunk).await.ok()?;
                if n == 0 {
                    return None;
                }
                raw.extend_from_slice(&chunk[..n]);
                if let Some(at) = raw.windows(4).position(|w| w == b"\r\n\r\n") {
                    break at + 4;
                }
            };
            let head = String::from_utf8_lossy(&raw[..head_end]).to_string();
            let length: usize = head
                .to_ascii_lowercase()
                .lines()
                .find_map(|l| l.strip_prefix("content-length:"))
                .and_then(|v| v.trim().parse().ok())
                .unwrap_or(0);
            while raw.len() < head_end + length {
                let n = stream.read(&mut chunk).await.ok()?;
                if n == 0 {
                    break;
                }
                raw.extend_from_slice(&chunk[..n]);
            }
            let reason = if status < 300 { "OK" } else { "Error" };
            let response = format!(
                "HTTP/1.1 {status} {reason}\r\ncontent-type: application/json\r\ncontent-length: {}\r\nconnection: close\r\n\r\n{body}",
                body.len()
            );
            let _ = stream.write_all(response.as_bytes()).await;
            Some((head, raw[head_end..].to_vec()))
        });
        (port, handle)
    }

    fn core(port: u16) -> CoreClient {
        let config = crate::http::HostConfig::new(&format!("http://127.0.0.1:{port}/api")).unwrap();
        CoreClient::new(config).unwrap()
    }

    #[test]
    fn a_missing_or_used_token_says_pick_again() {
        let broker = FileBroker::new();
        let err = prepare(&broker, "tok_0000000000000000", "conv_8f21ac9b0a1b").unwrap_err();
        assert_eq!(err.code, "token_expired");

        // RED when `take` stops consuming: a second attach would replay the read.
        let dir = temp_dir("once");
        let file = offer(&broker, &dir, "links.xlsx", b"x");
        assert!(prepare(&broker, &file.token, "conv_8f21ac9b0a1b").is_ok());
        assert_eq!(
            prepare(&broker, &file.token, "conv_8f21ac9b0a1b")
                .unwrap_err()
                .code,
            "token_expired"
        );
    }

    #[test]
    fn a_file_over_the_cap_is_too_large_before_any_request() {
        let dir = temp_dir("big");
        let broker = FileBroker::new();
        let path = dir.join("huge.xlsx");
        std::fs::write(&path, b"").unwrap();
        std::fs::OpenOptions::new()
            .write(true)
            .open(&path)
            .unwrap()
            .set_len(crate::files::MAX_ATTACHMENT_BYTES + 1)
            .unwrap();
        let file = broker.offer(&[path]).unwrap().remove(0);
        let err = prepare(&broker, &file.token, "conv_8f21ac9b0a1b").unwrap_err();
        assert_eq!(err.code, "file_too_large");
    }

    #[test]
    fn only_a_spreadsheet_is_accepted() {
        // A drop is not filtered by the picker, so the host checks again.
        let dir = temp_dir("format");
        let broker = FileBroker::new();
        let pdf = offer(&broker, &dir, "huong-dan.pdf", b"%PDF");
        assert_eq!(
            prepare(&broker, &pdf.token, "conv_8f21ac9b0a1b")
                .unwrap_err()
                .code,
            "unsupported_format"
        );
        for name in ["a.xlsx", "B.XLS", "c.csv"] {
            assert!(is_spreadsheet(name), "{name}");
        }
        for name in ["xlsx", "a.xlsm", "a.xlsx.exe", ""] {
            assert!(!is_spreadsheet(name), "{name}");
        }
    }

    #[test]
    fn a_hostile_conversation_id_never_consumes_the_token() {
        let dir = temp_dir("conv");
        let broker = FileBroker::new();
        let file = offer(&broker, &dir, "links.csv", b"url\n");
        let err = prepare(&broker, &file.token, "../chat").unwrap_err();
        assert_eq!(err.code, "invalid_request");
        assert_eq!(broker.len(), 1, "the pick survives a bad id");
    }

    #[test]
    fn errors_cross_the_boundary_as_code_and_message() {
        let json = serde_json::to_value(ChatAttachError::from(FileError::UnknownToken)).unwrap();
        assert_eq!(
            json,
            serde_json::json!({ "code": "token_expired", "message": "file_token_unknown" })
        );
        let status = |status: u16, detail: &str| {
            ChatAttachError::from(HttpError::Status {
                status,
                detail: detail.into(),
            })
            .code
        };
        assert_eq!(status(413, "FILE_TOO_LARGE"), "file_too_large");
        assert_eq!(
            status(400, "SAMPLE_UNSUPPORTED_FORMAT"),
            "unsupported_format"
        );
        assert_eq!(status(401, "x"), "not_authenticated");
        assert_eq!(status(502, "OBJECT_STORE_UNAVAILABLE"), "upload_failed");
        assert_eq!(
            ChatAttachError::from(IpcError::NotAuthenticated).code,
            "not_authenticated"
        );
    }

    #[tokio::test]
    async fn the_upload_carries_the_file_and_the_conversation_id() {
        let dir = temp_dir("upload");
        let broker = FileBroker::new();
        let file = offer(&broker, &dir, "danh-sach-link.xlsx", b"PK-excel-bytes");
        let prepared = prepare(&broker, &file.token, "conv_8f21ac9b0a1b").unwrap();
        let (port, server) = fake_core(
            200,
            r#"{"upload_id":"up_1","filename":"danh-sach-link.xlsx","size":14,"key":"k","attachment_id":"att_0123456789abcdef"}"#,
        )
        .await;

        let attached = upload(&core(port), "bearer-x", prepared).await.unwrap();
        assert_eq!(
            attached,
            ChatAttachment {
                attachment_id: "att_0123456789abcdef".into(),
                filename: "danh-sach-link.xlsx".into(),
                bytes: 14,
            }
        );
        let json = serde_json::to_value(&attached).unwrap();
        assert_eq!(json["attachmentId"], "att_0123456789abcdef");

        let (head, body) = server.await.unwrap().expect("one request");
        assert!(head.starts_with("POST /api/uploads "), "{head}");
        assert!(
            head.to_ascii_lowercase()
                .contains("authorization: bearer bearer-x"),
            "{head}"
        );
        let body = String::from_utf8_lossy(&body);
        // RED when the conversation field goes: the server would store a plain
        // upload and the chat message would 404.
        assert!(
            body.contains("name=\"conversation_id\"\r\n\r\nconv_8f21ac9b0a1b\r\n"),
            "{body}"
        );
        assert!(
            body.contains("name=\"file\"; filename=\"danh-sach-link.xlsx\""),
            "{body}"
        );
        assert!(body.contains("PK-excel-bytes"), "{body}");
        assert!(
            !body.contains(&dir.to_string_lossy().to_string()),
            "no path"
        );
    }

    #[tokio::test]
    async fn a_core_that_answers_without_an_attachment_id_fails_loud() {
        let dir = temp_dir("no-id");
        let broker = FileBroker::new();
        let file = offer(&broker, &dir, "a.csv", b"url\n");
        let prepared = prepare(&broker, &file.token, "conv_8f21ac9b0a1b").unwrap();
        let (port, _server) = fake_core(200, r#"{"upload_id":"up_1","filename":"a.csv"}"#).await;
        let err = upload(&core(port), "b", prepared).await.unwrap_err();
        assert_eq!(
            err,
            ChatAttachError::new("upload_failed", "attachment_id_missing")
        );
    }

    #[tokio::test]
    async fn a_413_from_the_core_is_file_too_large() {
        let dir = temp_dir("413");
        let broker = FileBroker::new();
        let file = offer(&broker, &dir, "a.xlsx", b"x");
        let prepared = prepare(&broker, &file.token, "conv_8f21ac9b0a1b").unwrap();
        let (port, _server) = fake_core(413, r#"{"detail":{"error":"FILE_TOO_LARGE"}}"#).await;
        let err = upload(&core(port), "b", prepared).await.unwrap_err();
        assert_eq!(err.code, "file_too_large");
    }

    #[test]
    fn a_drop_carries_its_point_in_css_pixels() {
        let point = css_point(tauri::PhysicalPosition::new(300.0, 120.0), 2.0);
        assert_eq!(point, serde_json::json!({ "x": 150.0, "y": 60.0 }));
        assert_eq!(
            css_point(tauri::PhysicalPosition::new(10.0, 4.0), 0.0),
            serde_json::json!({ "x": 10.0, "y": 4.0 })
        );

        let file = OfferedFile {
            token: "tok_a".into(),
            name: "a.csv".into(),
            bytes: 1,
        };
        assert_eq!(
            drop_payload(Ok(vec![file]), point.clone()),
            serde_json::json!({
                "files": [{ "token": "tok_a", "name": "a.csv", "bytes": 1 }],
                "x": 150.0, "y": 60.0,
            })
        );
        assert_eq!(
            drop_payload(Err(FileError::TooMany(13)), point),
            serde_json::json!({ "error": "too_many_files", "x": 150.0, "y": 60.0 })
        );
    }
}
