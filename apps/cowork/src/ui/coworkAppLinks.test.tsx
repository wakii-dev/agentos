/**
 * Review CW-9: a host error while taking the cold-start `rai-cowork://teach` link
 * is shown to the person, not swallowed (the Portal's "Mở trên Cowork" would
 * otherwise do nothing, silently). Signed out, so only the shell renders.
 */
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CoworkApp } from "./CoworkApp";

const off = () => Promise.resolve(() => {});

vi.mock("../ipc", () => ({
  isDesktopHost: () => true,
  authStatus: () => Promise.resolve({ authenticated: false, username: null, expires_in_s: null, flow: "none" }),
  authProviders: () => Promise.resolve([]),
  authLogin: vi.fn(),
  authSignOut: vi.fn(),
  onAuthEvent: () => off(),
  onRecordRequest: () => off(),
  recordRequestTake: () => Promise.resolve(null),
  onTeachOpen: () => off(),
  teachOpenTake: () => Promise.reject(new Error("ipc_unavailable")),
}));
vi.mock("./UpdateBanner", () => ({ UpdateBanner: () => null }));

afterEach(cleanup);

describe("the cold-start teach link (review CW-9)", () => {
  it("says the link could not be read when the host fails", async () => {
    render(<CoworkApp />);
    await waitFor(() => expect(screen.getByText(/Không đọc được liên kết mở phiên dạy việc/)).toBeTruthy());
  });
});
