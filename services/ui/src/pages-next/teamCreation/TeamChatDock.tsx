// ── Persistent chat dock (present in ALL 5 phases of the ONE wizard workflow) ──
// recruit → propose → orchestrate → trial → activate. Moved VERBATIM out of
// TeamCreation.tsx (TD-0092; whitespace-only re-indent). PRESENTATIONAL: every
// value arrives as a prop; the durable draft state stays in `DraftState`. The chat
// ORCHESTRATION (the /chat SSE turn, analysis dispatch, auto-propose, and the
// analysisFlash / changedAnalysisFields / undoTurnId writes) stays in the HOST —
// this dock only RENDERS the transcript + invokes the host callbacks passed here
// (INV-1: 0 useState/useReducer/dispatch for durable data; the only thing it toggles
// is the transient drawer-open flag via the host's setter). No op-chain editor lives
// here — just the shared ChatThread (INV-2).
import type { Dispatch, SetStateAction } from 'react';
import { FormattedMessage, useIntl } from 'react-intl';
import { MessageSquare, Sparkles, X, RotateCcw, Pencil } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ChatThread, type ChatThreadMessage } from '@/components/chat';
import type { Analysis, Phase } from './draftReducer';

export interface TeamChatDockProps {
  /** The backend session. The dock renders only once one exists (host-gated); still
   *  read here for the ChatThread `disabled` guard (kept verbatim). */
  sessionId: string | null;
  /** Whether the corner drawer is expanded (the FAB shows when this is false). */
  chatDockOpen: boolean;
  /** Toggle the drawer open/closed — the ONLY state this dock mutates, and it is
   *  transient UI (not durable draft data), so INV-1 holds. */
  setChatDockOpen: Dispatch<SetStateAction<boolean>>;
  /** Current wizard phase — drives the phase-aware subtitle + the recruit-only footer. */
  phase: Phase;
  /** A faint status line naming the grounded tool the last turn called (or ''). */
  chatToolNote: string;
  /** The durable chat transcript (hydrated from the backend; the host owns writes). */
  chatMessages: ChatThreadMessage[];
  /** In-flight flag for the current chat turn (single-flights the composer). */
  chatPending: boolean;
  /** An open conversational interview question + its answer chips (or null). */
  askUser: { question: string; options: string[]; turn_id: string } | null;
  /** Suggestion / clarification chips for the composer. */
  chatSuggestions: string[];
  /** Current analysis — only `clarification_needed` is read (recruit fallback chips). */
  analysis: Analysis | null;
  /** The analysis sub-sections a chat refine just changed (drives the recruit footer). */
  changedAnalysisFields: string[];
  /** turn_id of the last analysis-changing turn → drives the one-tap undo (or null). */
  undoTurnId: string | null;
  /** Send one chat turn — the host owns the /chat SSE orchestration (INV-1). */
  handleChatSend: (text: string) => void;
  /** Scroll the analysis card into view + re-flash it (host handler). */
  scrollToChangedAnalysis: () => void;
  /** Undo the last analysis-changing chat turn (host handler; restores the snapshot). */
  handleChatUndo: () => Promise<void>;
}

export function TeamChatDock({
  sessionId,
  chatDockOpen,
  setChatDockOpen,
  phase,
  chatToolNote,
  chatMessages,
  chatPending,
  askUser,
  chatSuggestions,
  analysis,
  changedAnalysisFields,
  undoTurnId,
  handleChatSend,
  scrollToChangedAnalysis,
  handleChatUndo,
}: TeamChatDockProps) {
  const intl = useIntl();
  return (
    <>
      {/* Floating launcher (FAB) — shown when the drawer is collapsed. Opens the
          corner chat without ever reserving layout width. */}
      {!chatDockOpen && (
        <Button
          size="icon"
          data-testid="chat-dock-fab"
          aria-expanded={false}
          aria-controls="team-creation-chat-drawer"
          aria-label={intl.formatMessage({ id: 'team_creation.chat.dock_open_fab', defaultMessage: 'Mở trò chuyện với trợ lý AI' })}
          onClick={() => setChatDockOpen(true)}
          className="fixed bottom-4 right-4 z-40 h-12 w-12 rounded-full shadow-2 print:hidden"
        >
          <MessageSquare className="h-5 w-5" strokeWidth={1.75} aria-hidden />
        </Button>
      )}
      {/* The drawer itself — a bounded overlay anchored to the bottom-right. Width
          is capped so it never exceeds the viewport on small screens
          (min(calc(100vw-2rem), 26rem)); height is bounded to the viewport. */}
      {/* The drawer stays MOUNTED while collapsed (preserves the `chat-dock`
          testid + a11y target) but is fully removed from view with the `hidden`
          utility. Note: we toggle `hidden` vs `flex` in the className rather than
          the HTML `hidden` attribute — a Tailwind display utility (`flex`) would
          otherwise win over the UA `[hidden]{display:none}` rule and leak the
          drawer. When closed, no layout/flex utility is applied, so `hidden`
          (display:none) holds. */}
      <aside
        id="team-creation-chat-drawer"
        data-testid="chat-dock"
        data-open={chatDockOpen ? 'true' : 'false'}
        aria-label={intl.formatMessage({ id: 'team_creation.chat.title', defaultMessage: 'Trò chuyện với trợ lý AI' })}
        className={
          chatDockOpen
            ? 'fixed bottom-4 right-4 z-40 w-[min(calc(100vw-2rem),26rem)] max-h-[min(80vh,40rem)] flex flex-col rounded-lg border border-line-soft bg-paper shadow-2 print:hidden'
            : 'hidden'
        }
      >
        <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-line-soft shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <Sparkles className="h-4 w-4 text-accent shrink-0" strokeWidth={1.75} aria-hidden />
            <div className="min-w-0">
              <h4 className="text-xs font-semibold uppercase text-muted-foreground truncate">
                <FormattedMessage id="team_creation.chat.title" defaultMessage="Trò chuyện với trợ lý AI" />
              </h4>
              {/* Phase-aware subtitle so the user knows what the assistant acts on now. */}
              <p className="text-[11px] text-muted-foreground truncate" data-testid="chat-dock-phase-hint">
                <FormattedMessage id={`team_creation.chat.dock_hint.${phase}`} />
              </p>
            </div>
          </div>
          <Button
            size="icon"
            variant="ghost"
            className="h-7 w-7 shrink-0"
            data-testid="chat-dock-toggle"
            aria-expanded={chatDockOpen}
            aria-label={intl.formatMessage({ id: 'team_creation.chat.dock_collapse', defaultMessage: 'Thu gọn trò chuyện' })}
            onClick={() => setChatDockOpen(false)}
          >
            <X className="h-4 w-4" />
          </Button>
        </div>
        {chatDockOpen && (
          <div className="p-4 space-y-2 overflow-y-auto">
            {chatToolNote && (
              <p className="text-xs text-muted-foreground italic" aria-live="polite">{chatToolNote}</p>
            )}
            <ChatThread
              messages={chatMessages}
              pending={chatPending && !(chatMessages.length > 0 && chatMessages[chatMessages.length - 1].role === 'assistant' && !!chatMessages[chatMessages.length - 1].streaming)}
              disabled={!sessionId || chatPending}
              suggestedReplies={
                // W2.5 T-2.5.1: an open interview question's choices take over the
                // chip rail (click-to-answer); the answer is sent as the next /chat
                // message. Otherwise the W1 suggestion/clarification chips apply.
                askUser?.options.length
                  ? askUser.options
                  : chatSuggestions.length > 0
                    ? chatSuggestions
                    : (phase === 'recruit' ? (analysis?.clarification_needed ?? []) : [])
              }
              onSend={handleChatSend}
              emptyHint={intl.formatMessage({ id: 'team_creation.chat.empty_hint', defaultMessage: 'Hỏi trợ lý về đội hình, nguồn dữ liệu, hoặc yêu cầu chỉnh sửa phân tích — ví dụ: “đổi báo cáo sang Excel”.' })}
            />
            {/* W2.5 T-2.5.1: the conversational interview question. Rendered as a
                distinct bubble UNDER the thread so it reads as "the AI is asking
                you"; the answer chips live on the ChatThread composer above, and a
                free-text answer also works (it's just the next /chat message). */}
            {askUser && (
              <div
                data-testid="ask-user-question"
                role="status"
                aria-live="polite"
                className="rounded-lg border border-accent/30 bg-accent-soft px-3 py-2"
              >
                <p className="text-[11px] font-medium uppercase tracking-wide text-accent inline-flex items-center gap-1">
                  <Sparkles className="h-3 w-3" strokeWidth={2} aria-hidden />
                  <FormattedMessage id="team_creation.conversational.question_label" defaultMessage="Trợ lý hỏi" />
                </p>
                <p className="mt-1 text-sm text-ink whitespace-pre-wrap">{askUser.question}</p>
                {askUser.options.length === 0 && (
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    <FormattedMessage
                      id="team_creation.conversational.answer_hint"
                      defaultMessage="Trả lời ngay trong ô chat bên dưới."
                    />
                  </p>
                )}
              </div>
            )}
            {/* W2 T-2.3: click-to-scroll footer pointing at what the refine changed. */}
            {changedAnalysisFields.length > 0 && !chatPending && phase === 'recruit' && (
              <button
                type="button"
                data-testid="analysis-updated-footer"
                onClick={scrollToChangedAnalysis}
                className="text-xs text-status-warn-text inline-flex items-center gap-1 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
              >
                <Pencil className="h-3 w-3" aria-hidden />
                <FormattedMessage
                  id="team_creation.analysis.updated_footer"
                  defaultMessage="Đã cập nhật {n} mục — bấm để xem"
                  values={{ n: changedAnalysisFields.length }}
                />
              </button>
            )}
            {undoTurnId && !chatPending && (
              <Button size="sm" variant="ghost" onClick={handleChatUndo}>
                <RotateCcw className="h-3.5 w-3.5 mr-1" strokeWidth={1.75} aria-hidden />
                <FormattedMessage id="team_creation.chat.undo" defaultMessage="Hoàn tác thay đổi vừa rồi" />
              </Button>
            )}
          </div>
        )}
      </aside>
    </>
  );
}
