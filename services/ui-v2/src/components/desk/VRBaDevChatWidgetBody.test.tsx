import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { VRBaDevChatWidgetBody } from "./VRBaDevChatWidgetBody";

const mockOnAuthStateChanged = vi.fn();
const mockSignInWithGoogle = vi.fn();
const mockTestConnection = vi.fn().mockResolvedValue(true);

vi.mock("firebase/auth", () => ({
  onAuthStateChanged: (...args: unknown[]) => mockOnAuthStateChanged(...args),
}));

vi.mock("@/lib/firebase", () => ({
  auth: {},
  db: {},
  OperationType: {
    CREATE: "create",
    UPDATE: "update",
    DELETE: "delete",
    LIST: "list",
    GET: "get",
    WRITE: "write",
  },
  handleFirestoreError: (err: unknown) => {
    throw err;
  },
  signInWithGoogleDesk: (...args: unknown[]) => mockSignInWithGoogle(...args),
  signOutDesk: vi.fn(),
  testConnection: () => mockTestConnection(),
}));

describe("VRBaDevChatWidgetBody", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows Google Sign-In prompt when unauthenticated without blocking the desk", async () => {
    mockOnAuthStateChanged.mockImplementation((_auth, cb: (u: null) => void) => {
      cb(null);
      return () => undefined;
    });

    render(<VRBaDevChatWidgetBody />);

    await waitFor(() => {
      expect(screen.getByTestId("badev-google-signin")).toBeTruthy();
    });
    expect(screen.getByText("Giao tiếp BA ↔ DEV trực tiếp")).toBeTruthy();
    expect(mockTestConnection).toHaveBeenCalledTimes(1);
  });
});
