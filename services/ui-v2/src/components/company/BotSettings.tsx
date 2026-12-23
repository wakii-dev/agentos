import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  fetchOrcaSettings, launchBot, patchOrcaSettings,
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
});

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
  const [tab, setTab] = useState<Tab>("launch");
  const [data, setData] = useState<OrcaSettings | null>(null);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  // launch form
  const [lf, setLf] = useState({ agent: "claude", worktree: "", model: "", effort: "", surface: "", prompt: "" }); // naming-ignore: tên field/key của orca

  useEffect(() => {
    fetchOrcaSettings().then((d) => {
      setData(d);
      setDraft({ ...d.settings });
    }).catch(() => setNote(t(msgs.loadFail)));
  }, []);

  async function save() {
    if (!window.confirm(t(msgs.confirmWrite))) return;
    setBusy(true);
    try {
      const updated = await patchOrcaSettings(draft);
      setData((d) => (d ? { ...d, settings: { ...d.settings, ...updated } } : d));
      setNote(t(msgs.saved));
    } catch {
      setNote(t(msgs.loadFail));
    } finally {
      setBusy(false);
    }
  }

  async function onLaunch(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    try {
      await launchBot({
        agent: lf.agent, // naming-ignore: tên field/key của orca // lint-copy-jargon-ignore: field RPC agent.launch
        ...(lf.worktree ? { worktree: lf.worktree } : {}),
        ...(lf.model ? { model: lf.model, ...(lf.effort ? { effort: lf.effort } : {}) } : {}),
        ...(lf.surface ? { surface: lf.surface } : {}),
        ...(lf.prompt ? { prompt: lf.prompt } : {}),
      });
      setNote(t(msgs.launched));
    } catch {
      setNote(t(msgs.loadFail));
    } finally {
      setBusy(false);
    }
  }

  const inp = "rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text w-full";
  const tabBtn = (id: Tab, label: string) => (
    <button key={id} onClick={() => setTab(id)}
            className={`bbgo-chip ${tab === id ? "is-active" : ""}`}>{label}</button>
  );

  return (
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
                    onChange={(e) => setLf({ ...lf, agent: e.target.value })} // naming-ignore: tên field/key của orca
                    aria-label={t(msgs.agent) /* naming-ignore: tên field/key của orca */}>
              {(data?.knownAgents ?? ["claude"]).map((a) => <option key={a}>{a}</option>)} {/* naming-ignore: tên field/key của orca */}
            </select>
            <select className="bbgo-chip bbgo-select" value={lf.surface}
                    onChange={(e) => setLf({ ...lf, surface: e.target.value })}
                    aria-label={t(msgs.surface)}>
              {/* label dữ liệu enum surface — không phải copy dịch được */}
              <option value="">—</option>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <option value="chat">chat</option>
              {/* eslint-disable-next-line formatjs/no-literal-string-in-jsx */}
              <option value="terminal">terminal</option>
            </select>
          </div>
          <input className={inp} placeholder={t(msgs.worktree)} value={lf.worktree}
                 onChange={(e) => setLf({ ...lf, worktree: e.target.value })} />
          <div className="flex gap-2">
            <input className={inp} placeholder={t(msgs.model)} value={lf.model}
                   onChange={(e) => setLf({ ...lf, model: e.target.value })} />
            <input className={`${inp} max-w-36`} placeholder={t(msgs.effort)} value={lf.effort}
                   onChange={(e) => setLf({ ...lf, effort: e.target.value })} />
          </div>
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
  );
}
