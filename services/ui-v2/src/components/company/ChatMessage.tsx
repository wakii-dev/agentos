// Copy người dùng đi qua defineMessages; label dữ liệu để nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import type { PendingGate } from "@/lib/companyTypes";
import { GateApproveModal } from "@/components/company/GateApproveModal";
import type { GateDeliveryState } from "@/components/company/GatesBar";
import type { Msg } from "@/components/company/SessionPanel";

const msgs = defineMessages({
  specDetails: { id: "shell.chat.spec-details", defaultMessage: "Chi tiết spec", description: "Mở xem spec của task trong dòng chat" },
  gateSent: { id: "shell.chat.gate-sent", defaultMessage: "Đã gửi lệnh duyệt — chờ xác nhận", description: "Trạng thái đã gửi duyệt gate ngay trong chat" },
  gateRelayed: { id: "shell.chat.gate-relayed", defaultMessage: "⏳ đã chuyển coordinator — chờ đóng", description: "Trạng thái gate đã relay coordinator ngay trong chat" },
  gatePortalNote: { id: "shell.chat.gate-portal-note", defaultMessage: "Duyệt gate ngay tại thẻ Cần bạn bên dưới trong phòng chat", description: "Ghi chú duyệt gate ngay trong thẻ Cần bạn ở phòng chat khi không khớp trực tiếp" },
  gateNotePh: { id: "shell.chat.gate-note-ph", defaultMessage: "Ghi chú lý do (tuỳ chọn)…", description: "Placeholder ghi chú tuỳ chọn khi từ chối hoặc yêu cầu sửa gate trong chat" },
  gateNoteSend: { id: "shell.chat.gate-note-send", defaultMessage: "Gửi", description: "Nút gửi quyết định gate kèm ghi chú" },
  gateNoteSkip: { id: "shell.chat.gate-note-skip", defaultMessage: "Bỏ qua ghi chú", description: "Nút gửi quyết định gate không cần ghi chú" },
  gateNoteCancel: { id: "shell.chat.gate-note-cancel", defaultMessage: "Huỷ", description: "Nút huỷ nhập ghi chú gate" },
  tagPhase: { id: "shell.chat.gate-tag-phase", defaultMessage: "Phase", description: "Nhãn gate cấp phase trong chat" },
  tagTask: { id: "shell.chat.gate-tag-task", defaultMessage: "Task", description: "Nhãn gate cấp task trong chat" },
  taskRetry: { id: "shell.chat.task-retry", defaultMessage: "Thử lại", description: "Nút thử lại task lỗi từ dòng chat" },
  forwardTeam: { id: "shell.chat.forward-team", defaultMessage: "Chuyển Team", description: "Nút chuyển tin nhắn sang khung chat Team" },
  askBa: { id: "shell.chat.ask-ba", defaultMessage: "Hỏi BA", description: "Nút gửi câu hỏi gate sang cho BA" },
  quoteMsg: { id: "shell.chat.quote-msg", defaultMessage: "Trích dẫn", description: "Nút trích dẫn tin nhắn vào khung soạn thảo" },
});

/**
 * Chat message templates (B duyệt list 2026-12-22 — phase 1):
 * - gate:  bot trình plan (bắt đầu [PLAN]…) → card viền vàng, nút duyệt Phase sau
 * - error: bot báo lỗi (API Error/Traceback) → card đỏ
 * - text:  mặc định — markdown-lite v2 (B 2026-12-22: dễ đọc hơn — đoạn văn,
 *          bullet, numbered list, heading, **bold**, quote, hr, code fence)
 */

export function classify(text: string): Msg["kind"] {
  if (/^\[PLAN\]/.test(text.trim()) || /plan gate/i.test(text)) return "gate";
  if (/API Error|Traceback|error code|\bfailed\b/i.test(text) && text.length < 800) return "error";
  return "text";
}

function isSafeUrl(url: string): boolean {
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:" || parsed.protocol === "mailto:";
  } catch {
    return false;
  }
}

// ── inline: `code` / [link](url) / ***bi*** / **bold** / ~~strike~~ / *em* ──
const INLINE_RE =
  /(`[^`\n]+`|\[[^\]]+\]\([^)\s]+\)|\*\*\*[^*\n]+\*\*\*|\*\*[^*\n]+\*\*|__[^_\n]+__|~~[^~\n]+~~|\*[^*\s][^*\n]*\*|\*[^*\s]\*|(?<![A-Za-z0-9])_[^_\s][^_\n]*_(?![A-Za-z0-9]))/g;

function renderInline(text: string, keyBase: string): React.ReactNode[] {
  const segs = text.split(INLINE_RE);
  return segs.map((s, i) => {
    const k = `${keyBase}-${i}`;
    if (!s) return null;
    if (s.startsWith("`") && s.endsWith("`") && s.length >= 2) {
      return <code key={k} className="bbgo-inline-code">{s.slice(1, -1)}</code>;
    }
    if (s.startsWith("[")) {
      const lm = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(s);
      if (lm && isSafeUrl(lm[2])) {
        return (
          <a key={k} href={lm[2]} target="_blank" rel="noopener noreferrer"
             className="underline underline-offset-2 opacity-90 hover:opacity-100"
             style={{ color: "#38bdf8" }}>
            {lm[1]}
          </a>
        );
      }
    }
    if (s.startsWith("***") && s.endsWith("***") && s.length > 6) {
      return <strong key={k} className="bbgo-md-strong"><em>{renderInline(s.slice(3, -3), k)}</em></strong>;
    }
    if ((s.startsWith("**") && s.endsWith("**") && s.length > 4) || (s.startsWith("__") && s.endsWith("__") && s.length > 4)) {
      return <strong key={k} className="bbgo-md-strong">{renderInline(s.slice(2, -2), k)}</strong>;
    }
    if (s.startsWith("~~") && s.endsWith("~~") && s.length > 4) {
      return <del key={k} className="opacity-70">{renderInline(s.slice(2, -2), k)}</del>;
    }
    if ((s.startsWith("*") && s.endsWith("*") && s.length > 2) || (s.startsWith("_") && s.endsWith("_") && s.length > 2)) {
      return <em key={k} className="italic">{renderInline(s.slice(1, -1), k)}</em>;
    }
    return <span key={k}>{s}</span>;
  });
}

// ── block parser: fence / heading / table / task / ul / ol / quote / hr / p ─
type Align = "left" | "center" | "right";
type Block =
  | { t: "code"; lang: string; body: string }
  | { t: "h"; level: number; body: string }
  | { t: "table"; headers: string[]; aligns: Align[]; rows: string[][] }
  | { t: "task"; items: { done: boolean; text: string }[] }
  | { t: "ul"; items: { text: string; indent: number }[] }
  | { t: "ol"; items: { text: string; indent: number }[] }
  | { t: "quote"; body: string }
  | { t: "hr" }
  | { t: "p"; body: string };

function splitTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((c) => c.trim());
}

function isTableSeparator(line: string): Align[] | null {
  const trimmed = line.trim();
  if (!trimmed.includes("|") && !trimmed.includes("-")) return null;
  const cells = splitTableRow(trimmed);
  if (cells.length === 0) return null;
  const aligns: Align[] = [];
  for (const c of cells) {
    if (!/^:?-{2,}:?$/.test(c)) return null;
    if (c.startsWith(":") && c.endsWith(":")) aligns.push("center");
    else if (c.endsWith(":")) aligns.push("right");
    else aligns.push("left");
  }
  return aligns;
}

function parseBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  const normalized = text.replace(/\r\n/g, "\n");
  const lines = normalized.split("\n");
  let para: string[] = [];

  const flush = () => {
    if (para.length) {
      blocks.push({ t: "p", body: para.join("\n") });
      para = [];
    }
  };

  for (let i = 0; i < lines.length; i += 1) {
    const raw = lines[i];
    const line = raw.trimEnd();
    const trimmed = line.trim();

    // fenced code block (``` or ~~~)
    const fence = /^(`{3,}|~{3,})([a-zA-Z0-9_+-]*)\s*$/.exec(trimmed);
    if (fence) {
      flush();
      const marker = fence[1];
      const lang = fence[2] || "";
      const bodyLines: string[] = [];
      let j = i + 1;
      while (j < lines.length && !lines[j].trim().startsWith(marker)) {
        bodyLines.push(lines[j]);
        j += 1;
      }
      blocks.push({ t: "code", lang, body: bodyLines.join("\n") });
      i = j;
      continue;
    }

    if (!trimmed) { flush(); continue; }

    // GFM table
    if (trimmed.includes("|") && i + 1 < lines.length) {
      const aligns = isTableSeparator(lines[i + 1]);
      if (aligns) {
        flush();
        const headers = splitTableRow(trimmed);
        const rows: string[][] = [];
        let j = i + 2;
        while (j < lines.length && lines[j].trim().includes("|") && lines[j].trim().length > 0) {
          rows.push(splitTableRow(lines[j]));
          j += 1;
        }
        blocks.push({ t: "table", headers, aligns, rows });
        i = j - 1;
        continue;
      }
    }

    const h = /^(#{1,6})\s+(.*)$/.exec(trimmed);
    if (h) { flush(); blocks.push({ t: "h", level: Math.min(h[1].length, 4), body: h[2] }); continue; }
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) { flush(); blocks.push({ t: "hr" }); continue; }

    const indent = Math.min(3, Math.floor((/^(\s*)/.exec(raw)?.[1].length ?? 0) / 2));

    const task = /^[-*•]\s+\[([ xX])\]\s+(.*)$/.exec(trimmed);
    if (task) {
      flush();
      const item = { done: task[1].toLowerCase() === "x", text: task[2] };
      const last = blocks[blocks.length - 1];
      if (last?.t === "task") last.items.push(item);
      else blocks.push({ t: "task", items: [item] });
      continue;
    }

    const ul = /^[-*•]\s+(.*)$/.exec(trimmed);
    if (ul) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.t === "ul") last.items.push({ text: ul[1], indent });
      else blocks.push({ t: "ul", items: [{ text: ul[1], indent }] });
      continue;
    }

    const ol = /^\d+[.)]\s+(.*)$/.exec(trimmed);
    if (ol) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.t === "ol") last.items.push({ text: ol[1], indent });
      else blocks.push({ t: "ol", items: [{ text: ol[1], indent }] });
      continue;
    }

    const q = /^>\s?(.*)$/.exec(trimmed);
    if (q) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.t === "quote") last.body += `\n${q[1]}`;
      else blocks.push({ t: "quote", body: q[1] });
      continue;
    }

    para.push(line);
  }
  flush();
  return blocks;
}

export function MarkdownText({
  text,
  onToggleChecklist,
  testIdPrefix,
}: {
  text: string;
  onToggleChecklist?: (itemIndex: number) => void;
  testIdPrefix?: string;
}) {
  const blocks = parseBlocks(text);
  const blockChecklistStarts = blocks.reduce<number[]>((acc, _b, idx) => {
    if (idx === 0) {
      acc.push(0);
    } else {
      const prev = blocks[idx - 1];
      acc.push(acc[idx - 1] + (prev.t === "task" ? prev.items.length : 0));
    }
    return acc;
  }, []);
  return (
    <div className="bbgo-md">
      {blocks.map((b, i) => {
        const k = `b${i}`;
        switch (b.t) {
          case "code":
            return (
              <div key={k} className="my-1 overflow-hidden rounded-lg border border-white/10 bg-black/40">
                {b.lang && (
                  <div className="border-b border-white/10 bg-white/5 px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-white/50">
                    {b.lang}
                  </div>
                )}
                <pre className="bbgo-code m-0 overflow-x-auto border-0 bg-transparent p-2.5 whitespace-pre">
                  <code>{b.body}</code>
                </pre>
              </div>
            );
          case "h":
            return <p key={k} className={`bbgo-md-h bbgo-md-h${b.level}`}>{renderInline(b.body, k)}</p>;
          case "table":
            return (
              <div key={k} className="my-1 overflow-x-auto rounded-lg border border-white/10">
                <table className="w-full border-collapse text-left text-xs">
                  <thead className="bg-white/5">
                    <tr>
                      {b.headers.map((h, j) => (
                        <th key={j}
                            className={`border-b border-white/10 px-2.5 py-1.5 font-semibold text-white/90 ${
                              b.aligns[j] === "right" ? "text-right" : b.aligns[j] === "center" ? "text-center" : "text-left"
                            }`}>
                          {renderInline(h, `${k}-h-${j}`)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {b.rows.map((row, r) => (
                      <tr key={r} className="border-b border-white/5 last:border-b-0">
                        {b.headers.map((_, j) => (
                          <td key={j}
                              className={`px-2.5 py-1.5 align-top text-white/80 ${
                                b.aligns[j] === "right" ? "text-right" : b.aligns[j] === "center" ? "text-center" : "text-left"
                              }`}>
                            {renderInline(row[j] ?? "", `${k}-r-${r}-${j}`)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case "task": {
            const blockStartIdx = blockChecklistStarts[i] ?? 0;
            return (
              <ul key={k} className="m-0 flex list-none flex-col gap-1 pl-1">
                {b.items.map((it, j) => {
                  const itemIdx = blockStartIdx + j;
                  if (onToggleChecklist) {
                    return (
                      <li key={j}>
                        <label className="flex cursor-pointer items-start gap-2 rounded px-1 py-0.5 hover:bg-white/[0.06]">
                          <input
                            type="checkbox"
                            checked={it.done}
                            onChange={() => onToggleChecklist(itemIdx)}
                            data-testid={testIdPrefix ? `${testIdPrefix}-check-${itemIdx}` : `chat-msg-check-${itemIdx}`}
                            className="mt-0.5 h-3.5 w-3.5 shrink-0 cursor-pointer accent-sky-400"
                          />
                          <span className={it.done ? "text-slate-400 line-through" : ""}>
                            {renderInline(it.text, `${k}-${j}`)}
                          </span>
                        </label>
                      </li>
                    );
                  }
                  return (
                    <li key={j} className="flex items-start gap-2">
                      <span aria-hidden className="mt-0.5 text-xs" style={{ color: it.done ? "#4ade80" : "rgba(255,255,255,0.4)" }}>
                        {it.done ? "☑" : "☐"}
                      </span>
                      <span className={it.done ? "opacity-75 line-through" : ""}>{renderInline(it.text, `${k}-${j}`)}</span>
                    </li>
                  );
                })}
              </ul>
            );
          }
          case "ul":
            return (
              <ul key={k} className="bbgo-md-ul">
                {b.items.map((it, j) => (
                  <li key={j} className={it.indent === 1 ? "ml-4" : it.indent === 2 ? "ml-8" : it.indent >= 3 ? "ml-12" : ""}>
                    {renderInline(it.text, `${k}-${j}`)}
                  </li>
                ))}
              </ul>
            );
          case "ol":
            return (
              <ol key={k} className="bbgo-md-ol">
                {b.items.map((it, j) => (
                  <li key={j} className={it.indent === 1 ? "ml-4" : it.indent === 2 ? "ml-8" : it.indent >= 3 ? "ml-12" : ""}>
                    {renderInline(it.text, `${k}-${j}`)}
                  </li>
                ))}
              </ol>
            );
          case "quote":
            return <blockquote key={k} className="bbgo-md-quote whitespace-pre-wrap">{renderInline(b.body, k)}</blockquote>;
          case "hr":
            return <hr key={k} className="bbgo-md-hr" />;
          default:
            return <p key={k} className="bbgo-md-p">{renderInline(b.body, k)}</p>;
        }
      })}
    </div>
  );
}

function Md({
  text,
  onToggleChecklist,
  testIdPrefix,
}: {
  text: string;
  onToggleChecklist?: (itemIndex: number) => void;
  testIdPrefix?: string;
}) {
  return <MarkdownText text={text} onToggleChecklist={onToggleChecklist} testIdPrefix={testIdPrefix} />;
}

function shortClock(ts?: string | null): string {
  if (!ts) return "";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function ChatMessage({
  msg,
  botName,
  pendingGate,
  gateSent,
  gateDelivery,
  isTaskFocused,
  onFocusTask,
  onRetryTask,
  onResolveGate,
  onForwardToTeam,
  onForwardGateToBa,
  onQuoteMessage,
  onToggleChecklist,
  checklistTestIdPrefix,
}: {
  msg: Msg;
  botName: string;
  pendingGate?: PendingGate | null;
  gateSent?: boolean;
  gateDelivery?: GateDeliveryState | null;
  isTaskFocused?: boolean;
  onFocusTask?: (taskId: string) => void;
  onRetryTask?: (taskId: string) => void;
  onResolveGate?: (resolution: string, note?: string) => void;
  onForwardToTeam?: (msg: Msg) => void;
  onForwardGateToBa?: (gate: PendingGate) => void;
  onQuoteMessage?: (msg: Msg) => void;
  onToggleChecklist?: (itemIndex: number) => void;
  checklistTestIdPrefix?: string;
}) {
  const [pendingResolution, setPendingResolution] = useState<string | null>(null);

  if (msg.kind === "task-start" && msg.task) {
    const tMeta = msg.task;
    const clock = shortClock(msg.ts);
    return (
      <li
        className={`bbgo-task-divider ${isTaskFocused ? "is-focused" : ""}`}
        data-testid={`chat-task-start-${tMeta.taskId}`}
      >
        <button
          type="button"
          onClick={() => onFocusTask?.(tMeta.taskId)}
          className="bbgo-task-divider-line w-full text-left hover:opacity-90"
        >
          <span className="bbgo-task-divider-badge">TASK</span>
          <span className="bbgo-task-divider-title">{tMeta.title}</span>
          {tMeta.requestedBy && <span className="bbgo-task-divider-meta">· {tMeta.requestedBy}</span>}
          {clock && <span className="bbgo-task-divider-meta font-mono">{clock}</span>}
        </button>
        {tMeta.spec && tMeta.spec !== tMeta.title && (
          <details className="bbgo-task-divider-spec">
            <summary>{t(msgs.specDetails)}</summary>
            <p>{tMeta.spec}</p>
          </details>
        )}
      </li>
    );
  }

  if ((msg.kind === "task-done" || msg.kind === "task-fail") && msg.task) {
    const isFail = msg.kind === "task-fail";
    const tMeta = msg.task;
    const clock = shortClock(msg.ts);
    return (
      <li
        className={`bbgo-msg-card ${isFail ? "bbgo-msg-task-fail" : "bbgo-msg-task-done"} ${isTaskFocused ? "is-focused" : ""}`}
        data-testid={`chat-task-end-${tMeta.taskId}`}
      >
        <div className="bbgo-msg-head">
          <button
            type="button"
            onClick={() => onFocusTask?.(tMeta.taskId)}
            className="flex min-w-0 flex-1 items-center gap-1.5 text-left hover:opacity-90"
          >
            <span className={`bbgo-msg-badge ${isFail ? "bbgo-msg-badge-err" : "bbgo-msg-badge-ok"}`}>
              {isFail ? "FAILED" : "DONE"}
            </span>
            <span className="truncate text-xs font-semibold bbgo-text">{tMeta.title}</span>
          </button>
          {isFail && onRetryTask && (
            <button
              type="button"
              onClick={() => onRetryTask(tMeta.taskId)}
              className="bbgo-task-mini-btn is-accent"
              data-testid={`chat-task-retry-${tMeta.taskId}`}
            >
              {t(msgs.taskRetry)}
            </button>
          )}
          {onForwardToTeam && (
            <button
              type="button"
              onClick={() => onForwardToTeam(msg)}
              className="bbgo-task-mini-btn whitespace-nowrap shrink-0"
              data-testid={`chat-forward-team-task-${tMeta.taskId}`}
            >
              {t(msgs.forwardTeam)}
            </button>
          )}
          {clock && <span className="font-mono text-[10px] bbgo-muted">{clock}</span>}
        </div>
        {(tMeta.lastFailure || tMeta.result) && (
          <div className="bbgo-text text-xs">
            <Md text={tMeta.lastFailure || tMeta.result || ""} />
          </div>
        )}
      </li>
    );
  }

  if (msg.who === "system") {
    const nlIdx = msg.text.indexOf("\n");
    if (nlIdx > 0) {
      const header = msg.text.slice(0, nlIdx).trim();
      const body = msg.text.slice(nlIdx + 1).trim();
      return (
        <li className="bbgo-sys-line">
          <details className="w-full" data-testid="chat-sys-detail">
            <summary className="cursor-pointer select-none hover:opacity-90">
              <span aria-hidden>◦</span> {header}
            </summary>
            {body && (
              <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded border border-white/10 bg-black/25 px-2 py-1.5 font-mono text-[11px] leading-relaxed text-slate-300">
                {body}
              </pre>
            )}
          </details>
        </li>
      );
    }
    return (
      <li className="bbgo-sys-line">
        <span aria-hidden>◦</span> {msg.text}
      </li>
    );
  }

  const kind = msg.kind ?? "text";
  const mine = msg.who === "me";
  const head = (
    <span className={`mr-2 font-mono text-xs text-hud-amber ${mine ? "mr-0 ml-2" : ""}`}>
      {mine ? "you" : botName}
    </span>
  );

  if (kind === "gate") {
    const isRelayed = gateDelivery?.mode === "relayed";
    const opts = pendingGate?.options.length ? pendingGate.options.slice(0, 4) : ["approve", "reject"];
    return (
      <li className="bbgo-msg-card bbgo-msg-gate">
        <div className="bbgo-msg-head">
          <span className="bbgo-msg-badge">GATE</span>
          {pendingGate && (
            <span className="bbgo-gates-tag">
              {pendingGate.ticketId || pendingGate.phase ? t(msgs.tagPhase) : t(msgs.tagTask)}
            </span>
          )}
          {head}
        </div>
        <div className="bbgo-text"><Md text={msg.text} /></div>
        {pendingGate && onResolveGate ? (
          <div className="mt-2 flex flex-col gap-1.5">
            {gateSent ? (
              <span className={`bbgo-gates-opt self-start ${isRelayed ? "is-relayed" : ""}`}>
                {isRelayed ? t(msgs.gateRelayed) : t(msgs.gateSent)}
              </span>
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-1.5">
                  {opts.map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      className="bbgo-gates-btn"
                      data-testid={`chat-gate-btn-${pendingGate.gateId}-${opt}`}
                      onClick={() => setPendingResolution(opt)}
                    >
                      {opt}
                    </button>
                  ))}
                  {onForwardGateToBa && (
                    <button
                      type="button"
                      onClick={() => onForwardGateToBa(pendingGate)}
                      className="bbgo-task-mini-btn whitespace-nowrap shrink-0"
                      data-testid={`chat-gate-ask-ba-${pendingGate.gateId}`}
                    >
                      {t(msgs.askBa)}
                    </button>
                  )}
                </div>
                {pendingResolution && (
                  <GateApproveModal
                    gate={pendingGate}
                    resolution={pendingResolution}
                    onCancel={() => setPendingResolution(null)}
                    onConfirm={async (_gate, resolution, note) => {
                      await Promise.resolve(onResolveGate(resolution, note));
                      setPendingResolution(null);
                    }}
                  />
                )}
              </>
            )}
          </div>
        ) : (
          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-1.5">
            <span className="bbgo-msg-note">{t(msgs.gatePortalNote)}</span>
            {pendingGate && onForwardGateToBa ? (
              <button
                type="button"
                onClick={() => onForwardGateToBa(pendingGate)}
                className="bbgo-task-mini-btn whitespace-nowrap shrink-0"
                data-testid={`chat-gate-ask-ba-${pendingGate.gateId}`}
              >
                {t(msgs.askBa)}
              </button>
            ) : onForwardToTeam ? (
              <button
                type="button"
                onClick={() => onForwardToTeam(msg)}
                className="bbgo-task-mini-btn whitespace-nowrap shrink-0"
              >
                {t(msgs.forwardTeam)}
              </button>
            ) : null}
          </div>
        )}
      </li>
    );
  }
  if (kind === "error") {
    return (
      <li className="bbgo-msg-card bbgo-msg-error">
        <div className="bbgo-msg-head flex items-center justify-between gap-1">
          <div className="flex items-center">
            <span className="bbgo-msg-badge bbgo-msg-badge-err">ERROR</span> {head}
          </div>
          {onForwardToTeam && (
            <button
              type="button"
              onClick={() => onForwardToTeam(msg)}
              className="bbgo-task-mini-btn whitespace-nowrap shrink-0"
              data-testid="chat-forward-team-error"
            >
              {t(msgs.forwardTeam)}
            </button>
          )}
        </div>
        <div className="bbgo-text"><Md text={msg.text} /></div>
      </li>
    );
  }
  return (
    <li className={`bbgo-msg-row group ${mine ? "text-right" : ""}`}>
      {head}
      <span className="bbgo-text">
        <Md text={msg.text} onToggleChecklist={onToggleChecklist} testIdPrefix={checklistTestIdPrefix} />
      </span>
      {(onQuoteMessage || onForwardToTeam) && (
        <div
          className={`mt-1 flex items-center gap-1.5 ${mine ? "justify-end" : "justify-start"} opacity-0 transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100`}
        >
          {onQuoteMessage && (
            <button
              type="button"
              onClick={() => onQuoteMessage(msg)}
              className="rounded border border-white/10 bg-white/[0.04] px-1.5 py-0.5 text-[9.5px] text-slate-300 hover:border-sky-400/40 hover:text-white"
              data-testid="chat-quote-msg"
              title={t(msgs.quoteMsg)}
            >
              {t(msgs.quoteMsg)}
            </button>
          )}
          {onForwardToTeam && (
            <button
              type="button"
              onClick={() => onForwardToTeam(msg)}
              className="rounded border border-white/10 bg-white/[0.04] px-1.5 py-0.5 text-[9.5px] text-slate-300 hover:border-sky-400/40 hover:text-white"
              data-testid="chat-forward-team-msg"
            >
              {t(msgs.forwardTeam)}
            </button>
          )}
        </div>
      )}
    </li>
  );
}
