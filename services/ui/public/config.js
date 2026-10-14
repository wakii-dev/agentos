// Runtime endpoint config. OVERWRITTEN at container start by the UI entrypoint
// (infra/docker/ui-entrypoint.sh) from AGENTOPS_API_BASE / AGENTOPS_WS_BASE env so one
// built image serves any environment without a rebuild. Empty here = the FE falls back
// to VITE_* (build-time) then same-origin "/api". See services/ui/src/lib/runtimeConfig.ts.
window.__APP_CONFIG__ = {};
