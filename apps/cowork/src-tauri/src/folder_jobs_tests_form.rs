//! The signed form (R-11) and `upload_hosts` entries with a path (R-13).

use super::*;
use crate::enforcer::Decision;

/// Signed fields whose values a careless sender would change.
const FIELDS: [(&str, &str); 5] = [
    ("key", "kho/2026/{id}$"),
    ("Content-Type", "application/pdf"),
    ("policy", "eyJleHAiOiIifQ==+/&=%2B"),
    ("x-amz-meta-note", " Đã duyệt \"lần 1\"\r\nhết "),
    ("x-amz-signature", "0123abcd"),
];

fn form_job(id: (u64, u64), edit: impl FnOnce(&mut serde_json::Value)) -> EdgeJob {
    upload_job(id, |p| {
        p["external_upload"] = serde_json::json!({
            "url": format!("https://{HOST}/kho"),
            "method": "POST",
            "fields": FIELDS.into_iter().collect::<std::collections::HashMap<_, _>>(),
            "file_field": "file",
        });
        edit(&mut p["external_upload"]);
    })
}

/// The parts of a sent form: headers and body of each, in order.
fn parts(head: &str, body: &[u8]) -> Vec<(String, Vec<u8>)> {
    let boundary = head
        .lines()
        .find_map(|l| l.strip_prefix("content-type: multipart/form-data; boundary="))
        .expect("the form's own content type");
    // Bytes as chars, so the text has the byte offsets of the body.
    let text: String = body.iter().map(|b| char::from(*b)).collect();
    text.strip_prefix(&format!("--{boundary}\r\n"))
        .unwrap()
        .strip_suffix(&format!("\r\n--{boundary}--\r\n"))
        .unwrap()
        .split(&format!("\r\n--{boundary}\r\n"))
        .map(|part| {
            let (head, value) = part.split_once("\r\n\r\n").unwrap();
            (head.to_string(), value.chars().map(|c| c as u8).collect())
        })
        .collect()
}

/// Runs `job` through the real client against a loopback destination.
async fn sent_to(m: &Machine, job: &EdgeJob, status: u16) -> (Outcome, String, Vec<u8>) {
    let (url, seen) = destination(status);
    let asked = job.payload["external_upload"]["url"].as_str().unwrap();
    let outcome = upload_with(&m.runtime, job, |mut link, body| async move {
        assert_eq!(link.url.as_str(), asked); // what the enforcer checked
        link.url = url;
        send_external(&core(), link, body).await
    })
    .await;
    let (head, body) = seen.join().unwrap();
    (outcome, head, body)
}

#[tokio::test]
async fn a_form_carries_every_signed_field_unchanged_and_the_file_last() {
    let m = machine("form");
    let job = form_job(m.file(NAME, b"%PDF\r\n\x00\xff"), |_| {});
    let (outcome, head, body) = sent_to(&m, &job, 204).await;
    assert_eq!(error(&outcome), "");

    assert!(head.starts_with("post /put\n"), "{head}");
    assert_eq!(head.matches("content-type:").count(), 1, "{head}");
    assert!(head.contains(&format!("content-length: {}\n", body.len())));
    for absent in ["authorization", "cookie", "transfer-encoding"] {
        assert!(!head.contains(absent), "{head}");
    }

    let mut parts = parts(&head, &body);
    let (file_head, file) = parts.pop().unwrap();
    assert_eq!(
        file_head,
        "Content-Disposition: form-data; name=\"file\"; filename=\"file\"\r\n\
         Content-Type: application/pdf"
    );
    assert_eq!(file, b"%PDF\r\n\x00\xff");

    let mut expected = FIELDS.map(|(name, value)| {
        let head = format!("Content-Disposition: form-data; name=\"{name}\"");
        (head, value.as_bytes().to_vec())
    });
    expected.sort();
    parts.sort();
    assert_eq!(parts, expected);

    // The person's file name holds an employee's name: no part of it leaves.
    let all = head + &String::from_utf8_lossy(&body);
    for word in [NAME, "ma-01", "nhan vien", "ghi chu"] {
        assert!(!all.contains(word), "{word}");
    }
}

#[tokio::test]
async fn a_redirected_form_may_have_arrived_and_is_not_followed() {
    for (status, code) in [
        (303, UPLOAD_UNKNOWN),
        (307, UPLOAD_UNKNOWN),
        (403, "http_403"),
        (503, UPLOAD_UNKNOWN),
    ] {
        let m = machine(&format!("form-{status}"));
        let job = form_job(m.file(NAME, b"pdf"), |_| {});
        // `destination` answers once: a followed redirect would find nobody.
        assert_eq!(error(&sent_to(&m, &job, status).await.0), code, "{status}");
        assert_eq!(m.status(&move_job()).await.1, "not_sent_from_here");
    }
}

#[tokio::test]
async fn a_file_the_destination_confirmed_moves_without_a_mark_only_if_unchanged() {
    let m = machine("confirmed");
    let (bytes, modified_at) = m.file(NAME, b"pdf");
    for (bytes, modified_at, code) in [
        (bytes + 1, modified_at, "file_changed"),
        (bytes, modified_at + 1, "file_changed"),
        (bytes, modified_at, ""),
        (bytes, modified_at, ""), // the same job again
    ] {
        let mut job = move_job();
        job.payload.insert(
            "confirmed".into(),
            serde_json::json!({ "bytes": bytes, "modified_at": modified_at }),
        );
        assert_eq!(m.status(&job).await.1, code);
        assert_eq!(m.root.join(NAME).exists(), !code.is_empty());
    }
    assert!(m.root.join(DONE).join(NAME).exists());
}

#[tokio::test]
async fn a_form_without_a_content_type_types_nothing_and_keeps_signed_headers() {
    let m = machine("form-untyped");
    let job = form_job(m.file(NAME, b"pdf"), |link| {
        link["fields"] = serde_json::json!({ "key": "k" });
        link["headers"] = serde_json::json!({ "X-Amz-Date": "20261216" });
    });
    let (_, head, body) = sent_to(&m, &job, 204).await;
    assert!(head.contains("x-amz-date: 20261216"), "{head}");
    let (file_head, _) = parts(&head, &body).pop().unwrap();
    assert!(!file_head.contains("Content-Type"), "{file_head}");
}

#[tokio::test]
async fn a_link_that_mixes_the_two_ways_is_refused_and_nothing_is_sent() {
    let m = machine("form-invalid");
    let id = m.file(NAME, b"pdf");
    type Edit = fn(&mut serde_json::Value);
    let cases: [(&str, Edit); 12] = [
        ("a redirect asked for", |l| {
            l["fields"]["Success_Action_Redirect"] = "https://x.example.test".into();
        }),
        ("one name for every file", |l| {
            l["fields"]["key"] = "kho/${filename}".into()
        }),
        ("post without file_field", |l| {
            l.as_object_mut().unwrap().remove("file_field");
        }),
        ("put with both", |l| l["method"] = "PUT".into()),
        ("put with fields", |l| {
            l["method"] = "PUT".into();
            l.as_object_mut().unwrap().remove("file_field");
        }),
        ("no method with file_field", |l| {
            let link = l.as_object_mut().unwrap();
            link.remove("method");
            link.remove("fields");
        }),
        ("field named as the file", |l| {
            l["fields"]["file"] = "x".into()
        }),
        ("the same in another case", |l| {
            l["fields"]["File"] = "x".into()
        }),
        ("a content type of its own", |l| {
            l["headers"] = serde_json::json!({ "Content-Type": "application/pdf" })
        }),
        ("an unsigned header", |l| {
            l["headers"] = serde_json::json!({ "Authorization": "Bearer x" })
        }),
        ("a type that is none", |l| {
            l["fields"]["Content-Type"] = "pdf\r\nX: y".into()
        }),
        ("too many fields", |l| {
            for n in 0..26 {
                l["fields"][format!("f{n}")] = "x".into();
            }
        }),
    ];
    for (label, edit) in cases {
        let (outcome, calls) = send(&m, &form_job(id, edit), PutAnswer::Stored).await;
        let got = (error(&outcome), calls);
        assert_eq!(got, ("upload_link_invalid", 0), "{label}");
    }
}

#[tokio::test]
async fn no_code_hash_or_scope_tells_where_a_file_went() {
    let m = machine("form-quiet");
    let id = m.file(NAME, b"pdf");
    let at = |path: &str| {
        let job = form_job(id, |l| l["url"] = format!("https://{HOST}{path}").into());
        crate::job_kinds::job_request(&job)
    };
    let request = at("/kho/secret-object");
    assert!(!format!("{request:?}").contains("secret-object"));
    let hash = |request| crate::enforcer::decision_hash(request, 3);
    assert_eq!(hash(&request), hash(&at("/kho/other")));
}

// ── where a link may point ──────────────────────────────────────────────────

/// Does a pack that declares only `entry` let a file go to `url`?
fn allowed(m: &Machine, id: (u64, u64), url: &str) -> bool {
    let job = form_job(id, |l| l["url"] = url.into());
    let (decision, _) = m.runtime.decide(&crate::job_kinds::job_request(&job));
    match decision {
        Decision::Allow => true,
        Decision::Deny { reason } => {
            assert_eq!(reason, folder_scope::UPLOAD_HOST_MISS, "{url}");
            false
        }
        other => panic!("{url}: {other:?}"),
    }
}

fn declaring(label: &str, entry: &str) -> (Machine, (u64, u64)) {
    let entries = serde_json::json!([entry]);
    let m = machine_with(label, |b| b["allowlist"]["upload_hosts"] = entries);
    let id = m.file(NAME, b"pdf");
    (m, id)
}

#[test]
fn an_entry_with_a_path_covers_whole_segments_of_that_host_only() {
    let (m, id) = declaring("path", "s3.example.test/kho/hr");
    for url in [
        "https://s3.example.test/kho/hr",
        "https://s3.example.test/kho/hr/",
        "https://s3.example.test/kho/hr?x=/../a%2Fb//",
        "https://s3.example.test/kho/hr/2026/a.pdf",
        "https://S3.example.test:443/kho/hr/a.pdf",
    ] {
        assert!(allowed(&m, id, url), "{url}");
    }
    for url in [
        "https://s3.example.test",
        "https://s3.example.test/",
        "https://s3.example.test/kho",
        "https://s3.example.test/kho/hr-khac/a",
        "https://s3.example.test/kho-khac/hr/a",
        "https://s3.example.test/Kho/hr/a",
        "https://s3.example.test/khac/kho/hr/a",
        "https://s3.example.test?/kho/hr/a",
        "https://s3.example.test:8443/kho/hr/a",
        "https://khac.example.test/kho/hr/a",
        "https://u@s3.example.test/kho/hr/a",
        "https://s3.example.test@khac.example.test/kho/hr/a",
    ] {
        assert!(!allowed(&m, id, url), "{url}");
    }
}

#[test]
fn a_path_that_reads_two_ways_is_covered_by_no_entry_with_a_path() {
    let (m, id) = declaring("hostile", "s3.example.test/kho");
    assert!(allowed(&m, id, "https://s3.example.test/kho/a.pdf"));
    for path in [
        // Leaves the bucket, or only enters it once normalised.
        "/kho/../khac/a",
        "/khac/../kho/a",
        "/kho/./a",
        "/kho/%2e%2e/khac/a",
        "/khac/%2E%2e/kho/a",
        "/kho/.%2e/khac/a",
        "/kho/..",
        // An encoded or doubled separator another server may resolve.
        "/kho%2Fa",
        "/kho/%2F..%2Fkhac",
        "/kho/a%20b",
        "/kho//a",
        "//kho/a",
        "/kho//",
        // Characters the parser rewrites or drops.
        "/kho\\..\\khac",
        "\\kho\\a",
        "\\@khac.example.test/kho/a",
        "/kho/a b",
        "/kho/\u{111}",
        "/k\tho/a",
        "/kho/a\n",
    ] {
        let url = format!("https://s3.example.test{path}");
        assert!(!allowed(&m, id, &url), "{path:?}");
    }
}

#[test]
fn an_entry_without_a_path_still_covers_the_whole_host() {
    let (m, id) = declaring("hostonly", "s3.example.test:8443");
    for path in ["", "/", "/kho/a", "/kho//a%20b", "/kho/../khac"] {
        let url = format!("https://s3.example.test:8443{path}");
        assert!(allowed(&m, id, &url), "{url}");
    }
    assert!(!allowed(&m, id, "https://s3.example.test/kho/a"));

    let (m, id) = declaring("portpath", "s3.example.test:8443/kho");
    assert!(allowed(&m, id, "https://s3.example.test:8443/kho/a"));
    assert!(!allowed(&m, id, "https://s3.example.test/kho/a"));
    assert!(!allowed(&m, id, "https://s3.example.test:8443/khac/a"));
}
