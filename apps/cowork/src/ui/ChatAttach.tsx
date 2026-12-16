/**
 * Đính kèm bảng tính trong chat (spec cowork-sheet-row-enrich H8).
 *
 * The person picks a spreadsheet with the HOST's dialog (the same `table` picker
 * "Dạy việc" uses) or drops it on the chat column; the host uploads it into the
 * open conversation and answers an `attachmentId`. This view holds only that id
 * and a chip — no path, no bytes, no request of its own. One attachment per
 * message for now.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Paperclip, X } from "lucide-react";

import { Badge, ErrorNote, Spinner } from "@/components/ui";

import {
  type ChatAttachment,
  type OfferedFile,
  chatAttach,
  isDesktopHost,
  onChatDrag,
  onChatFilesDropped,
  teachPickFiles,
} from "../ipc";

/** What the composer holds between "picked" and "sent". */
export type PendingAttachment =
  | { readonly phase: "uploading"; readonly name: string; readonly bytes: number }
  | { readonly phase: "ready"; readonly attachment: ChatAttachment; readonly conversationId: string };

/** The attach state the composer and the chat column share. */
export interface ChatAttachState {
  readonly enabled: boolean;
  readonly pending: PendingAttachment | null;
  readonly error: string;
  readonly dragOver: boolean;
  pick(): void;
  remove(): void;
  /** The ready attachment for THIS conversation, cleared once taken; `null` otherwise. */
  take(): ChatAttachment | null;
}

const COPY: Record<string, string> = {
  file_too_large: "Tệp quá lớn (tối đa 32 MB). Anh chị chọn tệp nhỏ hơn giúp em.",
  unsupported_format: "Chỉ đính kèm được bảng tính Excel hoặc CSV (.xlsx, .xls, .csv).",
  token_expired: "Tệp đã chọn hết hạn. Anh chị chọn lại tệp giúp em.",
  file_token_unknown: "Tệp đã chọn hết hạn. Anh chị chọn lại tệp giúp em.",
  file_not_readable: "Không đọc được tệp này trên máy. Anh chị kiểm tra tệp rồi chọn lại.",
  too_many_files: "Kéo thả nhiều tệp quá — anh chị thả từng bảng tính một giúp em.",
  not_authenticated: "Phiên đăng nhập đã hết. Anh chị đăng nhập lại nhé.",
};
const FALLBACK = "Chưa tải tệp lên được. Anh chị thử lại giúp em.";
export const STALE_CONVERSATION = "Cuộc trò chuyện đã đổi — anh chị đính kèm lại tệp giúp em.";
export const ONE_FILE_ONLY = "Mỗi lần chỉ gửi được một tệp — em lấy tệp đầu tiên.";

/** The error code of a host rejection: `{code}` from `chat_attach`, `code:detail` elsewhere. */
export function attachErrorCode(error: unknown): string {
  if (typeof error === "object" && error !== null && typeof (error as { code?: unknown }).code === "string") {
    return (error as { code: string }).code;
  }
  return String(error).split(":")[0] ?? "";
}

/** Plain-Vietnamese copy for a host rejection (or a drop refusal code). */
export function describeAttachError(error: unknown): string {
  return COPY[attachErrorCode(error)] ?? FALLBACK;
}

/** "tên · 12 KB" — what the chip says. */
export function chipLabel(name: string, bytes: number): string {
  const kb = Math.max(1, Math.round(bytes / 1024));
  return `${name} · ${kb.toLocaleString("vi-VN")} KB`;
}

export function useChatAttach(conversationId: () => string): ChatAttachState {
  const enabled = isDesktopHost();
  const [pending, setPending] = useState<PendingAttachment | null>(null);
  const [error, setError] = useState("");
  const [dragOver, setDragOver] = useState(false);
  // Read at upload/send time: the chat's accessor is re-created every render.
  const currentConversation = useRef(conversationId);
  currentConversation.current = conversationId;

  const upload = useCallback(
    (files: readonly OfferedFile[]) => {
      const file = files[0];
      if (!file) return;
      setError(files.length > 1 ? ONE_FILE_ONLY : "");
      const target = currentConversation.current();
      setPending({ phase: "uploading", name: file.name, bytes: file.bytes });
      chatAttach(file.token, target)
        .then((attachment) => setPending({ phase: "ready", attachment, conversationId: target }))
        .catch((e: unknown) => {
          setPending(null);
          setError(describeAttachError(e));
        });
    },
    [],
  );

  useEffect(() => {
    if (!enabled) return;
    const dropped = onChatFilesDropped((files, refused) => {
      setDragOver(false);
      if (refused) setError(describeAttachError(refused));
      else upload(files);
    });
    const drag = onChatDrag(setDragOver);
    return () => {
      void dropped.then((off) => off());
      void drag.then((off) => off());
    };
  }, [enabled, upload]);

  return {
    enabled,
    pending,
    error,
    dragOver,
    pick() {
      setError("");
      void teachPickFiles("table")
        .then(upload)
        .catch((e: unknown) => {
          // Closing the dialog is not a failure the person needs told about.
          if (!String(e).includes("file_dialog_cancelled")) setError(describeAttachError(e));
        });
    },
    remove() {
      setPending(null);
      setError("");
    },
    take() {
      if (pending?.phase !== "ready") return null;
      setPending(null);
      if (pending.conversationId !== currentConversation.current()) {
        setError(STALE_CONVERSATION);
        return null;
      }
      return pending.attachment;
    },
  };
}

/** The paperclip beside the input. */
export function ChatAttachButton({ attach, disabled }: { attach: ChatAttachState; disabled: boolean }) {
  if (!attach.enabled) return null;
  return (
    <button type="button" data-testid="chat-attach" aria-label="Đính kèm bảng tính" title="Đính kèm bảng tính (Excel, CSV)"
      disabled={disabled || attach.pending?.phase === "uploading"} onClick={attach.pick}
      className="grid h-10 w-10 shrink-0 cursor-pointer place-items-center rounded-xl text-muted transition hover:bg-card-2 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:cursor-not-allowed disabled:opacity-50">
      <Paperclip className="h-5 w-5" aria-hidden="true" />
    </button>
  );
}

/** What is being attached (uploading, or a chip with remove) and why it was not; above the input. */
export function ChatAttachTray({ attach }: { attach: ChatAttachState }) {
  const { pending } = attach;
  if (!attach.enabled || (!pending && !attach.error)) return null;
  return (
    <div className="flex flex-col gap-2 px-2 pt-1">
      {pending?.phase === "uploading" && <Spinner label={`Đang tải ${pending.name} lên…`} />}
      {pending?.phase === "ready" && (
        <span data-testid="chat-attach-chip" className="inline-flex items-center gap-1 self-start rounded-full bg-card-2 px-2 py-0.5">
          <Badge className="bg-transparent text-ink">{chipLabel(pending.attachment.filename, pending.attachment.bytes)}</Badge>
          <button type="button" data-testid="chat-attach-remove" aria-label={`Bỏ tệp ${pending.attachment.filename}`}
            onClick={attach.remove}
            className="cursor-pointer rounded p-1 text-muted hover:text-status-err focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </span>
      )}
      {attach.error && <div data-testid="chat-attach-error"><ErrorNote message={attach.error} /></div>}
    </div>
  );
}

/** The chat column's drop-target hint, shown while a drag hovers over it. */
export function ChatDropHint({ attach }: { attach: ChatAttachState }) {
  if (!attach.enabled || !attach.dragOver) return null;
  return (
    <p data-testid="chat-drop-hint" role="status"
      className="rounded-xl border border-dashed border-accent bg-accent/10 px-4 py-2 text-center text-sm text-ink">
      Thả bảng tính vào đây để đính kèm vào cuộc trò chuyện
    </p>
  );
}
