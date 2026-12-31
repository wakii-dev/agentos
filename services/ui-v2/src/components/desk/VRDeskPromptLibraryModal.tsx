import { useMemo, useState } from "react";
import { t, useLocale } from "@/lib/i18n";
import {
  DEFAULT_PROMPT_CATEGORIES,
  DEFAULT_QUICK_PROMPTS,
  type DeskQuickPrompt,
} from "./vrDeskTools";
import { promptLibMsgs } from "./deskWidgetMessages";

interface VRDeskPromptLibraryModalProps {
  open: boolean;
  prompts: DeskQuickPrompt[];
  onClose: () => void;
  onSavePrompts: (next: DeskQuickPrompt[]) => void;
  onUsePrompt: (template: string) => void;
}

const VARIABLES = [
  { token: "{bot}", descMsg: promptLibMsgs.varBot },
  { token: "{task}", descMsg: promptLibMsgs.varTask },
  { token: "{user}", descMsg: promptLibMsgs.varUser },
  { token: "{date}", descMsg: promptLibMsgs.varDate },
  { token: "{time}", descMsg: promptLibMsgs.varTime },
];

export function VRDeskPromptLibraryModal({
  open,
  prompts,
  onClose,
  onSavePrompts,
  onUsePrompt,
}: VRDeskPromptLibraryModalProps) {
  useLocale();
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("__all__");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftLabel, setDraftLabel] = useState("");
  const [draftCategory, setDraftCategory] = useState(() => DEFAULT_PROMPT_CATEGORIES[0]);
  const [draftPrompt, setDraftPrompt] = useState("");

  const categories = useMemo(() => {
    const set = new Set<string>(DEFAULT_PROMPT_CATEGORIES);
    prompts.forEach((p) => {
      if (p.category) set.add(p.category);
    });
    return ["__all__", ...Array.from(set)];
  }, [prompts]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return prompts.filter((p) => {
      if (categoryFilter !== "__all__" && (p.category || DEFAULT_PROMPT_CATEGORIES[0]) !== categoryFilter) return false;
      if (!q) return true;
      return `${p.label} ${p.category ?? ""} ${p.prompt}`.toLowerCase().includes(q);
    });
  }, [categoryFilter, prompts, search]);

  if (!open) return null;

  const startNew = () => {
    setEditingId("__new__");
    setDraftLabel("");
    setDraftCategory(DEFAULT_PROMPT_CATEGORIES[0]);
    setDraftPrompt("");
  };

  const startEdit = (item: DeskQuickPrompt) => {
    setEditingId(item.id);
    setDraftLabel(item.label);
    setDraftCategory(item.category || DEFAULT_PROMPT_CATEGORIES[0]);
    setDraftPrompt(item.prompt);
  };

  const handleSave = () => {
    const label = draftLabel.trim();
    const prompt = draftPrompt.trim();
    if (!label || !prompt) return;
    if (editingId === "__new__") {
      const created: DeskQuickPrompt = {
        id: `qp_${Date.now()}`,
        label,
        category: draftCategory.trim() || DEFAULT_PROMPT_CATEGORIES[0],
        prompt,
      };
      onSavePrompts([created, ...prompts]);
    } else if (editingId) {
      onSavePrompts(
        prompts.map((p) =>
          p.id === editingId
            ? { ...p, label, category: draftCategory.trim() || DEFAULT_PROMPT_CATEGORIES[0], prompt }
            : p,
        ),
      );
    }
    setEditingId(null);
  };

  const handleDelete = (id: string) => {
    onSavePrompts(prompts.filter((p) => p.id !== id));
    if (editingId === id) setEditingId(null);
  };

  const handleDuplicate = (item: DeskQuickPrompt) => {
    const copy: DeskQuickPrompt = {
      id: `qp_${Date.now()}`,
      label: `${item.label} ${t(promptLibMsgs.duplicateSuffix)}`,
      category: item.category || DEFAULT_PROMPT_CATEGORIES[0],
      prompt: item.prompt,
    };
    onSavePrompts([copy, ...prompts]);
  };

  const handleMove = (id: string, dir: -1 | 1) => {
    const idx = prompts.findIndex((p) => p.id === id);
    const target = idx + dir;
    if (idx < 0 || target < 0 || target >= prompts.length) return;
    const next = [...prompts];
    const [moved] = next.splice(idx, 1);
    next.splice(target, 0, moved);
    onSavePrompts(next);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#04070f]/75 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={t(promptLibMsgs.aria)}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      data-testid="vr-prompt-library-modal"
    >
      <div className="flex max-h-[84vh] w-full max-w-[780px] flex-col overflow-hidden rounded-2xl border border-slate-300/15 bg-[#0b1120] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200/10 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">{t(promptLibMsgs.title)}</h2>
            <p className="mt-0.5 text-[11px] text-slate-400">
              {t(promptLibMsgs.subtitle)}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => onSavePrompts([...DEFAULT_QUICK_PROMPTS])}
              className="rounded-lg border border-slate-200/12 bg-white/[0.03] px-2.5 py-1 text-[11px] text-slate-300 hover:bg-white/10 hover:text-white"
            >
              {t(promptLibMsgs.resetDefaults)}
            </button>
            <button
              type="button"
              onClick={startNew}
              className="rounded-lg border border-sky-400/45 bg-sky-500/20 px-2.5 py-1 text-[11px] font-medium text-sky-50 hover:bg-sky-500/30"
              data-testid="vr-prompt-new-btn"
            >
              {t(promptLibMsgs.addNew)}
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label={t(promptLibMsgs.closeAria)}
              className="rounded-lg px-2 py-1 text-base text-slate-400 hover:bg-white/10 hover:text-white"
            >
              {"×"}
            </button>
          </div>
        </div>

        <div className="flex flex-1 min-h-0 flex-col md:flex-row">
          {/* Left: Search + List */}
          <div className="flex min-h-0 flex-1 flex-col gap-2.5 border-b border-slate-200/10 p-3 md:border-b-0 md:border-r">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t(promptLibMsgs.searchPh)}
              className="w-full rounded-lg border border-slate-200/12 bg-[#0f172a] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 outline-none focus:border-sky-400/60"
            />
            <div className="flex flex-wrap gap-1">
              {categories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setCategoryFilter(cat)}
                  className={`rounded-md border px-2 py-0.5 text-[10.5px] font-medium ${
                    categoryFilter === cat
                      ? "border-sky-400/45 bg-sky-500/20 text-sky-50"
                      : "border-slate-200/10 bg-white/[0.02] text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {cat === "__all__" ? t(promptLibMsgs.allCat) : cat}
                </button>
              ))}
            </div>

            <div className="min-h-0 flex-1 space-y-1.5 overflow-y-auto pr-1">
              {filtered.length === 0 ? (
                <p className="py-6 text-center text-xs text-slate-500">{t(promptLibMsgs.empty)}</p>
              ) : (
                filtered.map((item) => (
                  <div
                    key={item.id}
                    className={`flex flex-col gap-1.5 rounded-xl border p-2.5 ${
                      editingId === item.id
                        ? "border-sky-400/45 bg-sky-500/10"
                        : "border-slate-200/10 bg-white/[0.03]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <span className="text-xs font-semibold text-slate-100">{item.label}</span>
                        <span className="ml-2 text-[10px] text-slate-400">{item.category || t(promptLibMsgs.defaultCat)}</span>
                      </div>
                      <div className="flex shrink-0 items-center gap-0.5">
                        <button
                          type="button"
                          onClick={() => handleMove(item.id, -1)}
                          title={t(promptLibMsgs.moveUp)}
                          className="rounded px-1 text-[11px] text-slate-400 hover:bg-white/10 hover:text-white"
                        >
                          {"↑"}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleMove(item.id, 1)}
                          title={t(promptLibMsgs.moveDown)}
                          className="rounded px-1 text-[11px] text-slate-400 hover:bg-white/10 hover:text-white"
                        >
                          {"↓"}
                        </button>
                      </div>
                    </div>
                    <p className="line-clamp-2 text-[11px] leading-relaxed text-slate-300/90">{item.prompt}</p>
                    <div className="flex flex-wrap items-center gap-1 pt-0.5">
                      <button
                        type="button"
                        onClick={() => {
                          onUsePrompt(item.prompt);
                          onClose();
                        }}
                        className="rounded-md border border-sky-400/40 bg-sky-500/18 px-2 py-0.5 text-[10.5px] font-medium text-sky-100 hover:bg-sky-500/28"
                      >
                        {t(promptLibMsgs.useNow)}
                      </button>
                      <button
                        type="button"
                        onClick={() => startEdit(item)}
                        className="rounded-md border border-slate-200/12 bg-white/[0.04] px-2 py-0.5 text-[10.5px] text-slate-200 hover:bg-white/10"
                      >
                        {t(promptLibMsgs.edit)}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDuplicate(item)}
                        className="rounded-md border border-slate-200/10 px-2 py-0.5 text-[10.5px] text-slate-400 hover:bg-white/8 hover:text-slate-100"
                      >
                        {t(promptLibMsgs.duplicate)}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDelete(item.id)}
                        className="ml-auto rounded-md px-2 py-0.5 text-[10.5px] text-slate-400 hover:bg-rose-500/20 hover:text-rose-200"
                      >
                        {t(promptLibMsgs.remove)}
                      </button>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Right: Editor */}
          <div className="flex w-full shrink-0 flex-col gap-3 p-3.5 md:w-[300px]">
            {editingId ? (
              <>
                <div className="text-xs font-semibold text-slate-100">
                  {t(editingId === "__new__" ? promptLibMsgs.editorNew : promptLibMsgs.editorEdit)}
                </div>
                <label className="flex flex-col gap-1 text-[11px] text-slate-300">
                  <span>{t(promptLibMsgs.fieldLabel)}</span>
                  <input
                    value={draftLabel}
                    onChange={(e) => setDraftLabel(e.target.value)}
                    placeholder={t(promptLibMsgs.fieldLabelPh)}
                    className="rounded-lg border border-slate-200/14 bg-[#0f172a] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-400/60"
                    data-testid="vr-prompt-label-input"
                  />
                </label>
                <label className="flex flex-col gap-1 text-[11px] text-slate-300">
                  <span>{t(promptLibMsgs.fieldCategory)}</span>
                  <input
                    list="vr-prompt-categories"
                    value={draftCategory}
                    onChange={(e) => setDraftCategory(e.target.value)}
                    className="rounded-lg border border-slate-200/14 bg-[#0f172a] px-2.5 py-1.5 text-xs text-slate-100 outline-none focus:border-sky-400/60"
                  />
                  <datalist id="vr-prompt-categories">
                    {DEFAULT_PROMPT_CATEGORIES.map((c) => (
                      <option key={c} value={c} />
                    ))}
                  </datalist>
                </label>
                <label className="flex flex-col gap-1 text-[11px] text-slate-300">
                  <span>{t(promptLibMsgs.fieldBody)}</span>
                  <textarea
                    rows={5}
                    value={draftPrompt}
                    onChange={(e) => setDraftPrompt(e.target.value)}
                    placeholder={t(promptLibMsgs.fieldBodyPh)}
                    className="resize-y rounded-lg border border-slate-200/14 bg-[#0f172a] px-2.5 py-2 text-xs leading-relaxed text-slate-100 outline-none focus:border-sky-400/60"
                    data-testid="vr-prompt-body-input"
                  />
                </label>
                <div className="flex flex-col gap-1">
                  <span className="text-[10.5px] text-slate-400">{t(promptLibMsgs.insertVar)}</span>
                  <div className="flex flex-wrap gap-1">
                    {VARIABLES.map((v) => (
                      <button
                        key={v.token}
                        type="button"
                        title={t(v.descMsg)}
                        onClick={() => setDraftPrompt((prev) => (prev ? `${prev} ${v.token}` : v.token))}
                        className="rounded border border-slate-200/14 bg-white/[0.04] px-1.5 py-0.5 font-mono text-[10.5px] text-sky-200 hover:border-sky-400/45 hover:bg-sky-500/15"
                      >
                        {v.token}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="mt-auto flex items-center gap-2 pt-2">
                  <button
                    type="button"
                    disabled={!draftLabel.trim() || !draftPrompt.trim()}
                    onClick={handleSave}
                    className="flex-1 rounded-lg border border-sky-400/50 bg-sky-500/25 py-1.5 text-xs font-semibold text-white hover:bg-sky-500/35 disabled:opacity-45"
                    data-testid="vr-prompt-save-btn"
                  >
                    {t(promptLibMsgs.save)}
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingId(null)}
                    className="rounded-lg border border-slate-200/14 bg-white/[0.04] px-3 py-1.5 text-xs text-slate-300 hover:bg-white/10"
                  >
                    {t(promptLibMsgs.cancel)}
                  </button>
                </div>
              </>
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-200/12 p-4 text-center text-xs text-slate-400">
                <p>{t(promptLibMsgs.emptyEditor)}</p>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
