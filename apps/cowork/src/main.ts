/**
 * Minimal webview entry: show whether the host answers, nothing more.
 *
 * This is a placeholder shell (T-35). T-8 points `build.frontendDist` at the
 * `services/ui-v2` build output and deletes this file — so resist adding product
 * UI here; it would be a second frontend to keep in sync.
 */
import { deviceStatus, isDesktopHost } from "./ipc";

const statusEl = document.querySelector<HTMLParagraphElement>("#status");

async function render(): Promise<void> {
  if (!statusEl) {
    return;
  }
  if (!isDesktopHost()) {
    statusEl.textContent = "Chạy ngoài host RAI Cowork — không có IPC.";
    return;
  }
  try {
    const status = await deviceStatus();
    statusEl.textContent = status.linked
      ? `Đã liên kết · policy v${status.policy_version ?? "?"}`
      : "Chưa liên kết máy.";
  } catch (error) {
    // Fail-loud: the skeleton host rejects with `not_implemented:T-8`, and that
    // is the message a developer needs to see, not a blank card.
    statusEl.textContent = `Host chưa trả lời: ${String(error)}`;
  }
}

void render();
