/** The folder question belongs to the app, not to a tab (#3300): signed in ⇒ it is mounted. */
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const off = () => Promise.resolve(() => {});
const auth = vi.hoisted(() => ({ signedIn: true, tell: (_: unknown) => {}, opened: 0 }));

vi.mock("../ipc", () => ({
  isDesktopHost: () => true,
  authStatus: () => Promise.resolve({ authenticated: auth.signedIn, username: "an", expires_in_s: 60, flow: "none" }),
  authProviders: () => Promise.resolve([]),
  authLogin: vi.fn(), authSignOut: vi.fn(),
  onAuthEvent: (tell: (e: unknown) => void) => { auth.tell = tell; return off(); },
  onRecordRequest: () => off(), onTeachOpen: () => off(),
  recordRequestTake: () => Promise.resolve(null), teachOpenTake: () => Promise.resolve(null),
}));
vi.mock("./FolderPrompt", () => ({ FolderPrompt: () => <p data-testid="folder-question" /> }));
vi.mock("./LoginPrompt", () => ({ LoginPrompt: () => null }));
vi.mock("./MachineLinkNotice", () => ({ MachineLinkNotice: () => null }));
vi.mock("./UpdateBanner", () => ({ UpdateBanner: () => null }));
vi.mock("./ChatPanel", () => ({ ChatPanel: () => null }));
vi.mock("./ConversationSidebar", async () => {
  const { useState } = await import("react");
  // Like the real list: what it holds is loaded once, when it is mounted.
  return { ConversationSidebar: () => <p data-testid="list">{useState(() => ++auth.opened)[0]}</p> };
});
vi.mock("./InboxPanel", () => ({ InboxPanel: () => null }));

import { CoworkApp } from "./CoworkApp";

afterEach(cleanup);

it("is mounted whichever tab is open, and only for a signed-in person", async () => {
  render(<CoworkApp />);
  expect(await screen.findByTestId("folder-question")).toBeTruthy();
  cleanup();
  auth.signedIn = false;
  render(<CoworkApp />);
  await new Promise((done) => setTimeout(done, 20));
  expect(screen.queryByTestId("folder-question")).toBeNull();
});

it("starts the panels over when another person signs in, and only then (#3301)", async () => {
  auth.signedIn = true;
  render(<CoworkApp />);
  const first = (await screen.findByTestId("list")).textContent;
  const now = (username: string) => act(() => auth.tell({
    status: { authenticated: true, username, expires_in_s: 60, flow: "pkce" }, error: null,
  }));
  now("an");
  expect(screen.getByTestId("list").textContent).toBe(first);
  now("binh");
  await waitFor(() => expect(screen.getByTestId("list").textContent).not.toBe(first));
});
