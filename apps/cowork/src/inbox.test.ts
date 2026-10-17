/**
 * The manager's inbox under overlapping refreshes.
 *
 * Refreshes DO overlap in the app: one fires on sign-in, one from the "Làm mới"
 * button, one after each decision. The list must end up showing every pending
 * row exactly once, and it must be the list of the latest read — an older read
 * resolving late may not overwrite a newer one.
 */
import { describe, expect, it } from "vitest";

import type { Transport } from "./api";
import { createInbox } from "./inbox";

function row(id: string): Record<string, unknown> {
  return {
    approval_id: id,
    run_id: `run_${id}`,
    step_id: "manager_approval",
    approver_role: "finance.approver",
    status: "pending",
    created_at: null,
    payload_json: {},
  };
}

/** A transport whose `approvals()` calls resolve only when the test says so. */
function deferredTransport() {
  const pending: Array<(value: unknown) => void> = [];
  const transport: Transport = {
    decisionMode: "direct",
    chat: () => Promise.resolve(),
    runEvents: () => Promise.resolve(),
    approvals: () => new Promise((resolve) => pending.push(resolve)),
    review: () => Promise.resolve(),
    decide: () => Promise.resolve({}),
  };
  return { transport, pending };
}

function renderedIds(mount: HTMLElement): string[] {
  return [...mount.querySelectorAll<HTMLElement>("[data-approval-id]")].map(
    (node) => node.dataset.approvalId ?? "",
  );
}

describe("inbox refresh", () => {
  it("renders each row once when two refreshes are in flight together", async () => {
    const mount = document.createElement("section");
    const { transport, pending } = deferredTransport();
    const inbox = createInbox({ mount, transport });

    const first = inbox.refresh();
    const second = inbox.refresh();
    pending[0]([row("appr_a")]);
    pending[1]([row("appr_a")]);
    await Promise.all([first, second]);

    expect(renderedIds(mount)).toEqual(["appr_a"]);
    expect(mount.querySelectorAll('[data-testid="inbox-accept-appr_a"]')).toHaveLength(1);
  });

  it("keeps the newest list when an older read resolves last", async () => {
    const mount = document.createElement("section");
    const { transport, pending } = deferredTransport();
    const inbox = createInbox({ mount, transport });

    const older = inbox.refresh();
    const newer = inbox.refresh();
    pending[1]([]); // newest read: the row was already decided
    await newer;
    pending[0]([row("appr_stale")]);
    await older;

    expect(renderedIds(mount)).toEqual([]);
    expect(mount.querySelector('[data-testid="inbox-empty"]')).not.toBeNull();
  });

  it("replaces an error from an earlier read instead of stacking under it", async () => {
    const mount = document.createElement("section");
    let fail = true;
    const transport: Transport = {
      ...deferredTransport().transport,
      approvals: () => (fail ? Promise.reject(new Error("offline")) : Promise.resolve([row("appr_b")])),
    };
    const inbox = createInbox({ mount, transport });

    await inbox.refresh();
    expect(mount.querySelector('[data-testid="inbox-error"]')).not.toBeNull();
    fail = false;
    await inbox.refresh();
    expect(mount.querySelector('[data-testid="inbox-error"]')).toBeNull();
    expect(renderedIds(mount)).toEqual(["appr_b"]);
  });
});
