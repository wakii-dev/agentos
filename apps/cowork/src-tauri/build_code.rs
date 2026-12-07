//! Embeds the App Center VersionCode of this build as `COWORK_BUILD_CODE`
//! (spec cowork-appcenter-distribution R-7, read by `src/app_update_wire.rs`).
//!
//! The release jobs register every build on App Center with VersionCode =
//! Jenkins `BUILD_NUMBER` (`scripts/ci/cowork-appcenter.sh`), so the same number
//! baked into the binary is what the core compares against "latest". Sources, in
//! order:
//!
//! * `COWORK_BUILD_CODE` — explicit;
//! * `TAURI_COWORK_BUILD_CODE` — the same value under a name `tauri ios|android
//!   build` forwards to the Xcode/Gradle Rust step (tauri-cli passes on only
//!   `TAURI*`, `WRY*`, `CARGO_*`, `RUST_*`, `TMPDIR`, `PATH` — see
//!   `MOBILE_CHANNEL_ENV` in build.rs); both set and different ⇒ the build stops;
//! * `BUILD_NUMBER` — Jenkins sets it on every desktop job, which runs cargo directly.
//!
//! None set (a developer build) ⇒ nothing is embedded and the app sends only its
//! version. A value that is not a plain integer stops the build (fail loud).

const ENV: &str = "COWORK_BUILD_CODE";
const MOBILE_ENV: &str = "TAURI_COWORK_BUILD_CODE";
const JENKINS_ENV: &str = "BUILD_NUMBER";

/// Resolves the build code and hands it to the crate via `rustc-env`.
pub fn embed() {
    for key in [ENV, MOBILE_ENV, JENKINS_ENV] {
        println!("cargo:rerun-if-env-changed={key}");
    }
    let read = |key: &str| {
        std::env::var(key)
            .ok()
            .map(|v| v.trim().to_string())
            .filter(|v| !v.is_empty())
    };
    let explicit = match (read(ENV), read(MOBILE_ENV)) {
        (Some(a), Some(b)) if a != b => {
            panic!("build_code_conflict: {ENV}={a} but {MOBILE_ENV}={b}")
        }
        (Some(a), _) => Some(a),
        (None, b) => b,
    };
    let Some(code) = explicit.or_else(|| read(JENKINS_ENV)) else {
        return;
    };
    if code.len() > 18 || !code.bytes().all(|b| b.is_ascii_digit()) {
        panic!("build_code_invalid: {code:?} is not a VersionCode (a plain integer)");
    }
    println!("cargo:rustc-env={ENV}={code}");
}
