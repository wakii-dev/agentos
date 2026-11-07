/**
 * The top band the scene keeps tags and banners out of (stage 6A): header row + KPI row, full width.
 * The header and KPI pills alone leave the stage showing between them, and a pod banner was measured
 * there at 924,60 335×46 (1440×900), under the header and beside the KPI strip.
 */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AppShell } from "@/ui/AppShell";
import { MARGIN, TOP_BAND_BOTTOM } from "./layout";

describe("top band", () => {
  afterEach(cleanup);

  it("spans the header and KPI rows edge to edge, and never takes the pointer", () => {
    render(
      <MemoryRouter initialEntries={["/office"]}>
        <AppShell stage={null} top={null} right={null} bottom={null}>{null}</AppShell>
      </MemoryRouter>,
    );
    const band = screen.getByTestId("top-band");
    expect(band.style.left).toBe(`${MARGIN}px`);
    expect(band.style.right).toBe(`${MARGIN}px`);
    expect(band.style.top).toBe(`${MARGIN}px`);
    expect(band.style.height).toBe(`${TOP_BAND_BOTTOM - MARGIN}px`);
    expect(band.className).toContain("pointer-events-none");
    expect(band.getAttribute("aria-hidden")).toBe("true");
    // Dimmed with the rest of the chrome under the reveal: it lives in the dimmable layer.
    expect(band.closest('[data-testid="chrome-dimmable"]')).not.toBeNull();
  });
});
