import { useMemo, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import { deskOsMsgs } from "./deskMessages";
import {
  COMMAND_SNIPPET_GROUPS,
  MAX_COMMAND_SNIPPETS,
  type CommandSnippet,
  type CommandSnippetGroup,
} from "./vrDeskTools";

export interface VRCommandSnippetsWidgetBodyProps {
  snippets: CommandSnippet[];
  onChangeSnippets: (next: CommandSnippet[]) => void;
  onNotify?: (msg: string) => void;
}

function getGroupLabel(group: CommandSnippetGroup): string {
  switch (group) {
    case "git":
      return t(deskOsMsgs.snippetsGroupGit);
    case "docker":
      return t(deskOsMsgs.snippetsGroupDocker);
    case "test":
      return t(deskOsMsgs.snippetsGroupTest);
    case "api":
      return t(deskOsMsgs.snippetsGroupApi);
    default:
      return t(deskOsMsgs.snippetsGroupOther);
  }
}

export function VRCommandSnippetsWidgetBody({
  snippets,
  onChangeSnippets,
  onNotify,
}: VRCommandSnippetsWidgetBodyProps) {
  useLocale();
  const [groupFilter, setGroupFilter] = useState<CommandSnippetGroup | "all">("all");
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(false);
  const [labelDraft, setLabelDraft] = useState("");
  const [commandDraft, setCommandDraft] = useState("");
  const [groupDraft, setGroupDraft] = useState<CommandSnippetGroup>("git");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return snippets.filter((s) => {
      if (groupFilter !== "all" && s.group !== groupFilter) return false;
      if (!q) return true;
      return (
        s.label.toLowerCase().includes(q) ||
        s.command.toLowerCase().includes(q) ||
        s.group.toLowerCase().includes(q)
      );
    });
  }, [groupFilter, search, snippets]);

  const handleAdd = (e: React.FormEvent) => {
    e.preventDefault();
    const label = labelDraft.trim().slice(0, 60);
    const command = commandDraft.trim().slice(0, 1000);
    if (!label || !command) return;
    if (snippets.length >= MAX_COMMAND_SNIPPETS) return;
    const item: CommandSnippet = {
      id: `snip_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
      label,
      group: groupDraft,
      command,
    };
    onChangeSnippets([item, ...snippets]);
    setLabelDraft("");
    setCommandDraft("");
    setAdding(false);
  };

  const handleCopy = async (item: CommandSnippet) => {
    try {
      if (typeof navigator !== "undefined" && navigator.clipboard) {
        await navigator.clipboard.writeText(item.command);
      }
      setCopiedId(item.id);
      onNotify?.(`${t(deskOsMsgs.snippetsCopiedBtn)}: ${item.label}`);
      window.setTimeout(() => {
        setCopiedId((cur) => (cur === item.id ? null : cur));
      }, 1500);
    } catch {
      /* ignore clipboard denial */
    }
  };

  const handleDelete = (id: string) => {
    onChangeSnippets(snippets.filter((s) => s.id !== id));
  };

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-2.5"
      data-testid="desk-os-snippets-widget"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-1 items-center gap-1.5">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t(deskOsMsgs.snippetsSearchPh)}
            data-testid="desk-os-snippets-search"
            className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
          />
          <button
            type="button"
            onClick={() => setAdding((v) => !v)}
            disabled={!adding && snippets.length >= MAX_COMMAND_SNIPPETS}
            data-testid="desk-os-snippets-add-toggle"
            className="shrink-0 whitespace-nowrap rounded-lg border border-sky-400/40 bg-sky-500/20 px-2.5 py-1.5 text-xs font-medium text-sky-50 transition-colors hover:bg-sky-500/30 disabled:opacity-40"
          >
            {adding ? t(deskOsMsgs.snippetsCancelBtn) : t(deskOsMsgs.snippetsAddBtn)}
          </button>
        </div>
      </div>

      {/* Group Filter Segmented Tabs */}
      <div className="flex items-center gap-1 overflow-x-auto pb-0.5">
        <button
          type="button"
          onClick={() => setGroupFilter("all")}
          className={`shrink-0 whitespace-nowrap rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
            groupFilter === "all"
              ? "bg-white/[0.15] text-white"
              : "text-slate-400 hover:bg-white/[0.06] hover:text-slate-100"
          }`}
        >
          {t(deskOsMsgs.snippetsGroupAll)}
        </button>
        {COMMAND_SNIPPET_GROUPS.map((g) => (
          <button
            key={g}
            type="button"
            onClick={() => setGroupFilter(g)}
            className={`shrink-0 whitespace-nowrap rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
              groupFilter === g
                ? "bg-white/[0.15] text-white"
                : "text-slate-400 hover:bg-white/[0.06] hover:text-slate-100"
            }`}
          >
            {getGroupLabel(g)}
          </button>
        ))}
      </div>

      {adding && (
        <form
          onSubmit={handleAdd}
          data-testid="desk-os-snippets-form"
          className="space-y-2 border-y border-white/[0.08] py-2.5"
        >
          <div className="flex items-center gap-2">
            <input
              value={labelDraft}
              onChange={(e) => setLabelDraft(e.target.value)}
              placeholder={t(deskOsMsgs.snippetsLabelPh)}
              data-testid="desk-os-snippets-label-input"
              className="min-w-0 flex-1 rounded-lg border border-white/10 bg-[#0d1527] px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
            />
            <select
              value={groupDraft}
              onChange={(e) => setGroupDraft(e.target.value as CommandSnippetGroup)}
              className="shrink-0 rounded-lg border border-white/10 bg-[#0d1527] px-2 py-1.5 text-xs text-slate-200 outline-none"
            >
              {COMMAND_SNIPPET_GROUPS.map((g) => (
                <option key={g} value={g} className="bg-[#0d1527]">
                  {getGroupLabel(g)}
                </option>
              ))}
            </select>
          </div>
          <input
            value={commandDraft}
            onChange={(e) => setCommandDraft(e.target.value)}
            placeholder={t(deskOsMsgs.snippetsCmdPh)}
            data-testid="desk-os-snippets-cmd-input"
            className="w-full rounded-lg border border-white/10 bg-[#0d1527] px-2.5 py-1.5 font-mono text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
          />
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={!labelDraft.trim() || !commandDraft.trim()}
              data-testid="desk-os-snippets-save-btn"
              className="rounded-lg bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition-colors hover:bg-sky-400 disabled:opacity-40"
            >
              {t(deskOsMsgs.snippetsSaveBtn)}
            </button>
          </div>
        </form>
      )}

      <div className="min-h-0 flex-1 divide-y divide-white/[0.06] overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-2 py-6 text-center">
            <p className="max-w-xs text-[11.5px] leading-relaxed text-slate-400">
              {t(deskOsMsgs.snippetsEmpty)}
            </p>
            {!adding && snippets.length === 0 && (
              <button
                type="button"
                onClick={() => setAdding(true)}
                className="rounded-lg border border-sky-400/40 bg-sky-500/20 px-3 py-1.5 text-xs font-medium text-sky-50 hover:bg-sky-500/30"
              >
                {t(deskOsMsgs.snippetsAddBtn)}
              </button>
            )}
          </div>
        ) : (
          filtered.map((item) => (
            <div
              key={item.id}
              data-testid={`desk-os-snippet-row-${item.id}`}
              className="flex items-start justify-between gap-2 py-2"
            >
              <div className="min-w-0 flex-1 space-y-0.5">
                <div className="flex items-center gap-1.5 text-xs">
                  <span className="truncate font-medium text-slate-100">{item.label}</span>
                  <span className="shrink-0 text-slate-600" aria-hidden="true">{"·"}</span>
                  <span className="shrink-0 text-[11px] text-slate-400">
                    {getGroupLabel(item.group)}
                  </span>
                </div>
                <div className="truncate font-mono text-[11px] text-slate-300" title={item.command}>
                  {item.command}
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void handleCopy(item)}
                  data-testid={`desk-os-snippet-copy-${item.id}`}
                  className="shrink-0 whitespace-nowrap rounded-md border border-white/12 bg-white/[0.05] px-2 py-1 text-[11px] font-medium text-slate-100 transition-colors hover:bg-white/[0.12]"
                >
                  {copiedId === item.id ? t(deskOsMsgs.snippetsCopiedBtn) : t(deskOsMsgs.snippetsCopyBtn)}
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(item.id)}
                  data-testid={`desk-os-snippet-del-${item.id}`}
                  className="shrink-0 whitespace-nowrap rounded-md px-1.5 py-1 text-[11px] text-slate-400 transition-colors hover:bg-rose-500/20 hover:text-rose-200"
                >
                  {t(deskOsMsgs.snippetsDeleteBtn)}
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
