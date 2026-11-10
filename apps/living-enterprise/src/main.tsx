import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { requirePortalSession } from "./adapters/session";
import { useStore } from "./engine/store";
import "./styles.css";

declare global {
  interface Window {
    /** Dev-only handle so the browser smoke lane can drive playback deterministically (seek, select). */
    __livingEnterpriseStore?: typeof useStore;
  }
}
if (import.meta.env.DEV) window.__livingEnterpriseStore = useStore;

// Routes live under the build base ("/" in dev, "/living-enterprise/" in the portal image, spec R-33).
const basename = import.meta.env.BASE_URL.replace(/\/$/, "") || "/";

// Signed-in portal users only (R-33): no session ⇒ the gate redirects to the portal login, nothing renders.
void requirePortalSession(import.meta.env.DEV).then((ok) => {
  if (!ok) return;
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <BrowserRouter basename={basename}>
        <App />
      </BrowserRouter>
    </StrictMode>,
  );
});
