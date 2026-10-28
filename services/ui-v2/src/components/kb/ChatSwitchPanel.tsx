/**
 * Sub-tab **"⏻ Kill switch"** trong Cấu hình của màn quản trị KB (spec kb-doc-faq-lifecycle
 * v2 R-41, R-40, D-18; T-22 — S10 gắn vào `KbAdmin`). Bố cục theo mockup
 * `mockup-kb-quan-tri_v2.html`: thẻ trạng thái (nút Tắt / Bật chỉ cho Quản trị), thẻ thông
 * báo + xem trước, nhật ký.
 *
 * Quyền do server quyết: ĐỌC cần `kb.admin` (403 ⇒ câu "không có quyền xem"), GHI cần
 * `kb.config` — thiếu thì panel chỉ xem (không nút, ô khoá). Cấp 1 / Cấp 2 không thấy nút
 * (§6 #5). Một lần ghi đặt trạng thái mới vào cache chung ⇒ dải đỏ đổi ngay.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fmtDateTime } from "@/lib/format";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import {
  CHAT_SWITCH_COPY as COPY, CHAT_SWITCH_KEYS, CHAT_SWITCH_STATE_LABEL,
} from "@/lib/kbChatSwitchLabels";
import { ChatSwitchDialog, type ChatSwitchDialogMode } from "@/components/kb/ChatSwitchDialogs";
import { ChatSwitchLog } from "@/components/kb/ChatSwitchLog";
import { ChatSwitchMessageForm } from "@/components/kb/ChatSwitchMessageForm";
import { ConfigReadOnlyNote, RefusedNote, useCanConfigure } from "@/components/kb/LifecycleConfigShared";
import { Badge, Button, Card, Spinner } from "@/components/ui";

export function ChatSwitchPanel() {
  const canWrite = useCanConfigure();
  const [dialog, setDialog] = useState<ChatSwitchDialogMode | null>(null);
  const [note, setNote] = useState<{ text: string; conflict: boolean } | null>(null);
  const state = useQuery({ queryKey: CHAT_SWITCH_KEYS.state, queryFn: () => kbChatSwitchApi.getSwitch() });

  if (state.isLoading) return <Spinner label="Đang tải trạng thái chatbot…" />;
  if (state.isError || !state.data) return <RefusedNote err={state.error} what="công tắc chatbot" />;
  const s = state.data;
  const off = s.state === "off";
  const badge = CHAT_SWITCH_STATE_LABEL[s.state];

  return (
    <div className="flex flex-col gap-5">
      {!canWrite && <ConfigReadOnlyNote />}
      <Card>
        <section aria-labelledby="kb-chat-switch-state" className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h2 id="kb-chat-switch-state" className="text-base font-semibold text-ink">Trạng thái chatbot</h2>
            <Badge className={badge.cls}>{badge.text}</Badge>
            <span className="grow" />
            {canWrite && (
              off ? (
                <Button onClick={() => { setNote(null); setDialog("on"); }}>{COPY.turnOn}</Button>
              ) : (
                <Button variant="danger" onClick={() => { setNote(null); setDialog("off"); }}>{COPY.turnOff}</Button>
              )
            )}
          </div>
          {!off && <p className="text-sm text-muted">{COPY.onHint}</p>}
          {off && (
            <p className="rounded-xl bg-status-err-bg px-3 py-2 text-sm text-status-err">
              {s.seeded
                ? <>Tắt bởi <b>{s.changed_by || "—"}</b> lúc {fmtDateTime(s.changed_at)} · Lý do: {s.reason || "—"}</>
                : COPY.notSeeded}
            </p>
          )}
          {note && (
            <p
              className={note.conflict ? "text-sm text-status-warn" : "text-sm text-status-ok"}
              role={note.conflict ? "alert" : "status"}
            >
              {note.text}
            </p>
          )}
        </section>
      </Card>
      <ChatSwitchMessageForm current={s} canWrite={canWrite} />
      <ChatSwitchLog />
      {dialog && (
        <ChatSwitchDialog
          mode={dialog}
          current={s}
          onClose={() => setDialog(null)}
          onDone={(text, conflict) => { setDialog(null); setNote({ text, conflict }); }}
        />
      )}
    </div>
  );
}
