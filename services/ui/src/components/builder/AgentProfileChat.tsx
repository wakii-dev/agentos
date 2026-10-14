import { useEffect, useRef } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { Send, ClipboardList, HelpCircle, OctagonX, Lightbulb, AlertTriangle, XCircle, CheckCircle2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import type { SpecDiff } from '@/types/api';

// A chat turn may carry a re-proposal (diff + pending directive) the user must
// approve/discard — so an agent edit is reviewable, never a silent no-op.
// Status indicator for an assistant turn — rendered as a lucide icon (ui-design-language §13),
// never an emoji prefix in the text string.
export type ChatKind = 'proposed' | 'clarify' | 'error' | 'not_applicable' | 'failed' | 'done';

export interface ChatMsg {
  role: 'user' | 'assistant';
  text: string;
  kind?: ChatKind;
  /** Optional secondary hint line (e.g. a suggested alternative) shown under the text. */
  hint?: string;
  proposal?: { directiveId: string; diff: SpecDiff; resolved?: 'approved' | 'discarded' };
}

// Maps an assistant status to its icon + semantic color token.
const CHAT_KIND_ICON: Record<ChatKind, { Icon: typeof ClipboardList; cls: string }> = {
  proposed: { Icon: ClipboardList, cls: 'text-accent' },
  clarify: { Icon: HelpCircle, cls: 'text-status-info' },
  error: { Icon: OctagonX, cls: 'text-status-err' },
  not_applicable: { Icon: AlertTriangle, cls: 'text-status-warn' },
  failed: { Icon: XCircle, cls: 'text-status-err' },
  done: { Icon: CheckCircle2, cls: 'text-status-ok' },
};

function SpecDiffView({ diff }: { diff: SpecDiff }) {
  // Use the status COLOR tokens (readable on bg-paper), NOT the *-ink tokens which are
  // pure white (meant as text ON a colored badge bg) → invisible on a light surface.
  const rows = [
    ...diff.added.map((p) => ({ sym: '+', cls: 'text-status-ok', path: p })),
    ...diff.removed.map((p) => ({ sym: '−', cls: 'text-status-err', path: p })),
    ...diff.changed.map((c) => ({ sym: '~', cls: 'text-accent', path: c.path })),
  ];
  if (rows.length === 0) return null;
  return (
    <div className="rounded-md bg-paper p-2 text-xs font-mono space-y-0.5 border border-line-soft">
      {rows.map((r, i) => (
        <div key={i} className={r.cls}><span className="inline-block w-3">{r.sym}</span>{r.path}</div>
      ))}
    </div>
  );
}

interface AgentProfileChatProps {
  /** Chat transcript (owned by the container so it survives tab switches). */
  messages: ChatMsg[];
  /** Current input value (controlled by the container). */
  input: string;
  /** A request is in flight — disables the input + actions. */
  sending: boolean;
  onInputChange: (value: string) => void;
  onSend: () => void;
  onApprove: (msgIdx: number, directiveId: string) => void;
  onDiscard: (msgIdx: number) => void;
}

/**
 * Presentational chat surface for the agent "Chỉnh sửa bằng chỉ thị" section.
 * State + the edit/approve/discard orchestration live in the container
 * (AgentProfilePanel) so the transcript survives a Đặc tả ↔ Hồ sơ tab switch
 * (Radix TabsContent unmounts the inactive tab). This component only renders the
 * transcript + input and owns the purely-visual auto-scroll concern.
 */
export function AgentProfileChat({ messages, input, sending, onInputChange, onSend, onApprove, onDiscard }: AgentProfileChatProps) {
  const intl = useIntl();
  const chatEndRef = useRef<HTMLDivElement>(null);

  // Auto-scroll chat
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  return (
    <div className="border-t border-line-soft pt-3 mt-auto">
      <h4 className="text-xs font-semibold uppercase text-muted-foreground mb-2">
        <FormattedMessage id="agent_profile.chat.title" defaultMessage="Chỉnh sửa bằng chỉ thị" />
      </h4>

      {/* Chat messages */}
      {messages.length > 0 && (
        <div className="space-y-2 mb-3 max-h-40 overflow-y-auto">
          {messages.map((msg, i) => {
            const kindMeta = msg.kind ? CHAT_KIND_ICON[msg.kind] : null;
            const KindIcon = kindMeta?.Icon;
            return (
            <div key={i} className={`text-sm rounded-lg px-3 py-2 ${msg.role === 'user' ? 'bg-accent-soft text-ink ml-8' : 'bg-paper-2 text-ink mr-8'}`}>
              <div className="flex items-start gap-1.5">
                {KindIcon && <KindIcon className={`h-4 w-4 mt-0.5 shrink-0 ${kindMeta!.cls}`} strokeWidth={1.75} aria-hidden />}
                <span className="whitespace-pre-wrap">{msg.text}</span>
              </div>
              {msg.hint && (
                <div className="mt-1 flex items-start gap-1.5 text-muted-foreground">
                  <Lightbulb className="h-4 w-4 mt-0.5 shrink-0 text-status-warn" strokeWidth={1.75} aria-hidden />
                  <span className="whitespace-pre-wrap">{msg.hint}</span>
                </div>
              )}
              {msg.proposal && (
                <div className="mt-2 space-y-2">
                  <SpecDiffView diff={msg.proposal.diff} />
                  {!msg.proposal.resolved ? (
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => onApprove(i, msg.proposal!.directiveId)} disabled={sending}>
                        <FormattedMessage id="agent_profile.chat.approve" defaultMessage="Duyệt" />
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => onDiscard(i)} disabled={sending}>
                        <FormattedMessage id="agent_profile.chat.discard" defaultMessage="Bỏ" />
                      </Button>
                    </div>
                  ) : (
                    <div className="text-xs text-muted-foreground flex items-center gap-1">
                      {msg.proposal.resolved === 'approved'
                        ? <><CheckCircle2 className="h-3.5 w-3.5 text-status-ok" strokeWidth={1.75} aria-hidden /><FormattedMessage id="agent_profile.chat.approved_tag" defaultMessage="Đã duyệt" /></>
                        : <FormattedMessage id="agent_profile.chat.discarded_tag" defaultMessage="Đã bỏ" />}
                    </div>
                  )}
                </div>
              )}
            </div>
            );
          })}
          <div ref={chatEndRef} />
        </div>
      )}

      {/* Input */}
      <div className="flex gap-2">
        <Input
          className="flex-1"
          placeholder={intl.formatMessage({ id: 'agent_profile.chat.placeholder', defaultMessage: 'Ví dụ: "Thêm bước verify file sau khi tải"' })}
          value={input}
          onChange={(e) => onInputChange(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !sending) onSend(); }}
          disabled={sending}
        />
        <Button size="icon" variant="default" onClick={onSend} disabled={!input.trim() || sending} aria-label="Gửi">
          <Send size={16} strokeWidth={1.5} />
        </Button>
      </div>
    </div>
  );
}
