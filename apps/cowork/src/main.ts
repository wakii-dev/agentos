/**
 * Webview entry. Two views, one bundle:
 *
 * * **`main`** — login, chat, the live run card and a read-only inbox.
 * * **`approval`** (`?window=approval`) — the host-owned decision surface. It
 *   renders a row the HOST fetched and emitted, and it is the only view with the
 *   capability to send a decision (B-P0-5). It never renders knowledge-base
 *   text, so there is nothing injectable in the one window that can decide.
 *
 * Login differs by environment, deliberately (plan AD-3): inside the host it is
 * PKCE in the system browser against the realm the host is configured with, and
 * the username/password fields are **removed from the document** rather than
 * hidden — the shipped desktop build has no business carrying a password box
 * that posts to `/auth/login`. In the plain-web bundle that the Playwright lane
 * drives there is no host, so the dev login path is used and the bearer stays in
 * memory for the life of the page.
 *
 * Two things arrive without being asked for, and both are host-pushed events
 * rather than polling: a session renewed (or lost) in the background
 * (`cowork://auth`, so an expired session states itself instead of the UI going
 * quiet), and a new signed build (`cowork://update`).
 */
import { activeTransport, devLogin, webAuthenticated, webSignOut } from "./api";
import { createChatScreen } from "./chat";
import { createInbox, describeRow, toApprovalRow } from "./inbox";
import {
  type AuthStatus,
  authLogin,
  authSignOut,
  authStatus,
  decisionFromHostWindow,
  isDesktopHost,
  onAuthEvent,
  onReviewPayload,
  onUpdateEvent,
  updateInstall,
  updateRelaunch,
  updateStatus,
} from "./ipc";
import { createUpdateBanner } from "./update";
import { describeAuthError, describeDecisionError, describeSession } from "./session";

function need<T extends HTMLElement>(selector: string): T {
  const node = document.querySelector<T>(selector);
  if (!node) throw new Error(`thiếu phần tử ${selector}`);
  return node;
}

function isDecisionView(): boolean {
  return new URLSearchParams(window.location.search).get("window") === "approval";
}

/** The host-owned decision window. */
async function mountDecisionView(root: HTMLElement): Promise<void> {
  root.replaceChildren();
  const heading = document.createElement("h2");
  heading.textContent = "Phiếu chờ duyệt";
  const detail = document.createElement("p");
  detail.dataset.testid = "decision-row";
  detail.textContent = "Đang chờ dữ liệu từ ứng dụng…";
  const actions = document.createElement("div");
  actions.className = "actions";
  const status = document.createElement("p");
  status.className = "note";
  root.append(heading, detail, actions, status);

  const { getCurrentWindow } = await import("@tauri-apps/api/window");

  await onReviewPayload((payload) => {
    const row = toApprovalRow(payload);
    if (!row) {
      detail.textContent = "Không đọc được phiếu này.";
      return;
    }
    detail.textContent = describeRow(row);
    actions.replaceChildren();

    const decide = (decision: "approved" | "rejected", label: string, testid: string): void => {
      const element = document.createElement("button");
      element.type = "button";
      element.dataset.testid = testid;
      element.textContent = label;
      element.addEventListener("click", () => {
        element.disabled = true;
        void decisionFromHostWindow(row.approval_id, decision)
          .then(() => getCurrentWindow().close())
          .catch((error: unknown) => {
            element.disabled = false;
            status.textContent = describeDecisionError(error);
          });
      });
      actions.append(element);
    };
    decide("approved", "Duyệt", "decision-accept");
    decide("rejected", "Từ chối", "decision-reject");
  });
}

/** Chat + inbox. */
async function mountMainView(root: HTMLElement): Promise<void> {
  const transport = activeTransport();
  const feed = need<HTMLElement>("#feed");
  const inboxMount = need<HTMLElement>("#inbox");
  const authLine = need<HTMLElement>("#auth-status");
  const loginForm = need<HTMLFormElement>("#login");
  const composer = need<HTMLFormElement>("#composer");
  const input = need<HTMLInputElement>("#chat-input");
  const signOut = need<HTMLButtonElement>("#sign-out");

  const inbox = createInbox({
    mount: inboxMount,
    transport,
    onDecided(row) {
      // The run continues after the barrier clears; re-attach so the live card
      // moves on without the user asking again (plan §2.6).
      void chat.resumeRun(row.run_id);
    },
  });

  const chat = createChatScreen({
    feed,
    transport,
    onApproval() {
      void inbox.refresh();
    },
  });

  const showStatus = (status: AuthStatus): void => {
    authLine.textContent = describeSession(status.authenticated, status.username);
    loginForm.hidden = status.authenticated;
    composer.hidden = !status.authenticated;
    // Without it there is no way to switch from the requester to the manager.
    signOut.hidden = !status.authenticated;
    root.dataset.authenticated = String(status.authenticated);
  };

  const refreshAll = async (): Promise<void> => {
    await inbox.refresh();
  };

  if (isDesktopHost()) {
    // PKCE: the host opens the system browser and keeps the token.
    //
    // The dev username/password fields are REMOVED from the document, not just
    // hidden: this is the shipped desktop build, and a password box that posts
    // to `/auth/login` has no business existing in it — `hidden` would still
    // leave it reachable from the console and from a DOM-walking script.
    loginForm.querySelectorAll<HTMLElement>("[data-web-only]").forEach((node) => {
      node.remove();
    });
    need<HTMLButtonElement>('[data-testid="login-submit"]').textContent =
      "Đăng nhập bằng tài khoản công ty";

    // Session restored by the host before the window appeared, or renewed in the
    // background later. Subscribing BEFORE the first read means a renewal that
    // lands during startup is not missed.
    await onAuthEvent((event) => {
      showStatus(event.status);
      if (event.error) {
        // Stated, never silent: a lost session must send the user to the login
        // surface with a reason.
        authLine.textContent = describeAuthError(event.error);
      }
      if (event.status.authenticated) void refreshAll();
    });
    showStatus(await authStatus());

    const banner = createUpdateBanner({
      mount: need<HTMLElement>("#update-banner"),
      install: updateInstall,
      relaunch: updateRelaunch,
    });
    await onUpdateEvent((status) => banner.render(status));
    banner.render(await updateStatus());

    loginForm.addEventListener("submit", (event) => {
      event.preventDefault();
      authLine.textContent = "Đang mở trình duyệt để đăng nhập…";
      void authLogin()
        .then(async (status) => {
          showStatus(status);
          await refreshAll();
        })
        .catch((error: unknown) => {
          authLine.textContent = describeAuthError(error);
        });
    });
  } else {
    showStatus({
      authenticated: webAuthenticated(),
      username: null,
      expires_in_s: null,
      flow: "none",
    });
    loginForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const username = need<HTMLInputElement>("#login-username").value.trim();
      const password = need<HTMLInputElement>("#login-password").value;
      void devLogin(username, password)
        .then(async () => {
          showStatus({
            authenticated: true,
            username,
            expires_in_s: null,
            flow: "none",
          });
          await refreshAll();
        })
        .catch((error: unknown) => {
          authLine.textContent = `Đăng nhập không thành công: ${String(error)}`;
        });
    });
  }

  signOut.addEventListener("click", () => {
    const done = (status: AuthStatus): void => {
      showStatus(status);
      feed.replaceChildren();
      inboxMount.replaceChildren();
    };
    if (isDesktopHost()) {
      void authSignOut()
        .then(done)
        .catch((error: unknown) => {
          authLine.textContent = describeAuthError(error);
        });
    } else {
      webSignOut();
      done({ authenticated: false, username: null, expires_in_s: null, flow: "none" });
    }
  });

  composer.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = input.value;
    input.value = "";
    void chat.ask(text);
  });

  need<HTMLButtonElement>("#inbox-refresh").addEventListener("click", () => {
    void inbox.refresh();
  });
}

async function boot(): Promise<void> {
  const root = need<HTMLElement>("#app");
  if (isDecisionView()) {
    await mountDecisionView(root);
    return;
  }
  await mountMainView(root);
}

void boot().catch((error: unknown) => {
  // Fail visible: a blank window is the hardest bug to report.
  const root = document.querySelector("#app");
  if (root) root.textContent = `Không khởi động được giao diện: ${String(error)}`;
});
