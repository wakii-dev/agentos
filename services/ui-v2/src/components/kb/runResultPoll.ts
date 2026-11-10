/**
 * Tin kết quả của lượt chạy tới SAU cửa sổ chuyển tiếp (access-request-chat-self-service
 * R-12, T-6c). Cửa sổ `chat_stream.relay_run_status` chỉ giữ ≤ 150 s; lượt chạy chờ duyệt
 * có thể xong sau nhiều giờ — khi đó server ghi tin `run_result` vào hội thoại
 * (`kb_run_message`) nhưng Portal không có kênh đẩy nào. Hội thoại đang mở mà còn một lượt
 * chạy CHƯA kết thúc ⇒ nạp lại transcript theo nhịp (`GET /kb/conversations/{id}` đã mang
 * `next_step`, không thêm endpoint).
 *
 * Luật (một chỗ duy nhất):
 *  - "lượt chạy đang theo" = `run_id` trong `next_step` của tin trợ lý; trạng thái của nó
 *    là tin MỚI NHẤT mang `run_id` đó. Còn chờ ⇔ `kind === "run_follow"` VÀ `phase` không
 *    thuộc `TERMINAL_RUN_PHASES` (mirror `chat_card_schema.TERMINAL_RUN_PHASES`).
 *  - nhịp 10 s trong 5 phút đầu, rồi 30 s; dừng hẳn sau 30 phút. Đồng hồ đếm lại khi mở
 *    lại hội thoại hoặc khi tập lượt chạy đang chờ đổi (vd một lượt mới được gửi).
 *  - trang bị ẩn ⇒ không nạp (`refetchIntervalInBackground: false`).
 *  - tin `run_result` (hoặc pha cuối) của lượt đó về ⇒ dừng ngay ở lần nạp đó.
 *  - chờ tóm tắt (spec kb-chat-run-recap R-7): tin `run_result` MỚI NHẤT của một lượt mang
 *    `recap_expected: true`, chưa có tin `run_recap` của lượt đó, và tin kết quả ghi chưa quá
 *    `RUN_POLL.recapWaitMs` ⇒ nạp lại mỗi `RUN_POLL.recapMs`. Đồng hồ chờ tóm tắt tách riêng,
 *    KHÔNG đếm lại đồng hồ của lượt đang chờ; phía máy người dùng cũng chặn ở `recapWaitMs` kể
 *    từ lúc thấy (đồng hồ máy lệch server không kéo dài nhịp). Tóm tắt về hoặc hết hạn ⇒ thôi
 *    (tải lại vẫn thấy). Tin `run_recap` không bao giờ là lượt đang chờ.
 */
import { useCallback, useRef } from "react";
import type { InfiniteData } from "@tanstack/react-query";
import type { KbConversationDetail, KbMessage, KbRunPhase } from "@/lib/kbTypes";

/** Mirror `services/runtime/ai/chat_card_schema.py :: TERMINAL_RUN_PHASES`. */
export const TERMINAL_RUN_PHASES: ReadonlySet<KbRunPhase> = new Set<KbRunPhase>(
  ["degraded", "succeeded", "partially_failed", "failed", "cancelled"]);

export const RUN_POLL = {
  fastMs: 10_000,
  slowMs: 30_000,
  /** Hết khoảng này thì chuyển sang nhịp chậm. */
  fastForMs: 5 * 60_000,
  /** Trần: quá khoảng này thì thôi — tải lại / mở lại hội thoại vẫn thấy kết quả. */
  maxMs: 30 * 60_000,
  /** Chờ tin `run_recap` tối đa chừng này kể từ tin `run_result` báo sẽ có tóm tắt (R-7). */
  recapWaitMs: 120_000,
  /** Nhịp nạp lại khi đang chờ tóm tắt. */
  recapMs: 4_000,
} as const;

type TranscriptPages = InfiniteData<KbConversationDetail, unknown>;

/**
 * Các trang transcript ghép theo thứ tự thời gian. `pages[0]` là trang MỚI NHẤT (xem
 * `useKbChat`), nên đảo thứ tự TRANG rồi mới nối — trong một trang server đã trả tăng dần.
 */
export function transcriptMessages(data: TranscriptPages | undefined): KbMessage[] {
  return [...(data?.pages ?? [])].reverse().flatMap((page) => page.messages);
}

/**
 * `run_id` của các lượt chạy trong transcript mà tin mới nhất về chúng chưa phải kết quả.
 *
 * Một tin nói thay cả chuỗi chuyển giao (`chain_run_ids`, spec chat-inline-approval R-1): nó là
 * tin mới nhất của MỌI lượt trong chuỗi, nên kết quả của lượt con cũng khép tin cũ của lượt cha.
 * Tin chỉ được tính khi vẫn là tin mới nhất của chính lượt hiệu lực của nó, nếu không một tin
 * cũ còn đứng tên lượt cha (ngoài chuỗi của tin sau) sẽ giữ nhịp nạp tới hết trần 30 phút.
 */
export function pendingRunIds(messages: KbMessage[]): string[] {
  const latest = new Map<string, NonNullable<KbMessage["next_step"]>>();
  for (const m of messages) {
    const step = m.role === "assistant" ? m.next_step : null;
    if (!step?.run_id) continue;
    for (const id of step.chain_run_ids ?? []) latest.set(id, step);
    latest.set(step.run_id, step);
  }
  return [...new Set(latest.values())]
    .filter((step) => latest.get(step.run_id) === step)
    .filter((step) => step.kind === "run_follow" && !TERMINAL_RUN_PHASES.has(step.phase))
    .map((step) => step.run_id);
}

/**
 * `run_id` của các lượt đang chờ tin tóm tắt tự động lúc `now` (ms epoch, truyền vào để test
 * tất định). Chờ ⇔ tin mới nhất của lượt (không kể tin tóm tắt) là `run_result` mang
 * `recap_expected: true`, chưa có tin `run_recap` cùng `run_id`, và `created_at` của tin kết
 * quả cách `now` chưa tới `RUN_POLL.recapWaitMs`. `created_at` null / không đọc được ⇒ không chờ.
 */
export function awaitingRecapRunIds(messages: KbMessage[], now: number): string[] {
  const results = new Map<string, KbMessage>();
  const recapped = new Set<string>();
  for (const m of messages) {
    const step = m.role === "assistant" ? m.next_step : null;
    if (!step?.run_id) continue;
    if (step.kind === "run_recap") recapped.add(step.run_id);
    else if (step.kind === "run_result") results.set(step.run_id, m);
    else results.delete(step.run_id);
  }
  return [...results.entries()]
    .filter(([runId, m]) => {
      if (recapped.has(runId) || m.next_step?.recap_expected !== true || !m.created_at) return false;
      const at = Date.parse(m.created_at);
      return Number.isFinite(at) && now - at < RUN_POLL.recapWaitMs;
    })
    .map(([runId]) => runId);
}

/** Nhịp nạp lại sau `elapsedMs` kể từ khi bắt đầu chờ; `false` = thôi. */
export function runPollInterval(elapsedMs: number): number | false {
  if (elapsedMs >= RUN_POLL.maxMs) return false;
  return elapsedMs < RUN_POLL.fastForMs ? RUN_POLL.fastMs : RUN_POLL.slowMs;
}

/** Gộp nhịp của lượt đang chờ với nhịp chờ tóm tắt: còn chờ tóm tắt ⇒ nhịp nhanh hơn trong hai. */
export function withRecapPoll(runInterval: number | false, awaitingRecap: boolean): number | false {
  if (!awaitingRecap) return runInterval;
  return runInterval === false ? RUN_POLL.recapMs : Math.min(runInterval, RUN_POLL.recapMs);
}

/**
 * `refetchInterval` cho transcript của `conversationId`. TanStack Query tính lại hàm này
 * sau MỖI lần query cập nhật, nên lần nạp mang tin kết quả cũng là lần tắt nhịp.
 *
 * `nonce` đổi ⇒ đếm lại từ đầu: vừa quyết định phiếu trong chat thì kết quả tới sớm, dù đồng hồ
 * của lượt đang chờ đã chậm lại hoặc đã hết trần (spec chat-inline-approval R-4).
 */
export function useRunResultPoll(conversationId: string | undefined, nonce = 0) {
  /** Mốc bắt đầu chờ của (hội thoại, tập lượt đang chờ, nonce) — một trong ba đổi ⇒ đếm lại. */
  const since = useRef<{ key: string; at: number } | null>(null);
  /** Mốc máy người dùng bắt đầu thấy (hội thoại, tập lượt chờ tóm tắt) — chặn trần phía client. */
  const recapSince = useRef<{ key: string; at: number } | null>(null);
  return useCallback(
    (query: { state: { data?: TranscriptPages } }): number | false => {
      const messages = transcriptMessages(query.state.data);
      const now = Date.now();
      const pending = conversationId ? pendingRunIds(messages) : [];
      const awaiting = conversationId ? awaitingRecapRunIds(messages, now) : [];
      let runInterval: number | false = false;
      if (pending.length === 0) {
        since.current = null;
      } else {
        const key = `${conversationId}|${pending.sort().join(",")}|${nonce}`;
        if (since.current?.key !== key) since.current = { key, at: now };
        runInterval = runPollInterval(now - since.current.at);
      }
      let awaitingRecap = false;
      if (awaiting.length === 0) {
        recapSince.current = null;
      } else {
        const key = `${conversationId}|${awaiting.sort().join(",")}`;
        if (recapSince.current?.key !== key) recapSince.current = { key, at: now };
        awaitingRecap = now - recapSince.current.at < RUN_POLL.recapWaitMs;
      }
      return withRecapPoll(runInterval, awaitingRecap);
    },
    [conversationId, nonce],
  );
}
