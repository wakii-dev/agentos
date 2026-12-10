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
 *  5. "Đồng ý" trên thẻ xác nhận chạy và chip "kiểm lại" (access-request-chat-self-service
 *     R-8/R-12) theo dõi lượt chạy NGAY trong hội thoại: stream `card` (thẻ `run_status`
 *     cập nhật trực tiếp) → `done` (tin về lượt chạy đã GHI vào hội thoại — có
 *     `message_id`, và có thể là hội thoại MỚI). Kết thúc đi đúng đường của `send`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { withoutLiveEcho } from "./liveTurnEcho";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/http";
import { kbApi } from "@/lib/kbApi";
import { CHAT_SWITCH_KEYS } from "@/lib/kbChatSwitchLabels";
import type { SseEvent } from "@/lib/sse";
import { formatApiError } from "@/lib/teachErrors";
import type {
  KbChatForm, KbClarifyOption, KbConfirmCard, KbDone, KbMessage, KbNextStepOption, KbProgress,
  KbRunStatusCard, KbScopeOption,
} from "@/lib/kbTypes";
import { confirmIdempotencyKey } from "@/components/kb/IntentCards";
import { RUN_FOLLOW, recheckIdempotencyKey } from "@/components/kb/IntentRunCards";
import { transcriptMessages, useRunResultPoll } from "@/components/kb/runResultPoll";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  streamBroken: { id: "kb.use-kb-chat.stream-broken", defaultMessage: "Phiên trả lời bị gián đoạn — vui lòng thử lại.", description: "Lỗi luồng trả lời bị đứt" },
  retryAfter: { id: "kb.use-kb-chat.retry-after", defaultMessage: "{message} (thử lại sau {s}s)", description: "Lỗi kèm thời gian chờ; {message} = câu server, {s} = số giây" },
  tooFast: { id: "kb.use-kb-chat.too-fast", defaultMessage: "Bạn gửi hơi nhanh — vui lòng chờ một chút rồi thử lại.", description: "Lỗi gửi quá nhanh" },
});

export interface LiveTurn {
  question: string;
  sentAfter?: KbMessage["id"] | null; // tin cuối transcript lúc gửi (#2968, liveTurnEcho.ts)
  /** Chữ bong bóng người dùng khi khác câu gửi đi — nhãn mục vừa chọn ở thẻ hỏi lại (#2966). */
  shown?: string;
  /** Chữ đang stream, hoặc `done.reply` khi lượt bị từ chối. */
  text: string;
  toolNote: string;
  /** Trạng thái tiến trình mới nhất (T-14) — hiện dòng trạng thái tới khi có chữ. */
  progress: KbProgress | null;
  /** Câu hỏi đầy đủ server đã hiểu (R-29) — "" khi không cần viết lại. */
  standaloneQuestion: string;
  done: KbDone | null;
  streaming: boolean;
  /**
   * Thẻ `run_status` mới nhất khi đang theo dõi lượt chạy (frame `card`, R-8) — hiện tới
   * khi `done` mang tin kết quả. `undefined`/`null` với lượt hỏi đáp thường.
   */
  runCard?: KbRunStatusCard | null;
}

/** Một lượt theo dõi lượt chạy: "Đồng ý"/"Thôi" trên thẻ xác nhận, hoặc chip kiểm lại. */
type RunFollowRequest =
  | { kind: "confirm"; card: KbConfirmCard; decision: "approve" | "cancel"; conversation?: string | null }
  | { kind: "recheck"; option: KbNextStepOption };

const streamBroken = (): string => t(MSG.streamBroken);

/** Thẻ của lượt tạm: thẻ của `done`, hoặc thẻ `run_status` đang cập nhật khi theo dõi. */
export function liveCards(live: LiveTurn | null) {
  if (live?.done) return live.done.cards;
  return live?.runCard ? [live.runCard] : [];
}

/** Prefix of every conversation transcript query (invalidate all of them with it). */
export const CONVERSATION_KEY_ROOT = ["kb", "conversation"] as const;

export function conversationKey(id: string) {
  return [...CONVERSATION_KEY_ROOT, id] as const;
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
          ? t(MSG.retryAfter, { message: detail.message_vi, s: detail.retry_after })
          : detail.message_vi;
      }
    } catch {
      // Thân không phải JSON → rơi xuống câu chung bên dưới.
    }
    return t(MSG.tooFast);
  }
  return formatApiError(err, streamBroken());
}

export function useKbChat(conversationId: string | undefined, onConversationCreated: (id: string) => void) {
  const qc = useQueryClient();
  const abortRef = useRef<AbortController | null>(null);
  const autoConfirmRef = useRef<((card: KbConfirmCard, conversation: string | null) => void) | null>(null);
  /** Id tin CUỐI của transcript lúc gửi — nhận ra hàng của lượt không có `message_id`
   *  (tạm dừng). Không dùng số tin: trang mới nhất có cỡ cố định nên số tin có thể không tăng. */
  const [live, setLive] = useState<LiveTurn | null>(null);
  /** Lượt tạm hiện tại cho callback (trả lại thẻ xác nhận khi theo dõi lỗi trước khi chạy). */
  const liveRef = useRef<LiveTurn | null>(null);
  useEffect(() => {
    liveRef.current = live;
  }, [live]);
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
   *
   * Còn lượt chạy chưa kết thúc ⇒ nạp lại theo nhịp để tin kết quả tới sau cửa sổ chuyển
   * tiếp tự hiện (R-12 — luật ở `runResultPoll.ts`).
   */
  const [runPollNonce, setRunPollNonce] = useState(0);
  const runResultPoll = useRunResultPoll(conversationId, runPollNonce);
  const detail = useInfiniteQuery({
    queryKey: conversationKey(conversationId ?? ""),
    queryFn: ({ pageParam }) =>
      kbApi.getConversation(conversationId as string, { before: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.older_cursor ?? undefined,
    enabled: !!conversationId,
    refetchInterval: runResultPoll,
    refetchIntervalInBackground: false,
  });
  const myScopes = useQuery({
    queryKey: ["kb", "scopes", "mine"],
    queryFn: () => kbApi.myScopes(),
    staleTime: 5 * 60 * 1000,
  });

  /** Các trang transcript đã tải, ghép lại theo thứ tự thời gian (`transcriptMessages`). */
  const messages = useMemo<KbMessage[]>(() => transcriptMessages(detail.data), [detail.data]);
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
    if (last && last.id !== (live?.sentAfter ?? null) && last.role === "assistant" && last.tier === done.tier) {
      setLive(null);
    }
  }, [messages, live?.done, live?.sentAfter]);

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
  /**
   * Sau `done`: nạp lại danh sách hội thoại; hội thoại MỚI ⇒ đổi URL (lượt tạm được giữ
   * tới khi transcript có đúng `message_id` — effect ở trên); cùng hội thoại ⇒ nạp lại
   * transcript. Không có id ⇒ giữ lượt tạm trên màn.
   */
  const settle = useCallback(
    async (done: KbDone | null) => {
      if (!done?.conversation_id) return;
      await qc.invalidateQueries({ queryKey: ["kb", "conversations"] });
      // Công tắc có thể vừa tắt / bật: làm tươi thông báo tạm dừng của màn chat (R-41).
      void qc.invalidateQueries({ queryKey: CHAT_SWITCH_KEYS.notice });
      if (done.conversation_id !== conversationId) {
        onConversationCreated(done.conversation_id);
        return;
      }
      await qc.invalidateQueries({ queryKey: conversationKey(done.conversation_id) });
    },
    [conversationId, onConversationCreated, qc],
  );

  const send = useCallback(
    async (
      message: string,
      extra: {
        scopeId?: number | null; sectionId?: number | null; intentLabel?: string | null;
        form?: KbChatForm; shown?: string;
      } = {},
    ) => {
      const question = message.trim();
      if (!question) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setStreamError("");
      setLive({ question, shown: extra.shown, sentAfter: lastMessageId, text: "", toolNote: "", progress: null, standaloneQuestion: "", done: null, streaming: true });
      // Holder (không dùng biến thường): TypeScript không theo được phép gán bên
      // trong callback, nên biến thường sẽ bị hẹp kiểu xuống `null`.
      const result: { done: KbDone | null } = { done: null };
      let failed = "";
      try {
        await kbApi.chat(
          {
            conversation_id: conversationId ?? liveRef.current?.done?.conversation_id ?? null, // URL chưa đổi ⇒ vẫn hội thoại của `done`
            message: question,
            // Chỉ gửi khi người dùng vừa chọn ở lượt này; các lượt sau server tự giữ (R-30).
            scope_id: extra.scopeId ?? (scopeTouched ? pinnedScope?.id ?? null : null),
            section_id: extra.sectionId ?? null,
            // Lựa chọn trên thẻ hỏi lại của Cổng ý định (R-1) — chỉ gửi khi có;
            // server kiểm lại nhãn theo quyền của người hỏi.
            ...(extra.intentLabel ? { intent_label: extra.intentLabel } : {}),
            // Giá trị thẻ form trong chat (access-request-chat-self-service R-1).
            ...(extra.form ? { form: extra.form } : {}),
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
              failed = data?.message_vi || streamBroken();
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
      await settle(result.done);
      // #2521: thẻ `auto_confirm` ⇒ tự xác nhận một lần, trong hội thoại CỦA lượt này; câu mới đã gửi ⇒ bỏ.
      if (controller.signal.aborted || abortRef.current !== controller) return;
      const auto = result.done?.cards?.find((c): c is KbConfirmCard => c.card === "confirm" && Boolean(c.auto_confirm));
      if (auto) autoConfirmRef.current?.(auto, result.done?.conversation_id ?? conversationId ?? null);
    },
    [chooseScope, conversationId, lastMessageId, pinnedScope, scopeTouched, settle],
  );

  /**
   * Theo dõi lượt chạy trong hội thoại (R-8/R-12). Lượt tạm hiện dòng "đang theo dõi" +
   * thẻ `run_status` cập nhật theo frame `card`; `done` thay bằng tin kết quả (đã ghi vào
   * hội thoại). Bị từ chối TRƯỚC stream (problem+json: 404/409/422) ⇒ câu tiếng Việt của
   * server + trả lại lượt cũ (thẻ xác nhận bấm lại được — cùng khoá chống trùng).
   */
  const follow = useCallback(
    async (request: RunFollowRequest) => {
      const before = liveRef.current;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setStreamError("");
      const question = request.kind === "recheck"
        ? request.option.label
        : before?.question || request.card.title;
      // Cùng câu với lượt tạm cũ ⇒ giữ mốc của nó để câu đã lưu vẫn bị ẩn (#2982).
      setLive({
        question, sentAfter: before?.question === question ? before.sentAfter : lastMessageId, text: "",
        toolNote: RUN_FOLLOW.following, progress: null,
        standaloneQuestion: "", done: null, streaming: true, runCard: null,
      });
      const result: { done: KbDone | null; started: boolean } = { done: null, started: false };
      let failed = "";
      const onEvent = (frame: SseEvent) => {
        if (frame.event === "card") {
          const card = frame.data as KbRunStatusCard | null;
          if (card?.card !== "run_status") return;
          result.started = true;
          setLive((prev) => (prev ? { ...prev, runCard: card } : prev));
        } else if (frame.event === "done") {
          const done = frame.data as KbDone;
          result.done = done;
          setLive((prev) => (prev
            ? { ...prev, text: done.reply, done, toolNote: "", streaming: false }
            : prev));
        } else if (frame.event === "error") {
          failed = (frame.data as { message_vi?: string } | null)?.message_vi || streamBroken();
        }
      };
      const conversation = request.kind === "confirm" && request.conversation !== undefined ? request.conversation : conversationId ?? null;
      try {
        if (request.kind === "confirm") {
          const { card, decision } = request;
          await kbApi.confirmFollow(
            { turn_id: card.turn_id, plan_hash: card.plan_hash, decision, follow: true,
              conversation_id: conversation },
            confirmIdempotencyKey(card), onEvent, controller.signal,
          );
        } else {
          await kbApi.recheck(
            { chip_id: request.option.id, conversation_id: conversation },
            recheckIdempotencyKey(request.option.id), onEvent, controller.signal,
          );
        }
      } catch (err) {
        failed = friendlyStreamError(err);
      }
      if (controller.signal.aborted) return;
      if (!failed && !result.done) failed = streamBroken();
      if (failed) {
        setStreamError(failed);
        // Đã có lượt chạy ⇒ giữ thẻ của nó (link trang lượt chạy); chưa ⇒ trả lượt cũ.
        setLive((prev) => (result.started && prev
          ? { ...prev, toolNote: "", streaming: false }
          : before));
        return;
      }
      await settle(result.done);
    },
    [conversationId, lastMessageId, settle],
  );

  const confirmRun = useCallback(
    (card: KbConfirmCard, decision: "approve" | "cancel") =>
      follow({ kind: "confirm", card, decision }),
    [follow],
  );
  useEffect(() => {
    autoConfirmRef.current = (card, conversation) => void follow({ kind: "confirm", card, decision: "approve", conversation });
  }, [follow]);

  const recheckRun = useCallback(
    (option: KbNextStepOption) => follow({ kind: "recheck", option }),
    [follow],
  );

  /** Chọn phạm vi cho câu hỏi mơ hồ: ghim chip + hỏi lại ĐÚNG câu hỏi đó. */
  const resendWithScope = useCallback(
    (question: string, scope: KbScopeOption) => {
      chooseScope(scope);
      return send(question, { scopeId: scope.id });
    },
    [chooseScope, send],
  );

  /** Chọn mục (R-31): hỏi lại đúng câu đó trong mục; bong bóng hiện nhãn mục đã chọn (#2966). */
  const resendWithSection = useCallback((question: string, option: KbClarifyOption) =>
    send(question, { sectionId: option.section_id, shown: option.label }), [send]);

  /** Chọn một việc trên thẻ hỏi lại của Cổng ý định: hỏi lại đúng câu đó, ghim nhãn. */
  const resendWithIntent = useCallback(
    (question: string, label: string) => send(question, { intentLabel: label }),
    [send],
  );

  /**
   * Phiếu trên thẻ vừa đổi: đọc lại thẻ theo người xem (hết nút, trạng thái cuối) + đếm lại nhịp
   * nạp để tin kết quả của lượt chạy tiếp về sớm (spec chat-inline-approval R-4).
   */
  const onApprovalDecided = useCallback(async () => {
    setRunPollNonce((n) => n + 1);
    if (conversationId) await qc.invalidateQueries({ queryKey: conversationKey(conversationId) });
  }, [conversationId, qc]);

  /** Gửi thẻ form trong chat: một lượt mới, nhãn = tiêu đề thẻ, giá trị đi trong `form`. */
  const submitForm = useCallback(
    (title: string, form: KbChatForm) => send(title, { form }),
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
    conversations, conversationItems, detail, messages: withoutLiveEcho(messages, live), detailScope, myScopes,
    live, streamError, activeScope,
    conversationQuery, searchConversations: setConversationQuery,
    send, resendWithScope, resendWithSection, resendWithIntent, submitForm, stop, chooseScope,
    confirmRun, recheckRun, onApprovalDecided,
  };
}
