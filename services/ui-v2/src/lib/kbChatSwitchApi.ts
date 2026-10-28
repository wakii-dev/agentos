/**
 * Typed API cho **công tắc tạm dừng chatbot KB** (spec kb-doc-faq-lifecycle v2 R-40, D-18).
 *
 * Cùng quy ước với `lib/kbLifecycleApi.ts`: mọi request qua `lib/http.ts` (rules.md §3.7 —
 * cấm raw fetch), route KB không prefix `/api` ở backend (rules.md §5.6).
 *
 * Quyền: đọc trạng thái + nhật ký = `kb.admin`; Bật / Tắt / sửa thông báo = `kb.config`;
 * `notice` (thông báo cho nhân viên) = `kb.read`. Mọi thao tác GHI mang `row_version`
 * của lần đọc (D-12): thiếu ⇒ 422 `fields.row_version`, cũ ⇒ 409 `STALE_VERSION`
 * (đọc bằng `staleVersionOf`). 409 `INVALID_TRANSITION` = đã tắt / đã bật rồi;
 * 409 `SWITCH_NOT_INITIALISED` = đơn vị chưa có công tắc (Bật hoặc Tắt một lần trước).
 */
import { call, qs } from "@/lib/http";
import type {
  KbChatSwitchLogPage, KbChatSwitchMessageInput, KbChatSwitchNotice, KbChatSwitchOffInput,
  KbChatSwitchOnInput, KbChatSwitchState,
} from "@/lib/kbChatSwitchTypes";

/** Số dòng nhật ký mỗi trang — bằng mặc định server (`kb_chat_switch.LOG_DEFAULT_LIMIT`). */
export const CHAT_SWITCH_LOG_PAGE_SIZE = 50;

export const kbChatSwitchApi = {
  /** Trạng thái công tắc của đơn vị (thanh đỏ trên mọi màn quản trị KB đọc từ đây). */
  getSwitch(): Promise<KbChatSwitchState> {
    return call(`/kb/chat-switch`);
  },

  /**
   * Thông báo cho màn chat của nhân viên: `{state, message, contact}`. Không đọc được
   * công tắc ⇒ backend trả `state: "off"` + thông báo mặc định (fail-closed).
   */
  getNotice(): Promise<KbChatSwitchNotice> {
    return call(`/kb/chat-switch/notice`);
  },

  /** Tắt chatbot trên mọi kênh — lý do bắt buộc, `confirm: true` (hộp xác nhận). */
  turnOff(input: KbChatSwitchOffInput): Promise<KbChatSwitchState> {
    return call(`/kb/chat-switch/off`, { method: "POST", body: input });
  },

  /** Bật lại chatbot (ghi chú tuỳ chọn). */
  turnOn(input: KbChatSwitchOnInput): Promise<KbChatSwitchState> {
    return call(`/kb/chat-switch/on`, { method: "POST", body: input });
  },

  /** Sửa thông báo tạm dừng + đầu mối liên hệ; trạng thái bật/tắt không đổi. */
  putMessage(input: KbChatSwitchMessageInput): Promise<KbChatSwitchState> {
    return call(`/kb/chat-switch/message`, { method: "PUT", body: input });
  },

  /**
   * MỘT TRANG nhật ký, mới nhất trước. Phân trang **cursor** (api-contract §3): trang sau
   * truyền `next_cursor` của trang trước; con trỏ lạ ⇒ 400 `INVALID_CURSOR`.
   */
  listLog(
    params: { cursor?: string | null; limit?: number } = {},
  ): Promise<KbChatSwitchLogPage> {
    const { cursor = null, limit = CHAT_SWITCH_LOG_PAGE_SIZE } = params;
    return call(`/kb/chat-switch/log${qs({ limit, cursor })}`);
  },
};
