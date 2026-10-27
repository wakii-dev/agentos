//! Embeds the built browser extension in the host binary (spec
//! cowork-extension-assist R-1, D-1), so "Cài tiện ích" can lay it out on disk
//! without a download.
//!
//! `include_bytes!` rather than tauri `bundle.resources`: tauri-build wants a
//! resource directory to exist for every build, `cargo test` included, while the
//! extension is only built by the app's `beforeBuildCommand`. Here a release
//! build without `apps/cowork-extension/dist` does not build at all
//! (`extension_dist_missing`), and a debug build embeds nothing — the host then
//! answers `extension_not_bundled` instead of laying out a stale or empty folder.
//!
//! The dist must carry the same `key` as the source manifest that `build.rs`
//! already checked against the channel, or the folder a person loads would get
//! another ID than the one the native host allows (`extension_dist_stale`).
use std::path::{Path, PathBuf};

use serde_json::Value;

/// Source maps are left out: Chrome does not need them to load the extension.
const SKIPPED_SUFFIXES: &[&str] = &[".map"];

/// Writes `$OUT_DIR/extension_bundle_gen.rs`: `EXTENSION_FILES`, one
/// `(relative path, bytes)` per file of the built extension.
pub fn bundle(manifest_dir: &Path, out: &Path, profile: &str) {
    let ext = manifest_dir.join("../../cowork-extension");
    let dist = ext.join("dist");
    println!("cargo:rerun-if-changed={}", dist.display());
    let entries = if dist.join("manifest.json").is_file() {
        check_same_key(&ext.join("manifest.json"), &dist.join("manifest.json"));
        let mut files = Vec::new();
        collect(&dist, &dist, &mut files);
        files.sort();
        files
    } else if profile == "release" {
        panic!(
            "extension_dist_missing: {} has no built extension — run \
             `npm --prefix apps/cowork-extension ci && npm --prefix apps/cowork-extension run build`",
            dist.display()
        );
    } else {
        Vec::new()
    };
    let mut generated = String::from(
        "/// The built browser extension, `(path relative to the extension root, bytes)`.\n\
         /// Empty in a debug build made without `apps/cowork-extension/dist`.\n\
         pub const EXTENSION_FILES: &[(&str, &[u8])] = &[\n",
    );
    for (relative, absolute) in &entries {
        println!("cargo:rerun-if-changed={}", absolute.display());
        let absolute = absolute.to_str().expect("extension_path_not_utf8");
        generated.push_str(&format!(
            "    ({relative:?}, include_bytes!({absolute:?})),\n"
        ));
    }
    generated.push_str("];\n");
    std::fs::write(out.join("extension_bundle_gen.rs"), generated)
        .expect("write extension_bundle_gen.rs");
}

/// `(relative path with '/' separators, absolute path)` of every file under `dir`.
fn collect(root: &Path, dir: &Path, files: &mut Vec<(String, PathBuf)>) {
    let listing = std::fs::read_dir(dir)
        .unwrap_or_else(|e| panic!("extension_dist_unreadable: {}: {e}", dir.display()));
    for entry in listing {
        let path = entry.expect("extension_dist_entry").path();
        if path.is_dir() {
            collect(root, &path, files);
            continue;
        }
        let relative = path
            .strip_prefix(root)
            .expect("under the dist root")
            .components()
            .map(|c| c.as_os_str().to_str().expect("extension_path_not_utf8"))
            .collect::<Vec<_>>()
            .join("/");
        if SKIPPED_SUFFIXES.iter().any(|s| relative.ends_with(s)) {
            continue;
        }
        files.push((relative, path));
    }
}

/// The dist manifest must carry the source manifest's `key` (same extension ID).
fn check_same_key(source: &Path, dist: &Path) {
    let key = |path: &Path| -> String {
        let raw = std::fs::read_to_string(path)
            .unwrap_or_else(|e| panic!("extension_manifest_unreadable: {}: {e}", path.display()));
        let doc: Value = serde_json::from_str(&raw)
            .unwrap_or_else(|e| panic!("extension_manifest_invalid: {}: {e}", path.display()));
        doc.get("key")
            .and_then(Value::as_str)
            .unwrap_or_default()
            .to_string()
    };
    if key(source) != key(dist) {
        panic!(
            "extension_dist_stale: {} has another key than {} — rebuild the extension",
            dist.display(),
            source.display()
        );
    }
}
