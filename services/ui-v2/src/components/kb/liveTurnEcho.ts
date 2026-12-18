import type { KbMessage } from "@/lib/kbTypes";

/**
 * #2968 — server lưu câu người dùng cả ở lượt rẽ sang quy trình/tool; lượt đó (thẻ chọn
 * việc, form) không có hàng trợ lý nên lượt tạm còn trên màn sau khi transcript nạp lại.
 * Khi transcript kết thúc bằng hàng người dùng MỚI hơn lúc gửi (`sentAfter`) mà lượt tạm
 * còn hiện, hàng đó chính là câu của lượt tạm ⇒ bỏ khỏi danh sách vẽ để không hiện hai lần.
 */
export function withoutLiveEcho(
  messages: KbMessage[],
  live: { sentAfter?: KbMessage["id"] | null } | null,
): KbMessage[] {
  const last = messages[messages.length - 1];
  if (!live || !last || last.role !== "user" || last.id === (live.sentAfter ?? null)) return messages;
  return messages.slice(0, -1);
}
