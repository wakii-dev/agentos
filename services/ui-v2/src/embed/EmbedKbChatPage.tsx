/**
 * Trang "Hỏi đáp quy định" cho WebView của app di động — bản gọn của `pages/KbChat.tsx`.
 *
 * Dùng lại NGUYÊN `useKbChat` + các thành phần `components/kb/*` (một cách hiển thị câu trả lời,
 * không lệch với portal). Khác portal ở hai chỗ:
 *   1. Không có khung portal (menu, PageHeader) và không router: hội thoại đang mở là state cục bộ.
 *   2. Lịch sử hội thoại là màn phủ toàn khung (điện thoại không có cột bên cạnh).
 *
 * Thẻ của Cổng ý định (xác nhận chạy, form, phê duyệt, trạng thái, kết quả) nối ĐÚNG như portal: cùng
 * `useKbChat`, cùng callback. Mọi thứ chạm vào trình duyệt đi qua app host (`hostLinks.ts`): link ngoài
 * (nguồn trích dẫn, tệp tải về) ⇒ `open_url`; link trong Portal (`/runs/<id>`) ⇒ `open_portal`.
 */
import { useMemo, useState } from "react";
import { History, SquarePen, X } from "lucide-react";
import { ApiError } from "@/lib/http";
import { messageText, type KbMessage, type KbScopeOption } from "@/lib/kbTypes";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { ChatBubble } from "@/components/kb/ChatBubble";
import { ChatComposer } from "@/components/kb/ChatComposer";
import { ChatSwitchNotice } from "@/components/kb/ChatSwitchNotice";
import { ConversationList } from "@/components/kb/ConversationList";
import { ScopeBanner } from "@/components/kb/ScopeBanner";
import { TimGreeting } from "@/components/kb/TimGreeting";
import { TouchSurfaceContext } from "@/components/kb/touchSurface";
import { liveCards, useKbChat } from "@/components/kb/useKbChat";
import { useTranscriptScroll } from "@/components/kb/useTranscriptScroll";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "embed.kb-chat.title", defaultMessage: "Hỏi đáp quy định", description: "Tiêu đề thanh trên của trang chat nhúng trong app di động" },
  history: { id: "embed.kb-chat.history", defaultMessage: "Lịch sử hội thoại", description: "aria-label nút mở lịch sử hội thoại và của màn lịch sử" },
  newChat: { id: "embed.kb-chat.new-chat", defaultMessage: "Câu hỏi mới", description: "aria-label nút bắt đầu hội thoại mới" },
  close: { id: "embed.kb-chat.close", defaultMessage: "Đóng", description: "aria-label nút đóng chat — báo app di động đóng màn hình" },
  transcript: { id: "embed.kb-chat.transcript", defaultMessage: "Nội dung hội thoại", description: "aria-label vùng hội thoại" },
  loading: { id: "embed.kb-chat.loading", defaultMessage: "Đang tải hội thoại…", description: "Spinner khi tải hội thoại" },
  older: { id: "embed.kb-chat.older", defaultMessage: "Xem tin cũ hơn", description: "Nút tải tin cũ hơn" },
  loadingOlder: { id: "embed.kb-chat.loading-older", defaultMessage: "Đang tải tin cũ hơn…", description: "Spinner khi tải tin cũ hơn" },
  olderError: { id: "embed.kb-chat.older-error", defaultMessage: "Không tải được tin cũ hơn.", description: "Lỗi tải tin cũ hơn" },
  retry: { id: "embed.kb-chat.retry", defaultMessage: "Thử lại", description: "Nút thử lại tải tin cũ hơn" },
  notFound: { id: "embed.kb-chat.not-found", defaultMessage: "Không tìm thấy hội thoại này (hoặc hội thoại không thuộc về bạn).", description: "Lỗi 404 hội thoại" },
  forbidden: { id: "embed.kb-chat.forbidden", defaultMessage: "Bạn chưa được cấp quyền hỏi đáp quy định.", description: "Lỗi 403 thiếu quyền kb.read" },
  loadError: { id: "embed.kb-chat.load-error", defaultMessage: "Không tải được hội thoại — vui lòng thử lại.", description: "Lỗi tải hội thoại chung" },
  scopesError: { id: "embed.kb-chat.scopes-error", defaultMessage: "Không tải được danh mục phạm vi — bạn vẫn hỏi được, Tím sẽ hỏi lại nếu cần.", description: "Lỗi tải danh mục phạm vi" },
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
  if (error instanceof ApiError && error.status === 404) return t(MSG.notFound);
  if (error instanceof ApiError && error.status === 403) return t(MSG.forbidden);
  return t(MSG.loadError);
}

export function EmbedKbChatPage({ onClose }: { onClose: () => void }) {
  const [conversationId, setConversationId] = useState<string | undefined>(undefined);
  const [historyOpen, setHistoryOpen] = useState(false);
  const chat = useKbChat(conversationId, setConversationId);

  const messages = chat.messages;
  const myScopes = useMemo(() => chat.myScopes.data?.scopes ?? [], [chat.myScopes.data]);
  /** Lựa chọn đóng khi mở lại hội thoại cũ: `scope_options` không được lưu theo tin. */
  const fallbackOptions = useMemo<KbScopeOption[]>(
    () => myScopes.map((s) => ({ id: s.id, label: s.label })),
    [myScopes],
  );

  const streaming = !!chat.live?.streaming;
  const empty = !conversationId || (messages.length === 0 && !chat.live && !chat.detail.isLoading);
  const { scrollRef, keepPositionForOlder } = useTranscriptScroll(
    conversationId, messages.length, chat.live?.text.length ?? 0,
  );
  const loadOlder = () => {
    keepPositionForOlder();
    void chat.detail.fetchNextPage();
  };
  const startNew = () => {
    setConversationId(undefined);
    setHistoryOpen(false);
  };

  return (
    <TouchSurfaceContext.Provider value>
    <div className="embed-touch flex h-dvh flex-col bg-bg text-ink">
      <header className="flex items-center gap-2 border-b border-line bg-card px-3 py-2">
        <h1 className="min-w-0 flex-1 truncate text-sm font-semibold">{t(MSG.title)}</h1>
        <Button type="button" variant="ghost" className="px-2.5" aria-label={t(MSG.history)} onClick={() => setHistoryOpen(true)}>
          <History className="h-4 w-4" aria-hidden="true" />
        </Button>
        <Button type="button" variant="ghost" className="px-2.5" aria-label={t(MSG.newChat)} onClick={startNew}>
          <SquarePen className="h-4 w-4" aria-hidden="true" />
        </Button>
        <Button type="button" variant="ghost" className="px-2.5" aria-label={t(MSG.close)} onClick={onClose}>
          <X className="h-4 w-4" aria-hidden="true" />
        </Button>
      </header>

      <main className="flex min-h-0 flex-1 flex-col gap-3 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        {chat.detail.isError && !chat.detail.isFetchNextPageError && (
          <ErrorNote message={detailErrorMessage(chat.detail.error)} />
        )}
        <ChatSwitchNotice />
        {chat.myScopes.isError && <ErrorNote message={t(MSG.scopesError)} />}
        <ScopeBanner scope={chat.activeScope} onClear={() => chat.chooseScope(null)} />

        <div
          ref={scrollRef}
          className="flex min-h-0 flex-1 flex-col gap-4 scrollbar-ui overflow-y-auto"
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
              className="w-full justify-center border-dashed text-xs"
            >
              {chat.detail.isFetchingNextPage ? <Spinner label={t(MSG.loadingOlder)} /> : t(MSG.older)}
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
                className="w-full justify-center text-xs"
              >
                {t(MSG.retry)}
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
              onPickSection={(option) => chat.resendWithSection(questionBefore(messages, index), option)}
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
                onPickSection={(option) => chat.resendWithSection(chat.live?.question ?? "", option)}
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
          compact
        />
      </main>

      {historyOpen && (
        <div
          className="fixed inset-0 z-20 scrollbar-ui overflow-y-auto bg-bg p-3"
          role="dialog"
          aria-modal="true"
          aria-label={t(MSG.history)}
        >
          <ConversationList
            items={chat.conversationItems}
            activeId={conversationId}
            loading={chat.conversations.isLoading}
            loadError={chat.conversations.isError && !chat.conversations.isFetchNextPageError}
            hasMore={!!chat.conversations.hasNextPage}
            loadingMore={chat.conversations.isFetchingNextPage}
            loadMoreError={chat.conversations.isFetchNextPageError}
            query={chat.conversationQuery}
            onSelect={(id) => {
              setConversationId(id);
              setHistoryOpen(false);
            }}
            onCreate={startNew}
            onLoadMore={() => chat.conversations.fetchNextPage()}
            onRetry={() => chat.conversations.refetch()}
            onSearch={chat.searchConversations}
            onHide={() => setHistoryOpen(false)}
          />
        </div>
      )}
    </div>
    </TouchSurfaceContext.Provider>
  );
}
