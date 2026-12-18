//! The pages the loopback listener shows in the system browser once a login or a logout is
//! over (#3375): the look of the Portal's sign-in page (dark AgentOS gradient, white card
//! with the AgentOS mark) instead of a line of plain text.
//!
//! One static HTML document per outcome, built from fixed strings only: nothing the browser
//! sent (path, query, `state`, `code`) is ever written into it, so there is nothing to
//! escape. No script, no external resource; a Content-Security-Policy of `default-src
//! 'none'` with inline styles only says so to the browser as well. The colours are the
//! Portal tokens of `services/ui-v2/src/styles.css` (light and dark), copied because this
//! page is served by the host, not by the web bundle.

/// What the browser is told.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Page {
    SignedIn,
    SignInFailed,
    BadRequest,
    SignedOut,
    NotFound,
}

impl Page {
    pub fn status(self) -> u16 {
        match self {
            Self::SignedIn | Self::SignedOut => 200,
            Self::SignInFailed | Self::BadRequest => 400,
            Self::NotFound => 404,
        }
    }

    /// `(title, line, ok)`: the heading, the one sentence under it, and the mark shown.
    fn words(self) -> (&'static str, &'static str, bool) {
        match self {
            Self::SignedIn => (
                "Đăng nhập xong",
                "Anh chị quay lại ứng dụng RAI Cowork nhé. Tab này đóng được rồi.",
                true,
            ),
            Self::SignInFailed => (
                "Đăng nhập không thành công",
                "Anh chị quay lại ứng dụng RAI Cowork và thử đăng nhập lại.",
                false,
            ),
            Self::BadRequest => (
                "Yêu cầu không hợp lệ",
                "Anh chị đóng tab này được rồi.",
                false,
            ),
            Self::SignedOut => (
                "Đã đăng xuất",
                "Anh chị đóng tab này được rồi. Lần sau mở RAI Cowork sẽ đăng nhập lại.",
                true,
            ),
            Self::NotFound => ("Không tìm thấy", "Trang này không có.", false),
        }
    }

    /// The whole document.
    pub fn html(self) -> String {
        let (title, line, ok) = self.words();
        let (mark_class, mark) = if ok {
            ("ok", OK_MARK)
        } else {
            ("err", ERR_MARK)
        };
        format!(
            "<!DOCTYPE html><html lang=\"vi\"><head><meta charset=\"utf-8\">\
             <meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\
             <title>{title} · RAI Cowork</title><style>{STYLE}</style></head><body>\
             <main class=\"frame\"><div class=\"card\">\
             <div class=\"brand\"><span class=\"logo\">A</span><span class=\"name\">AgentOS</span></div>\
             <span class=\"mark {mark_class}\" aria-hidden=\"true\">{mark}</span>\
             <p class=\"eyebrow\">RAI Cowork</p><h1>{title}</h1><p class=\"line\">{line}</p>\
             </div></main></body></html>"
        )
    }
}

const OK_MARK: &str = "<svg viewBox=\"0 0 24 24\" width=\"28\" height=\"28\" fill=\"none\" \
    stroke=\"currentColor\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\">\
    <path d=\"M5 12.5l4.5 4.5L19 7.5\"/></svg>";

const ERR_MARK: &str = "<svg viewBox=\"0 0 24 24\" width=\"28\" height=\"28\" fill=\"none\" \
    stroke=\"currentColor\" stroke-width=\"2.5\" stroke-linecap=\"round\"><path d=\"M12 7v6\"/>\
    <path d=\"M12 17h.01\"/></svg>";

/// Portal tokens: sidebar gradient, `--gradient-ai`, card / ink / muted, status ok / err.
const STYLE: &str = ":root{--bg1:#172554;--bg2:#123a5a;--card:#ffffff;--ink:#152238;\
--muted:#5d6c82;--accent:#3157d5;--ok:#157340;--ok-bg:#e3f4ea;--err:#ba2446;--err-bg:#fbe7ec;\
--ai:linear-gradient(120deg,#3157d5 0%,#2787e6 55%,#20c7d9 100%)}\
@media (prefers-color-scheme:dark){:root{--bg1:#111f43;--bg2:#11324f;--card:#172641;\
--ink:#eef4fb;--muted:#9aabc0;--accent:#7ea2ff;--ok:#30d158;--ok-bg:#16351f;--err:#ff6961;\
--err-bg:#3a1a22}}\
*{box-sizing:border-box}html,body{height:100%;margin:0}\
body{font-family:ui-sans-serif,system-ui,-apple-system,\"Segoe UI\",Roboto,\"Helvetica Neue\",Arial,sans-serif;\
background:linear-gradient(165deg,var(--bg1) 0%,var(--bg2) 100%);color:var(--ink);\
display:flex;align-items:center;justify-content:center;padding:24px}\
.frame{width:100%;max-width:440px;border-radius:25px;padding:1px;background:var(--ai);\
box-shadow:0 12px 34px rgba(0,0,0,.38)}\
.card{border-radius:24px;background:var(--card);padding:36px 32px;text-align:center}\
.brand{display:flex;align-items:center;justify-content:center;gap:10px;margin-bottom:28px}\
.logo{display:grid;place-items:center;width:36px;height:36px;border-radius:10px;background:var(--ai);\
color:#fff;font-weight:700}\
.name{font-size:20px;font-weight:700;letter-spacing:-.03em}\
.mark{display:inline-grid;place-items:center;width:56px;height:56px;border-radius:50%}\
.mark.ok{color:var(--ok);background:var(--ok-bg)}.mark.err{color:var(--err);background:var(--err-bg)}\
.eyebrow{margin:20px 0 0;font-size:14px;font-weight:600;color:var(--accent)}\
h1{margin:8px 0 0;font-size:26px;font-weight:600;letter-spacing:-.03em;text-wrap:balance}\
.line{margin:10px 0 0;font-size:15px;line-height:1.5;color:var(--muted);text-wrap:pretty}";

#[cfg(test)]
mod tests {
    use super::*;

    const ALL: [Page; 5] = [
        Page::SignedIn,
        Page::SignInFailed,
        Page::BadRequest,
        Page::SignedOut,
        Page::NotFound,
    ];

    #[test]
    fn every_page_is_a_self_contained_document() {
        for page in ALL {
            let html = page.html();
            assert!(html.starts_with("<!DOCTYPE html>"), "{page:?}");
            assert!(html.contains("charset=\"utf-8\""));
            assert!(html.contains("AgentOS") && html.contains("RAI Cowork"));
            // Nothing loads from anywhere and nothing runs.
            for banned in ["<script", "http://", "https://", "src=", "@import", "url("] {
                assert!(!html.contains(banned), "{page:?} holds {banned}");
            }
        }
    }

    #[test]
    fn each_outcome_says_what_happened() {
        assert!(Page::SignedIn.html().contains("<h1>Đăng nhập xong</h1>"));
        assert!(Page::SignedOut.html().contains("<h1>Đã đăng xuất</h1>"));
        assert!(
            Page::SignInFailed
                .html()
                .contains("<h1>Đăng nhập không thành công</h1>")
        );
        assert!(Page::SignedIn.html().contains("mark ok"));
        assert!(Page::SignInFailed.html().contains("mark err"));
        assert_eq!(
            ALL.map(Page::status),
            [200, 400, 400, 200, 404],
            "statuses kept from the plain-text pages"
        );
    }
}
