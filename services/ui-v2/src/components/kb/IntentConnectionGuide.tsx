/**
 * Thẻ hướng dẫn đăng ký kết nối cá nhân (spec access-request-chat-self-service R-17).
 *
 * Các bước đọc chạy bằng mã truy cập cá nhân (PAT) của chính người xin (`runner_pat`).
 * Người chưa đăng ký ⇒ chat nói rõ phải làm gì, kèm link "Kết nối của tôi" và 3 bước.
 * Đăng ký xong, lượt chạy đang chờ (`awaiting_login`) tự chạy tiếp — không phải gõ lại.
 *
 * Hiện khi server cho biết (dữ liệu, không đoán theo hệ thống nào):
 *  - thẻ `run_status` ở pha `awaiting_login`, hoặc
 *  - thẻ `next_steps` có link tới trang "Kết nối của tôi".
 */
import { useId } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, KeyRound } from "lucide-react";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "kb.intent-connection-guide.title", defaultMessage: "Anh chị cần đăng ký kết nối trước", description: "Tiêu đề hướng dẫn kết nối" },
  lead: { id: "kb.intent-connection-guide.lead", defaultMessage: "Em đọc thông tin bằng mã truy cập cá nhân (PAT) của chính anh chị, nên cần anh chị đăng ký một lần ở «Kết nối của tôi».", description: "Giải thích" },
  step1: { id: "kb.intent-connection-guide.step1", defaultMessage: "Mở «Kết nối của tôi» bằng nút bên dưới.", description: "Bước 1" },
  step2: { id: "kb.intent-connection-guide.step2", defaultMessage: "Chọn hệ thống (vd Jira, Confluence) rồi dán mã truy cập cá nhân (PAT) tạo ở trang hồ sơ của hệ thống đó.", description: "Bước 2" },
  step3: { id: "kb.intent-connection-guide.step3", defaultMessage: "Bấm lưu rồi quay lại đây — việc đang chờ sẽ tự chạy tiếp, anh chị không phải gõ lại.", description: "Bước 3" },
  open: { id: "kb.intent-connection-guide.open", defaultMessage: "Mở Kết nối của tôi", description: "Nút mở trang kết nối" },
});

/** Route "Kết nối của tôi" (`App.tsx`, mục nav `lib/nav.ts`). */
export const MY_CONNECTIONS_PATH = "/my-connections";

export const CONNECTION_GUIDE = {
  get title(): string { return t(MSG.title); },
  get lead(): string { return t(MSG.lead); },
  get steps(): readonly string[] { return [t(MSG.step1), t(MSG.step2), t(MSG.step3)]; },
  get open(): string { return t(MSG.open); },
};

/** Link `next_steps` trỏ tới "Kết nối của tôi" (đường dẫn thuần, đã qua `isPortalPath`). */
export function isConnectionsLink(path: string): boolean {
  return path === MY_CONNECTIONS_PATH || path.startsWith(`${MY_CONNECTIONS_PATH}/`);
}

export function IntentConnectionGuide({ to = MY_CONNECTIONS_PATH }: { to?: string }) {
  const titleId = useId();
  return (
    <section
      className="rounded-xl border border-line bg-status-warn-bg/40 p-3 text-sm text-ink"
      aria-labelledby={titleId}
      data-card="connection_guide"
    >
      <p id={titleId} className="flex items-center gap-2 font-semibold">
        <KeyRound className="h-4 w-4 text-status-warn" aria-hidden="true" />
        {CONNECTION_GUIDE.title}
      </p>
      <p className="mt-1 text-xs text-muted">{CONNECTION_GUIDE.lead}</p>
      <ol className="mt-2 list-decimal space-y-1 pl-5 text-xs">
        {CONNECTION_GUIDE.steps.map((step) => <li key={step}>{step}</li>)}
      </ol>
      <Link
        to={to}
        className="mt-3 inline-flex items-center gap-1 rounded-full border border-line bg-card px-3 py-1.5 text-xs font-semibold text-ink hover:border-accent/35"
      >
        {CONNECTION_GUIDE.open} <ExternalLink className="h-3 w-3" aria-hidden="true" />
      </Link>
    </section>
  );
}
