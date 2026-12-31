import { beforeEach, describe, expect, it } from "vitest";
import {
  loadCustomWidgetDefs,
  sanitizeCustomWidgetDefs,
  sanitizeSafeHttpUrl,
  saveCustomWidgetDefs,
  type CustomWidgetDefinition,
} from "./vrWidgets";

describe("vrWidgets", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("rejects unsafe non-http(s) URLs in custom link/embed add-on definitions", () => {
    expect(sanitizeSafeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(sanitizeSafeHttpUrl("data:text/html,<h1>x</h1>")).toBeNull();
    expect(sanitizeSafeHttpUrl("https://grafana.example.com/d/1")).toBe("https://grafana.example.com/d/1");

    const sanitized = sanitizeCustomWidgetDefs([
      {
        id: "c1",
        kind: "link_board",
        title: "Tools",
        links: [
          { id: "l1", label: "Bad", url: "javascript:void(0)" },
          { id: "l2", label: "Docs", url: "https://docs.example.com" },
        ],
      },
      { id: "c2", kind: "embed_frame", title: "Unsafe", embedUrl: "javascript:alert(1)" },
    ]);
    expect(sanitized.length).toBe(2);
    expect(sanitized[0].links?.length).toBe(1);
    expect(sanitized[0].links?.[0].label).toBe("Docs");
    expect(sanitized[1].embedUrl).toBeUndefined();
  });

  it("isolates custom widget definitions per user account", () => {
    const def: CustomWidgetDefinition = {
      id: "c_alice",
      kind: "metric_card",
      title: "PR reviewed",
      metricValue: 3,
      metricTarget: 10,
      metricUnit: "PR",
    };

    saveCustomWidgetDefs("alice@example.com", [def]);

    expect(loadCustomWidgetDefs("alice@example.com")).toHaveLength(1);
    expect(loadCustomWidgetDefs("alice@example.com")[0].title).toBe("PR reviewed");
    expect(loadCustomWidgetDefs("bob@example.com")).toHaveLength(0);
  });
});
