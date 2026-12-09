/**
 * Trang "Hỏi đáp quy định" (spec kb-policy-chatbot T-7 · R-06, R-07, R-09, R-17, R-18).
 *
 * Hội thoại mở theo URL (`/kb-chat/:conversationId`) để refresh + Back/Forward giữ
 * đúng lịch sử — cùng pattern với `/teams/:sessionId`. Toàn bộ nghiệp vụ stream ở
 * `components/kb/useKbChat.ts`; trang này chỉ dựng layout + ghép câu hỏi ↔ câu trả lời.
 */
import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError } from "@/lib/http";
import { TIM } from "@/lib/kbLabels";
import { messageText, type KbMessage, type KbScopeOption } from "@/lib/kbTypes";
import { Button, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { ChatBubble } from "@/components/kb/ChatBubble";
import { ChatComposer } from "@/components/kb/ChatComposer";
import { ChatSwitchNotice } from "@/components/kb/ChatSwitchNotice";
import { ConversationList } from "@/components/kb/ConversationList";
import { HistoryToggleBar } from "@/components/kb/HistoryToggleBar";
import { ScopeBanner } from "@/components/kb/ScopeBanner";
import { TimGreeting } from "@/components/kb/TimGreeting";
import { liveCards, useKbChat } from "@/components/kb/useKbChat";
import { useTranscriptScroll } from "@/components/kb/useTranscriptScroll";
import { defineMessages, t } from "@/lib/i18n";
import { KB_HISTORY_HIDDEN_KEY } from "@/lib/shellLayout";
import { useStoredFlag } from "@/lib/useStoredFlag";

const MSG = defineMessages({
  notFound: { id: "kb.chat-page.not-found", defaultMessage: "Không tìm thấy hội thoại này (hoặc hội thoại không thuộc về bạn).", description: "Lỗi 404 hội thoại" },
  forbidden: { id: "kb.chat-page.forbidden", defaultMessage: "Bạn chưa được cấp quyền hỏi đáp quy định (kb.read).", description: "Lỗi 403" },
  loadError: { id: "kb.chat-page.load-error", defaultMessage: "Không tải được hội thoại — vui lòng thử lại.", description: "Lỗi tải hội thoại" },
  title: { id: "kb.chat-page.title", defaultMessage: "Hỏi đáp quy định", description: "Tiêu đề trang" },
  scopesError: { id: "kb.chat-page.scopes-error", defaultMessage: "Không tải được danh mục phạm vi — bạn vẫn hỏi được, Tím sẽ hỏi lại nếu cần.", description: "Lỗi tải phạm vi" },
  transcript: { id: "kb.chat-page.transcript", defaultMessage: "Nội dung hội thoại", description: "aria-label vùng hội thoại" },
  loading: { id: "kb.chat-page.loading", defaultMessage: "Đang tải hội thoại…", description: "Spinner" },
  older: { id: "kb.chat-page.older", defaultMessage: "Xem tin cũ hơn", description: "Nút tải tin cũ" },
  loadingOlder: { id: "kb.chat-page.loading-older", defaultMessage: "Đang tải tin cũ hơn…", description: "Spinner" },
  olderError: { id: "kb.chat-page.older-error", defaultMessage: "Không tải được tin cũ hơn.", description: "Lỗi tải tin cũ" },
  retryAria: { id: "kb.chat-page.retry-aria", defaultMessage: "Thử tải lại tin cũ hơn", description: "aria-label" },
  retry: { id: "kb.chat-page.retry", defaultMessage: "Thử lại", description: "Nút thử lại" },
});

/** Nhãn "Áp dụng cho" của CHÍNH tin đó (persist trên kb_message.scope_id). */
function messageScope(m: KbMessage): KbScopeOption | null {
  if (m.role !== "assistant" || m.scope_id == null) return null;
  return { id: m.scope_id, label: m.scope_label ?? "" };
}

/** Câu hỏi gần nhất TRƯỚC một câu trả lời — dùng để hỏi lại khi chọn phạm vi. */
function questionBefore(messages: KbMessage[], index: number): string {
  for (let i = index - 1; i >= 0; i -= 1) {
    if (messages[i].role === "user") return messages[i].content;
  }
  return "";
}

/** Thẻ của tin về lượt chạy (R-12, `next_step.cards`) — mở lại hội thoại vẫn thấy kết quả. */
function messageCards(m: KbMessage) {
  const cards = m.role === "assistant" ? m.next_step?.cards : null;
  return Array.isArray(cards) ? cards : null;
}

function detailErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 404) {
    return t(MSG.notFound);
  }
  if (error instanceof ApiError && error.status === 403) {
    return t(MSG.forbidden);
  }
  return t(MSG.loadError);
}

export function KbChatPage() {
  const { conversationId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();
  const [historyHidden, setHistoryHidden] = useStoredFlag(KB_HISTORY_HIDDEN_KEY, false);
  // Nút vừa bấm biến mất khỏi DOM ⇒ chỉ khi người dùng tự bật/tắt mới chuyển focus sang nút đối ứng
  // (không cướp focus lúc tải trang với cờ đã lưu).
  const [toggled, setToggled] = useState(false);
  const toggleHistory = (hidden: boolean) => {
    setToggled(true);
    setHistoryHidden(hidden);
  };
  const chat = useKbChat(conversationId, (id) => navigate(`/kb-chat/${id}`, { replace: true }));

  const messages = chat.messages;
  const myScopes = useMemo(() => chat.myScopes.data?.scopes ?? [], [chat.myScopes.data]);
  /** Lựa chọn đóng khi mở lại hội thoại cũ: `scope_options` không được lưu theo tin. */
  const fallbackOptions = useMemo<KbScopeOption[]>(
    () => myScopes.map((s) => ({ id: s.id, label: s.label })),
    [myScopes],
  );

  const streaming = !!chat.live?.streaming;
  const empty = !conversationId || (messages.length === 0 && !chat.live && !chat.detail.isLoading);
  /** Mở hội thoại ⇒ xuống đáy; nạp tin cũ hơn ⇒ giữ nguyên chỗ đang đọc. */
  const { scrollRef, keepPositionForOlder } = useTranscriptScroll(
    conversationId, messages.length, chat.live?.text.length ?? 0,
  );
  const loadOlder = () => {
    keepPositionForOlder();
    void chat.detail.fetchNextPage();
  };

  return (
    <>
      <PageHeader title={t(MSG.title)} desc={TIM.pageDesc} />
      {/* Mobile khai cột tường minh `minmax(0,1fr)`: cột implicit `auto` lấy min-content của
          tiêu đề lịch sử dài ⇒ cột rộng hơn viewport, đẩy ô soạn + nút Gửi ra ngoài (#1637). */}
      <div
        className={historyHidden
          ? "grid grid-cols-[minmax(0,1fr)] gap-6"
          : "grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]"}
      >
        {!historyHidden && <ConversationList
          items={chat.conversationItems}
          activeId={conversationId}
          loading={chat.conversations.isLoading}
          loadError={chat.conversations.isError && !chat.conversations.isFetchNextPageError}
          hasMore={!!chat.conversations.hasNextPage}
          loadingMore={chat.conversations.isFetchingNextPage}
          loadMoreError={chat.conversations.isFetchNextPageError}
          query={chat.conversationQuery}
          onSelect={(id) => navigate(`/kb-chat/${id}`)}
          onCreate={() => navigate("/kb-chat")}
          onLoadMore={() => chat.conversations.fetchNextPage()}
          onRetry={() => chat.conversations.refetch()}
          onSearch={chat.searchConversations}
          onHide={() => toggleHistory(true)}
          focusHide={toggled}
        />}

        <section className="flex min-w-0 flex-col gap-4">
          {historyHidden && (
            <HistoryToggleBar
              onShow={() => toggleHistory(false)}
              focusShow={toggled}
              onCreate={() => navigate("/kb-chat")}
            />
          )}
          {/* Lỗi của TOÀN transcript (trang đầu / nạp lại). Lỗi riêng của trang cũ
              hơn hiện cạnh nút "Xem tin cũ hơn" bên dưới, không xoá phần đã đọc. */}
          {chat.detail.isError && !chat.detail.isFetchNextPageError && (
            <ErrorNote message={detailErrorMessage(chat.detail.error)} />
          )}
          {/* v2 R-41: chatbot đang tạm dừng ⇒ thông báo + đầu mối ngay đầu khung chat. */}
          <ChatSwitchNotice />
          {chat.myScopes.isError && (
            <ErrorNote message={t(MSG.scopesError)} />
          )}

          {/* Nhãn phạm vi bền vững (R-5 phương án B): nói rõ "ống kính" đang áp
              + nút bỏ chọn (gửi clear_scope ở lượt kế qua chooseScope(null)). */}
          <ScopeBanner scope={chat.activeScope} onClear={() => chat.chooseScope(null)} />

          {/* Vùng cuộn của transcript: trang đầu là các tin MỚI NHẤT và khung mở
              ra ở đáy; các trang cũ hơn chèn lên đầu qua nút dưới đây. */}
          <div
            ref={scrollRef}
            className="flex max-h-[calc(100vh-24rem)] min-h-0 flex-col gap-4 scrollbar-ui overflow-y-auto"
            aria-live="polite"
            aria-busy={streaming}
            aria-label={t(MSG.transcript)}
          >
            {chat.detail.isLoading && <Spinner label={t(MSG.loading)} />}

            {chat.detail.hasNextPage && !chat.detail.isFetchNextPageError && (
              <Button
                type="button"
                variant="ghost"
                onClick={loadOlder}
                disabled={chat.detail.isFetchingNextPage}
                aria-label={t(MSG.older)}
                className="w-full justify-center border-dashed text-xs"
              >
                {chat.detail.isFetchingNextPage
                  ? <Spinner label={t(MSG.loadingOlder)} />
                  : t(MSG.older)}
              </Button>
            )}

            {chat.detail.isFetchNextPageError && (
              <div className="flex flex-col gap-2">
                <ErrorNote message={t(MSG.olderError)} />
                <Button
                  type="button"
                  variant="ghost"
                  onClick={loadOlder}
                  disabled={chat.detail.isFetchingNextPage}
                  aria-label={t(MSG.retryAria)}
                  className="w-full justify-center text-xs"
                >
                  {chat.detail.isFetchingNextPage
                    ? <Spinner label={t(MSG.loadingOlder)} />
                    : t(MSG.retry)}
                </Button>
              </div>
            )}

            {empty && !chat.detail.isError && (
              <TimGreeting onPick={(question) => chat.send(question)} disabled={streaming} />
            )}

            {messages.map((m, index) => (
              <ChatBubble
                key={m.id}
                role={m.role}
                text={messageText(m)}
                verdict={m.verdict}
                tier={m.tier}
                citations={m.citations}
                scope={messageScope(m)}
                scopeOptions={fallbackOptions}
                standaloneQuestion={m.standalone_question}
                clarifyOptions={m.clarify_options}
                messageId={m.role === "assistant" ? m.id : null}
                feedback={m.feedback}
                onPickScope={(scope) => chat.resendWithScope(questionBefore(messages, index), scope)}
                onPickSection={(option) =>
                  chat.resendWithSection(questionBefore(messages, index), option)
                }
                cards={messageCards(m)}
                onRecheck={chat.recheckRun}
                onApprovalDecided={chat.onApprovalDecided}
                cardsDisabled={streaming}
                autoSummary={m.role === "assistant" && m.next_step?.kind === "run_recap"}
              />
            ))}

            {chat.live && (
              <>
                <ChatBubble role="user" text={chat.live.shown || chat.live.question} />
                <ChatBubble
                  role="assistant"
                  text={chat.live.text}
                  streaming={chat.live.streaming}
                  toolNote={chat.live.toolNote}
                  progress={chat.live.progress}
                  verdict={chat.live.done?.verdict ?? null}
                  tier={chat.live.done?.tier ?? null}
                  citations={chat.live.done?.citations ?? []}
                  scope={chat.live.done?.scope ?? null}
                  scopeOptions={chat.live.done?.scope_options ?? []}
                  standaloneQuestion={chat.live.standaloneQuestion}
                  clarifyOptions={chat.live.done?.clarify_options ?? []}
                  contact={chat.live.done?.contact ?? ""}
                  messageId={chat.live.done?.message_id ?? null}
                  onPickScope={(scope) => chat.resendWithScope(chat.live?.question ?? "", scope)}
                  onPickSection={(option) =>
                    chat.resendWithSection(chat.live?.question ?? "", option)
                  }
                  cards={liveCards(chat.live)}
                  onPickIntent={(label) => chat.resendWithIntent(chat.live?.question ?? "", label)}
                  onSubmitForm={(title, form) => chat.submitForm(title, form)}
                  onConfirm={chat.confirmRun}
                  onRecheck={chat.recheckRun}
                  onApprovalDecided={chat.onApprovalDecided}
                />
              </>
            )}

            {chat.streamError && <ErrorNote message={chat.streamError} />}
          </div>

          <ChatComposer
            scopes={myScopes}
            activeScope={chat.activeScope}
            onChangeScope={chat.chooseScope}
            onSend={(message) => chat.send(message)}
            onStop={chat.stop}
            streaming={streaming}
          />
        </section>
      </div>
    </>
  );
}
