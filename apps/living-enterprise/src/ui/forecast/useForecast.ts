/**
 * The forecast of the department being tried, read once a second from the one feed (`selectFeed`) and the
 * roster (spec R-25, R-26): the office's clock moves every frame, a forecast does not need to. The change is
 * `store.whatIf` when one is open (the proposal card's "Thử nếu như" fills it, T-17), else the team as it is.
 */
import { useEffect, useMemo, useState } from "react";
import type { DepartmentId, WhatIfChange } from "@/domain/types";
import { forecastTeam, type TeamForecast } from "@/domain/forecast";
import { selectFeed } from "@/engine/feed";
import { useStore, type AppState } from "@/engine/store";
import { forecastContextOf, type ForecastContext } from "./base";
import { startChange } from "./model";

const POLL_MS = 1_000;

export function readForecastContext(s: AppState, groupId: DepartmentId): ForecastContext {
  return forecastContextOf(groupId, { feed: selectFeed(s), workers: s.workers, summary: s.liveSummary, wallNow: Date.now() });
}

export interface Forecast {
  ctx: ForecastContext;
  change: WhatIfChange;
  forecast: TeamForecast;
}

/** Polls while `groupId` is set; null when it is not. */
export function useForecast(groupId: DepartmentId | null): Forecast | null {
  const whatIf = useStore((s) => s.whatIf);
  const mode = useStore((s) => s.mode);
  const [ctx, setCtx] = useState<ForecastContext | null>(null);
  useEffect(() => {
    if (!groupId) return;
    const poll = () => setCtx(readForecastContext(useStore.getState(), groupId));
    poll();
    const id = window.setInterval(poll, POLL_MS);
    return () => window.clearInterval(id);
  }, [groupId, mode]);
  return useMemo(() => {
    if (!groupId || !ctx || ctx.groupId !== groupId || ctx.mode !== mode) return null;
    const change = whatIf && whatIf.groupId === groupId ? whatIf : startChange(ctx);
    return { ctx, change, forecast: forecastTeam(ctx.base, change) };
  }, [ctx, whatIf, groupId, mode]);
}
