// HO AgentOps prototype — app shell helpers (vanilla JS, no build)
// Provides: renderShell(activeKey, content), mountSlideover(id), toast(msg)

const NAV = [
  { key: "dashboard",  label: "Trang chủ",         href: "index.html",       icon: "🏠" },
  { key: "templates",  label: "Mẫu quy trình",    href: "templates.html",    icon: "📚" },
  { key: "runs",       label: "Lượt chạy",        href: "runs.html",         icon: "▶️" },
  { key: "approvals",  label: "Duyệt",             href: "approvals.html",    icon: "✅", badge: 3 },
  { key: "audit",      label: "Nhật ký",          href: "audit.html",         icon: "🕘" },
  { key: "sessions",   label: "Phiên đăng nhập",  href: "sessions.html",     icon: "🔐" },
];
const NAV_ADMIN = [
  { key: "builder",  label: "Thiết kế quy trình", href: "builder.html",   icon: "🧩" },
  { key: "settings", label: "Cài đặt",            href: "settings.html",  icon: "⚙️" },
];

export function renderShell(activeKey) {
  const sidebar = `
    <aside class="sidebar">
      <div class="brand">
        <div class="logo" title="FRT">F</div>
        <div>
          <div class="name">AgentOps</div>
          <div class="sub">FRT · Hội sở</div>
        </div>
      </div>
      <nav>
        ${NAV.map(n => `
          <a href="${n.href}" class="${n.key === activeKey ? "active" : ""}">
            <span class="ico" aria-hidden="true">${n.icon}</span>
            <span>${n.label}</span>
            ${n.badge ? `<span class="badge-count">${n.badge}</span>` : ""}
          </a>`).join("")}
        <div class="section-label">Nâng cao</div>
        ${NAV_ADMIN.map(n => `
          <a href="${n.href}" class="${n.key === activeKey ? "active" : ""}">
            <span class="ico">${n.icon}</span><span>${n.label}</span>
          </a>`).join("")}
      </nav>
    </aside>`;

  const topbar = `
    <div class="topbar">
      <div class="search">
        <span class="ico">🔍</span>
        <input placeholder="Tìm mẫu, lượt chạy, phê duyệt…  (Ctrl+K)" />
      </div>
      <div class="spacer"></div>
      <button class="icon-btn" title="Thông báo">🔔<span class="dot"></span></button>
      <div class="user" title="Đăng xuất">
        <div class="avatar">PĐ</div>
        <div><div class="name">Phạm Đăng Khôi</div></div>
      </div>
    </div>`;

  return { sidebar, topbar };
}

export function mountShell(activeKey) {
  const root = document.getElementById("app");
  if (!root) return;
  const { sidebar, topbar } = renderShell(activeKey);
  const existing = root.querySelector(".main")?.innerHTML || "";
  root.outerHTML = `
    <div class="app" id="app">
      ${sidebar}
      <div class="main">
        ${topbar}
        <div class="content">${existing}</div>
      </div>
    </div>`;
}

export function toast(msg, kind = "info") {
  let zone = document.querySelector(".toast-zone");
  if (!zone) {
    zone = document.createElement("div");
    zone.className = "toast-zone";
    document.body.appendChild(zone);
  }
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  zone.appendChild(el);
  setTimeout(() => { el.style.opacity = "0"; setTimeout(() => el.remove(), 300); }, 3000);
}

export function openSlideover(id) {
  const so = document.getElementById(id);
  const scrim = document.getElementById(id + "-scrim");
  if (!so || !scrim) return;
  scrim.classList.add("open");
  so.classList.add("open");
}
export function closeSlideover(id) {
  const so = document.getElementById(id);
  const scrim = document.getElementById(id + "-scrim");
  scrim?.classList.remove("open");
  so?.classList.remove("open");
}

// Make available globally for inline onclick
window.AOPS = { toast, openSlideover, closeSlideover };
