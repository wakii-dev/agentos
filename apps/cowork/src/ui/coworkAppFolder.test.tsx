/** The folder question belongs to the app, not to a tab (#3300): signed in ⇒ it is mounted. */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const off = () => Promise.resolve(() => {});
const auth = vi.hoisted(() => ({ signedIn: true }));

vi.mock("../ipc", () => ({
  isDesktopHost: () => true,
  authStatus: () => Promise.resolve({ authenticated: auth.signedIn, username: "an", expires_in_s: 60, flow: "none" }),
  authProviders: () => Promise.resolve([]),
  authLogin: vi.fn(), authSignOut: vi.fn(),
  onAuthEvent: () => off(), onRecordRequest: () => off(), onTeachOpen: () => off(),
  recordRequestTake: () => Promise.resolve(null), teachOpenTake: () => Promise.resolve(null),
}));
vi.mock("./FolderPrompt", () => ({ FolderPrompt: () => <p data-testid="folder-question" /> }));
vi.mock("./LoginPrompt", () => ({ LoginPrompt: () => null }));
vi.mock("./UpdateBanner", () => ({ UpdateBanner: () => null }));
vi.mock("./ChatPanel", () => ({ ChatPanel: () => null }));
vi.mock("./ConversationSidebar", () => ({ ConversationSidebar: () => null }));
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
