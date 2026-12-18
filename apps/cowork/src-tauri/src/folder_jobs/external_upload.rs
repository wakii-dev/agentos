//! Sending one file to the link another system signed (spec cowork-folder-transfer
//! R-3, R-11, D-6, D-24): a PUT whose body is the file, or a POST form (S3 POST
//! policy) of every signed field, then the file last.
//!
//! The link, its fields and their values are a capability. [`UploadLink`] has no
//! `Debug` so none of them can be printed; only a bounded code leaves this module.

use std::time::Duration;

use reqwest::multipart::{Form, Part};
use url::Url;

use crate::contracts::schemas::{EdgeJobExternalUpload, EdgeJobExternalUploadMethod as Method};
use crate::http::CoreClient;

const UPLOAD_TIMEOUT: Duration = Duration::from_secs(300);
const LINK_INVALID: &str = "upload_link_invalid";
/// Most fields a form carries (contract `EdgeJobExternalUpload.fields`).
const MAX_FIELDS: usize = 30;
/// The file name every form carries: the real one holds an employee's name.
const FORM_FILE_NAME: &str = "file";

/// What the destination did with the request.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PutAnswer {
    /// 2xx.
    Stored,
    /// Definitely not stored; the code says why.
    Refused(String),
    /// The request may have arrived ([`super::UPLOAD_UNKNOWN`]).
    Unknown,
}

/// A link this host accepted.
pub struct UploadLink {
    pub url: Url,
    pub headers: Vec<(String, String)>,
    /// `Some` = POST a form, `None` = PUT the file.
    pub form: Option<SignedForm>,
}

/// The form a link was signed with.
pub struct SignedForm {
    fields: Vec<(String, String)>,
    file_field: String,
}

impl UploadLink {
    pub fn read(link: &EdgeJobExternalUpload) -> Result<Self, &'static str> {
        let url = Url::parse(link.url.as_str()).map_err(|_| LINK_INVALID)?;
        let headers = signed_headers(link).map_err(|()| LINK_INVALID)?;
        let form = match (link.method, link.file_field.as_ref()) {
            (Method::Put, None) if link.fields.is_empty() => None,
            (Method::Post, Some(file_field)) => {
                // The form has its own content type, which holds its boundary.
                if headers.iter().any(|(name, _)| name == "content-type") {
                    return Err(LINK_INVALID);
                }
                Some(SignedForm::read(link, file_field.as_str())?)
            }
            _ => return Err(LINK_INVALID),
        };
        Ok(Self { url, headers, form })
    }
}

impl SignedForm {
    fn read(link: &EdgeJobExternalUpload, file_field: &str) -> Result<Self, &'static str> {
        let mut fields: Vec<(String, String)> = link
            .fields
            .iter()
            .map(|(name, value)| (name.to_string(), value.to_string()))
            .collect();
        fields.sort();
        let form = Self {
            fields,
            file_field: file_field.to_string(),
        };
        // A form that asks for a redirect hides whether the file was stored, and
        // `${filename}` is one name here, so every file would replace the last.
        let unusable = |(name, value): &(String, String)| {
            name.eq_ignore_ascii_case(file_field)
                || name.eq_ignore_ascii_case("success_action_redirect")
                || name.eq_ignore_ascii_case("redirect")
                || value.contains("${filename}")
        };
        if form.fields.len() > MAX_FIELDS
            || form.fields.iter().any(unusable)
            || form.file_part(Vec::new()).is_err()
        {
            return Err(LINK_INVALID);
        }
        Ok(form)
    }

    /// The file under its neutral name, typed as the signed `Content-Type` says.
    fn file_part(&self, body: Vec<u8>) -> reqwest::Result<Part> {
        let part = Part::bytes(body).file_name(FORM_FILE_NAME);
        let mut fields = self.fields.iter();
        match fields.find(|(name, _)| name.eq_ignore_ascii_case("content-type")) {
            Some((_, mime)) => part.mime_str(mime),
            None => Ok(part),
        }
    }

    /// Every field as it was signed, then the file: S3 ignores what follows it.
    fn with_file(self, body: Vec<u8>) -> reqwest::Result<Form> {
        let file = self.file_part(body)?;
        let fields = self.fields.into_iter();
        let form = fields.fold(Form::new(), |form, (name, value)| form.text(name, value));
        Ok(form.part(self.file_field, file))
    }
}

/// The headers the link was signed with. Any other name refuses the link: a
/// server must not be able to add, say, a cookie to a request of this machine.
fn signed_headers(link: &EdgeJobExternalUpload) -> Result<Vec<(String, String)>, ()> {
    link.headers
        .iter()
        .map(|(name, value)| {
            let name = name.to_ascii_lowercase();
            let known = matches!(name.as_str(), "content-type" | "content-md5")
                || name.starts_with("x-amz-")
                || name.starts_with("x-goog-");
            let clean = reqwest::header::HeaderName::from_bytes(name.as_bytes()).is_ok()
                && reqwest::header::HeaderValue::from_str(value.as_str()).is_ok();
            if known && clean {
                Ok((name, value.to_string()))
            } else {
                Err(())
            }
        })
        .collect()
}

/// One request, no redirect, no credential of this host. The link never reaches a
/// log line: only the code does.
pub async fn send_external(core: &CoreClient, link: UploadLink, body: Vec<u8>) -> PutAnswer {
    let builder = reqwest::Client::builder()
        .redirect(reqwest::redirect::Policy::none())
        .connect_timeout(Duration::from_secs(15));
    // The host's one proxy/TLS posture.
    let client = match crate::http::apply_host_policy(builder, core.config().host()).build() {
        Ok(client) => client,
        Err(_) => return PutAnswer::Refused("upload_client".into()),
    };
    let is_form = link.form.is_some();
    let request = match link.form {
        None => client.put(link.url).body(body),
        Some(form) => match form.with_file(body) {
            Ok(form) => client.post(link.url).multipart(form),
            Err(_) => return PutAnswer::Refused(LINK_INVALID.into()),
        },
    };
    let mut request = request.timeout(UPLOAD_TIMEOUT);
    for (name, value) in link.headers {
        request = request.header(name, value);
    }
    match request.send().await {
        // Stores answer a form they took with a redirect (303).
        Ok(answer) if is_form && answer.status().is_redirection() => PutAnswer::Unknown,
        Ok(answer) => answer_of(answer.status()),
        // Never connected, so nothing was sent.
        Err(err) if err.is_connect() || err.is_builder() => {
            PutAnswer::Refused("upload_unreachable".into())
        }
        Err(_) => PutAnswer::Unknown,
    }
}

/// What a status line says about the file. No 5xx (nor 408) says it did not arrive: a proxy
/// answers 502, 503 or 524 on its own when the destination took the body and was slow.
pub fn answer_of(status: reqwest::StatusCode) -> PutAnswer {
    if status.is_success() {
        PutAnswer::Stored
    } else if status.is_redirection() {
        PutAnswer::Refused("upload_redirected".into())
    } else if status.is_client_error() && status != reqwest::StatusCode::REQUEST_TIMEOUT {
        PutAnswer::Refused(format!("http_{}", status.as_u16()))
    } else {
        PutAnswer::Unknown
    }
}
