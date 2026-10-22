//! The release channel this binary was built for — the client's trust anchor
//! (spec cowork-windows R-4, ADR-0083).
//!
//! Which core the host talks to, which realm it logs in at, which update feed it
//! reads and which key that feed must be signed with are all decided at BUILD
//! time from `apps/cowork/release-channels/<channel>.json` (`build.rs`
//! validates the file and generates the constants included below). They cannot
//! come from the server: the host needs them before it can trust anything the
//! server says. Changing channel therefore means a new, separately signed build.
//!
//! Only the `local` channel compiles with `cfg(cowork_sandbox)`, so only that
//! binary carries [`SANDBOX_HOSTS`] / [`SANDBOX_INGRESS`] — the self-signed TLS
//! exception, the DNS pin and the env overrides do not exist in a ci/uat/prod
//! build at all, rather than existing behind a flag.

/// A browser the extension can run in.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Browser {
    Chrome,
    Edge,
}

impl Browser {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Chrome => "chrome",
            Self::Edge => "edge",
        }
    }
}

/// Where an extension ID comes from: the store item, or the key in
/// `manifest.json` (Load unpacked).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum IdSource {
    Store,
    Unpacked,
}

/// One extension ID the native host accepts as a caller.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ExtensionId {
    pub id: &'static str,
    /// `None` = valid in any browser (an unpacked build keyed by our own key).
    pub browser: Option<Browser>,
    pub source: IdSource,
}

include!(concat!(env!("OUT_DIR"), "/release_channel_gen.rs"));

/// `true` when `id` is one of this channel's extension IDs (exact match).
pub fn is_allowed_extension(id: &str) -> bool {
    EXTENSION_IDS.iter().any(|ext| ext.id == id)
}

/// The store-issued ID of this channel's extension in `browser`, if the channel
/// has one. `None` means "no store item yet" — nothing may point at a store.
pub fn store_id(browser: Browser) -> Option<&'static str> {
    EXTENSION_IDS
        .iter()
        .find(|ext| ext.source == IdSource::Store && ext.browser.is_none_or(|only| only == browser))
        .map(|ext| ext.id)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn host_of(url: &str) -> String {
        url::Url::parse(url)
            .expect("channel URLs are validated at build time")
            .host_str()
            .unwrap_or_default()
            .to_string()
    }

    #[test]
    fn the_channel_coordinates_are_https_urls_with_a_real_shape() {
        assert!(["local", "ci", "uat", "prod"].contains(&NAME));
        for url in [CORE_BASE_URL, OIDC_ISSUER, UPDATER_ENDPOINT] {
            assert!(url.starts_with("https://"), "{url}");
            assert!(!host_of(url).is_empty(), "{url}");
        }
        // The feed is per platform, so macOS and Windows can ship independently.
        assert!(
            UPDATER_ENDPOINT.ends_with("/cowork/updates/{{target}}-{{arch}}/latest.json"),
            "{UPDATER_ENDPOINT}"
        );
    }

    #[test]
    fn extension_ids_are_pinned_exactly() {
        assert!(!EXTENSION_IDS.is_empty());
        for ext in EXTENSION_IDS {
            assert!(is_allowed_extension(ext.id));
            assert_eq!(ext.id.len(), 32);
        }
        // Near-misses a prefix/suffix/case check would have let in.
        let first = EXTENSION_IDS[0].id;
        assert!(!is_allowed_extension(&first[..31]));
        assert!(!is_allowed_extension(&format!("{first}a")));
        assert!(!is_allowed_extension(&first.to_ascii_uppercase()));
        assert!(!is_allowed_extension(""));
    }

    #[test]
    fn a_channel_without_a_store_item_points_at_no_store() {
        // AD-2: until D-3 every channel only has the dev-key unpacked ID, so no
        // external-extension key may be written for any browser (R-11).
        for browser in [Browser::Chrome, Browser::Edge] {
            if let Some(id) = store_id(browser) {
                let ext = EXTENSION_IDS.iter().find(|e| e.id == id).unwrap();
                assert_eq!(
                    ext.source,
                    IdSource::Store,
                    "an unpacked ID is not a store item"
                );
            }
        }
        if EXTENSION_IDS.iter().all(|e| e.source == IdSource::Unpacked) {
            assert_eq!(store_id(Browser::Chrome), None);
            assert_eq!(store_id(Browser::Edge), None);
        }
    }

    #[test]
    fn browser_order_is_non_empty_without_duplicates() {
        assert!(!BROWSER_ORDER.is_empty());
        for (i, b) in BROWSER_ORDER.iter().enumerate() {
            assert!(!BROWSER_ORDER[..i].contains(b), "{} twice", b.as_str());
        }
        assert_eq!(Browser::Chrome.as_str(), "chrome");
        assert_eq!(Browser::Edge.as_str(), "edge");
    }

    #[test]
    fn the_updater_key_is_a_minisign_public_key_when_present() {
        let Some(key) = UPDATER_PUBKEY else {
            // AD-1: only a channel that declared updater_pending gets here.
            assert_ne!(NAME, "local", "local always has its key");
            return;
        };
        let text = String::from_utf8(
            base64::Engine::decode(&base64::engine::general_purpose::STANDARD, key).unwrap(),
        )
        .unwrap();
        assert!(minisign_verify::PublicKey::decode(&text).is_ok());
        assert!(!text.contains("secret key"), "that is a PRIVATE key");
    }

    #[cfg(cowork_sandbox)]
    #[test]
    fn the_sandbox_exists_only_on_reserved_names_and_a_private_ingress() {
        assert_eq!(NAME, "local");
        for host in SANDBOX_HOSTS {
            assert!(
                host.ends_with(".test") || host.ends_with(".localhost"),
                "{host}"
            );
        }
        for url in [CORE_BASE_URL, OIDC_ISSUER, UPDATER_ENDPOINT] {
            assert!(SANDBOX_HOSTS.contains(&host_of(url).as_str()), "{url}");
        }
        let ingress: std::net::SocketAddrV4 = SANDBOX_INGRESS.parse().unwrap();
        assert!(ingress.ip().is_loopback() || ingress.ip().is_private());
    }

    #[cfg(not(cowork_sandbox))]
    #[test]
    fn a_non_local_build_names_no_sandbox_host() {
        for url in [CORE_BASE_URL, OIDC_ISSUER, UPDATER_ENDPOINT] {
            let host = host_of(url);
            assert!(
                !host.ends_with(".test") && !host.ends_with(".localhost"),
                "{host}"
            );
        }
    }
}
