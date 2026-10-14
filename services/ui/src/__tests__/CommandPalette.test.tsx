import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { IntlProvider } from "react-intl";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { CommandPalette } from "@/components/composite/CommandPalette";

// Mock api.user
vi.mock("@/lib/api", () => ({
  api: {
    user: () => ({ name: "test", roles: ["platform.admin"] }),
    isAuthed: () => true,
  },
}));

function Wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={{}}>
        <MemoryRouter>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

describe("CommandPalette (WP-S15-9)", () => {
  it("opens on Cmd+K", () => {
    render(<CommandPalette />, { wrapper: Wrapper });
    // Initially closed
    expect(screen.queryByPlaceholderText("Tìm kiếm lệnh...")).not.toBeInTheDocument();
    // Trigger Cmd+K
    fireEvent.keyDown(document, { key: "k", metaKey: true });
    expect(screen.getByPlaceholderText("Tìm kiếm lệnh...")).toBeInTheDocument();
  });

  it("shows admin commands for admin role", () => {
    render(<CommandPalette />, { wrapper: Wrapper });
    fireEvent.keyDown(document, { key: "k", metaKey: true });
    expect(screen.getByText("Quản lý người dùng")).toBeInTheDocument();
  });
});
