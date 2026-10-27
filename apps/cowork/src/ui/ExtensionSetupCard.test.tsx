/**
 * "Cài tiện ích" (spec cowork-extension-assist R-3): what the person sees before
 * and after pressing the button, and a refusal in words they can act on.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ExtensionSetupCard, describeSetupError, setupSteps } from "./ExtensionSetupCard";

const ipc = vi.hoisted(() => ({ extensionSetup: vi.fn() }));
vi.mock("../ipcExtension", () => ipc);

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("ExtensionSetupCard", () => {
  it("asks the host to set up, then shows the folder and copies it", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    Object.assign(navigator, { clipboard: { writeText } });
    ipc.extensionSetup.mockResolvedValue({
      path: "/Users/an/RAI/Extension",
      browser: "chrome",
      open_error: null,
      extension_id: "ljgmklfooocbibfinifilbonbheiopkh",
    });
    render(<ExtensionSetupCard />);
    expect(screen.queryByTestId("extension-setup-steps")).toBeNull();

    fireEvent.click(screen.getByTestId("extension-setup-start"));

    await waitFor(() => expect(screen.getByTestId("extension-setup-steps")).toBeTruthy());
    expect(ipc.extensionSetup).toHaveBeenCalledWith();
    expect(screen.getByTestId("extension-setup-path").textContent).toContain(
      "RAI/Extension",
    );
    expect(writeText).toHaveBeenCalledWith(
      "/Users/an/RAI/Extension",
    );
    expect(screen.getByRole("status").textContent).toContain("Chrome");
  });

  it("still shows the steps when no browser could be opened", async () => {
    ipc.extensionSetup.mockResolvedValue({
      path: "C:\\Users\\an\\RAI\\Extension",
      browser: null,
      open_error: "browser_not_installed",
      extension_id: null,
    });
    render(<ExtensionSetupCard />);
    fireEvent.click(screen.getByTestId("extension-setup-start"));
    await waitFor(() => expect(screen.getByTestId("extension-setup-steps")).toBeTruthy());
    expect(screen.getByRole("status").textContent).toContain("chrome://extensions");
  });

  it("turns a build without the extension into an instruction", async () => {
    ipc.extensionSetup.mockRejectedValue("host:extension_not_bundled");
    render(<ExtensionSetupCard />);
    fireEvent.click(screen.getByTestId("extension-setup-start"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("bản Cowork mới nhất"));
  });
});

describe("setupSteps / describeSetupError", () => {
  it("words the folder step for the OS", () => {
    // The folder sits in the home folder, which both pickers show in their sidebar.
    expect(setupSteps(true)[1]).toContain("“RAI”");
    expect(setupSteps(true)[1]).toContain("⌘⇧G");
    expect(setupSteps(false)[1]).toContain("\\RAI");
  });

  it("keeps an unknown code visible for support", () => {
    expect(describeSetupError("host:extension_write:PermissionDenied")).toContain(
      "extension_write:PermissionDenied",
    );
  });
});
