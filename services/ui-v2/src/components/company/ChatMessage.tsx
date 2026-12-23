// Copy người dùng qua defineMessages ở SessionPanel; label dữ liệu để nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import type { Msg } from "@/components/company/SessionPanel";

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

// ── inline: `code` + **bold** ───────────────────────────────────────────────
function renderInline(text: string, keyBase: string) {
  const segs = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return segs.map((s, i) => {
    const k = `${keyBase}-${i}`;
    if (s.startsWith("`") && s.endsWith("`") && s.length > 2) {
      return <code key={k} className="bbgo-inline-code">{s.slice(1, -1)}</code>;
    }
    if (s.startsWith("**") && s.endsWith("**") && s.length > 4) {
      return <strong key={k} className="bbgo-md-strong">{s.slice(2, -2)}</strong>;
    }
    return <span key={k}>{s}</span>;
  });
}

// ── block parser: fence / heading / bullet / ordered / quote / hr / para ────
type Block =
  | { t: "code"; body: string }
  | { t: "h"; level: number; body: string }
  | { t: "ul"; items: string[] }
  | { t: "ol"; items: string[] }
  | { t: "quote"; body: string }
  | { t: "hr" }
  | { t: "p"; body: string };

function parseBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  const fenceParts = text.split(/```/);
  fenceParts.forEach((part, idx) => {
    if (idx % 2 === 1) {
      blocks.push({ t: "code", body: part.replace(/^[a-zA-Z0-9_-]*\n/, "").trim() });
      return;
    }
    const lines = part.split("\n");
    let para: string[] = [];
    const flush = () => {
      if (para.length) {
        blocks.push({ t: "p", body: para.join("\n") });
        para = [];
      }
    };
    for (const raw of lines) {
      const line = raw.trimEnd();
      const t = line.trim();
      if (!t) { flush(); continue; }
      const h = /^(#{1,4})\s+(.*)$/.exec(t);
      if (h) { flush(); blocks.push({ t: "h", level: h[1].length, body: h[2] }); continue; }
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(t)) { flush(); blocks.push({ t: "hr" }); continue; }
      const ul = /^[-*•]\s+(.*)$/.exec(t);
      if (ul) {
        flush();
        const last = blocks[blocks.length - 1];
        if (last?.t === "ul") last.items.push(ul[1]);
        else blocks.push({ t: "ul", items: [ul[1]] });
        continue;
      }
      const ol = /^\d+[.)]\s+(.*)$/.exec(t);
      if (ol) {
        flush();
        const last = blocks[blocks.length - 1];
        if (last?.t === "ol") last.items.push(ol[1]);
        else blocks.push({ t: "ol", items: [ol[1]] });
        continue;
      }
      const q = /^>\s?(.*)$/.exec(t);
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
  });
  return blocks;
}

function Md({ text }: { text: string }) {
  const blocks = parseBlocks(text);
  return (
    <div className="bbgo-md">
      {blocks.map((b, i) => {
        const k = `b${i}`;
        switch (b.t) {
          case "code":
            return <pre key={k} className="bbgo-code">{b.body}</pre>;
          case "h":
            return <p key={k} className={`bbgo-md-h bbgo-md-h${b.level}`}>{renderInline(b.body, k)}</p>;
          case "ul":
            return (
              <ul key={k} className="bbgo-md-ul">
                {b.items.map((it, j) => <li key={j}>{renderInline(it, `${k}-${j}`)}</li>)}
              </ul>
            );
          case "ol":
            return (
              <ol key={k} className="bbgo-md-ol">
                {b.items.map((it, j) => <li key={j}>{renderInline(it, `${k}-${j}`)}</li>)}
              </ol>
            );
          case "quote":
            return <blockquote key={k} className="bbgo-md-quote">{renderInline(b.body, k)}</blockquote>;
          case "hr":
            return <hr key={k} className="bbgo-md-hr" />;
          default:
            return <p key={k} className="bbgo-md-p">{renderInline(b.body, k)}</p>;
        }
      })}
    </div>
  );
}

export function ChatMessage({ msg, botName }: { msg: Msg; botName: string }) {
  if (msg.who === "system") {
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
    return (
      <li className="bbgo-msg-card bbgo-msg-gate">
        <div className="bbgo-msg-head">
          <span className="bbgo-msg-badge">GATE</span> {head}
        </div>
        <div className="bbgo-text"><Md text={msg.text} /></div>
        <div className="bbgo-msg-note">Duyệt gate qua portal — phase giao việc</div>
      </li>
    );
  }
  if (kind === "error") {
    return (
      <li className="bbgo-msg-card bbgo-msg-error">
        <div className="bbgo-msg-head">
          <span className="bbgo-msg-badge bbgo-msg-badge-err">ERROR</span> {head}
        </div>
        <div className="bbgo-text"><Md text={msg.text} /></div>
      </li>
    );
  }
  return (
    <li className={`bbgo-msg-row ${mine ? "text-right" : ""}`}>
      {head}
      <span className="bbgo-text"><Md text={msg.text} /></span>
    </li>
  );
}
