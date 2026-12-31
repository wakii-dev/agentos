/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import {
  fetchOrcaBots,
  fetchOrcaEnvironments,
  fetchOrcaRepos,
  fetchOrcaSettings, launchBot, patchOrcaSettings,
  type OrcaBotRow,
  type OrcaEnvironment,
  type OrcaRepo,
  type OrcaSettings,
} from "@/lib/session";

const msgs = defineMessages({
  launch: { id: "shell.bots.launch", defaultMessage: "Khởi tạo bot", description: "Tab launch bot" },
  defaults: { id: "shell.bots.defaults", defaultMessage: "Default per-agent", description: "Tab defaults" }, // naming-ignore: tên field/key của orca // lint-copy-jargon-ignore: tên setting của orca
  runtime: { id: "shell.bots.runtime", defaultMessage: "Runtime", description: "Tab runtime settings" },
  agent: { id: "shell.bots.agent", defaultMessage: "Agent CLI", description: "Nhãn agent" }, // naming-ignore: tên field/key của orca // lint-copy-jargon-ignore: tên tính năng orca
  worktree: { id: "shell.bots.worktree", defaultMessage: "Worktree selector (path:… / branch:… / folder:…)", description: "Nhãn worktree" },
  model: { id: "shell.bots.model", defaultMessage: "Model (đổi model = bot mới)", description: "Nhãn model" },
  effort: { id: "shell.bots.effort", defaultMessage: "Effort (cần model)", description: "Nhãn effort" },
  surface: { id: "shell.bots.surface", defaultMessage: "Surface", description: "Nhãn surface" },
  prompt: { id: "shell.bots.prompt", defaultMessage: "Prompt khởi đầu", description: "Nhãn prompt" },
  go: { id: "shell.bots.go", defaultMessage: "Launch bot", description: "Nút launch" },
  launched: { id: "shell.bots.launched", defaultMessage: "Đã launch — xem receipt", description: "Launch ok" },
  save: { id: "shell.bots.save", defaultMessage: "Lưu (ghi thẳng config orca)", description: "Nút lưu settings" },
  confirmWrite: { id: "shell.bots.confirm", defaultMessage: "Ghi THẲNG config app orca đang mở — chắc chứ?", description: "Xác nhận trước khi settings.update" },
  saved: { id: "shell.bots.saved", defaultMessage: "Đã lưu", description: "Lưu ok" },
  loadFail: { id: "shell.bots.load-fail", defaultMessage: "Orca không với tới", description: "Lỗi tải settings" },
  listTitle: { id: "shell.bots.list-title", defaultMessage: "Bots orca đang có", description: "Tiêu đề danh sách bot trên orca" },
  refresh: { id: "shell.bots.refresh", defaultMessage: "Làm mới", description: "Nút làm mới danh sách bot" },
  hostFilterLabel: { id: "shell.bots.host-filter", defaultMessage: "Lọc theo Host:", description: "Nhãn bộ lọc host" },
  hostAll: { id: "shell.bots.host-all", defaultMessage: "Tất cả ({n})", description: "Lọc tất cả bot" },
  hostLocal: { id: "shell.bots.host-local", defaultMessage: "Local ({n})", description: "Lọc bot chạy local" },
  botsLoading: { id: "shell.bots.loading", defaultMessage: "Đang tải danh sách bot…", description: "Trạng thái tải danh sách bot" },
  botsEmptyHost: { id: "shell.bots.empty-host", defaultMessage: "Không có bot nào đang chạy trên host {host}.", description: "Trống theo host" },
  botsEmptyAll: { id: "shell.bots.empty-all", defaultMessage: "Chưa có bot nào đang chạy trên Orca. Khởi tạo bot ở form bên dưới.", description: "Chưa có bot nào" },
  selectWorktree: { id: "shell.bots.select-worktree", defaultMessage: "-- Chọn Worktree / Repo --", description: "Placeholder chọn worktree/repo" },
  hostGroupLocal: { id: "shell.bots.group-local", defaultMessage: "Máy chủ cục bộ (Local)", description: "Nhóm repo local" },
  hostGroupRemote: { id: "shell.bots.group-remote", defaultMessage: "Host: {host}", description: "Nhóm repo remote" },
  defaultModelOpt: { id: "shell.bots.default-model", defaultMessage: "-- Model mặc định ({cli}) --", description: "Tùy chọn model mặc định" },
  customModelOpt: { id: "shell.bots.custom-model", defaultMessage: "Khác (tự nhập model ID)…", description: "Tùy chọn nhập model tùy chỉnh" },
  defaultEffortOpt: { id: "shell.bots.default-effort", defaultMessage: "Effort: mặc định", description: "Tùy chọn effort mặc định" },
});

type ModelOption = { value: string; label: string };

const CLAUDE_MODELS: ModelOption[] = [
  { value: "claude-sonnet-4-6", label: "Claude Sonnet 4.6 (standard)" },
  { value: "claude-opus-4-7", label: "Claude Opus 4.7 (heavy)" },
  { value: "claude-opus-5-5", label: "Claude Opus 5.5" },
  { value: "claude-haiku-4-5-20251001", label: "Claude Haiku 4.5 (light)" },
];

const AGENT_MODELS: Record<string, ModelOption[]> = {
  claude: CLAUDE_MODELS,
  "claude-agent-teams": CLAUDE_MODELS,
  codex: [
    { value: "gpt-5-codex", label: "GPT-5 Codex" },
    { value: "o3", label: "o3" },
    { value: "gpt-4.1", label: "GPT-4.1" },
  ],
  gemini: [
    { value: "gemini-2.5-pro", label: "Gemini 2.5 Pro" },
    { value: "gemini-2.5-flash", label: "Gemini 2.5 Flash" },
  ],
  "copilot-cli": [
    { value: "claude-sonnet-4-6", label: "Claude Sonnet 4.6" },
    { value: "gpt-4.1", label: "GPT-4.1" },
  ],
};

const EFFORT_OPTIONS: ModelOption[] = [
  { value: "low", label: "low" },
  { value: "medium", label: "medium" },
  { value: "high", label: "high" },
  { value: "max", label: "max" },
];

const CUSTOM_MODEL_VALUE = "__custom__";

type Tab = "launch" | "defaults" | "runtime";
const GROUPS: Record<Exclude<Tab, "launch">, string[]> = {
  defaults: ["defaultTuiAgent", "agentDefaultSurface", "disabledTuiAgents", "agentDefaultArgs", // naming-ignore: tên field/key của orca
    "agentDefaultEnv", "agentCmdOverrides", "nativeChatAutoName", "nativeChatAutoContinueAfterUsageLimit",
    "nativeChatIdleStopMinutes", "nativeChatInheritShellEnvironment"],
  runtime: ["nestedWorkerMaxDepth", "orchestrationWorkerAutoReleaseEnabled", "defaultTaskSource",
    "branchPrefix", "terminalScrollbackRows"],
};

function Field({ k, type, value, agents, onChange }: { // naming-ignore: tên field/key của orca
  k: string; type: string; value: unknown; agents: string[]; // naming-ignore: tên field/key của orca
  onChange: (v: unknown) => void;
}) {
  const cls = "rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text w-full";
  if (type === "bool") {
    return (
      <label className="flex items-center justify-between gap-3 text-sm">
        <span className="bbgo-text font-mono text-xs">{k}</span>
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
      </label>
    );
  }
  if (type === "int") {
    return (
      <label className="flex items-center justify-between gap-3 text-sm">
        <span className="bbgo-text font-mono text-xs">{k}</span>
        <input type="number" className={`${cls} max-w-28`} value={Number(value ?? 0)}
               onChange={(e) => onChange(Number(e.target.value))} />
      </label>
    );
  }
  if (type === "map" || type === "list") {
    const text = type === "list" ? (Array.isArray(value) ? value.join(", ") : "") : JSON.stringify(value ?? {}, null, 0);
    return (
      <label className="flex flex-col gap-1 text-sm">
        <span className="bbgo-text font-mono text-xs">{k}</span>
        {type === "list" ? (
          <input className={cls} value={text}
                 onChange={(e) => onChange(e.target.value.split(",").map((s) => s.trim()).filter(Boolean))} />
        ) : (
          <textarea className={`${cls} min-h-16 font-mono text-xs`} value={text}
                    onChange={(e) => {
                      try { onChange(JSON.parse(e.target.value || "{}")); } catch { /* đợi JSON hợp lệ */ }
                    }} />
        )}
      </label>
    );
  }
  const options = k === "defaultTuiAgent" ? agents : k === "agentDefaultSurface" ? ["terminal", "chat"] : null; // naming-ignore: tên field/key của orca
  return (
    <label className="flex items-center justify-between gap-3 text-sm">
      <span className="bbgo-text font-mono text-xs">{k}</span>
      {options ? (
        <select className={`${cls} max-w-44`} value={String(value ?? "")}
                onChange={(e) => onChange(e.target.value)}>
          {options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      ) : (
        <input className={`${cls} max-w-56`} value={String(value ?? "")}
               onChange={(e) => onChange(e.target.value)} />
      )}
    </label>
  );
}

/** Setting bot giống app orca: 3 tab — launch / per-agent defaults / runtime. */ // naming-ignore: tên field/key của orca
export function BotSettings() {
  useLocale();
  const [tab, setTab] = useState<Tab>("launch");
  const [data, setData] = useState<OrcaSettings | null>(null);
  const [orcaRepos, setOrcaRepos] = useState<OrcaRepo[]>([]);
  const [orcaBots, setOrcaBots] = useState<OrcaBotRow[]>([]);
  const [orcaEnvs, setOrcaEnvs] = useState<OrcaEnvironment[]>([]);
  const [botHostFilter, setBotHostFilter] = useState<string>("all");
  const [botsLoading, setBotsLoading] = useState(true);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  // launch form
  const [lf, setLf] = useState({ agent: "claude", worktree: "", model: "", effort: "", surface: "", prompt: "" }); // naming-ignore: tên field/key của orca
  const [customModel, setCustomModel] = useState(false);

  const refreshBots = () => {
    setBotsLoading(true);
    fetchOrcaBots()
      .then(setOrcaBots)
      .catch(() => setOrcaBots([]))
      .finally(() => setBotsLoading(false));
    fetchOrcaEnvironments()
      .then(setOrcaEnvs)
      .catch(() => setOrcaEnvs([]));
  };

  useEffect(() => {
    fetchOrcaSettings().then((d) => {
      setData(d);
      setDraft({ ...d.settings });
    }).catch((err) => setNote(err instanceof Error && err.message ? err.message : t(msgs.loadFail)));
    fetchOrcaRepos().then(setOrcaRepos).catch(() => setOrcaRepos([]));
    refreshBots();
  }, []);

  async function save() {
    if (!window.confirm(t(msgs.confirmWrite))) return;
    setBusy(true);
    try {
      const updated = await patchOrcaSettings(draft);
      setData((d) => (d ? { ...d, settings: { ...d.settings, ...updated } } : d));
      setNote(t(msgs.saved));
    } catch (err) {
      setNote(err instanceof Error && err.message ? err.message : t(msgs.loadFail));
    } finally {
      setBusy(false);
    }
  }

  async function onLaunch(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setNote("");
    try {
      const trimmedModel = lf.model.trim();
      const selectedRepo = orcaRepos.find((rp) => rp.path === lf.worktree);
      const env = selectedRepo?.environment || selectedRepo?._env || undefined;
      await launchBot({
        agent: lf.agent, // naming-ignore: tên field/key của orca // lint-copy-jargon-ignore: field RPC agent.launch
        ...(lf.worktree ? { worktree: lf.worktree.startsWith("/") ? `path:${lf.worktree}` : lf.worktree } : {}),
        ...(env ? { environment: env } : {}),
        ...(trimmedModel ? { model: trimmedModel, ...(lf.effort ? { effort: lf.effort } : {}) } : {}),
        ...(lf.surface ? { surface: lf.surface } : {}),
        ...(lf.prompt ? { prompt: lf.prompt } : {}),
      });
      setNote(t(msgs.launched));
      refreshBots();
    } catch (err) {
      setNote(err instanceof Error && err.message ? err.message : t(msgs.loadFail));
    } finally {
      setBusy(false);
    }
  }

  const inp = "rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text w-full";
  const tabBtn = (id: Tab, label: string) => (
    <button key={id} onClick={() => setTab(id)}
            className={`bbgo-chip ${tab === id ? "is-active" : ""}`}>{label}</button>
  );

  const modelOptions = AGENT_MODELS[lf.agent] ?? CLAUDE_MODELS;
  const selectCls = `${inp} bbgo-select`;
  const modelSelectValue = customModel ? CUSTOM_MODEL_VALUE : lf.model;

  return (
    <div className="flex flex-col gap-5">
      <section className="bbgo-card p-5" data-testid="orca-bots-list">
        <div className="bbgo-card-head">
          <h2 className="bbgo-text">{t(msgs.listTitle)}</h2>
          <span className="bbgo-count-chip">{orcaBots.length}</span>
          <button type="button" onClick={refreshBots} disabled={botsLoading} className="bbgo-chip ml-auto text-xs">
            {botsLoading ? "…" : t(msgs.refresh)}
          </button>
        </div>

        {/* Lọc theo Host */}
        <div className="flex flex-wrap items-center gap-1.5 my-3">
          <span className="text-xs bbgo-muted mr-1">{t(msgs.hostFilterLabel)}</span>
          <button
            type="button"
            onClick={() => setBotHostFilter("all")}
            className={`bbgo-chip text-xs ${botHostFilter === "all" ? "is-active" : ""}`}
          >
            {t(msgs.hostAll, { n: orcaBots.length })}
          </button>
          <button
            type="button"
            onClick={() => setBotHostFilter("local")}
            className={`bbgo-chip text-xs ${botHostFilter === "local" ? "is-active" : ""}`}
          >
            {t(msgs.hostLocal, { n: orcaBots.filter((b) => !b.environment).length })}
          </button>
          {orcaEnvs.map((env) => {
            const count = orcaBots.filter((b) => b.environment === env.name).length;
            return (
              <button
                key={env.id || env.name}
                type="button"
                onClick={() => setBotHostFilter(env.name)}
                className={`bbgo-chip text-xs ${botHostFilter === env.name ? "is-active" : ""}`}
              >
                {env.name} ({count})
              </button>
            );
          })}
        </div>

        {(() => {
          const displayedBots = orcaBots.filter((b) => {
            if (botHostFilter === "all") return true;
            if (botHostFilter === "local") return !b.environment;
            return b.environment === botHostFilter;
          });

          if (displayedBots.length === 0) {
            return (
              <p className="bbgo-muted text-sm py-2">
                {botsLoading
                  ? t(msgs.botsLoading)
                  : botHostFilter !== "all"
                    ? t(msgs.botsEmptyHost, { host: botHostFilter })
                    : t(msgs.botsEmptyAll)}
              </p>
            );
          }

          return (
            <ul className="grid grid-cols-2 gap-1.5 text-sm">
              {displayedBots.map((b) => {
                const host = b.environment || null;
                const statusTone =
                  b.status === "working"
                    ? "is-active"
                    : b.status === "blocked"
                      ? "bbgo-chip-degraded"
                      : b.status === "waiting"
                        ? "bbgo-chip-mock"
                        : "";
                return (
                  <li key={b.id} className="bbgo-item-row min-w-0">
                    <span className="bbgo-avatar">{(b.name || "?").slice(0, 1)}</span>
                    <span className="min-w-0 flex-1 truncate">
                      <span className="bbgo-text flex items-center justify-between gap-2">
                        <span className="truncate">{b.name}</span>
                        <span className="flex shrink-0 items-center gap-1">
                          <span className={`bbgo-chip text-[10px] py-0.5 px-1.5 ${statusTone}`}>
                            {b.status}
                          </span>
                          <span className="bbgo-chip text-[10px] py-0.5 px-1.5">
                            {b.kind}
                          </span>
                          <span className={`bbgo-chip text-[10px] py-0.5 px-1.5 ${host ? "bbgo-chip-mock" : ""}`}>
                            {host ? `Host: ${host}` : "Host: Local"}
                          </span>
                        </span>
                      </span>
                      <span className="bbgo-muted block truncate text-xs">
                        {b.agent ? `${b.agent} · ` : ""}
                        {b.repo || b.id}
                      </span>
                    </span>
                  </li>
                );
              })}
            </ul>
          );
        })()}
      </section>

      <section className="bbgo-card p-5">
      <div className="flex gap-2">
        {tabBtn("launch", t(msgs.launch))}
        {tabBtn("defaults", t(msgs.defaults))}
        {tabBtn("runtime", t(msgs.runtime))}
      </div>
      {note && <p className="mt-2 text-sm text-hud-amber">{note}</p>}

      {tab === "launch" && (
        <form onSubmit={onLaunch} className="mt-3 flex flex-col gap-2">
          <div className="flex gap-2">
            <select className="bbgo-chip bbgo-select" value={lf.agent} // naming-ignore: tên field/key của orca
                    onChange={(e) => {
                      setCustomModel(false);
                      setLf({ ...lf, agent: e.target.value, model: "", effort: "" });
                    }} // naming-ignore: tên field/key của orca
                    aria-label={t(msgs.agent) /* naming-ignore: tên field/key của orca */}>
              {(data?.knownAgents ?? ["claude"]).map((a) => <option key={a}>{a}</option>)} {/* naming-ignore: tên field/key của orca */}
            </select>
            <select className="bbgo-chip bbgo-select" value={lf.surface}
                    onChange={(e) => setLf({ ...lf, surface: e.target.value })}
                    aria-label={t(msgs.surface)}>
              {/* label dữ liệu enum surface — không phải copy dịch được */}
              <option value="">—</option>
              <option value="chat">chat</option>
              <option value="terminal">terminal</option>
            </select>
          </div>
          <select value={lf.worktree}
                  onChange={(e) => setLf({ ...lf, worktree: e.target.value })}
                  className={selectCls}
                  aria-label={t(msgs.worktree)}>
            <option value="">{t(msgs.selectWorktree)}</option>
            {Object.entries(
              orcaRepos.reduce<Record<string, OrcaRepo[]>>((acc, rp) => {
                const host = rp.environment || rp._env || "local";
                (acc[host] ||= []).push(rp);
                return acc;
              }, {})
            ).map(([hostKey, rps]) => (
              <optgroup
                key={hostKey}
                label={hostKey === "local" ? t(msgs.hostGroupLocal) : t(msgs.hostGroupRemote, { host: hostKey })}
              >
                {rps.map((rp) => (
                  <option key={rp.orcaRepoId || rp.path} value={rp.path}>
                    {`${rp.name} (${rp.path})`}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          <div className="flex gap-2">
            <select className={selectCls} value={modelSelectValue}
                    onChange={(e) => {
                      const val = e.target.value;
                      if (val === CUSTOM_MODEL_VALUE) {
                        setCustomModel(true);
                        setLf({ ...lf, model: "" });
                      } else {
                        setCustomModel(false);
                        setLf({ ...lf, model: val, ...(val ? {} : { effort: "" }) });
                      }
                    }}
                    aria-label={t(msgs.model)}>
              <option value="">{t(msgs.defaultModelOpt, { cli: lf.agent })}</option>
              {modelOptions.map((m) => (
                <option key={m.value} value={m.value}>{m.label}</option>
              ))}
              <option value={CUSTOM_MODEL_VALUE}>{t(msgs.customModelOpt)}</option>
            </select>
            <select className={`${selectCls} max-w-40 disabled:opacity-50`} value={lf.effort}
                    disabled={!lf.model}
                    onChange={(e) => setLf({ ...lf, effort: e.target.value })}
                    aria-label={t(msgs.effort)}>
              <option value="">{t(msgs.defaultEffortOpt)}</option>
              {EFFORT_OPTIONS.map((ef) => (
                <option key={ef.value} value={ef.value}>{ef.label}</option>
              ))}
            </select>
          </div>
          {customModel && (
            <input className={inp} placeholder={t(msgs.model)} value={lf.model}
                   onChange={(e) => setLf({ ...lf, model: e.target.value })} />
          )}
          <textarea className={`${inp} min-h-16`} placeholder={t(msgs.prompt)} value={lf.prompt}
                    onChange={(e) => setLf({ ...lf, prompt: e.target.value })} />
          <button type="submit" disabled={busy} className="bbgo-chip self-start">{t(msgs.go)}</button>
        </form>
      )}

      {tab !== "launch" && data && (
        <div className="mt-3 flex flex-col gap-2">
          {GROUPS[tab].map((k) => (
            <Field key={k} k={k} type={data.schema[k] ?? "str"} value={draft[k]} agents={data.knownAgents} // naming-ignore: tên field/key của orca
                   onChange={(v) => setDraft((d) => ({ ...d, [k]: v }))} />
          ))}
          <button onClick={save} disabled={busy} className="bbgo-chip self-start">
            {busy ? "…" : t(msgs.save)}
          </button>
        </div>
      )}
      {tab !== "launch" && !data && <p className="mt-2 text-sm bbgo-muted">{note || "…"}</p>}
      </section>
    </div>
  );
}
