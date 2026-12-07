//! H9 host rules (spec cowork-sheet-row-enrich): every replayed navigate is
//! checked, and `allowlist.read_origins` counts for read jobs only.

use super::*;
use crate::contracts::EdgeJob;
use crate::enforcer::{ALLOWLIST_MISS, Decision, decide};
use crate::policy::fixtures::{far_future, now, pack_body, sign, signing_key};
use crate::policy::verify_pack;

const PORTAL: &str = "https://portal.frt.vn";
const SITE: &str = "https://www.page-site.vn";

/// A signed pack whose general allowlist is [`PORTAL`] and whose owner granted
/// [`SITE`] for reading; `write_effects = grant` and a read_write grant on
/// `dir`, as a machine that saves pages into a folder has.
fn pack(dir: &std::path::Path, read_origins: serde_json::Value) -> PolicyPack {
    let mut body = pack_body(1, far_future());
    body["allowlist"] = serde_json::json!({
        "origins": [PORTAL], "apps": [], "read_origins": read_origins,
    });
    body["approval"] = serde_json::json!({ "write_effects": "grant" });
    body["grants"] = serde_json::json!([
        { "id": "g1", "root": dir.to_string_lossy(), "mode": "read_write" }
    ]);
    verify_pack(&sign(&body), &signing_key().verifying_key(), now()).expect("fixture pack")
}

fn temp_dir(label: &str) -> std::path::PathBuf {
    let dir = std::env::temp_dir().join(format!("cowork-web-scope-{label}-{}", std::process::id()));
    std::fs::create_dir_all(&dir).expect("temp dir");
    dir.canonicalize().expect("canonical temp dir")
}

fn job(kind: &str, payload: serde_json::Value) -> EdgeJob {
    serde_json::from_value(serde_json::json!({
        "job_id": "ej_9f1c2d3e4a5b", "run_id": "run_2026w43_0001", "step_id": "doc_trang__device",
        "kind": kind, "payload": payload, "status": "queued",
        "timeout_at": "2026-12-31T00:00:00Z",
    }))
    .expect("contract job")
}

/// The platform-made page read: `navigate ${url}` + `capture_page`.
fn page_read(effect: &str, dir: &std::path::Path, url: &str) -> serde_json::Value {
    serde_json::json!({
        "level": 1, "origin": SITE, "effect": effect, "download_dir": dir.to_string_lossy(),
        "steps": [
            { "seq": 1, "action": "navigate", "url": "${url}" },
            { "seq": 2, "action": "capture_page", "filename": "page.html" },
        ],
        "dynamic_params": { "url": url },
    })
}

fn decided(pack: &PolicyPack, payload: serde_json::Value) -> Decision {
    let job = job("replay_web", payload);
    decide(Some(pack), &crate::job_kinds::job_request(&job))
}

const MISS: Decision = Decision::Deny {
    reason: ALLOWLIST_MISS,
};

/// A replay whose steps open a popup (`new_page`) at `popup_url`.
fn with_popup(popup_url: &str) -> serde_json::Value {
    serde_json::json!({
        "level": 1, "origin": PORTAL,
        "steps": [
            { "seq": 1, "action": "click", "selectors": [{ "strategy": "css", "value": "#sao-ke" }] },
            { "seq": 2, "action": "new_page", "url": popup_url, "page_index": 1 },
            { "seq": 3, "action": "click", "selectors": [{ "strategy": "css", "value": "#tai" }], "page_index": 1 },
            { "seq": 4, "action": "close_page", "page_index": 1 },
        ],
    })
}

#[test]
fn a_popup_is_held_to_the_allowlist_like_any_navigation() {
    // RED when `new_page` stops counting: a recording could open any site in
    // the person's signed-in browser and the extension would drive it.
    let dir = temp_dir("popup");
    let pack = pack(&dir, serde_json::json!([]));
    assert_eq!(
        decided(&pack, with_popup("https://portal.frt.vn/sao-ke")),
        Decision::Allow
    );
    assert_eq!(
        decided(&pack, with_popup("https://ads.example.test/landing")),
        MISS
    );
    // A popup with no address cannot be placed, so it is refused, not skipped.
    let mut unnamed = with_popup("https://portal.frt.vn/sao-ke");
    unnamed["steps"][1].as_object_mut().unwrap().remove("url");
    assert_eq!(decided(&pack, unnamed), MISS);
}

#[test]
fn a_popup_before_the_login_marker_is_the_persons_own() {
    let dir = temp_dir("popup-login");
    let pack = pack(&dir, serde_json::json!([]));
    let payload = serde_json::json!({
        "level": 1, "origin": PORTAL,
        "steps": [
            { "seq": 1, "action": "new_page", "url": "https://sso.example.test/", "page_index": 1 },
            { "seq": 2, "action": "__login_phase_end" },
            { "seq": 3, "action": "click", "selectors": [{ "strategy": "css", "value": "#a" }] },
        ],
    });
    assert_eq!(decided(&pack, payload), Decision::Allow);
}

#[test]
fn a_read_job_may_open_a_site_its_owner_granted_for_reading() {
    let dir = temp_dir("read");
    let granted = pack(&dir, serde_json::json!([SITE]));
    let payload = page_read("read", &dir, "https://www.page-site.vn/post/1?x=2");
    // The folder write still goes through the grant (write_effects = grant ⇒ Allow).
    assert_eq!(decided(&granted, payload.clone()), Decision::Allow);
    // RED when read_origins is ignored: without the grant the same job misses.
    assert_eq!(decided(&pack(&dir, serde_json::json!([])), payload), MISS);
}

#[test]
fn a_write_job_never_uses_a_read_grant() {
    let dir = temp_dir("write");
    let granted = pack(&dir, serde_json::json!([SITE]));
    // The server says write.
    assert_eq!(
        decided(
            &granted,
            page_read("write", &dir, "https://www.page-site.vn/p")
        ),
        MISS
    );
    // No effect at all is not read (fail closed).
    let mut unlabelled = page_read("read", &dir, "https://www.page-site.vn/p");
    unlabelled.as_object_mut().unwrap().remove("effect");
    assert_eq!(decided(&granted, unlabelled), MISS);
    // The server says read but the steps type something: the host does not agree.
    let mut typed = page_read("read", &dir, "https://www.page-site.vn/p");
    typed["steps"].as_array_mut().unwrap().insert(
        1,
        serde_json::json!({ "seq": 9, "action": "input", "value": "x",
                            "selectors": [{ "strategy": "css", "value": "#q" }] }),
    );
    assert_eq!(decided(&granted, typed), MISS);
    // A submit marker makes it a write as well.
    let mut submits = page_read("read", &dir, "https://www.page-site.vn/p");
    submits["steps"][1]["submits"] = serde_json::json!(true);
    assert_eq!(decided(&granted, submits), MISS);
    // And a job with a write confirmation is a write whatever it claims.
    let mut confirmed = page_read("read", &dir, "https://www.page-site.vn/p");
    confirmed["confirm"] = serde_json::json!({});
    let request = crate::job_kinds::job_request(&job("replay_web", confirmed));
    assert!(!request.web.read);
}

#[test]
fn every_replayed_navigate_must_be_allowed_not_only_the_job_origin() {
    let dir = temp_dir("navigate");
    let pack = pack(&dir, serde_json::json!([SITE]));
    // payload.origin is the allowed portal, the row's link goes elsewhere.
    let mut stray = page_read("read", &dir, "https://elsewhere.example/p/1");
    stray["origin"] = serde_json::json!(PORTAL);
    // RED when only payload.origin is checked.
    assert_eq!(decided(&pack, stray), MISS);

    // A fixed second hop to a listed site is fine; an unlisted one is not.
    let hop = |url: &str| {
        let mut payload = page_read("read", &dir, "https://www.page-site.vn/p/1");
        payload["steps"]
            .as_array_mut()
            .unwrap()
            .push(serde_json::json!({ "seq": 3, "action": "navigate", "url": url }));
        payload
    };
    assert_eq!(
        decided(&pack, hop("https://portal.frt.vn/report")),
        Decision::Allow
    );
    assert_eq!(decided(&pack, hop("https://sso.unlisted.vn/login")), MISS);
    // A URL that is not http(s) once resolved is a miss, never skipped.
    assert_eq!(decided(&pack, hop("javascript:alert(1)")), MISS);
    assert_eq!(
        decided(&pack, page_read("read", &dir, "file:///etc/passwd")),
        MISS
    );
    // A placeholder the job does not carry cannot be checked, so it is refused.
    let mut missing = page_read("read", &dir, "https://www.page-site.vn/p");
    missing["dynamic_params"] = serde_json::json!({});
    assert_eq!(decided(&pack, missing), MISS);
}

#[test]
fn the_sign_in_steps_before_the_marker_are_not_replayed_so_not_checked() {
    let dir = temp_dir("marker");
    let pack = pack(&dir, serde_json::json!([SITE]));
    let mut payload = page_read("read", &dir, "https://www.page-site.vn/p/1");
    let steps = payload["steps"].as_array_mut().unwrap();
    steps.insert(0, serde_json::json!({ "seq": 0, "action": "navigate", "url": "https://sso.unlisted.vn/login" }));
    steps.insert(
        1,
        serde_json::json!({ "seq": 0, "action": "__login_phase_end" }),
    );
    assert_eq!(decided(&pack, payload), Decision::Allow);
}

#[test]
fn urls_resolve_like_the_extension_and_origins_serialise_like_the_server() {
    let params = serde_json::json!({ "url": "https://a.vn/x", "id": "7", "n": 3 });
    let params = params.as_object();
    assert_eq!(resolve("${url}", params).as_deref(), Some("https://a.vn/x"));
    assert_eq!(
        resolve("https://b.vn/p/${id}?q=${id}", params).as_deref(),
        Some("https://b.vn/p/7?q=7")
    );
    // Not a placeholder name ⇒ literal, as the extension's regex leaves it.
    assert_eq!(
        resolve("https://b.vn/${a b}/$x", params).as_deref(),
        Some("https://b.vn/${a b}/$x")
    );
    assert_eq!(resolve("${missing}", params), None);
    assert_eq!(
        resolve("${n}", params),
        None,
        "non-string params are not passed to the extension"
    );
    assert_eq!(resolve("${url}", None), None);

    assert_eq!(
        web_origin("https://WWW.Page-Site.vn:443/p?q=1#f").as_deref(),
        Some(SITE)
    );
    assert_eq!(
        web_origin("http://host.vn:8080/").as_deref(),
        Some("http://host.vn:8080")
    );
    assert_eq!(
        web_origin("https://bücher.example/").as_deref(),
        Some("https://xn--bcher-kva.example")
    );
    assert_eq!(web_origin("about:blank"), None);
}

#[test]
fn only_replaying_kinds_carry_a_web_scope() {
    let dir = temp_dir("kinds");
    let payload = page_read("read", &dir, "https://www.page-site.vn/p");
    assert!(scope_of(&job("replay_web", payload.clone())).read);
    assert_eq!(
        scope_of(&job("replay_web", payload.clone())).navigates,
        vec![Some(SITE.to_string())]
    );
    assert!(scope_of(&job("replay_test", payload.clone())).read);
    assert_eq!(scope_of(&job("record_web", payload)), WebScope::default());
}

#[test]
fn a_pack_without_read_origins_still_parses_and_grants_nothing_extra() {
    let mut body = pack_body(1, far_future());
    body["allowlist"] = serde_json::json!({ "origins": [PORTAL], "apps": [] });
    let pack = verify_pack(&sign(&body), &signing_key().verifying_key(), now()).expect("old pack");
    assert!(pack.allowlist.read_origins.is_empty());
    assert!(origin_allowed_for(&pack, PORTAL, false));
    assert!(!origin_allowed_for(&pack, SITE, true));
}
