import { useEffect, useState } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import { isSoundMuted, setSoundMuted } from "@/lib/soundAlerts";
import { ACCENT_SWATCHES, loadThemePrefs, saveThemePrefs, type AccentPreset, type ThemePrefs } from "@/lib/themePrefs";
import { createUser, fetchOrcaRepos, listUsers, type Me, type OrcaRepo, type UserRow } from "@/lib/session";
import { BotSettings } from "@/components/company/BotSettings";
import { OrgAdmin } from "@/components/company/OrgAdmin";
import { PairHostPanel } from "@/components/company/PairHostPanel";
import { RaiSettingsPanel } from "@/components/company/RaiSettingsPanel";
import { WebhookSettingsPanel } from "@/components/company/WebhookSettingsPanel";
import { GitLabSettingsPanel } from "@/components/company/GitLabSettingsPanel";
import { DeskSettingsPanel } from "@/components/company/DeskSettingsPanel";
import type { BotBubble } from "@/lib/companyTypes";
import type { DeskLayoutPreset, DeskState } from "@/lib/devDesk";
import type { DeskUserPreferences } from "@/components/desk/vrDeskTools";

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
  navWebhook: { id: "shell.settings.nav.webhooks", defaultMessage: "Webhooks", description: "Nav: tích hợp webhooks & CI/CD" },
  navGitlab: { id: "shell.settings.nav.gitlab", defaultMessage: "GitLab", description: "Nav: tích hợp GitLab MR & CI/CD" },
  navDesk: { id: "shell.settings.nav.desk", defaultMessage: "Bàn làm việc", description: "Nav: cấu hình Bàn làm việc Dev" },
  orcaReposTitle: { id: "shell.settings.orca-repos", defaultMessage: "Repos orca đang có", description: "Checkout git orca hiện tại" },
  languageTitle: { id: "shell.settings.language", defaultMessage: "Ngôn ngữ giao diện", description: "Cài đặt ngôn ngữ hiển thị runtime" },
  langVi: { id: "shell.settings.lang-vi", defaultMessage: "Tiếng Việt (vi)", description: "Lựa chọn tiếng Việt" },
  langEn: { id: "shell.settings.lang-en", defaultMessage: "English (en)", description: "Lựa chọn tiếng Anh" },
  soundTitle: { id: "shell.settings.sound-title", defaultMessage: "Âm thanh cảnh báo", description: "Cài đặt bật tắt chuông cảnh báo" },
  soundDesc: { id: "shell.settings.sound-desc", defaultMessage: "Phát chuông nhẹ khi có Gate mới hoặc cảnh báo Watchdog.", description: "Mô tả cài đặt chuông cảnh báo" },
  soundOn: { id: "shell.settings.sound-on", defaultMessage: "Đang bật âm", description: "Trạng thái âm thanh đang bật" },
  soundOff: { id: "shell.settings.sound-off", defaultMessage: "Đã tắt âm", description: "Trạng thái âm thanh đang tắt" },
  themeTitle: { id: "shell.settings.theme-title", defaultMessage: "Giao diện & Màu nhấn", description: "Tiêu đề tuỳ biến theme OLED và màu nhấn" },
  themeAccentLabel: { id: "shell.settings.theme-accent", defaultMessage: "Màu nhấn chủ đạo (Accent)", description: "Nhãn chọn màu nhấn" },
  themeOledLabel: { id: "shell.settings.theme-oled", defaultMessage: "Chế độ nền đen OLED thuần (#000)", description: "Nhãn bật tắt OLED true black" },
  themeOledOn: { id: "shell.settings.theme-oled-on", defaultMessage: "OLED Đen thuần: Bật", description: "Trạng thái OLED bật" },
  themeOledOff: { id: "shell.settings.theme-oled-off", defaultMessage: "OLED Đen thuần: Tắt", description: "Trạng thái OLED tắt" },
  hostBadge: { id: "shell.settings.host-badge", defaultMessage: "Host: {host}", description: "Nhãn máy chủ chạy repo Orca" },
  hostLocal: { id: "shell.settings.host-local", defaultMessage: "Local", description: "Giá trị host cục bộ" },
});

const ACCENT_KEYS: AccentPreset[] = ["cyan", "emerald", "violet", "amber", "rose"];

type Section = "orgs" | "desk" | "rai" | "pair" | "profile" | "users" | "bots" | "repos" | "webhook" | "gitlab";

/** Trang Cài đặt (redesign 22/12): sidebar chọn mục + 1 panel hiển thị —
 * hết cảnh cuộn dọc qua OrgAdmin/User/Bots/Repos chồng nhau. Admin-only mục
 * ẩn với member (backend vẫn chặn 403). */
export function Settings({
  me,
  orgId,
  initialSection,
  soundMuted,
  onToggleSound,
  deskState,
  onChangeDeskState,
  deskUserPrefs,
  onChangeDeskUserPrefs,
  bots,
  onApplyDeskPreset,
  onDeskBackupRestored,
}: {
  me: Me;
  orgId?: string;
  initialSection?: Section;
  soundMuted?: boolean;
  onToggleSound?: () => void;
  deskState?: DeskState;
  onChangeDeskState?: (updater: (prev: DeskState) => DeskState) => void;
  deskUserPrefs?: DeskUserPreferences;
  onChangeDeskUserPrefs?: (updater: (prev: DeskUserPreferences) => DeskUserPreferences) => void;
  bots?: BotBubble[];
  onApplyDeskPreset?: (preset: DeskLayoutPreset) => void;
  onDeskBackupRestored?: () => void;
}) {
  useLocale();
  const isAdmin = me.role === "admin";
  const [section, setSection] = useState<Section>(initialSection ?? "orgs");
  const [localMuted, setLocalMuted] = useState<boolean>(() => isSoundMuted());
  const effectiveMuted = soundMuted ?? localMuted;
  const [themePrefs, setThemePrefs] = useState<ThemePrefs>(() => loadThemePrefs());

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
    ...(deskState && onChangeDeskState ? [{ key: "desk" as Section, label: t(msgs.navDesk) }] : []),
    { key: "rai", label: t(msgs.navRai) },
    { key: "pair", label: t(msgs.navPair) },
    { key: "profile", label: t(msgs.profile) },
    { key: "webhook" as Section, label: t(msgs.navWebhook) },
    { key: "gitlab" as Section, label: t(msgs.navGitlab) },
    ...(isAdmin ? [
      { key: "users" as Section, label: t(msgs.userMgmt) },
      { key: "bots" as Section, label: t(msgs.navBots) },
      { key: "repos" as Section, label: t(msgs.navRepos) },
    ] : []),
  ];

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 p-4 sm:p-6">
      <div className="flex items-center justify-between rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 px-5 py-3.5 shadow-[0_12px_32px_rgba(2,6,23,0.45)] backdrop-blur-xl">
        <h1 className="text-lg font-semibold text-slate-100">{t(msgs.title)}</h1>
      </div>
      <div className="flex flex-col gap-6 md:flex-row md:items-start md:gap-7">
        <nav
          className="flex shrink-0 flex-row gap-1 overflow-x-auto rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-2 shadow-[0_12px_32px_rgba(2,6,23,0.45)] backdrop-blur-xl md:w-52 md:flex-col"
          aria-label={t(msgs.title)}
        >
          {nav.map((n) => (
            <button
              key={n.key}
              type="button"
              onClick={() => setSection(n.key)}
              aria-current={section === n.key ? "page" : undefined}
              className={`shrink-0 rounded-xl border px-3 py-2 text-left text-xs font-medium whitespace-nowrap transition-colors ${
                section === n.key
                  ? "border-cyan-400/35 bg-cyan-500/15 text-cyan-100"
                  : "border-transparent text-slate-300 hover:bg-white/[0.05] hover:text-white"
              }`}
              data-testid={`settings-nav-${n.key}`}
            >
              {n.label}
            </button>
          ))}
        </nav>

        <div className="min-w-0 flex-1 w-full">
          {section === "orgs" && <OrgAdmin />}

          {section === "desk" && deskState && onChangeDeskState && (
            <DeskSettingsPanel
              deskState={deskState}
              onChangeDeskState={onChangeDeskState}
              userPrefs={deskUserPrefs}
              onChangeUserPrefs={onChangeDeskUserPrefs}
              bots={bots ?? []}
              userKey={me.email}
              onApplyPreset={onApplyDeskPreset}
              onBackupRestored={onDeskBackupRestored}
            />
          )}

          {section === "rai" && <RaiSettingsPanel orgId={orgId} canEdit={isAdmin} />}

          {section === "pair" && <PairHostPanel autoFocus />}

          {section === "profile" && (
            <div className="flex flex-col gap-5">
              <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
                <div className="border-b border-white/[0.07] pb-2.5">
                  <h2 className="text-sm font-semibold text-slate-100">{t(msgs.profile)}</h2>
                </div>
                <dl className="mt-3 text-sm">
                  <div className="flex justify-between py-1.5">
                    <dt className="text-slate-400">{t(msgs.email)}</dt>
                    <dd className="font-mono text-xs text-slate-100">{me.email}</dd>
                  </div>
                  <div className="flex justify-between py-1.5">
                    <dt className="text-slate-400">{t(msgs.role)}</dt>
                    <dd>
                      <span
                        className={`inline-flex rounded-md border px-2 py-0.5 text-xs font-medium ${
                          me.role === "admin"
                            ? "border-amber-400/40 bg-amber-500/15 text-amber-200"
                            : "border-white/[0.1] bg-white/[0.05] text-slate-200"
                        }`}
                      >
                        {t(me.role === "admin" ? msgs.adminRole : msgs.memberRole)}
                      </span>
                    </dd>
                  </div>
                </dl>
              </section>

              <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
                <div className="border-b border-white/[0.07] pb-2.5">
                  <h2 className="text-sm font-semibold text-slate-100">{t(msgs.languageTitle)}</h2>
                </div>
                <div className="mt-3 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void import("@/lib/i18n").then(({ setLocale }) => setLocale("vi"))}
                    className="rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-400/40 hover:text-white"
                    data-testid="lang-vi-btn"
                  >
                    {t(msgs.langVi)}
                  </button>
                  <button
                    type="button"
                    onClick={() => void import("@/lib/i18n").then(({ setLocale }) => setLocale("en"))}
                    className="rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-400/40 hover:text-white"
                    data-testid="lang-en-btn"
                  >
                    {t(msgs.langEn)}
                  </button>
                </div>
              </section>

              <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
                <div className="border-b border-white/[0.07] pb-2.5">
                  <h2 className="text-sm font-semibold text-slate-100">{t(msgs.soundTitle)}</h2>
                </div>
                <p className="mt-2 text-xs text-slate-400">{t(msgs.soundDesc)}</p>
                <div className="mt-3 flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      if (onToggleSound) {
                        onToggleSound();
                      } else {
                        const next = !localMuted;
                        setLocalMuted(next);
                        setSoundMuted(next);
                      }
                    }}
                    className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                      !effectiveMuted
                        ? "border-cyan-400/45 bg-cyan-500/15 text-cyan-100"
                        : "border-white/[0.1] bg-[#060a14]/80 text-slate-300 hover:text-white"
                    }`}
                    data-testid="settings-sound-toggle"
                  >
                    {t(effectiveMuted ? msgs.soundOff : msgs.soundOn)}
                  </button>
                </div>
              </section>

              <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
                <div className="border-b border-white/[0.07] pb-2.5">
                  <h2 className="text-sm font-semibold text-slate-100">{t(msgs.themeTitle)}</h2>
                </div>
                <div className="mt-3 flex flex-col gap-4">
                  <div>
                    <span className="mb-2 block text-xs text-slate-400">{t(msgs.themeAccentLabel)}</span>
                    <div className="flex flex-wrap items-center gap-2">
                      {ACCENT_KEYS.map((preset) => {
                        const active = themePrefs.accent === preset;
                        return (
                          <button
                            key={preset}
                            type="button"
                            onClick={() => setThemePrefs(saveThemePrefs({ ...themePrefs, accent: preset }))}
                            className={`inline-flex cursor-pointer items-center rounded-lg border px-3 py-1.5 text-xs font-medium capitalize transition-colors ${
                              active
                                ? "border-cyan-400/45 bg-cyan-500/15 text-cyan-100"
                                : "border-white/[0.1] bg-[#060a14]/80 text-slate-300 hover:text-white"
                            }`}
                            data-testid={`settings-accent-${preset}`}
                          >
                            <span
                              className="mr-1.5 inline-block h-2.5 w-2.5 rounded-full"
                              style={{ backgroundColor: ACCENT_SWATCHES[preset].hex }}
                              aria-hidden
                            />
                            {preset}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div>
                    <span className="mb-2 block text-xs text-slate-400">{t(msgs.themeOledLabel)}</span>
                    <button
                      type="button"
                      onClick={() =>
                        setThemePrefs(saveThemePrefs({ ...themePrefs, oledBlack: !themePrefs.oledBlack }))
                      }
                      className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                        themePrefs.oledBlack
                          ? "border-cyan-400/45 bg-cyan-500/15 text-cyan-100"
                          : "border-white/[0.1] bg-[#060a14]/80 text-slate-300 hover:text-white"
                      }`}
                      data-testid="settings-oled-toggle"
                    >
                      {t(themePrefs.oledBlack ? msgs.themeOledOn : msgs.themeOledOff)}
                    </button>
                  </div>
                </div>
              </section>
            </div>
          )}

          {section === "users" && (
            <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(300px,360px)_1fr]">
              <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
                <div className="mb-3 border-b border-white/[0.07] pb-2.5">
                  <h2 className="text-sm font-semibold text-slate-100">{t(msgs.newUser)}</h2>
                </div>
                <form onSubmit={onSubmit} className="flex flex-col gap-3">
                  <input
                    name="email"
                    type="email"
                    required
                    placeholder={t(msgs.email)}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/60 focus:outline-none"
                  />
                  <input
                    name="password"
                    type="password"
                    required
                    placeholder={t(msgs.password)}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/60 focus:outline-none"
                  />
                  <select
                    value={newRole}
                    onChange={(e) => setNewRole(e.target.value)}
                    className="self-start rounded-lg border border-white/[0.1] bg-[#060a14]/80 px-3 py-1.5 text-xs text-slate-200 focus:border-cyan-400/60 focus:outline-none"
                  >
                    <option value="member" className="bg-[#0b1222]">{t(msgs.memberRole)}</option>
                    <option value="admin" className="bg-[#0b1222]">{t(msgs.adminRole)}</option>
                  </select>
                  <button
                    type="submit"
                    className="self-start rounded-lg border border-cyan-400/45 bg-cyan-500/20 px-3.5 py-1.5 text-xs font-medium text-cyan-100 hover:bg-cyan-500/30"
                  >
                    {t(msgs.newUser)}
                  </button>
                  {msg && (
                    <span role="alert" className="text-sm text-status-err">
                      {t(msg === "created" ? msgs.created : msg === "dup" ? msgs.dup : msgs.forbidden)}
                    </span>
                  )}
                </form>
              </section>
              <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
                <div className="mb-3 flex items-center justify-between border-b border-white/[0.07] pb-2.5">
                  <h2 className="text-sm font-semibold text-slate-100">{t(msgs.userMgmt)}</h2>
                  <span className="rounded-md border border-white/[0.08] bg-[#060a14]/80 px-2 py-0.5 font-mono text-xs tabular-nums text-slate-300">
                    {(users ?? []).length}
                  </span>
                </div>
                <ul className="flex flex-col gap-1.5 text-sm">
                  {(users ?? []).map((u) => (
                    <li key={u.email} className="bbgo-item-row">
                      <span className="bbgo-avatar">{u.email.slice(0, 1)}</span>
                      <span className="min-w-0 flex-1 truncate text-slate-100">{u.email}</span>
                      <span
                        className={`rounded-md border px-2 py-0.5 text-xs font-medium ${
                          u.role === "admin"
                            ? "border-amber-400/40 bg-amber-500/15 text-amber-200"
                            : "border-white/[0.08] bg-white/[0.04] text-slate-300"
                        }`}
                      >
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

          {section === "gitlab" && <GitLabSettingsPanel />}

          {section === "repos" && (
            <div className="flex flex-col gap-5">
              <section className="rounded-2xl border border-white/[0.08] bg-[#0b1222]/85 p-5 shadow-[0_14px_36px_rgba(2,6,23,0.45)] backdrop-blur-xl">
                <div className="mb-3 flex items-center justify-between border-b border-white/[0.07] pb-2.5">
                  <h2 className="text-sm font-semibold text-slate-100">{t(msgs.orcaReposTitle)}</h2>
                  <span className="rounded-md border border-white/[0.08] bg-[#060a14]/80 px-2 py-0.5 font-mono text-xs tabular-nums text-slate-300">
                    {orcaRepos.length}
                  </span>
                </div>
                <ul className="grid grid-cols-1 gap-2 text-sm md:grid-cols-2">
                  {orcaRepos.map((rp) => {
                    const host = rp.environment || rp._env;
                    return (
                      <li key={rp.orcaRepoId} className="bbgo-item-row min-w-0">
                        <span className="bbgo-avatar">{(rp.name || "?").slice(0, 1)}</span>
                        <span className="min-w-0 flex-1 truncate">
                          <span className="flex items-center justify-between gap-2 text-slate-100">
                            <span className="truncate">{rp.name}</span>
                            <span
                              className={`shrink-0 rounded-md border px-1.5 py-0.5 text-[10px] font-medium ${
                                host
                                  ? "border-amber-400/40 bg-amber-500/15 text-amber-200"
                                  : "border-white/[0.08] bg-white/[0.04] text-slate-300"
                              }`}
                            >
                              {t(msgs.hostBadge, { host: host || t(msgs.hostLocal) })}
                            </span>
                          </span>
                          <span className="block truncate text-xs text-slate-400">{rp.path}</span>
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
