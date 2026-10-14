// Multi-tenant theming + light/dark theme + mobile sidebar drawer.
// Each prototype page should include in <head> BEFORE stylesheets:
//   <script>
//     (function(){
//       var t = localStorage.getItem("aops.theme");
//       if (!t) t = matchMedia('(prefers-color-scheme: dark)').matches ? "dark" : "light";
//       document.documentElement.dataset.theme = t;
//       document.documentElement.dataset.tenant = localStorage.getItem("aops.tenant") || "frt";
//     })();
//   </script>
//   <script defer src="shared/tenant.js"></script>
// The inline IIFE sets data-theme + data-tenant before first paint (no FOUC).

const TENANTS = {
  frt: {
    id: "frt", label: "FRT Hội sở", sub: "Holding · Tài chính tổng",
    logo: "F", color: "#0F172A",
    desc: "Màu trung tính cho admin / quản trị toàn tập đoàn",
  },
  fptshop: {
    id: "fptshop", label: "FPT Shop", sub: "Bán lẻ điện máy",
    logo: "FS", color: "#F37021",
    desc: "Màu cam thương hiệu retail",
  },
  longchau: {
    id: "longchau", label: "Long Châu", sub: "Dược phẩm",
    logo: "LC", color: "#0066B3",
    desc: "Màu xanh dược phẩm",
  },
};

function getTenant() { return localStorage.getItem("aops.tenant") || "frt"; }
function setTenant(id) {
  if (!TENANTS[id]) return;
  localStorage.setItem("aops.tenant", id);
  document.documentElement.dataset.tenant = id;
  applyBranding();
  renderTenantMenu();
}

function getTheme() {
  return document.documentElement.dataset.theme || "light";
}
function setTheme(mode) {
  if (mode !== "light" && mode !== "dark") return;
  localStorage.setItem("aops.theme", mode);
  document.documentElement.dataset.theme = mode;
  renderThemeButton();
}
function toggleTheme() {
  setTheme(getTheme() === "dark" ? "light" : "dark");
}

function applyBranding() {
  const t = TENANTS[getTenant()];
  document.querySelectorAll(".sidebar .brand .logo").forEach(el => {
    el.textContent = t.logo;
    el.style.fontSize = t.logo.length > 1 ? "13px" : "16px";
  });
  document.querySelectorAll(".sidebar .brand .sub").forEach(el => {
    el.textContent = `FRT · ${t.label}`;
  });
}

function buildHamburger() {
  const topbar = document.querySelector(".topbar");
  if (!topbar || topbar.querySelector(".hamburger")) return;
  const btn = document.createElement("button");
  btn.className = "hamburger";
  btn.setAttribute("aria-label", "Mở menu");
  btn.innerHTML = "☰";
  // Insert at very start
  topbar.insertBefore(btn, topbar.firstChild);

  // Scrim element
  let scrim = document.querySelector(".sidebar-scrim");
  if (!scrim) {
    scrim = document.createElement("div");
    scrim.className = "sidebar-scrim";
    document.body.appendChild(scrim);
  }

  const sidebar = document.querySelector(".sidebar");
  const closeDrawer = () => {
    sidebar?.classList.remove("open");
    scrim.classList.remove("open");
  };
  btn.addEventListener("click", e => {
    e.stopPropagation();
    sidebar?.classList.toggle("open");
    scrim.classList.toggle("open");
  });
  scrim.addEventListener("click", closeDrawer);
  // Close drawer when clicking a nav link
  sidebar?.querySelectorAll("nav a").forEach(a => a.addEventListener("click", closeDrawer));
  // Close on Escape
  document.addEventListener("keydown", e => { if (e.key === "Escape") closeDrawer(); });
}

function buildThemeToggle() {
  const topbar = document.querySelector(".topbar");
  if (!topbar || topbar.querySelector(".theme-toggle")) return;
  const btn = document.createElement("button");
  btn.className = "icon-btn theme-toggle";
  btn.setAttribute("aria-label", "Đổi sáng / tối");
  btn.title = "Đổi giao diện sáng / tối";
  topbar.insertBefore(btn, topbar.querySelector(".tenant-switch") || topbar.querySelector(".user"));
  btn.addEventListener("click", toggleTheme);
  renderThemeButton();
}
function renderThemeButton() {
  const btn = document.querySelector(".theme-toggle");
  if (!btn) return;
  btn.textContent = getTheme() === "dark" ? "☀️" : "🌙";
  btn.title = getTheme() === "dark" ? "Chuyển sang chế độ sáng" : "Chuyển sang chế độ tối";
}

function buildTenantSwitcher() {
  const topbar = document.querySelector(".topbar");
  if (!topbar || topbar.querySelector(".tenant-switch")) return;

  const wrap = document.createElement("div");
  wrap.className = "tenant-switch";
  wrap.innerHTML = `
    <button class="tenant-trigger" id="t-trigger" title="Đổi đơn vị / brand">
      <span class="swatch"></span>
      <span id="t-label"></span>
      <span class="chev">▾</span>
    </button>
    <div class="tenant-menu" id="t-menu">
      <div class="hint">Đổi giao diện theo đơn vị bạn đang phục vụ</div>
      ${Object.values(TENANTS).map(t => `
        <button class="opt" data-id="${t.id}">
          <span class="swatch" style="background:${t.color};">${t.logo}</span>
          <span class="meta">
            <span class="name">${t.label}</span>
            <span class="sub">${t.desc}</span>
          </span>
          <span class="check">✓</span>
        </button>`).join("")}
      <div class="divider"></div>
      <div class="hint">Production: tenant quyết định bởi RBAC / SSO group claim, không tự chọn được.</div>
    </div>
  `;

  const user = topbar.querySelector(".user");
  if (user) topbar.insertBefore(wrap, user); else topbar.appendChild(wrap);

  const trigger = wrap.querySelector("#t-trigger");
  const menu = wrap.querySelector("#t-menu");

  trigger.addEventListener("click", e => {
    e.stopPropagation();
    menu.classList.toggle("open");
  });
  document.addEventListener("click", () => menu.classList.remove("open"));
  menu.querySelectorAll(".opt").forEach(b => b.addEventListener("click", () => {
    setTenant(b.dataset.id);
    menu.classList.remove("open");
  }));
}

function renderTenantMenu() {
  const cur = getTenant();
  const t = TENANTS[cur];
  const lbl = document.getElementById("t-label");
  if (lbl) lbl.textContent = t.label;
  document.querySelectorAll(".tenant-menu .opt").forEach(o => {
    o.classList.toggle("active", o.dataset.id === cur);
  });
}

// Sync with system theme changes (only if user hasn't manually pinned)
window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", e => {
  if (!localStorage.getItem("aops.theme")) {
    document.documentElement.dataset.theme = e.matches ? "dark" : "light";
    renderThemeButton();
  }
});

// --- A11y auto-fixups (WCAG 2.1 AA hardening pass) ----------------------
function applyA11y() {
  // Active sidebar nav → aria-current="page"
  document.querySelectorAll(".sidebar nav a.active").forEach(a => {
    a.setAttribute("aria-current", "page");
  });
  // Sidebar nav → role="navigation" + aria-label
  document.querySelectorAll(".sidebar nav").forEach(n => {
    if (!n.hasAttribute("role")) n.setAttribute("role", "navigation");
    if (!n.hasAttribute("aria-label")) n.setAttribute("aria-label", "Menu chính");
  });
  // Notification bell — currently emoji-only buttons
  document.querySelectorAll(".topbar .icon-btn").forEach(b => {
    if (b.hasAttribute("aria-label")) return;
    const text = b.textContent.trim();
    if (text.startsWith("🔔")) b.setAttribute("aria-label", "Thông báo");
    else if (text === "☰") b.setAttribute("aria-label", "Mở menu");
    else if (text === "🌙" || text === "☀️") b.setAttribute("aria-label", "Đổi giao diện sáng / tối");
  });
  // Tabs → role="tablist" / role="tab" / aria-selected
  document.querySelectorAll(".tabs").forEach(list => {
    if (!list.hasAttribute("role")) list.setAttribute("role", "tablist");
    list.querySelectorAll(".tab").forEach(t => {
      t.setAttribute("role", "tab");
      t.setAttribute("aria-selected", t.classList.contains("active") ? "true" : "false");
      t.setAttribute("tabindex", t.classList.contains("active") ? "0" : "-1");
    });
  });
  // Wizard steps → aria-current="step" on current
  document.querySelectorAll(".wiz-step").forEach(s => {
    if (s.classList.contains("current")) s.setAttribute("aria-current", "step");
    else s.removeAttribute("aria-current");
  });
  // Sidebar drawer state on mobile → aria-expanded on hamburger
  const ham = document.querySelector(".topbar .hamburger");
  const sidebar = document.querySelector(".sidebar");
  if (ham && sidebar) {
    const sync = () => ham.setAttribute("aria-expanded", sidebar.classList.contains("open") ? "true" : "false");
    sync();
    new MutationObserver(sync).observe(sidebar, { attributes: true, attributeFilter: ["class"] });
  }
  // Re-apply on tab clicks (state changes after init)
  document.querySelectorAll(".tabs .tab").forEach(t => t.addEventListener("click", () => {
    setTimeout(applyA11y, 0); // wait for active class swap
  }));
  // Re-apply when wizard step changes (run-new.html)
  document.querySelectorAll(".wiz-step").forEach(s => {
    new MutationObserver(() => applyA11y()).observe(s, { attributes: true, attributeFilter: ["class"] });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  applyBranding();
  buildHamburger();
  buildThemeToggle();
  buildTenantSwitcher();
  renderTenantMenu();
  applyA11y();
});
