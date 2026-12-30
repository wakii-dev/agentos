/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  applyMarkdownSnippet,
  countWordsAndChars,
  formatSavedTime,
  STICKY_PAD_COLOR_LIST,
  STICKY_PAD_THEMES,
  toggleMarkdownCheckboxAtLine,
  type MarkdownFormatAction,
  type StickyPadFontSize,
  type StickyPadState,
  type StickyPadViewMode,
} from "./vrStickyPad";
import { sanitizeSafeHttpUrl } from "./vrWidgets";

interface VRStickyMarkdownPadProps {
  widgetId: string;
  pad: StickyPadState;
  deskNotesFallback: string;
  onUpdatePad: (widgetId: string, next: StickyPadState, immediate?: boolean) => void;
}

const FONT_SIZE_CLASS: Record<StickyPadFontSize, string> = {
  sm: "text-[11px] leading-[1.5]",
  md: "text-[12.5px] leading-[1.55]",
  lg: "text-[14px] leading-[1.6]",
};

/**
 * Pure-React inline Markdown tokenizer (zero dangerouslySetInnerHTML).
 * Handles bold (**), italic (*), inline code (`), and safe http/https links.
 */
function renderInlineMarkdown(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const tokenRe = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let idx = 0;

  while ((match = tokenRe.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const tok = match[0];
    const key = `${keyPrefix}-${idx++}`;
    if (tok.startsWith("**") && tok.endsWith("**")) {
      nodes.push(
        <strong key={key} className="font-semibold text-white">
          {tok.slice(2, -2)}
        </strong>,
      );
    } else if (tok.startsWith("*") && tok.endsWith("*")) {
      nodes.push(
        <em key={key} className="italic text-slate-200">
          {tok.slice(1, -1)}
        </em>,
      );
    } else if (tok.startsWith("`") && tok.endsWith("`")) {
      nodes.push(
        <code
          key={key}
          className="rounded bg-black/35 px-1 py-px font-mono text-[0.92em] text-sky-200"
        >
          {tok.slice(1, -1)}
        </code>,
      );
    } else if (tok.startsWith("[")) {
      const linkMatch = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(tok);
      const safeUrl = linkMatch ? sanitizeSafeHttpUrl(linkMatch[2]) : null;
      if (linkMatch && safeUrl) {
        nodes.push(
          <a
            key={key}
            href={safeUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="underline decoration-sky-400/60 underline-offset-2 text-sky-300 hover:text-sky-100"
          >
            {linkMatch[1]}
          </a>,
        );
      } else {
        nodes.push(tok);
      }
    }
    lastIndex = match.index + tok.length;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

export function SafeMarkdownView({
  content,
  fontSize,
  onToggleCheckbox,
}: {
  content: string;
  fontSize: StickyPadFontSize;
  onToggleCheckbox: (lineIndex: number) => void;
}) {
  if (!content.trim()) {
    return (
      <div className="py-4 text-center text-[11px] text-slate-400/80">
        Chưa có nội dung. Chuyển sang Edit để viết Markdown.
      </div>
    );
  }

  const lines = content.split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Fenced code block
    if (line.trim().startsWith("```")) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        codeLines.push(lines[i]);
        i += 1;
      }
      i += 1;
      blocks.push(
        <pre
          key={`code-${i}`}
          className="my-1.5 overflow-x-auto rounded-lg border border-white/10 bg-black/40 p-2 font-mono text-[10.5px] leading-snug text-slate-100"
        >
          <code>{codeLines.join("\n")}</code>
        </pre>,
      );
      continue;
    }

    // Blank line
    if (!line.trim()) {
      blocks.push(<div key={`sp-${i}`} className="h-1.5" />);
      i += 1;
      continue;
    }

    // Horizontal rule
    if (/^\s*([-*_]){3,}\s*$/.test(line)) {
      blocks.push(<hr key={`hr-${i}`} className="my-1.5 border-white/12" />);
      i += 1;
      continue;
    }

    // Headings
    const headingMatch = /^(#{1,3})\s+(.*)$/.exec(line);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const cls =
        level === 1
          ? "mt-1 mb-0.5 text-[1.22em] font-bold text-white"
          : level === 2
            ? "mt-1 mb-0.5 text-[1.12em] font-semibold text-white"
            : "mt-0.5 text-[1.04em] font-semibold text-slate-100";
      blocks.push(
        <div key={`h-${i}`} className={cls}>
          {renderInlineMarkdown(headingMatch[2], `h-${i}`)}
        </div>,
      );
      i += 1;
      continue;
    }

    // Interactive Task Checkbox
    const todoMatch = /^\s*[-*+]\s+\[([ xX])\]\s?(.*)$/.exec(line);
    if (todoMatch) {
      const lineIdx = i;
      const checked = todoMatch[1].toLowerCase() === "x";
      blocks.push(
        <label
          key={`td-${i}`}
          className="flex cursor-pointer items-start gap-1.5 py-0.5 text-slate-100 hover:text-white"
        >
          <input
            type="checkbox"
            checked={checked}
            onChange={() => onToggleCheckbox(lineIdx)}
            className="mt-[3px] h-3.5 w-3.5 shrink-0 accent-emerald-400"
          />
          <span className={checked ? "line-through text-slate-400" : ""}>
            {renderInlineMarkdown(todoMatch[2], `td-${i}`)}
          </span>
        </label>,
      );
      i += 1;
      continue;
    }

    // Blockquote
    const quoteMatch = /^\s*>\s?(.*)$/.exec(line);
    if (quoteMatch) {
      blocks.push(
        <blockquote
          key={`bq-${i}`}
          className="my-1 border-l-2 border-white/25 pl-2 italic text-slate-300"
        >
          {renderInlineMarkdown(quoteMatch[1], `bq-${i}`)}
        </blockquote>,
      );
      i += 1;
      continue;
    }

    // Unordered list item
    const ulMatch = /^\s*[-*+]\s+(.*)$/.exec(line);
    if (ulMatch) {
      blocks.push(
        <div key={`ul-${i}`} className="flex items-start gap-1.5 pl-1 text-slate-100">
          <span className="mt-[6px] h-1 w-1 shrink-0 rounded-full bg-slate-300" />
          <span className="min-w-0 flex-1">{renderInlineMarkdown(ulMatch[1], `ul-${i}`)}</span>
        </div>,
      );
      i += 1;
      continue;
    }

    // Ordered list item
    const olMatch = /^\s*(\d+)\.\s+(.*)$/.exec(line);
    if (olMatch) {
      blocks.push(
        <div key={`ol-${i}`} className="flex items-start gap-1.5 pl-0.5 text-slate-100">
          <span className="shrink-0 font-mono text-[0.9em] text-slate-400">{`${olMatch[1]}.`}</span>
          <span className="min-w-0 flex-1">{renderInlineMarkdown(olMatch[2], `ol-${i}`)}</span>
        </div>,
      );
      i += 1;
      continue;
    }

    // Paragraph line
    blocks.push(
      <p key={`p-${i}`} className="break-words text-slate-100">
        {renderInlineMarkdown(line, `p-${i}`)}
      </p>,
    );
    i += 1;
  }

  return (
    <div
      className={`min-h-0 flex-1 overflow-y-auto px-0.5 ${FONT_SIZE_CLASS[fontSize]}`}
      data-testid="sticky-pad-preview"
    >
      {blocks}
    </div>
  );
}

const FORMAT_BUTTONS: Array<{ action: MarkdownFormatAction; label: string; title: string }> = [
  { action: "bold", label: "B", title: "Bold (**text**)" },
  { action: "italic", label: "I", title: "Italic (*text*)" },
  { action: "heading", label: "H", title: "Heading (## )" },
  { action: "bullet", label: "•", title: "Bullet list (- )" },
  { action: "todo", label: "☐", title: "Checklist (- [ ] )" },
  { action: "code", label: "</>", title: "Inline / block code" },
];

export function VRStickyMarkdownPad({
  widgetId,
  pad,
  deskNotesFallback,
  onUpdatePad,
}: VRStickyMarkdownPadProps) {
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [savingState, setSavingState] = useState<"idle" | "saving" | "saved">(
    pad.updatedAt ? "saved" : "idle",
  );
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  const theme = STICKY_PAD_THEMES[pad.color];
  const stats = countWordsAndChars(pad.content);

  const patchPad = (partial: Partial<StickyPadState>, immediate = false) => {
    const next: StickyPadState = {
      ...pad,
      ...partial,
      updatedAt: new Date().toISOString(),
    };
    setSavingState(immediate ? "saved" : "saving");
    onUpdatePad(widgetId, next, immediate);
    if (!immediate) {
      window.setTimeout(() => setSavingState("saved"), 260);
    }
  };

  const applyFormat = (action: MarkdownFormatAction) => {
    const ta = textareaRef.current;
    const start = ta?.selectionStart ?? pad.content.length;
    const end = ta?.selectionEnd ?? pad.content.length;
    const res = applyMarkdownSnippet(pad.content, start, end, action);
    patchPad({ content: res.value }, false);
    window.requestAnimationFrame(() => {
      if (!textareaRef.current) return;
      textareaRef.current.focus();
      textareaRef.current.setSelectionRange(res.cursorStart, res.cursorEnd);
    });
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(pad.content);
      setCopied(true);
      if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      /* ignore clipboard denial */
    }
  };

  const savedClock = formatSavedTime(pad.updatedAt);

  return (
    <div
      className="flex h-full min-h-0 flex-col gap-1.5"
      data-testid={`sticky-markdown-pad-${widgetId}`}
    >
      {/* Compact Pad Control Bar */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-1 border-b border-white/10 pb-1.5">
        <div className="flex items-center gap-0.5 rounded-lg border border-white/10 bg-black/25 p-0.5">
          {(
            [
              { id: "edit", label: "Edit" },
              { id: "split", label: "Split" },
              { id: "preview", label: "Preview" },
            ] as Array<{ id: StickyPadViewMode; label: string }>
          ).map((mode) => (
            <button
              key={mode.id}
              type="button"
              onClick={() => patchPad({ viewMode: mode.id }, true)}
              data-testid={`sticky-pad-mode-${mode.id}`}
              className={`rounded px-1.5 py-0.5 text-[9.5px] font-medium transition-colors ${
                pad.viewMode === mode.id
                  ? "bg-white/16 text-white"
                  : "text-slate-400 hover:bg-white/8 hover:text-slate-100"
              }`}
            >
              {mode.label}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1">
          {pad.viewMode !== "preview" && (
            <div className="flex items-center gap-0.5">
              {FORMAT_BUTTONS.map((btn) => (
                <button
                  key={btn.action}
                  type="button"
                  title={btn.title}
                  onClick={() => applyFormat(btn.action)}
                  className="rounded px-1 py-0.5 font-mono text-[10px] text-slate-300 hover:bg-white/12 hover:text-white"
                >
                  {btn.label}
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            aria-label="Customize sticky pad"
            title="Customize color, font & actions"
            onClick={() => setSettingsOpen((v) => !v)}
            data-testid={`sticky-pad-settings-btn-${widgetId}`}
            className={`rounded px-1.5 py-0.5 text-[10.5px] ${
              settingsOpen
                ? "bg-white/18 text-white"
                : "text-slate-300 hover:bg-white/10 hover:text-white"
            }`}
          >
            ⚙
          </button>
        </div>
      </div>

      {/* Inline Customization Drawer */}
      {settingsOpen && (
        <div
          className="flex shrink-0 flex-col gap-2 rounded-xl border border-white/12 bg-black/35 p-2 text-[10.5px]"
          data-testid={`sticky-pad-settings-${widgetId}`}
        >
          <div className="flex items-center gap-1.5">
            <span className="shrink-0 text-slate-400">Title</span>
            <input
              type="text"
              value={pad.title}
              maxLength={40}
              onChange={(e) => patchPad({ title: e.target.value }, false)}
              onBlur={() => onUpdatePad(widgetId, { ...pad, updatedAt: new Date().toISOString() }, true)}
              placeholder="Quick Notes"
              data-testid={`sticky-pad-title-input-${widgetId}`}
              className="min-w-0 flex-1 rounded border border-white/12 bg-white/[0.06] px-1.5 py-0.5 text-[10.5px] text-slate-100 outline-none focus:border-sky-400/50"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1">
              {STICKY_PAD_COLOR_LIST.map((swatch) => (
                <button
                  key={swatch.id}
                  type="button"
                  title={swatch.label}
                  aria-label={`Color ${swatch.label}`}
                  onClick={() => patchPad({ color: swatch.id }, true)}
                  data-testid={`sticky-pad-color-${swatch.id}`}
                  className={`h-4 w-4 rounded-full ${swatch.swatchClass} ${
                    pad.color === swatch.id ? "ring-2 ring-white ring-offset-1 ring-offset-slate-900" : "opacity-75 hover:opacity-100"
                  }`}
                />
              ))}
            </div>
            <div className="flex items-center gap-0.5 rounded border border-white/10 bg-white/[0.04] p-0.5">
              {(["sm", "md", "lg"] as StickyPadFontSize[]).map((sz) => (
                <button
                  key={sz}
                  type="button"
                  onClick={() => patchPad({ fontSize: sz }, true)}
                  data-testid={`sticky-pad-font-${sz}`}
                  className={`rounded px-1.5 py-0.5 text-[9.5px] font-semibold uppercase ${
                    pad.fontSize === sz ? "bg-white/20 text-white" : "text-slate-400 hover:text-white"
                  }`}
                >
                  {sz === "sm" ? "S" : sz === "md" ? "M" : "L"}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => void handleCopy()}
              className="rounded border border-white/12 bg-white/[0.06] px-2 py-0.5 text-[10px] text-slate-200 hover:bg-white/12"
            >
              {copied ? "Copied!" : "Copy MD"}
            </button>
            {deskNotesFallback.trim() && (
              <button
                type="button"
                onClick={() => {
                  const merged = pad.content.trim()
                    ? `${pad.content.trimEnd()}\n\n${deskNotesFallback.trim()}`
                    : deskNotesFallback.trim();
                  patchPad({ content: merged }, true);
                  setSettingsOpen(false);
                }}
                className="rounded border border-sky-400/35 bg-sky-500/15 px-2 py-0.5 text-[10px] text-sky-100 hover:bg-sky-500/25"
              >
                Import Desk Note
              </button>
            )}
            <button
              type="button"
              onClick={() => {
                patchPad({ content: "" }, true);
                setSettingsOpen(false);
              }}
              className="ml-auto rounded border border-rose-400/30 bg-rose-500/10 px-2 py-0.5 text-[10px] text-rose-200 hover:bg-rose-500/20"
            >
              Clear
            </button>
          </div>
        </div>
      )}

      {/* Editor / Split / Preview Body */}
      <div
        className={`min-h-0 flex-1 ${
          pad.viewMode === "split" ? "grid grid-cols-2 gap-2" : "flex flex-col"
        }`}
      >
        {pad.viewMode !== "preview" && (
          <textarea
            ref={textareaRef}
            value={pad.content}
            onChange={(e) => patchPad({ content: e.target.value }, false)}
            onBlur={() => onUpdatePad(widgetId, { ...pad, updatedAt: new Date().toISOString() }, true)}
            placeholder={"# Quick Notes\n- [ ] Idea 1\n- **Bold** & `code` supported\nAuto-saved locally."}
            spellCheck={false}
            data-testid={`sticky-pad-textarea-${widgetId}`}
            className={`min-h-0 w-full flex-1 resize-none rounded-lg bg-black/18 p-2 font-mono text-slate-100 placeholder:text-slate-400/60 outline-none focus:bg-black/28 ${FONT_SIZE_CLASS[pad.fontSize]} ${
              pad.viewMode === "split" ? "border border-white/10" : ""
            }`}
          />
        )}
        {pad.viewMode !== "edit" && (
          <div
            className={`flex min-h-0 flex-1 flex-col overflow-hidden ${
              pad.viewMode === "split" ? "rounded-lg border border-white/10 bg-black/16 p-2" : "px-0.5"
            }`}
          >
            <SafeMarkdownView
              content={pad.content}
              fontSize={pad.fontSize}
              onToggleCheckbox={(lineIdx) =>
                patchPad({ content: toggleMarkdownCheckboxAtLine(pad.content, lineIdx) }, true)
              }
            />
          </div>
        )}
      </div>

      {/* Footer: Word Count & Local Auto-Save Status */}
      <div className="flex shrink-0 items-center justify-between border-t border-white/10 pt-1 font-mono text-[9.5px] tabular-nums text-slate-400">
        <span>{`${stats.words}w · ${stats.chars}c`}</span>
        <span className={`flex items-center gap-1 ${theme.accentTextClass}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${theme.dotClass}`} />
          {savingState === "saving"
            ? "Saving…"
            : savedClock
              ? `Saved ${savedClock}`
              : "Auto-save local"}
        </span>
      </div>
    </div>
  );
}
