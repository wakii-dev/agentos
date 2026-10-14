import { useCallback, useState } from 'react';

export interface SelectOption {
  value: string;
  label: string;
  selected: boolean;
}

export interface SelectOverlayState {
  options: SelectOption[];
  rect: { x: number; y: number; width: number; height: number };
}

type SelectOptionSender = (msg: { type: 'select_option'; value: string }) => void;

interface SelectOpenMessage {
  type?: string;
  options?: SelectOption[];
  rect?: SelectOverlayState['rect'];
}

/**
 * Native-`<select>` overlay shared by /sessions (LiveBrowserCapture) and the recording studio.
 *
 * A native `<select>` popup is rendered by the OS OUTSIDE the page DOM, so it can never appear
 * in the CDP screencast. The backend (`BrowserSession._handle_click`) intercepts the click and
 * forwards a `select_open` envelope (option list + the element rect); the consumer draws a
 * clickable HTML overlay over the canvas and applies the choice via `select_option`. The logic
 * was byte-identical in both surfaces — this is the single copy (no drift).
 */
export function useSelectOverlay(send: SelectOptionSender) {
  const [overlay, setOverlay] = useState<SelectOverlayState | null>(null);

  /** Feed every inbound WS text message here; returns true iff it was a `select_open` we consumed. */
  const handleMessage = useCallback((msg: SelectOpenMessage): boolean => {
    if (msg.type === 'select_open' && msg.rect) {
      setOverlay({ options: msg.options || [], rect: msg.rect });
      return true;
    }
    return false;
  }, []);

  /** Dismiss the overlay (e.g. a click anywhere outside an option). */
  const dismiss = useCallback(() => setOverlay(null), []);

  /** Apply an option: send `select_option` to the remote browser and close the overlay. */
  const pick = useCallback((value: string) => {
    send({ type: 'select_option', value });
    setOverlay(null);
  }, [send]);

  return { overlay, handleMessage, dismiss, pick };
}
