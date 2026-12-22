// Copy người dùng qua defineMessages; label dữ liệu giữ nguyên.
/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { getChat, type ChatInfo } from "@/lib/session";
import type { BotBubble } from "@/lib/companyTypes";

const msgs = defineMessages({
  title: { id: "shell.botm.title", defaultMessage: "Cài đặt bot", description: "Tiêu đề modal cài đặt bot" },
  kind: { id: "shell.botm.kind", defaultMessage: "Loại", description: "Nhãn loại session" },
  repo: { id: "shell.botm.repo", defaultMessage: "Repo/Workspace", description: "Nhãn repo" },
  state: { id: "shell.botm.state", defaultMessage: "Trạng thái", description: "Nhãn trạng thái" },
  lastMsg: { id: "shell.botm.last-msg", defaultMessage: "Tin nhắn cuối", description: "Nhãn tin nhắn cuối" },
  terminal: { id: "shell.botm.terminal", defaultMessage: "Worker terminal — chỉ xem (orca giới hạn nhắn theo ID).", description: "Ghi chú terminal" },
  chatNote: { id: "shell.botm.chat-note", defaultMessage: "Chat trực tiếp trong panel phiên (click bubble).", description: "Ghi chú chat" },
  modelNote: { id: "shell.botm.model-note", defaultMessage: "Đổi model/effort per-session: orca có RPC nhưng portal chưa mở (schema picks chưa chốt).", description: "Ghi chú model per-session" },
  defaultsCta: { id: "shell.botm.defaults-cta", defaultMessage: "Mở default theo loại agent", description: "Nút mở cài đặt chung" }, // naming-ignore: tên field/key của orca // lint-copy-jargon-ignore: tên setting của orca
});

/** Modal cài đặt bot: info thật + state live (poll /chat). Per-session model
 * picks chờ schema orca chốt — hiển thị trung thực. */
export function BotSettingsModal({ bot, botId, onClose }: {
  botId: string;
  bot: BotBubble | null;
  onClose: () => void;
}) {
  const [live, setLive] = useState<ChatInfo | null>(null);
  useEffect(() => {
    const tick = () => {
      getChat(botId).then(setLive).catch(() => undefined);
    };
    tick();
    const iv = setInterval(tick, 3000);
    return () => clearInterval(iv);
  }, [botId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const name = live?.title ?? bot?.name ?? botId;
  const kind = live?.kind ?? bot?.kind ?? "chat";
  const repo = bot?.repo ?? "";
  const state = live?.state ?? bot?.status ?? "…";

  return (
    <div className="bbgo-modal-backdrop" onClick={onClose}>
      <div className="bbgo-modal" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center">
          <h2 className="text-base font-semibold bbgo-text">{name}</h2>
          <span className="bbgo-muted ml-2 text-xs">· {t(msgs.title)}</span>
          <button onClick={onClose} aria-label="close" className="bbgo-muted ml-auto text-lg hover:text-white">×</button>
        </div>
        <dl className="mt-3 flex flex-col gap-2 text-sm">
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.kind)}</dt>
            <dd className="bbgo-text font-mono text-xs">{kind}</dd>
          </div>
          <div className="flex justify-between gap-4">
            <dt className="bbgo-muted">{t(msgs.state)}</dt>
            <dd className="bbgo-text font-mono text-xs">{state}</dd>
          </div>
          {repo && (
            <div className="flex justify-between gap-4">
              <dt className="bbgo-muted">{t(msgs.repo)}</dt>
              <dd className="bbgo-text font-mono text-xs">{repo}</dd>
            </div>
          )}
          {live?.lastAssistantMessage && (
            <div className="flex flex-col gap-1">
              <dt className="bbgo-muted">{t(msgs.lastMsg)}</dt>
              <dd className="bbgo-card-row px-2 py-1.5 text-xs bbgo-text">{live.lastAssistantMessage}</dd>
            </div>
          )}
        </dl>
        <p className="mt-3 text-xs bbgo-muted">
          {kind === "terminal" ? t(msgs.terminal) : t(msgs.chatNote)}
        </p>
        <p className="mt-1 text-xs bbgo-muted">{t(msgs.modelNote)}</p>
        <div className="mt-3 flex justify-end">
          <button onClick={onClose} className="bbgo-chip">{t(msgs.defaultsCta)}</button>
        </div>
      </div>
    </div>
  );
}
