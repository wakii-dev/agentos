import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import { initTelemetry } from './lib/telemetry';
import { attemptChunkReload } from './lib/chunkReload';
import './styles.css';

// Initialize OpenTelemetry browser SDK before React mounts so document-load
// instrumentation can capture the initial navigation timing. No-op when
// `VITE_TELEMETRY_ENABLED !== "true"` — see ADR-0004 + S13 E9.
initTelemetry();

// Vite's official deploy version-skew recovery: when a dynamic import fails
// (e.g. the previous build's hashed chunks were deleted by the new deploy),
// Vite dispatches `vite:preloadError`. We reload once (sessionStorage-guarded)
// to fetch a fresh index.html referencing the new chunk names. We do NOT call
// preventDefault, so if the guard suppresses the reload the error still
// propagates to the ErrorBoundary fallback instead of silently hanging.
// See https://vite.dev/guide/build#load-error-handling (verified via Context7).
window.addEventListener('vite:preloadError', () => {
  attemptChunkReload();
});

createRoot(document.getElementById('root')!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);
