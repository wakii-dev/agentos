/**
 * Adapter contract between the platform and the visualization store (meta-prompt §17).
 * Demo adapter = scripted missions (DEMO). Live adapter = read-only AgentOS BFF endpoints.
 * Neither adapter ever triggers a workflow or writes to the platform.
 */
import type { Worker, WorkerState } from "@/domain/types";

export interface PlatformSnapshot {
  workers: Worker[];
  states: Record<string, WorkerState>;
  /** Provenance for every number produced by this adapter. */
  provenance: "simulated" | "measured";
  fetchedAt: number;
}

export interface PlatformAdapter {
  readonly kind: "demo" | "live";
  /** Start feeding the store; returns a disposer. Must never throw synchronously. */
  connect(): () => void;
}
