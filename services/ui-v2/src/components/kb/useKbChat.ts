/**
 * State của một lượt hỏi đáp quy định (spec R-06, R-07, R-09, R-18, R-29..R-31).
 *
 * Hợp đồng quan trọng ở đây:
 *  1. `delta` chỉ để HIỂN THỊ tạm. Khi `done.verdict !== "answered"` thì phần chữ
 *     đã stream bị THAY bằng `done.reply` — câu trả lời không qua kiểm định
 *     không được phép đọng lại trên màn (ADR-0050 §3/§4).
 *  2. `done` mang `conversation_id` + `message_id` (T-23), nên KHÔNG còn phải nạp
 *     lại transcript hay tra hội thoại theo tiêu đề để biết id. Refresh vẫn giữ
 *     lịch sử nhờ URL `/kb-chat/:conversationId`.
 *  3. Phạm vi KHÔNG BAO GIỜ tự đoán. Lượt sau cũng KHÔNG cần gửi lại `scope_id`:
 *     server giữ phạm vi của hội thoại (R-30). FE chỉ gửi khi người dùng vừa chọn.
 *  4. `rewrite` cho biết câu nối tiếp đã được hiểu thành câu nào (R-29) — hiện ra
 *     để người dùng sửa được nếu hiểu sai.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { kbApi } from "@/lib/kbApi";
import { CHAT_SWITCH_KEYS } from "@/lib/kbChatSwitchLabels";
import { formatApiError } from "@/lib/teachErrors";
import type {
  KbClarifyOption, KbDone, KbMessage, KbProgress, KbScopeOption,
} from "@/lib/kbTypes";

export interface LiveTurn {
  question: string;
  /** Chữ đang stream, hoặc `done.reply` khi lượt bị từ chối. */
  text: string;
  toolNote: string;
  /** Trạng thái tiến trình mới nhất (T-14) — hiện dòng trạng thái tới khi có chữ. */
  progress: KbProgress | null;
  /** Câu hỏi đầy đủ server đã hiểu (R-29) — "" khi không cần viết lại. */
  standaloneQuestion: string;
  done: KbDone | null;
  streaming: boolean;
}

export function conversationKey(id: string) {
  return ["kb", "conversation", id] as const;
}

/**
 * Lời báo lỗi stream thân thiện. Quota (R-8) trả HTTP 429 với thân JSON
 * `{detail:{message_vi, retry_after}}` — hiện câu tiếng Việt đó (kèm "thử lại sau Ns")
 * thay vì chuỗi thô "429 Too Many Requests". Mọi lỗi khác qua bộ định dạng chung
 * `formatApiError` — KHÔNG render thông điệp lỗi thô (vd "500 Server Error", TD-0414).
 */
export function friendlyStreamError(err: unknown): string {
  if (err instanceof ApiError && err.status === 429) {
    try {
      const detail = (JSON.parse(err.body) as {
        detail?: { message_vi?: string; retry_after?: number };
      }).detail;
      if (detail?.message_vi) {
        return detail.retry_after
          ? `${detail.message_vi} (thử lại sau ${detail.retry_after}s)`
          : detail.message_vi;
      }
    } catch {
      // Thân không phải JSON → rơi xuống câu chung bên dưới.
    }
    return "Bạn gửi hơi nhanh — vui lòng chờ một chút rồi thử lại.";
  }
  return formatApiError(err, "Phiên trả lời bị gián đoạn — vui lòng thử lại.");
}

export function useKbChat(conversationId: string | undefined, onConversationCreated: (id: string) => void) {
  const qc = useQueryClient();
  const abortRef = useRef<AbortController | null>(null);
  /** Id tin CUỐI của transcript lúc gửi — nhận ra hàng của lượt không có `message_id`
   *  (tạm dừng). Không dùng số tin: trang mới nhất có cỡ cố định nên số tin có thể không tăng. */
  const sentAfterIdRef = useRef<KbMessage["id"] | null>(null);
  const [live, setLive] = useState<LiveTurn | null>(null);
  const [streamError, setStreamError] = useState<string>("");
  const [pinnedScope, setPinnedScope] = useState<KbScopeOption | null>(null);
  /**
   * Phân biệt "chưa đụng tới" với "chủ động bỏ chọn": nếu chỉ dùng `null` thì
   * người dùng không thể gỡ phạm vi đã ghi trên hội thoại (luôn bị fallback về
   * `detail.scope`) — mà ADR-0054 §2 yêu cầu đổi được bất kỳ lúc nào.
   */
  const [scopeTouched, setScopeTouched] = useState(false);

  /**
   * Lịch sử hội thoại phân trang theo con trỏ (api-contract §3). GIỮ NGUYÊN tiền
   * tố queryKey `["kb","conversations"]` để `invalidateQueries` sau mỗi lượt vẫn
   * nạp lại (react-query khớp theo TIỀN TỐ) — react-query nạp lại TỪNG trang đã
   * tải (trang đầu trước), nên hội thoại vừa trả lời nhảy lên đầu mà không mất
   * các trang đã bấm "Xem thêm". `next_cursor === null` ⇒ `undefined` ⇒
   * `hasNextPage === false` (hết).
   *
   * R-28: `q` nằm TRONG queryKey — đổi từ khoá là một tập kết quả KHÁC, nên phải
   * đi lại từ trang 1. Giữ con trỏ cũ sẽ định vị vào giữa tập đã lọc khác (`q`
   * không được mã hoá trong cursor — handoff 2-I §3.3), và `q` được gửi lại cùng
   * MỌI trang vì nó là điều kiện WHERE.
   */
  const [conversationQuery, setConversationQuery] = useState("");
  const conversations = useInfiniteQuery({
    queryKey: ["kb", "conversations", conversationQuery],
    queryFn: ({ pageParam }) =>
      kbApi.listConversations({ cursor: pageParam, q: conversationQuery || null }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  /**
   * Transcript phân trang theo con trỏ, LÙI về quá khứ (TD-0343). Trang đầu
   * (`before: null`) là các tin MỚI NHẤT, nên mở hội thoại dài là thấy ngay chỗ
   * đang dở; "trang kế" ở đây nghĩa là "trang CŨ HƠN".
   *
   * Vì sao dùng `getNextPageParam` chứ KHÔNG phải `getPreviousPageParam` (dù
   * hướng đi là về quá khứ): khi một infinite query bị `invalidateQueries` (mỗi
   * lượt xong đều gọi), query-core nạp lại các trang bằng cách bắt đầu từ
   * `pageParams[0]` rồi suy ra tham số trang sau bằng `getNextPageParam` trên dữ
   * liệu VỪA nạp (`query-core/src/infiniteQueryBehavior.ts`, v5.90). Nếu chuỗi
   * trang nằm ở hướng `previous` thì lần nạp lại đó dừng ngay sau trang đầu và
   * transcript co lại còn một trang. Giữ "cũ hơn" ở hướng `next` thì lần nạp lại
   * tự xâu đúng: trang mới nhất được làm mới, các cửa sổ cũ TRƯỢT theo nên không
   * hở một khoảng tin ở giữa — và các trang đã bấm "Xem tin cũ hơn" vẫn còn.
   */
  const detail = useInfiniteQuery({
    queryKey: conversationKey(conversationId ?? ""),
    queryFn: ({ pageParam }) =>
      kbApi.getConversation(conversationId as string, { before: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.older_cursor ?? undefined,
    enabled: !!conversationId,
  });
  const myScopes = useQuery({
    queryKey: ["kb", "scopes", "mine"],
    queryFn: () => kbApi.myScopes(),
    staleTime: 5 * 60 * 1000,
  });

  /**
   * Các trang transcript đã tải, ghép lại theo thứ tự thời gian. `pages[0]` là
   * trang MỚI NHẤT (xem ghi chú ở query trên), nên phải đảo thứ tự TRANG rồi mới
   * nối — trong một trang thì server đã trả theo thứ tự tăng.
   */
  const messages = useMemo<KbMessage[]>(
    () => [...(detail.data?.pages ?? [])].reverse().flatMap((page) => page.messages),
    [detail.data],
  );
  /** Phạm vi đang ghi trên hội thoại — đọc ở trang mới nhất (trang nào cũng mang). */
  const detailScope = detail.data?.pages[0]?.scope ?? null;

  // Đổi hội thoại → bỏ ghim cục bộ, phạm vi đọc lại từ hội thoại đã lưu.
  useEffect(() => {
    setPinnedScope(null);
    setScopeTouched(false);
    setStreamError("");
    // Giữ lượt VỪA XONG nếu URL đổi vì chính lượt đó (hội thoại mới) — nếu dọn
    // ngay thì câu trả lời biến mất tới khi transcript nạp xong. Mọi trường hợp
    // khác (người dùng mở hội thoại khác) thì dọn.
    setLive((prev) => (prev?.done && prev.done.conversation_id === conversationId ? prev : null));
    abortRef.current?.abort();
  }, [conversationId]);

  /**
   * Lượt tạm chỉ được dọn khi transcript ĐÃ có đúng dòng đó (`message_id`), nên
   * câu trả lời không bao giờ nháy mất giữa lúc nạp lại — và không bị hiện hai lần.
   */
  useEffect(() => {
    const done = live?.done;
    if (!done) return;
    const messageId = done.message_id;
    if (messageId) {
      if (messages.some((m) => m.id === messageId)) setLive(null);
      return;
    }
    // Lượt tạm dừng (R-40): server giữ `message_id` (không cho 👍/👎) nhưng VẪN lưu hàng
    // transcript. Dọn lượt tạm khi transcript đã dài hơn lúc gửi và kết thúc bằng hàng trợ
    // lý cùng `tier` MỚI (id khác tin cuối lúc gửi) — nếu không, câu thông báo hiện hai lần.
    const last = messages[messages.length - 1];
    if (last && last.id !== sentAfterIdRef.current && last.role === "assistant" && last.tier === done.tier) {
      setLive(null);
    }
  }, [messages, live?.done]);

  // Unmount → hủy stream đang chạy (không để setState sau khi tháo component).
  useEffect(() => () => abortRef.current?.abort(), []);

  /**
   * Chip phạm vi: lựa chọn cục bộ > phạm vi đã ghi trên hội thoại > phạm vi từ
   * tài khoản (R-26). Cùng thứ tự với server, nên chip luôn nói đúng điều server
   * sẽ làm; quy tắc "đúng 1 bộ phận" do server quyết (`account_scope`).
   */
  const activeScope: KbScopeOption | null = scopeTouched
    ? pinnedScope
    : detailScope ?? myScopes.data?.account_scope ?? null;

  /** Người dùng chọn / bỏ chọn phạm vi ở ô soạn. */
  const chooseScope = useCallback((scope: KbScopeOption | null) => {
    setScopeTouched(true);
    setPinnedScope(scope);
  }, []);

  const lastMessageId = messages[messages.length - 1]?.id ?? null;
  const send = useCallback(
    async (
      message: string,
      extra: { scopeId?: number | null; sectionId?: number | null; intentLabel?: string | null } = {},
    ) => {
      const question = message.trim();
      if (!question) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      sentAfterIdRef.current = lastMessageId;
      setStreamError("");
      setLive({ question, text: "", toolNote: "", progress: null, standaloneQuestion: "", done: null, streaming: true });

      // Holder (không dùng biến thường): TypeScript không theo được phép gán bên
      // trong callback, nên biến thường sẽ bị hẹp kiểu xuống `null`.
      const result: { done: KbDone | null } = { done: null };
      let failed = "";
      try {
        await kbApi.chat(
          {
            conversation_id: conversationId ?? null,
            message: question,
            // Chỉ gửi khi người dùng vừa chọn ở lượt này; các lượt sau server tự giữ (R-30).
            scope_id: extra.scopeId ?? (scopeTouched ? pinnedScope?.id ?? null : null),
            section_id: extra.sectionId ?? null,
            // Lựa chọn trên thẻ hỏi lại của Cổng ý định (R-1) — chỉ gửi khi có;
            // server kiểm lại nhãn theo quyền của người hỏi.
            ...(extra.intentLabel ? { intent_label: extra.intentLabel } : {}),
            // Chủ động BỎ chọn phạm vi ⇒ phải nói rõ, vì `scope_id: null` chỉ có
            // nghĩa "không nêu" và server sẽ dùng phạm vi đang giữ (R-30).
            clear_scope: scopeTouched && !pinnedScope && extra.scopeId == null,
          },
          (frame) => {
            if (frame.event === "delta") {
              const text = (frame.data as { text?: string } | null)?.text ?? "";
              if (text) setLive((prev) => (prev ? { ...prev, text: prev.text + text } : prev));
            } else if (frame.event === "rewrite") {
              const asked = (frame.data as { standalone_question?: string } | null)?.standalone_question ?? "";
              if (asked) setLive((prev) => (prev ? { ...prev, standaloneQuestion: asked } : prev));
            } else if (frame.event === "tool_call") {
              const note = (frame.data as { summary_vi?: string } | null)?.summary_vi ?? "";
              setLive((prev) => (prev ? { ...prev, toolNote: note } : prev));
            } else if (frame.event === "progress") {
              // T-14: trạng thái tiến trình (đang tìm → tìm thấy N → đang soạn →
              // đang kiểm). UI chrome; chữ đã-kiểm vẫn tới qua `delta`.
              const data = frame.data as KbProgress | null;
              if (data?.stage) setLive((prev) => (prev ? { ...prev, progress: data } : prev));
            } else if (frame.event === "done") {
              const done = frame.data as KbDone;
              result.done = done;
              setLive((prev) =>
                prev
                  ? {
                      ...prev,
                      // Từ chối ⇒ BỎ phần đã stream, chỉ hiện lời từ chối.
                      // done.reply is authoritative: verified + display-normalised by
                      // the server (markers/markdown removed). Deltas are a preview only.
                      text: done.reply || prev.text,
                      standaloneQuestion: done.standalone_question ?? prev.standaloneQuestion,
                      done,
                      toolNote: "",
                      progress: null,
                      streaming: false,
                    }
                  : prev,
              );
              if (done.scope) chooseScope(done.scope);
            } else if (frame.event === "error") {
              const data = frame.data as { message_vi?: string } | null;
              failed = data?.message_vi || "Phiên trả lời bị gián đoạn — vui lòng thử lại.";
            }
          },
          controller.signal,
        );
      } catch (err) {
        failed = friendlyStreamError(err);
      }

      if (controller.signal.aborted) return;
      if (failed) {
        setStreamError(failed);
        setLive(null);
        return;
      }
      const done = result.done;
      if (!done?.conversation_id) return; // không có id ⇒ giữ lượt tạm trên màn
      await qc.invalidateQueries({ queryKey: ["kb", "conversations"] });
      // Công tắc có thể vừa tắt / bật: làm tươi thông báo tạm dừng của màn chat (R-41).
      void qc.invalidateQueries({ queryKey: CHAT_SWITCH_KEYS.notice });
      if (done.conversation_id !== conversationId) {
        // Hội thoại mới: đổi URL ⇒ query detail nạp lịch sử; lượt tạm được giữ
        // tới khi transcript có đúng message_id (effect ở trên).
        onConversationCreated(done.conversation_id);
        return;
      }
      await qc.invalidateQueries({ queryKey: conversationKey(done.conversation_id) });
    },
    [chooseScope, conversationId, lastMessageId, onConversationCreated, pinnedScope, qc, scopeTouched],
  );

  /** Chọn phạm vi cho câu hỏi mơ hồ: ghim chip + hỏi lại ĐÚNG câu hỏi đó. */
  const resendWithScope = useCallback(
    (question: string, scope: KbScopeOption) => {
      chooseScope(scope);
      return send(question, { scopeId: scope.id });
    },
    [chooseScope, send],
  );

  /** Chọn mục cho câu hỏi có nhiều trường hợp (R-31): hỏi lại đúng câu đó, giới hạn trong mục. */
  const resendWithSection = useCallback(
    (question: string, option: KbClarifyOption) => send(question, { sectionId: option.section_id }),
    [send],
  );

  /** Chọn một việc trên thẻ hỏi lại của Cổng ý định: hỏi lại đúng câu đó, ghim nhãn. */
  const resendWithIntent = useCallback(
    (question: string, label: string) => send(question, { intentLabel: label }),
    [send],
  );

  const stop = useCallback(() => {
    abortRef.current?.abort();
    setLive(null);
  }, []);

  /** Các trang đã tải ghép lại — thứ tự server (updated_at DESC) được giữ nguyên. */
  const conversationItems = useMemo(
    () => (conversations.data?.pages ?? []).flatMap((p) => p.conversations),
    [conversations.data],
  );

  return {
    conversations, conversationItems, detail, messages, detailScope, myScopes,
    live, streamError, activeScope,
    conversationQuery, searchConversations: setConversationQuery,
    send, resendWithScope, resendWithSection, resendWithIntent, stop, chooseScope,
  };
}
