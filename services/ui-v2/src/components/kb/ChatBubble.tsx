/**
 * Một bóng chat. Dùng cho CẢ tin đã lưu trong DB và lượt đang stream — nhận props
 * thuần (presentational) nên chỉ có MỘT cách hiển thị câu trả lời, không lệch giữa
 * "vừa trả lời" và "mở lại hội thoại".
 */
import { Loader2, ShieldAlert, UserRound } from "lucide-react";
import { cn } from "@/lib/format";
import { isPausedTurn, progressLabel, TIM, verdictLabel } from "@/lib/kbLabels";
import type {
  KbChatCard, KbChatForm, KbCitation, KbClarifyOption, KbConfirmCard, KbNextStepOption,
  KbProgress, KbScopeOption, KbVerdict,
} from "@/lib/kbTypes";
import { Badge } from "@/components/ui";
import { AnswerText } from "@/components/kb/AnswerText";
import { CitationList } from "@/components/kb/CitationList";
import { ClarifyOptions } from "@/components/kb/ClarifyOptions";
import { FeedbackButtons } from "@/components/kb/FeedbackButtons";
import { IntentCards } from "@/components/kb/IntentCards";
import { ScopeOptions } from "@/components/kb/ScopeOptions";
import { TimAvatar } from "@/components/kb/TimAvatar";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  appliesTo: { id: "kb.chat-bubble.applies-to", defaultMessage: "Áp dụng cho: {scope}", description: "Badge phạm vi câu trả lời" },
  autoSummary: { id: "kb.chat-bubble.auto-summary", defaultMessage: "Tóm tắt tự động", description: "Badge trên tin tóm tắt tự động sau khi lượt chạy kết thúc (kb-chat-run-recap R-5)" },
});

export interface ChatBubbleProps {
  role: "user" | "assistant";
  text: string;
  streaming?: boolean;
  toolNote?: string;
  /** Trạng thái tiến trình khi đang trả lời (T-14) — hiện dòng trạng thái tới khi có chữ. */
  progress?: KbProgress | null;
  verdict?: KbVerdict | null;
  /**
   * `tier` của lượt (R-15): phân biệt "ngoài phạm vi kho văn bản" / "chưa hỗ trợ
   * thao tác" với "thiếu căn cứ" — cả ba đều về `verdict="abstained"`, nên nhãn
   * chỉ đúng khi đọc thêm trường này (`kbLabels.verdictLabel`).
   */
  tier?: string | null;
  citations?: KbCitation[] | null;
  /** Phạm vi của câu trả lời — luôn hiện khi có (R-17 "Áp dụng cho: …"). */
  scope?: KbScopeOption | null;
  scopeOptions?: KbScopeOption[];
  /** Câu hỏi đầy đủ server đã hiểu từ câu nối tiếp (R-29) — hiện khi khác câu gốc. */
  standaloneQuestion?: string | null;
  /** Lựa chọn đóng khi verdict = needs_clarify (R-31). */
  clarifyOptions?: KbClarifyOption[] | null;
  contact?: string;
  /** Có id ⇒ đã lưu DB ⇒ đánh giá được. */
  messageId?: string | null;
  feedback?: number | null;
  onPickScope?: (scope: KbScopeOption) => void;
  onPickSection?: (option: KbClarifyOption) => void;
  /** false where the source cannot be opened from this surface (RAI Cowork). */
  citationsOpenable?: boolean;
  /** Thẻ của Cổng ý định (xác nhận chạy / tình hình chạy / Dạy việc / hỏi lại). */
  cards?: KbChatCard[] | null;
  onPickIntent?: (label: string) => void;
  /** Gửi thẻ form trong chat (access-request-chat-self-service R-1). */
  onSubmitForm?: (title: string, form: KbChatForm) => void;
  /** "Đồng ý"/"Thôi" trên thẻ xác nhận chạy — theo dõi lượt chạy trong hội thoại (R-8/R-12). */
  onConfirm?: (card: KbConfirmCard, decision: "approve" | "cancel") => void;
  /** Chip "Em đăng nhập rồi, kiểm lại" trên tin về lượt chạy (R-8). */
  onRecheck?: (option: KbNextStepOption) => void;
  /** Phiếu trên thẻ duyệt vừa đổi ⇒ nạp lại hội thoại (spec chat-inline-approval R-4). */
  onApprovalDecided?: () => void | Promise<void>;
  /** Khoá nút trên thẻ (vd một lượt khác đang chạy) — mặc định theo `streaming`. */
  cardsDisabled?: boolean;
  /** Tin tóm tắt tự động sau lượt chạy (`next_step.kind = run_recap`, spec kb-chat-run-recap R-5). */
  autoSummary?: boolean;
}

export function ChatBubble({
  role, text, streaming, toolNote, progress, verdict, tier, citations, scope, scopeOptions,
  standaloneQuestion, clarifyOptions, contact, messageId, feedback,
  onPickScope, onPickSection, citationsOpenable = true, cards, onPickIntent,
  onSubmitForm, onConfirm, onRecheck, onApprovalDecided, cardsDisabled, autoSummary,
}: ChatBubbleProps) {
  const isUser = role === "user";
  // v2 R-40/R-41: lượt bị công tắc tạm dừng chặn — frame `done` mang `verdict="paused"`,
  // hàng mở lại mang `verdict NULL` + `tier="paused"`. Cả hai: nhãn "Chatbot tạm dừng",
  // KHÔNG có 👍/👎 (không phải câu trả lời để đánh giá — OQ-20, TD-2169).
  const paused = isPausedTurn(verdict, tier);
  const badge = verdictLabel(verdict, tier);
  const refused = paused || (!!verdict && verdict !== "answered");

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="flex max-w-[85%] items-start gap-2">
          <p className="whitespace-pre-wrap rounded-2xl bg-accent/10 px-4 py-2.5 text-sm leading-6 text-ink" data-i18n="user-content">{text}</p>
          <span className="mt-1 grid h-7 w-7 shrink-0 place-items-center rounded-full bg-card-2 text-muted" aria-hidden="true">
            <UserRound className="h-4 w-4" />
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="rounded-2xl border border-line bg-card p-4">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <TimAvatar size={24} />
        <span className="text-xs font-semibold text-ink">{TIM.name}</span>
        <span className="text-xs text-muted">· {TIM.role}</span>
        {badge && (
          <Badge className={badge.cls}>
            <ShieldAlert className="mr-1 inline h-3 w-3 align-[-2px]" aria-hidden="true" />
            {badge.text}
          </Badge>
        )}
        {scope && (
          <Badge className="bg-status-info-bg text-status-info">{t(MSG.appliesTo, { scope: scope.label })}</Badge>
        )}
        {autoSummary && <Badge className="bg-status-info-bg text-status-info">{t(MSG.autoSummary)}</Badge>}
      </div>

      {/* Dòng trạng thái khi đang trả lời: ưu tiên tiến trình (T-14) rồi tới
          tool_call; chỉ hiện khi CHƯA có chữ (có chữ rồi thì chính chữ là tín
          hiệu). Giọng trung tính (kbLabels), không phải giọng Tím. */}
      {streaming && !text && (progress || toolNote) && (
        <p className="mb-2 flex items-center gap-1.5 text-xs text-muted">
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          {progress ? progressLabel(progress.stage, progress.count) : `${toolNote}…`}
        </p>
      )}

      {/* R-29: nói rõ bot hiểu câu nối tiếp thành câu nào — hiểu sai thì người
          dùng thấy ngay và hỏi lại, không phải đoán vì sao trả lời lệch. Câu dẫn
          trùng `kb_persona.UNDERSTOOD_AS_PREFIX` ở BE. */}
      {standaloneQuestion && (
        <p className="mb-2 rounded-xl bg-card-2 px-3 py-2 text-xs text-muted">
          {TIM.understoodAs} <span className="font-semibold text-ink" data-i18n="user-content">{standaloneQuestion}</span>
        </p>
      )}

      <div className={cn("whitespace-pre-wrap text-sm leading-6", refused ? "text-muted" : "text-ink")}>
        {/* R-14: URL trong câu trả lời của Tím phải bấm được, mở tab mới. Tách
            chuỗi thành text + <a> bằng React (không dangerouslySetInnerHTML) nên
            chữ đang stream cũng an toàn. #2789: dòng `| … |` nguyên văn ⇒ <table>. */}
        <AnswerText text={text} />
        {streaming && !text && !progress && !toolNote && <span className="text-muted">{TIM.composing}</span>}
        {streaming && text && <span className="ml-0.5 animate-pulse text-accent">▍</span>}
      </div>

      {refused && contact && (
        <p className="mt-2 rounded-xl bg-card-2 px-3 py-2 text-xs text-ink">
          {TIM.contactPrefix} <span className="font-semibold" data-i18n="user-content">{contact}</span>
        </p>
      )}

      {verdict === "needs_scope" && onPickScope && (
        <ScopeOptions options={scopeOptions ?? []} onPick={onPickScope} disabled={streaming} />
      )}

      {verdict === "needs_clarify" && onPickSection && (
        <ClarifyOptions
          options={clarifyOptions ?? []}
          onPick={onPickSection}
          disabled={streaming}
        />
      )}

      <IntentCards cards={cards} onPickIntent={onPickIntent} onSubmitForm={onSubmitForm}
        onConfirm={onConfirm} onRecheck={onRecheck} onApprovalDecided={onApprovalDecided}
        disabled={cardsDisabled ?? streaming} />

      <CitationList citations={citations ?? []} openable={citationsOpenable} />

      {messageId && !streaming && !paused && <FeedbackButtons messageId={messageId} value={feedback ?? null} />}
    </div>
  );
}
