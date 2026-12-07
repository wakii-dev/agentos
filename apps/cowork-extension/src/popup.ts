/**
 * The toolbar popup (#2658): asks the service worker what is running, shows it,
 * and offers "Dừng". Everything it shows comes from [`popupView`]; every text is
 * set with `textContent`, never as HTML.
 *
 * Polls once a second while open — a popup lives only as long as it is shown,
 * so there is nothing to clean up.
 */
import { type PopupRequest, type PopupStatus, type PopupView, popupView } from "./popup-status";

const POLL_MS = 1_000;

function el(id: string): HTMLElement {
  const found = document.getElementById(id);
  if (!found) throw new Error(`popup.html has no #${id}`);
  return found;
}

function show(id: string, text: string | undefined): void {
  const node = el(id);
  node.textContent = text ?? "";
  node.hidden = !text;
}

function render(view: PopupView): void {
  el("dot").className = `dot ${view.connection.ok ? "ok" : "down"}`;
  el("connection").textContent = view.connection.text;
  show("hint", view.hint);
  el("job").hidden = !view.job;
  show("job-title", view.job?.title);
  show("job-site", view.job?.site);
  show("job-detail", view.job?.detail);
  const percent = view.job?.percent;
  el("job-bar").hidden = percent === undefined;
  el("job-bar-fill").style.width = `${percent ?? 0}%`;
  el("stop-area").hidden = !view.stop;
  show("note", view.note);
}

async function ask(request: PopupRequest): Promise<void> {
  let status: PopupStatus | null = null;
  try {
    status = ((await chrome.runtime.sendMessage(request)) as PopupStatus | undefined) ?? null;
  } catch (error) {
    // The worker was restarting; the next poll asks again.
    console.warn("[cowork] popup request failed", error);
  }
  render(popupView(status));
}

const stop = el("stop") as HTMLButtonElement;
stop.addEventListener("click", () => {
  stop.disabled = true;
  void ask({ type: "popup.stop" }).finally(() => {
    stop.disabled = false;
  });
});

void ask({ type: "popup.status" });
setInterval(() => void ask({ type: "popup.status" }), POLL_MS);
