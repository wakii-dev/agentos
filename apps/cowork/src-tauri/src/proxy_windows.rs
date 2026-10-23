//! Windows half of [`crate::proxy`]: PAC / WPAD through WinHTTP (spec
//! `cowork-windows` §Design 7, R-9). All `unsafe` Win32 of the proxy lives here.
//!
//! * **When** — only if the user's Internet Options say so
//!   (`WinHttpGetIEProxyConfigForCurrentUser`: an auto-config URL or
//!   "Automatically detect settings"). Otherwise [`PacAnswer::NotConfigured`] and
//!   the static `ProxyServer`/`ProxyOverride` path decides.
//! * **How** — `WinHttpGetProxyForUrl` for the target URL on one WinHTTP session,
//!   opened lazily and kept for the process (sync mode, no proxy of its own).
//!   The script download is bounded by [`PAC_TIMEOUT_MS`].
//! * **Auto-detect that finds nothing is not an error.** "Automatically detect
//!   settings" is on by default on Windows, and most networks publish no WPAD:
//!   `ERROR_WINHTTP_AUTODETECTION_FAILED` with no auto-config URL is the
//!   documented "no WPAD here" answer, so it is [`PacAnswer::NotConfigured`].
//!   Every other failure — including that code when an auto-config URL is set —
//!   is [`PacAnswer::Failed`] and gets reported.

use std::ffi::c_void;
use std::ptr::null;
use std::sync::OnceLock;

use url::Url;
use windows_sys::Win32::Foundation::{GetLastError, GlobalFree};
use windows_sys::Win32::Networking::WinHttp::{
    ERROR_WINHTTP_AUTODETECTION_FAILED, WINHTTP_ACCESS_TYPE_NAMED_PROXY,
    WINHTTP_ACCESS_TYPE_NO_PROXY, WINHTTP_AUTO_DETECT_TYPE_DHCP, WINHTTP_AUTO_DETECT_TYPE_DNS_A,
    WINHTTP_AUTOPROXY_AUTO_DETECT, WINHTTP_AUTOPROXY_CONFIG_URL, WINHTTP_AUTOPROXY_OPTIONS,
    WINHTTP_CURRENT_USER_IE_PROXY_CONFIG, WINHTTP_PROXY_INFO, WinHttpCloseHandle,
    WinHttpGetIEProxyConfigForCurrentUser, WinHttpGetProxyForUrl, WinHttpOpen, WinHttpSetTimeouts,
};
use windows_sys::core::PWSTR;

use super::{PacAnswer, PacResolver};

/// Upper bound (ms) for each phase of fetching a PAC script (resolve, connect,
/// send, receive). The lookup runs on the connect path of a request, so a dead
/// PAC server must cost seconds, not WinHTTP's default minute.
pub const PAC_TIMEOUT_MS: i32 = 10_000;

/// The PAC half of the user's Internet Options proxy settings. The static half
/// (`lpszProxy`/`lpszProxyBypass`) is freed unread: hyper-util reads the same
/// values from the registry for the static path.
#[derive(Debug, Default)]
pub(super) struct IeConfig {
    pub auto_detect: bool,
    pub auto_config_url: Option<String>,
}

impl IeConfig {
    /// `WinHttpGetIEProxyConfigForCurrentUser`, or the Win32 error code.
    pub(super) fn current() -> Result<Self, u32> {
        let mut raw = WINHTTP_CURRENT_USER_IE_PROXY_CONFIG::default();
        // SAFETY: `raw` is a valid out-structure; every string it returns is
        // taken (and GlobalFree'd) exactly once below, success or not.
        unsafe {
            let ok = WinHttpGetIEProxyConfigForCurrentUser(&mut raw) != 0;
            let code = if ok { 0 } else { GetLastError() };
            let config = Self {
                auto_detect: raw.fAutoDetect != 0,
                auto_config_url: take(raw.lpszAutoConfigUrl),
            };
            take(raw.lpszProxy);
            take(raw.lpszProxyBypass);
            if ok { Ok(config) } else { Err(code) }
        }
    }

    fn wants_pac(&self) -> bool {
        self.auto_detect || self.auto_config_url.is_some()
    }
}

/// Copies a WinHTTP-allocated wide string and frees it.
///
/// # Safety
/// `ptr` is null or a NUL-terminated string allocated with `GlobalAlloc` that
/// nothing else frees.
unsafe fn take(ptr: PWSTR) -> Option<String> {
    if ptr.is_null() {
        return None;
    }
    // SAFETY: per the contract above.
    unsafe {
        let len = (0..).take_while(|&i| *ptr.add(i) != 0).count();
        let value = String::from_utf16_lossy(std::slice::from_raw_parts(ptr, len));
        GlobalFree(ptr as *mut c_void);
        Some(value).filter(|v| !v.is_empty())
    }
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

/// A WinHTTP session handle, closed on drop.
struct Session(*mut c_void);

// SAFETY: a WinHTTP session handle may be used from any thread.
unsafe impl Send for Session {}
// SAFETY: as above; `WinHttpGetProxyForUrl` is safe to call concurrently.
unsafe impl Sync for Session {}

impl Drop for Session {
    fn drop(&mut self) {
        // SAFETY: the handle came from WinHttpOpen and is closed once.
        unsafe { WinHttpCloseHandle(self.0) };
    }
}

impl Session {
    fn open() -> Result<Self, u32> {
        let user_ua = wide(concat!("rai-cowork/", env!("CARGO_PKG_VERSION")));
        // SAFETY: `user_ua` outlives the call; null proxy/bypass with NO_PROXY.
        let handle = unsafe {
            WinHttpOpen(
                user_ua.as_ptr(),
                WINHTTP_ACCESS_TYPE_NO_PROXY,
                null(),
                null(),
                0,
            )
        };
        if handle.is_null() {
            // SAFETY: no preconditions.
            return Err(unsafe { GetLastError() });
        }
        let session = Self(handle);
        let t = PAC_TIMEOUT_MS;
        // SAFETY: live session handle.
        if unsafe { WinHttpSetTimeouts(session.0, t, t, t, t) } == 0 {
            // SAFETY: no preconditions.
            return Err(unsafe { GetLastError() });
        }
        Ok(session)
    }
}

/// [`PacResolver`] over WinHTTP.
pub(super) struct WinHttpPac {
    session: OnceLock<Result<Session, u32>>,
}

impl WinHttpPac {
    pub(super) fn new() -> Self {
        Self {
            session: OnceLock::new(),
        }
    }
}

impl PacResolver for WinHttpPac {
    fn resolve(&self, target: &Url) -> PacAnswer {
        let config = match IeConfig::current() {
            Ok(config) => config,
            Err(code) => return PacAnswer::Failed(code),
        };
        if !config.wants_pac() {
            return PacAnswer::NotConfigured;
        }
        let session = match self.session.get_or_init(Session::open) {
            Ok(session) => session,
            Err(code) => return PacAnswer::Failed(*code),
        };
        let mut options = WINHTTP_AUTOPROXY_OPTIONS {
            fAutoLogonIfChallenged: 1,
            ..Default::default()
        };
        if config.auto_detect {
            options.dwFlags |= WINHTTP_AUTOPROXY_AUTO_DETECT;
            options.dwAutoDetectFlags =
                WINHTTP_AUTO_DETECT_TYPE_DHCP | WINHTTP_AUTO_DETECT_TYPE_DNS_A;
        }
        let script = config.auto_config_url.as_deref().map(wide);
        if let Some(script) = &script {
            options.dwFlags |= WINHTTP_AUTOPROXY_CONFIG_URL;
            options.lpszAutoConfigUrl = script.as_ptr();
        }
        let url = wide(target.as_str());
        let mut info = WINHTTP_PROXY_INFO::default();
        // SAFETY: `url`, `script` and `options` outlive the call; the strings
        // in `info` are taken (and freed) right after.
        let (ok, proxy) = unsafe {
            let ok = WinHttpGetProxyForUrl(session.0, url.as_ptr(), &mut options, &mut info) != 0;
            let code = if ok { 0 } else { GetLastError() };
            let proxy = take(info.lpszProxy);
            take(info.lpszProxyBypass);
            (if ok { Ok(()) } else { Err(code) }, proxy)
        };
        match ok {
            Err(ERROR_WINHTTP_AUTODETECTION_FAILED) if config.auto_config_url.is_none() => {
                PacAnswer::NotConfigured
            }
            Err(code) => PacAnswer::Failed(code),
            Ok(()) if info.dwAccessType == WINHTTP_ACCESS_TYPE_NAMED_PROXY => {
                match proxy.and_then(|list| first_proxy(&list, target.scheme())) {
                    Some(proxy) => PacAnswer::Proxy(proxy),
                    None => PacAnswer::Direct,
                }
            }
            Ok(()) => PacAnswer::Direct,
        }
    }
}

/// The first proxy in a WinHTTP proxy list that applies to `scheme`.
///
/// Format (`WINHTTP_PROXY_INFO::lpszProxy`): entries separated by `;` or
/// whitespace, each `[<scheme>=][<scheme>://]<server>[:<port>]`. An entry with a
/// `<scheme>=` prefix applies to that target scheme only. No applicable entry ⇒
/// `None` (direct).
pub(super) fn first_proxy(list: &str, scheme: &str) -> Option<Url> {
    list.split(|c: char| c == ';' || c.is_whitespace())
        .filter(|entry| !entry.is_empty())
        .filter_map(|entry| match entry.split_once('=') {
            Some((only, server)) if only.eq_ignore_ascii_case(scheme) => Some(server),
            Some(_) => None,
            None => Some(entry),
        })
        .find_map(|server| {
            if server.contains("://") {
                Url::parse(server).ok()
            } else {
                Url::parse(&format!("http://{server}")).ok()
            }
        })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_first_applicable_entry_of_a_proxy_list_wins() {
        let url = |s: &str| Url::parse(s).unwrap();
        assert_eq!(
            first_proxy("proxy.corp:8080", "https"),
            Some(url("http://proxy.corp:8080"))
        );
        assert_eq!(
            first_proxy("a.corp:1; b.corp:2", "https"),
            Some(url("http://a.corp:1"))
        );
        assert_eq!(
            first_proxy("http=h.corp:80;https=s.corp:443", "https"),
            Some(url("http://s.corp:443"))
        );
        assert_eq!(first_proxy("http=h.corp:80", "https"), None);
        assert_eq!(first_proxy("", "https"), None);
        assert_eq!(
            first_proxy("https://tls.corp:8443", "https"),
            Some(url("https://tls.corp:8443"))
        );
    }

    /// The real WinHTTP call works on this machine. No assertion on the values:
    /// they belong to whoever configured the machine. Only the KIND is printed
    /// (`--nocapture`), never a URL or host.
    #[test]
    fn the_current_user_proxy_config_can_be_read() {
        let config = IeConfig::current().expect("WinHttpGetIEProxyConfigForCurrentUser");
        let kind = match (&config.auto_config_url, config.auto_detect) {
            (Some(_), _) => "pac",
            (None, true) => "autodetect",
            (None, false) => "no-pac",
        };
        eprintln!("proxy_config_kind={kind}");
    }
}
