/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { createUser, fetchOrcaRepos, listUsers, type Me, type OrcaRepo, type UserRow } from "@/lib/session";
import { BotSettings } from "@/components/company/BotSettings";
import { OrgAdmin } from "@/components/company/OrgAdmin";
import { PairHostPanel } from "@/components/company/PairHostPanel";
import { RaiSettingsPanel } from "@/components/company/RaiSettingsPanel";
import { WebhookSettingsPanel } from "@/components/company/WebhookSettingsPanel";

const msgs = defineMessages({
  title: { id: "shell.settings.title", defaultMessage: "Cài đặt", description: "Tiêu đề trang cài đặt" },
  profile: { id: "shell.settings.profile", defaultMessage: "Tài khoản", description: "Mục thông tin tài khoản" },
  role: { id: "shell.settings.role", defaultMessage: "Quyền", description: "Nhãn role" },
  userMgmt: { id: "shell.settings.users", defaultMessage: "Quản lý người dùng", description: "Mục quản lý user (admin)" },
  newUser: { id: "shell.settings.new-user", defaultMessage: "Tạo người dùng", description: "Nút tạo user" },
  email: { id: "shell.settings.email", defaultMessage: "Email", description: "Nhãn email" },
  password: { id: "shell.settings.password", defaultMessage: "Mật khẩu", description: "Nhãn mật khẩu" },
  roleLabel: { id: "shell.settings.role-select", defaultMessage: "Quyền", description: "Nhãn chọn role" },
  created: { id: "shell.settings.created", defaultMessage: "Đã tạo", description: "Báo tạo user thành công" },
  dup: { id: "shell.settings.dup", defaultMessage: "Email đã tồn tại", description: "Lỗi email trùng" },
  forbidden: { id: "shell.settings.forbidden", defaultMessage: "Chỉ admin", description: "Lỗi không đủ quyền" },
  memberRole: { id: "shell.settings.role-member", defaultMessage: "Thành viên", description: "Role member" },
  adminRole: { id: "shell.settings.role-admin", defaultMessage: "Quản trị", description: "Role admin" },
  navOrgs: { id: "shell.settings.nav.orgs", defaultMessage: "Dự án", description: "Nav: quản dự án (org)" },
  navBots: { id: "shell.settings.nav.bots", defaultMessage: "Bots", description: "Nav: cài đặt bots" },
  navRepos: { id: "shell.settings.nav.repos", defaultMessage: "Repos", description: "Nav: quản repo" },
  navRai: { id: "shell.settings.nav.rai", defaultMessage: "RAI MCP", description: "Nav: cấu hình lớp nối RAI MCP" },
  navPair: { id: "shell.settings.nav.pair", defaultMessage: "Pair Host", description: "Nav: ghép nối máy Orca từ xa" },
  orcaReposTitle: { id: "shell.settings.orca-repos", defaultMessage: "Repos orca đang có", description: "Checkout git orca hiện tại" },
  languageTitle: { id: "shell.settings.language", defaultMessage: "Ngôn ngữ giao diện", description: "Cài đặt ngôn ngữ hiển thị runtime" },
  langVi: { id: "shell.settings.lang-vi", defaultMessage: "Tiếng Việt (vi)", description: "Lựa chọn tiếng Việt" },
  langEn: { id: "shell.settings.lang-en", defaultMessage: "English (en)", description: "Lựa chọn tiếng Anh" },
});

type Section = "orgs" | "rai" | "pair" | "profile" | "users" | "bots" | "repos" | "webhook";

/** Trang Cài đặt (redesign 22/12): sidebar chọn mục + 1 panel hiển thị —
 * hết cảnh cuộn dọc qua OrgAdmin/User/Bots/Repos chồng nhau. Admin-only mục
 * ẩn với member (backend vẫn chặn 403). */
export function Settings({
  me,
  orgId,
  initialSection,
}: {
  me: Me;
  orgId?: string;
  initialSection?: Section;
}) {
  const isAdmin = me.role === "admin";
  const [section, setSection] = useState<Section>(initialSection ?? "orgs");

  useEffect(() => {
    if (initialSection) setSection(initialSection);
  }, [initialSection]);
  const [users, setUsers] = useState<UserRow[] | null>(null);
  const [orcaRepos, setOrcaRepos] = useState<OrcaRepo[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newRole, setNewRole] = useState("member");
  const [msg, setMsg] = useState<"created" | "dup" | "forbidden" | null>(null);

  useEffect(() => {
    // load dữ liệu hiện tại mỗi lần mở tab (không giữ stale từ mount)
    if (!isAdmin) return;
    if (section === "users") listUsers().then(setUsers).catch(() => setUsers(null));
    if (section === "repos") {
      fetchOrcaRepos().then(setOrcaRepos).catch(() => setOrcaRepos([]));
    }
  }, [isAdmin, section]);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try {
      await createUser(email, password, newRole);
      setMsg("created");
      setEmail("");
      setPassword("");
      const fresh = await listUsers();
      setUsers(fresh);
    } catch (err) {
      setMsg(err instanceof Error && err.message === "duplicate" ? "dup"
        : err instanceof Error && err.message === "forbidden" ? "forbidden" : "forbidden");
    }
  }

  const nav: { key: Section; label: string }[] = [
    { key: "orgs", label: t(msgs.navOrgs) },
    { key: "rai", label: t(msgs.navRai) },
    { key: "pair", label: t(msgs.navPair) },
    { key: "profile", label: t(msgs.profile) },
    { key: "webhook" as Section, label: "Webhooks" },
    ...(isAdmin ? [
      { key: "users" as Section, label: t(msgs.userMgmt) },
      { key: "bots" as Section, label: t(msgs.navBots) },
      { key: "repos" as Section, label: t(msgs.navRepos) },
    ] : []),
  ];

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 p-6">
      <h1 className="text-xl font-semibold bbgo-text">{t(msgs.title)}</h1>
      <div className="flex items-start gap-8">
        <nav className="bbgo-settings-nav flex w-48 shrink-0 flex-col gap-1" aria-label={t(msgs.title)}>
          {nav.map((n) => (
            <button key={n.key} onClick={() => setSection(n.key)}
                    aria-current={section === n.key ? "page" : undefined}
                    className={`bbgo-settings-item ${section === n.key ? "is-active" : ""}`}
                    data-testid={`settings-nav-${n.key}`}>
              {n.label}
            </button>
          ))}
        </nav>

        <div className="min-w-0 flex-1 w-full">
          {section === "orgs" && <OrgAdmin />}

          {section === "rai" && <RaiSettingsPanel orgId={orgId} canEdit={isAdmin} />}

          {section === "pair" && <PairHostPanel autoFocus />}

          {section === "profile" && (
            <div className="flex flex-col gap-5">
              <section className="bbgo-card p-5">
                <div className="bbgo-card-head"><h2 className="bbgo-text">{t(msgs.profile)}</h2></div>
                <dl className="mt-2 text-sm">
                  <div className="flex justify-between py-1">
                    <dt className="bbgo-muted">{t(msgs.email)}</dt>
                    <dd className="bbgo-text">{me.email}</dd>
                  </div>
                  <div className="flex justify-between py-1">
                    <dt className="bbgo-muted">{t(msgs.role)}</dt>
                    <dd>
                      <span className={me.role === "admin" ? "bbgo-chip bbgo-chip-mock" : "bbgo-chip"}>
                        {t(me.role === "admin" ? msgs.adminRole : msgs.memberRole)}
                      </span>
                    </dd>
                  </div>
                </dl>
              </section>

              <section className="bbgo-card p-5">
                <div className="bbgo-card-head"><h2 className="bbgo-text">{t(msgs.languageTitle)}</h2></div>
                <div className="mt-2 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void import("@/lib/i18n").then(({ setLocale }) => setLocale("vi"))}
                    className="bbgo-chip"
                    data-testid="lang-vi-btn"
                  >
                    {t(msgs.langVi)}
                  </button>
                  <button
                    type="button"
                    onClick={() => void import("@/lib/i18n").then(({ setLocale }) => setLocale("en"))}
                    className="bbgo-chip"
                    data-testid="lang-en-btn"
                  >
                    {t(msgs.langEn)}
                  </button>
                </div>
              </section>
            </div>
          )}

          {section === "users" && (
            <div className="grid grid-cols-[minmax(320px,380px)_1fr] gap-5">
              <section className="bbgo-card p-5">
                <div className="bbgo-card-head"><h2 className="bbgo-text">{t(msgs.newUser)}</h2></div>
                <form onSubmit={onSubmit} className="flex flex-col gap-3">
                  <input name="email" type="email" required placeholder={t(msgs.email)} value={email}
                         onChange={(e) => setEmail(e.target.value)}
                         className="rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text" />
                  <input name="password" type="password" required placeholder={t(msgs.password)} value={password}
                         onChange={(e) => setPassword(e.target.value)}
                         className="rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text" />
                  <select value={newRole} onChange={(e) => setNewRole(e.target.value)}
                          className="bbgo-chip bbgo-select self-start">
                    <option value="member">{t(msgs.memberRole)}</option>
                    <option value="admin">{t(msgs.adminRole)}</option>
                  </select>
                  <button type="submit" className="bbgo-chip self-start">{t(msgs.newUser)}</button>
                  {msg && (
                    <span role="alert" className="text-sm text-status-err">
                      {t(msg === "created" ? msgs.created : msg === "dup" ? msgs.dup : msgs.forbidden)}
                    </span>
                  )}
                </form>
              </section>
              <section className="bbgo-card p-5">
                <div className="bbgo-card-head"><h2 className="bbgo-text">{t(msgs.userMgmt)}</h2>
                  <span className="bbgo-count-chip">{(users ?? []).length}</span></div>
                <ul className="flex flex-col gap-1.5 text-sm">
                  {(users ?? []).map((u) => (
                    <li key={u.email} className="bbgo-item-row">
                      <span className="bbgo-avatar">{u.email.slice(0, 1)}</span>
                      <span className="bbgo-text min-w-0 flex-1 truncate">{u.email}</span>
                      <span className={`bbgo-chip ${u.role === "admin" ? "bbgo-chip-mock" : ""}`}>
                        {u.role === "admin" ? t(msgs.adminRole) : t(msgs.memberRole)}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            </div>
          )}

          {section === "bots" && <BotSettings />}

          {section === "webhook" && <WebhookSettingsPanel canEdit={isAdmin} />}

          {section === "repos" && (
            <div className="flex flex-col gap-5">
              <section className="bbgo-card p-5">
                <div className="bbgo-card-head"><h2 className="bbgo-text">{t(msgs.orcaReposTitle)}</h2>
                  <span className="bbgo-count-chip">{orcaRepos.length}</span></div>
                <ul className="grid grid-cols-2 gap-1.5 text-sm">
                  {orcaRepos.map((rp) => {
                    const host = rp.environment || rp._env;
                    return (
                      <li key={rp.orcaRepoId} className="bbgo-item-row min-w-0">
                        <span className="bbgo-avatar">{(rp.name || "?").slice(0, 1)}</span>
                        <span className="min-w-0 flex-1 truncate">
                          <span className="bbgo-text flex items-center justify-between gap-2">
                            <span className="truncate">{rp.name}</span>
                            <span className={`bbgo-chip text-[10px] py-0.5 px-1.5 shrink-0 ${host ? "bbgo-chip-mock" : ""}`}>
                              {host ? `Host: ${host}` : "Host: Local"}
                            </span>
                          </span>
                          <span className="bbgo-muted block truncate text-xs">{rp.path}</span>
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </section>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
