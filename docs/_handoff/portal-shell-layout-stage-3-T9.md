# portal-shell-layout — Stage 3 / T-9 (user guides) done

Files changed: `docs/guide/user-guide.html` (VN), `docs/guide/agentops-user-guide.html` (EN). No images added; the guides contain no old-shell screenshots.

## VN (`user-guide.html`)
- Section `#login` ("Đăng nhập, điều hướng & cá nhân hoá"): lead sentence; "Điều hướng qua menu bên" gains two steps (`#sidebar-collapse`: Thu gọn / Mở rộng thanh bên; 48px top bar with bell + avatar); control table rows "Ảnh đại diện → Menu tài khoản" (replaces the sidebar-footer Đăng xuất row) and "Thu gọn thanh bên / Mở rộng thanh bên"; Cài đặt row mentions Giao diện.
- `<h3>Giao diện sáng / tối</h3>` rewritten as steps, now `id="theme"` (Sáng / Tối / Theo hệ thống, per browser, immediate, default Theo hệ thống).
- `<h3>Chỉnh cài đặt cá nhân</h3>`: card "Ngôn ngữ & giao diện" bullet updated.
- `<h3>Đăng xuất</h3>` now `id="logout"`: avatar -> "Menu tài khoản" (name, "Phiên làm việc an toàn", "Đăng xuất"); small screens keep the button under the nav bar.
- `#settings` section: lead, "Ngôn ngữ & giao diện" step 3 (select Giao diện), control table row (old "Ghi chú giao diện sáng/tối" replaced by "Giao diện").
- `#kb-chat`: new `<h3 id="kb-chat-history">` (Tìm hội thoại, 2-line title + scope line + hover title, Ẩn lịch sử hội thoại, Lịch sử / Câu hỏi mới row, remembered per browser). The dd/mm/yyyy · hh:mm date format is NOT documented (not in this change).

## EN (`agentops-user-guide.html`)
- `#s2-login`: sign-out bullets rewritten (avatar -> Menu tài khoản), new `id="s2-logout"`; new bullet `id="s2-sidebar-collapse"` (collapse/expand, top bar 48px).
- `#s10`: "Ngôn ngữ & giao diện" table row updated (Giao diện select); old "no theme switch" sentence replaced by new `<h3 id="s10-theme">`.
- `#s6c-chat`: new first bullet `id="s6c-chat-history"` (conversation history column, hide/show).

## Spec anchors
All named EN anchors exist: `#s2-login`, `#s10`, `#s6c-chat`. VN has no numeric anchors; real ones used: `#login` (login/logout/nav, includes the sections "Giao diện sáng / tối", "Chỉnh cài đặt cá nhân", "Đăng xuất"), `#settings`, `#kb-chat`. New anchors: VN `sidebar-collapse`, `theme`, `logout`, `kb-chat-history`; EN `s2-logout`, `s2-sidebar-collapse`, `s10-theme`, `s6c-chat-history`.

## Checks
HTML parses (html.parser) for both files; no duplicate ids; no remaining "chưa có công tắc chủ đề" / "no theme switch" text.
