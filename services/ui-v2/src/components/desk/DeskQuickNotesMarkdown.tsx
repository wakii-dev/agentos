import { Fragment, type ReactNode } from "react";

function sanitizeMarkdownHref(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "https:" || parsed.protocol === "http:" || parsed.protocol === "mailto:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let idx = 0;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    const key = `${keyPrefix}-${idx++}`;

    if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push(
        <strong key={key} className="font-semibold text-white">
          {token.slice(2, -2)}
        </strong>,
      );
    } else if (token.startsWith("*") && token.endsWith("*")) {
      nodes.push(
        <em key={key} className="italic text-slate-200">
          {token.slice(1, -1)}
        </em>,
      );
    } else if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push(
        <code
          key={key}
          className="rounded bg-white/10 px-1 py-0.5 font-mono text-[11px] text-sky-200"
        >
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("[")) {
      const splitIdx = token.indexOf("](");
      const label = token.slice(1, splitIdx);
      const rawUrl = token.slice(splitIdx + 2, -1);
      const safeHref = sanitizeMarkdownHref(rawUrl);
      if (safeHref) {
        nodes.push(
          <a
            key={key}
            href={safeHref}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sky-300 underline decoration-sky-400/50 underline-offset-2 hover:text-sky-200"
          >
            {label}
          </a>,
        );
      } else {
        nodes.push(label);
      }
    }
    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

export function DeskQuickNotesMarkdown({
  content,
  emptyLabel,
}: {
  content: string;
  emptyLabel: string;
}) {
  if (!content.trim()) {
    return (
      <div
        className="flex min-h-[120px] flex-1 items-center justify-center rounded-xl border border-white/10 bg-white/[0.03] p-3 text-xs text-slate-500"
        data-testid="desk-os-notes-preview"
      >
        {emptyLabel}
      </div>
    );
  }

  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Fenced code block
    if (line.trimStart().startsWith("```")) {
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trimStart().startsWith("```")) {
        codeLines.push(lines[i]);
        i += 1;
      }
      i += 1;
      blocks.push(
        <pre
          key={`code-${i}`}
          className="overflow-x-auto rounded-lg border border-white/10 bg-black/40 p-2 font-mono text-[11px] leading-relaxed text-sky-100"
        >
          <code>{codeLines.join("\n")}</code>
        </pre>,
      );
      continue;
    }

    // Blank line
    if (!line.trim()) {
      i += 1;
      continue;
    }

    // Heading
    const headingMatch = /^(#{1,3})\s+(.*)$/.exec(line);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const cls =
        level === 1
          ? "text-sm font-semibold text-white"
          : level === 2
            ? "text-[13px] font-semibold text-slate-100"
            : "text-xs font-semibold text-slate-200";
      blocks.push(
        <div key={`h-${i}`} className={cls}>
          {renderInline(headingMatch[2], `h-${i}`)}
        </div>,
      );
      i += 1;
      continue;
    }

    // Blockquote
    if (line.trimStart().startsWith("> ")) {
      blocks.push(
        <blockquote
          key={`q-${i}`}
          className="border-l-2 border-sky-400/50 pl-2.5 text-xs italic text-slate-300"
        >
          {renderInline(line.trimStart().slice(2), `q-${i}`)}
        </blockquote>,
      );
      i += 1;
      continue;
    }

    // Bullet / checklist group
    if (/^\s*[-*]\s+/.test(line)) {
      const items: ReactNode[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        const raw = lines[i].replace(/^\s*[-*]\s+/, "");
        const checkMatch = /^\[([ xX])\]\s*(.*)$/.exec(raw);
        if (checkMatch) {
          const checked = checkMatch[1].toLowerCase() === "x";
          items.push(
            <li key={`li-${i}`} className="flex items-start gap-2 text-xs text-slate-200">
              <span
                className={`mt-0.5 inline-flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded border text-[9px] ${
                  checked
                    ? "border-sky-400/70 bg-sky-500/25 text-sky-100"
                    : "border-white/25 bg-transparent text-transparent"
                }`}
                aria-hidden="true"
              >
                {checked ? "✓" : "·"}
              </span>
              <span className={checked ? "text-slate-500 line-through" : ""}>
                {renderInline(checkMatch[2], `chk-${i}`)}
              </span>
            </li>,
          );
        } else {
          items.push(
            <li key={`li-${i}`} className="flex items-start gap-2 text-xs text-slate-200">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-400" aria-hidden="true" />
              <span>{renderInline(raw, `bl-${i}`)}</span>
            </li>,
          );
        }
        i += 1;
      }
      blocks.push(
        <ul key={`ul-${i}`} className="space-y-1 pl-0.5">
          {items}
        </ul>,
      );
      continue;
    }

    // Paragraph
    blocks.push(
      <p key={`p-${i}`} className="text-xs leading-relaxed text-slate-200">
        {renderInline(line, `p-${i}`)}
      </p>,
    );
    i += 1;
  }

  return (
    <div
      className="min-h-[120px] flex-1 space-y-2 overflow-y-auto rounded-xl border border-white/10 bg-white/[0.03] p-2.5"
      data-testid="desk-os-notes-preview"
    >
      {blocks.map((block, idx) => (
        <Fragment key={idx}>{block}</Fragment>
      ))}
    </div>
  );
}
