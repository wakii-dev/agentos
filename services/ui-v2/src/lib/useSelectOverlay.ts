import { useCallback, useState } from "react";
import type { BrowserStreamMessage } from "@/lib/useBrowserStream";

export interface SelectOption {
  value: string;
  label: string;
  selected: boolean;
}

export interface SelectOverlayState {
  options: SelectOption[];
  rect: { x: number; y: number; width: number; height: number };
}

type SelectOptionSender = (msg: BrowserStreamMessage) => void;

interface SelectOpenMessage extends BrowserStreamMessage {
  options?: SelectOption[];
  rect?: SelectOverlayState["rect"];
}

/**
 * Overlay `<select>` native — dùng chung cho màn chụp phiên (LiveBrowserCapture) và studio dạy
 * portal (RecordingStudio), port từ v1 (services/ui/.../useSelectOverlay.ts) — MỘT bản, không drift.
 *
 * Popup của `<select>` native do OS vẽ NGOÀI DOM trang nên không bao giờ lọt vào screencast CDP.
 * Backend (`BrowserSession._handle_click`) chặn click, gửi envelope `select_open` (danh sách option
 * + rect phần tử); consumer vẽ overlay HTML clickable đè canvas rồi áp lựa chọn qua `select_option`.
 */
export function useSelectOverlay(send: SelectOptionSender) {
  const [overlay, setOverlay] = useState<SelectOverlayState | null>(null);

  /** Đưa mọi message WS text vào đây; trả true nếu đó là `select_open` đã tiêu thụ. */
  const handleMessage = useCallback((msg: BrowserStreamMessage): boolean => {
    const m = msg as SelectOpenMessage;
    if (m.type === "select_open" && m.rect) {
      setOverlay({ options: m.options ?? [], rect: m.rect });
      return true;
    }
    return false;
  }, []);

  /** Đóng overlay (vd click ra ngoài option). */
  const dismiss = useCallback(() => setOverlay(null), []);

  /** Áp một option: gửi `select_option` tới browser từ xa rồi đóng overlay. */
  const pick = useCallback(
    (value: string) => {
      send({ type: "select_option", value });
      setOverlay(null);
    },
    [send],
  );

  return { overlay, handleMessage, dismiss, pick };
}
