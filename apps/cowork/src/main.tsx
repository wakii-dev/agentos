/**
 * RAI Cowork webview entry. Two windows share this bundle:
 *
 * * **`main`** — chat, run tracking and a READ-ONLY inbox (no decision command:
 *   the capability is not granted to this window, B-P0-5);
 * * **`approval`** (`?window=approval`) — the host-owned decision surface.
 *
 * Both render with the ui-v2 design system (rules §3.7): one look for the
 * portal and Cowork.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import "./theme.css";
import { CoworkApp } from "./ui/CoworkApp";
import { DecisionView } from "./ui/DecisionView";

const isDecisionView = new URLSearchParams(window.location.search).get("window") === "approval";

const root = document.getElementById("root");
if (!root) throw new Error("thiếu phần tử #root");
createRoot(root).render(
  <StrictMode>{isDecisionView ? <DecisionView /> : <CoworkApp />}</StrictMode>,
);
