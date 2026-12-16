/**
 * The machine's job line: what it is running and what waits for its browser
 * (`device_queue`), and the one button for a job stopped on a code
 * (`device_job_continue`), or on a folder (`device_job_pick_folder`). Re-exported by `ipc.ts`, which stays the one import;
 * split out because `ipc.ts` is at its size budget (TD-1940).
 */
import { invoke } from "@tauri-apps/api/core";

/** One job this machine is running or holding for its browser (`device_queue`). */
export type QueueItem = {
  readonly job_id: string;
  /** The step, as the person knows it. */
  readonly label: string;
  /** Host of the site the job works on. */
  readonly site: string | null;
  readonly state: "running" | "waiting";
  /** 1-based place in the line, for a waiting job. */
  readonly position: number | null;
  /** The job stopped on a code only the person can type on the page. */
  readonly waiting_for_person: boolean;
};

/** What the machine is running and what waits for its browser — the host's own list. */
export async function deviceQueue(): Promise<unknown> {
  return await invoke<unknown>("device_queue");
}

/** "Tôi đã nhập xong" — the code was typed on the page; the stopped job carries on. */
export async function deviceJobContinue(jobId: string): Promise<unknown> {
  return await invoke<unknown>("device_job_continue", { jobId });
}

/**
 * "Chọn thư mục" — the host opens the system's folder dialog for this job and starts it
 * with what was chosen. `false` when the dialog was closed. The window never sees the path.
 */
export async function deviceJobPickFolder(jobId: string): Promise<boolean> {
  return await invoke<boolean>("device_job_pick_folder", { jobId });
}
