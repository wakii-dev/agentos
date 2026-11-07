import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { useStore } from "./engine/store";
import "./styles.css";

declare global {
  interface Window {
    /** Dev-only handle so the browser smoke lane can drive playback deterministically (seek, select). */
    __livingEnterpriseStore?: typeof useStore;
  }
}
if (import.meta.env.DEV) window.__livingEnterpriseStore = useStore;

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
);
