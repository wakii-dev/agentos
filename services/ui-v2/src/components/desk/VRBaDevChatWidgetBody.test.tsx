import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { VRBaDevChatWidgetBody } from "./VRBaDevChatWidgetBody";
import type { BaDevMessage, BaDevThread } from "./vrBaDevSync";

const mockOnAuthStateChanged = vi.fn();
const mockSignInWithGoogle = vi.fn();
const mockTestConnection = vi.fn().mockResolvedValue(true);
const mockSyncUserProfiles = vi.fn();
const mockSubscribeUserThreads = vi.fn();
const mockSubscribeThreadMessages = vi.fn();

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
  getGoogleAccessToken: vi.fn().mockReturnValue(null),
  clearGoogleAccessToken: vi.fn(),
  authorizeGoogleMeetToken: vi.fn(),
  signInWithGoogleDesk: (...args: unknown[]) => mockSignInWithGoogle(...args),
  signOutDesk: vi.fn(),
  testConnection: () => mockTestConnection(),
}));

vi.mock("./vrBaDevSync", async () => {
  const actual = await vi.importActual<typeof import("./vrBaDevSync")>("./vrBaDevSync");
  return {
    ...actual,
    syncUserProfiles: (...args: unknown[]) => mockSyncUserProfiles(...args),
    subscribeUserThreads: (...args: unknown[]) => mockSubscribeUserThreads(...args),
    subscribeThreadMessages: (...args: unknown[]) => mockSubscribeThreadMessages(...args),
  };
});

describe("VRBaDevChatWidgetBody", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows official Sign in with Google button and workflow preview when unauthenticated", async () => {
    mockOnAuthStateChanged.mockImplementation((_auth, cb: (u: null) => void) => {
      cb(null);
      return () => undefined;
    });

    render(<VRBaDevChatWidgetBody />);

    await waitFor(() => {
      expect(screen.getByTestId("badev-google-signin")).toBeTruthy();
    });
    expect(screen.getByText("Sign in with Google")).toBeTruthy();
    expect(screen.getByTestId("badev-open-workflow-guest")).toBeTruthy();
    expect(mockTestConnection).toHaveBeenCalledTimes(1);
  });

  it("emits live messages via onMessagesLoaded and bundles locked Decision Log to AI", async () => {
    const sampleThread: BaDevThread = {
      id: "th-42",
      ownerId: "u-1",
      title: "Thanh toán QR",
      jiraKey: "PAY-42",
      status: "open",
      memberUids: ["u-1"],
      openBlockerCount: 0,
      decisionCount: 1,
      lastMessagePreview: "Chốt Option A",
    };
    const sampleMessages: BaDevMessage[] = [
      {
        id: "m-1",
        threadId: "th-42",
        senderUid: "u-1",
        senderName: "Lan BA",
        senderRole: "ba",
        kind: "decision",
        body: "Dùng chuẩn VietQR v2",
        severity: "non_blocker",
        optionA: "",
        optionB: "",
        resolutionStatus: "resolved",
        selectedOption: "",
        decisionNote: "Dùng chuẩn VietQR v2",
        resolvedByUid: "u-1",
        resolvedByName: "Lan BA",
      },
    ];

    mockOnAuthStateChanged.mockImplementation((_auth, cb: (u: { uid: string; displayName: string }) => void) => {
      cb({ uid: "u-1", displayName: "Lan BA" });
      return () => undefined;
    });
    mockSyncUserProfiles.mockResolvedValue({
      uid: "u-1",
      displayName: "Lan BA",
      role: "ba",
    });
    mockSubscribeUserThreads.mockImplementation((_uid: string, cb: (list: BaDevThread[]) => void) => {
      cb([sampleThread]);
      return () => undefined;
    });
    mockSubscribeThreadMessages.mockImplementation((_tid: string, cb: (list: BaDevMessage[]) => void) => {
      cb(sampleMessages);
      return () => undefined;
    });

    const onMessagesLoaded = vi.fn();
    const onForwardToAi = vi.fn();

    render(
      <VRBaDevChatWidgetBody
        initialThreadId="th-42"
        onMessagesLoaded={onMessagesLoaded}
        onForwardToAi={onForwardToAi}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("badev-forward-decision-log")).toBeTruthy();
    });
    expect(onMessagesLoaded).toHaveBeenCalledWith("th-42", sampleMessages);

    fireEvent.click(screen.getByTestId("badev-forward-decision-log"));
    expect(onForwardToAi).toHaveBeenCalledTimes(1);
    const forwardedPrompt = onForwardToAi.mock.calls[0][0] as string;
    expect(forwardedPrompt).toContain("PAY-42");
    expect(forwardedPrompt).toContain("Dùng chuẩn VietQR v2");
  });

  it("requires a Jira key when creating a BA-DEV channel without an existing task context", async () => {
    mockOnAuthStateChanged.mockImplementation((_auth, cb: (u: { uid: string; displayName: string }) => void) => {
      cb({ uid: "u-1", displayName: "Lan BA" });
      return () => undefined;
    });
    mockSyncUserProfiles.mockResolvedValue({
      uid: "u-1",
      displayName: "Lan BA",
      role: "ba",
    });
    mockSubscribeUserThreads.mockImplementation((_uid: string, cb: (list: BaDevThread[]) => void) => {
      cb([]);
      return () => undefined;
    });

    render(<VRBaDevChatWidgetBody />);

    await waitFor(() => {
      expect(screen.getByTestId("badev-live-widget")).toBeTruthy();
    });

    fireEvent.click(screen.getByText("+ Tạo kênh"));
    const titleInput = screen.getByTestId("badev-new-title-input");
    const jiraInput = screen.getByTestId("badev-new-jira-input");
    const submitBtn = screen.getByTestId("badev-create-submit") as HTMLButtonElement;

    fireEvent.change(titleInput, { target: { value: "Chốt spec thanh toán" } });
    expect(screen.getByTestId("badev-jira-required-hint")).toBeTruthy();
    expect(submitBtn.disabled).toBe(true);

    fireEvent.change(jiraInput, { target: { value: "PAY-101" } });
    expect(screen.queryByTestId("badev-jira-required-hint")).toBeNull();
    expect(submitBtn.disabled).toBe(false);
  });

  it("toggles markdown checklist items in team chat messages and updates progress bar live", async () => {
    const sampleThread: BaDevThread = {
      id: "th-cl",
      ownerId: "u-1",
      title: "Checklist verify",
      jiraKey: "PAY-120",
      status: "open",
      memberUids: ["u-1"],
      openBlockerCount: 0,
      decisionCount: 0,
      lastMessagePreview: "QA checklist",
    };
    const sampleMessages: BaDevMessage[] = [
      {
        id: "m-cl-1",
        threadId: "th-cl",
        senderUid: "u-1",
        senderName: "Lan BA",
        senderRole: "ba",
        kind: "chat",
        body: "Checklist:\n- [ ] Check staging build\n- [ ] Sign off release",
        severity: "non_blocker",
        optionA: "",
        optionB: "",
        resolutionStatus: "open",
        selectedOption: "",
        decisionNote: "",
        resolvedByUid: "",
        resolvedByName: "",
      },
    ];

    mockOnAuthStateChanged.mockImplementation((_auth, cb: (u: { uid: string; displayName: string }) => void) => {
      cb({ uid: "u-1", displayName: "Lan BA" });
      return () => undefined;
    });
    mockSyncUserProfiles.mockResolvedValue({
      uid: "u-1",
      displayName: "Lan BA",
      role: "ba",
    });
    mockSubscribeUserThreads.mockImplementation((_uid: string, cb: (list: BaDevThread[]) => void) => {
      cb([sampleThread]);
      return () => undefined;
    });
    mockSubscribeThreadMessages.mockImplementation((_tid: string, cb: (list: BaDevMessage[]) => void) => {
      cb(sampleMessages);
      return () => undefined;
    });

    render(<VRBaDevChatWidgetBody initialThreadId="th-cl" />);

    const prog = await screen.findByTestId("badev-thread-checklist-progress");
    expect(prog.getAttribute("data-percent")).toBe("0");

    fireEvent.click(screen.getByTestId("badev-msg-check-m-cl-1-0"));
    expect(prog.getAttribute("data-completed")).toBe("1");
    expect(prog.getAttribute("data-percent")).toBe("50");

    fireEvent.click(screen.getByTestId("badev-msg-check-m-cl-1-1"));
    expect(prog.getAttribute("data-completed")).toBe("2");
    expect(prog.getAttribute("data-percent")).toBe("100");
  });
});
