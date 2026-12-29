// Copy người dùng qua defineMessages; email/repo là dữ liệu để nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { setOrgAutonomy } from "@/lib/orgSettings";
import { RepoMrTarget } from "@/components/company/RepoMrTarget";
import {
  addOrgBot,
  deleteOrg,
  addOrgMember,
  addOrgRepoOrca,
  createOrg,
  fetchLiveBots,
  fetchOrcaRepos,
  fetchOrgBots,
  fetchOrgs,
  removeOrgBot,
  type LiveBot,
  type OrcaRepo,
  type OrgBot,
  type OrgRow,
} from "@/lib/session";

/**
 * Quản organization (B chốt 2026-12-22 — dự án = org). UX (redesign 22/12):
 * mỗi org = 1 dòng tóm tắt bấm mở; trong là 3 tab (Nhân viên / Repos / Bots),
 * mỗi tab 1 list + 1 form — hết cảnh 3 form chồng nhau trong 1 card.
 */
const msgs = defineMessages({
  title: { id: "shell.orgs.title", defaultMessage: "Organizations (dự án)", description: "Tiêu đề quản org" },
  newName: { id: "shell.orgs.new-name", defaultMessage: "Tên dự án mới…", description: "Placeholder tạo org" },
  create: { id: "shell.orgs.create", defaultMessage: "Tạo organization", description: "Nút tạo org" },
  addMember: { id: "shell.orgs.add-member", defaultMessage: "Thêm nhân viên (email)…", description: "Placeholder thêm member" },
  addRepo: { id: "shell.orgs.add-repo", defaultMessage: "Gắn repo…", description: "Label chọn repo" },
  add: { id: "shell.orgs.add", defaultMessage: "Thêm", description: "Nút thêm" },
  runLabel: { id: "shell.orgs.run", defaultMessage: "backlog", description: "Nhãn run chính của org" },
  noRun: { id: "shell.orgs.no-run", defaultMessage: "chưa có run orca", description: "Org chưa gắn run" },
  membersLabel: { id: "shell.orgs.members", defaultMessage: "nhân viên", description: "Nhãn members" },
  botsLabel: { id: "shell.orgs.bots", defaultMessage: "bots", description: "Nhãn bots của org" },
  addBot: { id: "shell.orgs.add-bot", defaultMessage: "Gắn bot…", description: "Label chọn bot gắn org" },
  remove: { id: "shell.orgs.remove", defaultMessage: "Gỡ", description: "Nút gỡ bot khỏi org" },
  del: { id: "shell.orgs.delete", defaultMessage: "Xoá dự án", description: "Nút xoá org (owner)" },
  delConfirm: { id: "shell.orgs.delete-confirm", defaultMessage: "Xoá chắc? (không hoàn lại)", description: "Xác nhận bước 2 khi xoá org" },
  tabMembers: { id: "shell.orgs.tab.members", defaultMessage: "Nhân viên", description: "Tab members" },
  tabRepos: { id: "shell.orgs.tab.repos", defaultMessage: "Repos", description: "Tab repos" },
  tabBots: { id: "shell.orgs.tab.bots", defaultMessage: "Bots", description: "Tab bots" },
  open: { id: "shell.orgs.open", defaultMessage: "Mở chi tiết", description: "Mở card org" },
  close: { id: "shell.orgs.close", defaultMessage: "Thu gọn", description: "Đóng card org" },
  autonomyLabel: { id: "shell.orgs.autonomy", defaultMessage: "Tự làm việc (bỏ qua duyệt gate)", description: "Nhãn toggle autonomy mode" },
  autonomyWarn: { id: "shell.orgs.autonomy-warning", defaultMessage: "Bật = bot tự chạy không chờ duyệt plan-gate. Chỉ bật cho bot tin cậy.", description: "Cảnh báo khi bật autonomy mode" },
});

type OrgTab = "members" | "repos" | "bots";
const TABS: { key: OrgTab; labelKey: keyof typeof msgs }[] = [
  { key: "members", labelKey: "tabMembers" },
  { key: "repos", labelKey: "tabRepos" },
  { key: "bots", labelKey: "tabBots" },
];

export function OrgAdmin({ onChanged }: { onChanged?: () => void }) {
  const [orgs, setOrgs] = useState<OrgRow[] | null>(null);
  const [orcaRepos, setOrcaRepos] = useState<OrcaRepo[]>([]);
  const [liveBots, setLiveBots] = useState<LiveBot[]>([]);
  const [orgBots, setOrgBots] = useState<Record<string, OrgBot[]>>({});
  const [botPick, setBotPick] = useState<Record<string, string>>({});
  const [newName, setNewName] = useState("");
  const [memberEmail, setMemberEmail] = useState<Record<string, string>>({});
  const [repoPick, setRepoPick] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string>("");
  const [tab, setTab] = useState<Record<string, OrgTab>>({});

  const refresh = () => {
    fetchOrgs().then((os) => {
      setOrgs(os);
      for (const o of os) {
        fetchOrgBots(o.id).then((bs) => setOrgBots((prev) => ({ ...prev, [o.id]: bs })))
          .catch(() => undefined);
      }
    }).catch(() => setOrgs([]));
    fetchOrcaRepos().then(setOrcaRepos).catch(() => setOrcaRepos([]));
    fetchLiveBots().then(setLiveBots).catch(() => setLiveBots([]));
  };
  useEffect(refresh, []);

  const wrap = async (fn: () => Promise<void>) => {
    setError(null);
    try {
      await fn();
      refresh();
      onChanged?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <section className="bbgo-card p-5" data-testid="org-admin">
      <h2 className="text-sm font-semibold bbgo-text">{t(msgs.title)}</h2>
      <form className="mt-3 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const name = newName.trim();
              if (!name) return;
              void wrap(async () => {
                await createOrg(name);
                setNewName("");
              });
            }}>
        <input value={newName} onChange={(e) => setNewName(e.target.value)}
               placeholder={t(msgs.newName)}
               className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text" />
        <button type="submit" className="bbgo-chip">{t(msgs.create)}</button>
      </form>
      {error && <p className="mt-2 text-xs" role="alert" style={{ color: "#fb7185" }}>{error}</p>}
      <ul className="mt-5 flex flex-col gap-4 text-sm">
        {(orgs ?? []).map((o) => {
          const open = openId === o.id;
          const curTab = tab[o.id] ?? "members";
          const bots = orgBots[o.id] ?? [];
          return (
            <li key={o.id} className="bbgo-card-row flex flex-col gap-3 px-4 py-3">
              {/* hàng tóm tắt — bấm mở/thu; counts hiện ngay cả khi thu gọn */}
              <div className="flex w-full items-center gap-2">
                <button type="button" className="flex min-w-0 flex-1 items-center gap-2 text-left"
                        aria-expanded={open} data-testid={`org-toggle-${o.id}`}
                        onClick={() => setOpenId(open ? "" : o.id)}>
                  <span className="bbgo-text font-semibold">{o.name}</span>
                  <span className="bbgo-muted font-mono text-xs">
                    {o.run_id ? `${t(msgs.runLabel)} ${o.run_id.slice(0, 14)}…` : t(msgs.noRun)}
                  </span>
                  <span className="bbgo-muted text-xs ml-auto">
                    {o.members.length} {t(msgs.membersLabel)} · {o.repos.length} repos ·{" "}
                    {bots.length} {t(msgs.botsLabel)}
                  </span>
                </button>
                <button type="button" className="bbgo-remove-btn shrink-0"
                        data-testid={`org-delete-${o.id}`}
                        onClick={() => {
                          if (window.confirm(t(msgs.delConfirm))) {
                            void wrap(async () => {
                              await deleteOrg(o.id);
                              setOpenId("");
                            });
                          }
                        }}>
                  {t(msgs.del)}
                </button>
                <button type="button" aria-label={open ? t(msgs.close) : t(msgs.open)}
                        aria-expanded={open}
                        onClick={() => setOpenId(open ? "" : o.id)}
                        className="bbgo-muted shrink-0 text-xs">
                  <span aria-hidden>{open ? "▾" : "▸"}</span>
                </button>
              </div>
              {!open && (
                <p className="bbgo-muted text-xs">
                  {t(msgs.membersLabel)}: {o.members.map((m) => m.email).join(", ") || "—"}
                </p>
              )}
              {open && (
                <>
                  {/* (tk_36db086ca2) autonomy mode — opt-in, owner org duy nhất */}
                  <div className="flex items-center gap-2" data-testid={`org-autonomy-${o.id}`}>
                    <label className="bbgo-text text-xs flex items-center gap-1">
                      <input type="checkbox" checked={!!o.autonomy_bypass_gate}
                             onChange={(e) => {
                               const enabled = e.target.checked;
                               if (enabled && !window.confirm(t(msgs.autonomyWarn))) {
                                 e.target.checked = false;
                                 return;
                               }
                               void wrap(async () => {
                                 await setOrgAutonomy(o.id, enabled);
                               });
                             }} />
                      {t(msgs.autonomyLabel)}
                    </label>
                  </div>
                  <div role="tablist" className="bbgo-org-tabs flex gap-1">
                    {TABS.map((tb) => (
                      <button key={tb.key} role="tab" aria-selected={curTab === tb.key}
                              className={`bbgo-chip ${curTab === tb.key ? "is-active" : ""}`}
                              data-testid={`org-tab-${tb.key}-${o.id}`}
                              onClick={() => setTab((prev) => ({ ...prev, [o.id]: tb.key }))}>
                        {t(msgs[tb.labelKey])}
                      </button>
                    ))}
                  </div>

                  {curTab === "members" && (
                    <div className="grid grid-cols-[1fr_minmax(240px,300px)] gap-4">
                      <p className="bbgo-muted text-xs leading-5 self-start">
                        {o.members.length === 0 ? "—" : o.members.map((m) => (
                          <span key={m.email} className="bbgo-card-row mb-1.5 block px-3 py-1.5">
                            {m.email} <span className="bbgo-muted">({m.org_role})</span>
                          </span>
                        ))}
                      </p>
                      <form className="flex flex-col gap-2 self-start"
                            onSubmit={(e) => {
                              e.preventDefault();
                              const email = (memberEmail[o.id] ?? "").trim();
                              if (!email) return;
                              void wrap(async () => {
                                await addOrgMember(o.id, email);
                                setMemberEmail((prev) => ({ ...prev, [o.id]: "" }));
                              });
                            }}>
                        <input value={memberEmail[o.id] ?? ""}
                               onChange={(e) => setMemberEmail((prev) => ({ ...prev, [o.id]: e.target.value }))}
                               placeholder={t(msgs.addMember)}
                               className="min-w-0 rounded-lg border border-white/10 bg-white/5 px-2 py-1.5 text-xs bbgo-text" />
                        <button type="submit" className="bbgo-chip self-start">{t(msgs.add)}</button>
                      </form>
                    </div>
                  )}

                  {curTab === "repos" && (
                    <div className="grid grid-cols-[1fr_minmax(240px,300px)] gap-4">
                      <p className="bbgo-muted text-xs leading-5 self-start">
                        {o.repos.length === 0 ? "—" : o.repos.map((r) => {
                          const isRemote = r.name.includes(" · ");
                          const hostLabel = isRemote ? r.name.split(" · ")[0] : "Local";
                          return (
                            <span key={r.id} className="bbgo-card-row mb-1.5 block px-3 py-1.5">
                              <span className="flex items-center justify-between gap-2">
                                <span className="font-medium text-white/90">{r.name}</span>
                                <span className={`bbgo-chip text-[10px] py-0.5 px-1.5 shrink-0 ${isRemote ? "bbgo-chip-mock" : ""}`}>
                                  Host: {hostLabel}
                                </span>
                              </span>
                              <span className="bbgo-muted text-xs block truncate mt-0.5">{r.path || r.url}</span>
                              <RepoMrTarget orgId={o.id} repoId={r.id} repoName={r.name}
                                            initial={r.mr_target_branch ?? ""} wrap={wrap} />
                            </span>
                          );
                        })}
                      </p>
                      <form className="flex flex-col gap-2 self-start"
                            onSubmit={(e) => {
                              e.preventDefault();
                              const orcaRepoId = repoPick[o.id] ?? "";
                              if (!orcaRepoId) return;
                              void wrap(async () => {
                                await addOrgRepoOrca(o.id, orcaRepoId);
                                setRepoPick((prev) => ({ ...prev, [o.id]: "" }));
                              });
                            }}>
                        <select value={repoPick[o.id] ?? ""}
                                onChange={(e) => setRepoPick((prev) => ({ ...prev, [o.id]: e.target.value }))}
                                className="min-w-0 rounded-lg border border-white/10 bg-white/5 px-2 py-1.5 text-xs bbgo-text"
                                aria-label={t(msgs.addRepo)}>
                          <option value="">{t(msgs.addRepo)}</option>
                          {Object.entries(
                            orcaRepos.reduce<Record<string, OrcaRepo[]>>((acc, rp) => {
                              const host = rp.environment || rp._env || "local";
                              (acc[host] ||= []).push(rp);
                              return acc;
                            }, {})
                          ).map(([hostKey, rps]) => (
                            <optgroup key={hostKey} label={hostKey === "local" ? "🖥️ Máy chủ cục bộ (Local)" : `🌐 Host: ${hostKey}`}>
                              {rps.map((rp) => (
                                <option key={rp.orcaRepoId || rp.path} value={rp.orcaRepoId}>
                                  {rp.name} — {rp.path}
                                </option>
                              ))}
                            </optgroup>
                          ))}
                        </select>
                        <button type="submit" className="bbgo-chip self-start">{t(msgs.add)}</button>
                      </form>
                    </div>
                  )}

                  {curTab === "bots" && (
                    <div className="grid grid-cols-[1fr_minmax(240px,300px)] gap-4">
                      <p className="bbgo-muted text-xs leading-5 self-start">
                        {bots.length === 0 ? "—" : bots.map((b) => (
                          <span key={b.id} className="bbgo-card-row mb-1.5 flex items-center justify-between px-3 py-1.5">
                            {b.title || b.id.slice(0, 8)}
                            <button type="button" className="bbgo-chip" aria-label={t(msgs.remove)}
                                    data-testid={`org-bot-remove-${b.id.slice(0, 8)}`}
                                    onClick={() => void wrap(async () => {
                                      await removeOrgBot(o.id, b.id);
                                    })}>
                              ✕
                            </button>
                          </span>
                        ))}
                      </p>
                      <form className="flex flex-col gap-2 self-start"
                            onSubmit={(e) => {
                              e.preventDefault();
                              const botId = botPick[o.id] ?? "";
                              if (!botId) return;
                              const bot = liveBots.find((b) => b.id === botId);
                              void wrap(async () => {
                                await addOrgBot(o.id, botId, bot?.name ?? "");
                                setBotPick((prev) => ({ ...prev, [o.id]: "" }));
                              });
                            }}>
                        <select value={botPick[o.id] ?? ""}
                                onChange={(e) => setBotPick((prev) => ({ ...prev, [o.id]: e.target.value }))}
                                className="min-w-0 rounded-lg border border-white/10 bg-white/5 px-2 py-1.5 text-xs bbgo-text"
                                aria-label={t(msgs.addBot)}>
                          <option value="">{t(msgs.addBot)}</option>
                          {liveBots.filter((b) => !bots.some((ob) => ob.id === b.id))
                            .map((b) => (
                              <option key={b.id} value={b.id}>{b.name}</option>
                            ))}
                        </select>
                        <button type="submit" className="bbgo-chip self-start">{t(msgs.add)}</button>
                      </form>
                    </div>
                  )}
                </>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
