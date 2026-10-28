/**
 * Contract: every DOM fact the KB Playwright lanes assume (`e2e/helpers/kbDom.ts`)
 * still holds against the REAL component.
 *
 * Why (kb-v2-port S4, rules §13.3): 11 lane failures on kind were selectors ported
 * from v2 that no longer matched the v3 DOM — the persona role label (v3 codemod),
 * the tab name with an R-27 badge, the citation button's aria-label, the FAQ search
 * label, the FAQ edit button's aria-label. None of that could fail before a 4-minute
 * wait on a live cluster. Pinning the constants here makes drift a red unit test.
 */
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import type { ReactNode } from "react";
import {
  CITATION_OPEN_ORIGINAL, FAQ_EDIT_BUTTON, FAQ_NON_BUTTON_ACTIONS, FAQ_OPEN_LABEL, FAQ_PENDING_LABEL,
  FAQ_SEARCH_LABEL, KB_ADMIN_TAB_ID, KB_CONFIG_SECTION_ID, KB_MY_PERMISSIONS_TESTID,
  OUT_OF_SCOPE_LABEL, TIM_ROLE, kbAdminDocumentPath,
} from "../../e2e/helpers/kbDom";
import { kbDocumentSearch } from "@/components/kb/DocLifecycleShared";
import { MyPermissionsCard } from "@/components/kb/MyPermissionsCard";
import { TIM, verdictLabel } from "@/lib/kbLabels";
import { CONFIG_SECTION_LABELS } from "@/lib/kbQualityLabels";
import { faqLifecycleLabel } from "@/lib/kbFaqLabels";
import { CHAT_SWITCH_COPY } from "@/lib/kbChatSwitchLabels";
import { TIER_OUT_OF_SCOPE } from "@/lib/kbTypes";
import { faqStatusLabel } from "@/lib/kbFaqApi";
import type { KbFaq } from "@/lib/kbFaqTypes";
import { CitationList } from "@/components/kb/CitationList";
import { FaqFilters } from "@/components/kb/FaqFilters";
import { FaqRowActions } from "@/components/kb/FaqRowActions";
import { KbAdminPage } from "@/pages/KbAdmin";
import { kbWorklistApi } from "@/lib/kbWorklistApi";
import { useCapability } from "@/lib/useCapability";

// The admin page's panels are not under test here — only the tab strip.
vi.mock("@/components/kb/DocumentsTab", () => ({ DocumentsTab: () => null }));
vi.mock("@/components/kb/FaqTab", () => ({ FaqTab: () => null }));
vi.mock("@/components/kb/FeedbackTab", () => ({ FeedbackTab: () => null }));
vi.mock("@/components/kb/DictionaryTab", () => ({ DictionaryTab: () => null }));
vi.mock("@/components/kb/QuarantineTab", () => ({ QuarantineTab: () => null }));
vi.mock("@/components/kb/GateLogTab", () => ({ GateLogTab: () => null }));
vi.mock("@/components/kb/UnansweredTab", () => ({ UnansweredTab: () => null }));
vi.mock("@/components/kb/QualityTab", () => ({ QualityTab: () => null }));
vi.mock("@/components/kb/LifecycleConfigTab", () => ({ LifecycleConfigTab: () => null }));
vi.mock("@/components/kb/ChatSwitchBanner", () => ({ ChatSwitchBanner: () => null }));
vi.mock("@/components/kb/ChatSwitchPanel", () => ({ ChatSwitchPanel: () => null }));
vi.mock("@/lib/useCapability", () => ({ useCapability: vi.fn() }));
vi.mock("@/lib/kbLifecycleApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbLifecycleApi")>();
  return {
    ...actual,
    kbLifecycleApi: { ...actual.kbLifecycleApi, myPermissions: vi.fn(() => new Promise(() => {})) },
  };
});
vi.mock("@/lib/kbWorklistApi", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/kbWorklistApi")>();
  return { ...actual, kbWorklistApi: { ...actual.kbWorklistApi, counts: vi.fn() } };
});

function withQuery(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>,
  );
}

function candidateFaq(over: Partial<KbFaq> = {}): KbFaq {
  return {
    id: 41, question: "Phụ cấp ca đêm là bao nhiêu?", answer: "77000 đồng mỗi ca.",
    answer_spans: [], paraphrases: [], section_path: "Điều 1", source_document_id: 7,
    section_id: 9, origin: "generated", status: "candidate", needs_review: false,
    needs_review_reason: null, effective_from: null, effective_to: null,
    published_by: null, published_at: null, reject_reason: null, retract_reason: null,
    revision: 1, edited_by: null, edited_at: null, created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-10T00:00:00Z", has_embedding: false, doc_code: "QD-E2E",
    document_title: "E2E", document_status: "ready", scope_ids: [2],
    unhelpful_total: 0, allowed_actions: ["edit"], ...over,
  };
}

describe("KB e2e DOM contract (e2e/helpers/kbDom.ts ↔ components)", () => {
  it("answer bubbles are found by Tím's role line", () => {
    expect(TIM_ROLE).toBe(TIM.role);
  });

  it("every admin tab label maps to the id the page renders, and badges join the name", async () => {
    vi.mocked(useCapability).mockReturnValue({ allowed: true, resolved: true, loading: false });
    vi.mocked(kbWorklistApi.counts).mockResolvedValue({ faq: 50 });
    const { container } = withQuery(<KbAdminPage />);

    const tabs = await screen.findAllByRole("tab");
    expect(tabs).toHaveLength(Object.keys(KB_ADMIN_TAB_ID).length);
    for (const [label, id] of Object.entries(KB_ADMIN_TAB_ID)) {
      const tab = container.querySelector(`#kb-tab-${id}`);
      expect(tab, `no #kb-tab-${id}`).not.toBeNull();
      expect(tab?.textContent?.startsWith(label), `#kb-tab-${id} is not "${label}"`).toBe(true);
    }
    // Why the lanes click by id: with work pending the accessible name is NOT the label.
    await waitFor(() => expect(screen.getByLabelText("50 việc cần xử lý")).toBeTruthy());
    expect(screen.queryByRole("tab", { name: "FAQ" })).toBeNull();
  });

  it("Cấu hình sub-tab labels/ids match the page: Kill switch first, then the six config sections", () => {
    expect(KB_CONFIG_SECTION_ID).toEqual({
      [CHAT_SWITCH_COPY.subTab]: "kill-switch",
      ...Object.fromEntries(Object.entries(CONFIG_SECTION_LABELS).map(([id, label]) => [label, id])),
    });
    expect(Object.values(KB_CONFIG_SECTION_ID)[0]).toBe("kill-switch");
  });

  it("a citation's open button is named by CITATION_OPEN_ORIGINAL", () => {
    render(<CitationList citations={[{
      chunk_id: 1, document_id: 2, doc_code: "QĐ-ICT-01", title: "Quy định trực",
      section_path: "Điều 2", section_label: "Điều 2", page_from: null, effective_from: null,
      snippet: "",
    }]} />);
    expect(screen.getAllByRole("button", { name: CITATION_OPEN_ORIGINAL })).toHaveLength(1);
  });

  it("an out-of-scope refusal is labelled OUT_OF_SCOPE_LABEL", () => {
    expect(verdictLabel("abstained", TIER_OUT_OF_SCOPE)?.text).toBe(OUT_OF_SCOPE_LABEL);
  });

  it("a FAQ waiting in the chain reads FAQ_PENDING_LABEL", () => {
    expect(faqStatusLabel("candidate")).toBe(FAQ_PENDING_LABEL);
  });

  it("a fresh AI FAQ's R-2 state badge reads FAQ_OPEN_LABEL", () => {
    expect(faqLifecycleLabel("open")).toBe(FAQ_OPEN_LABEL);
  });

  it("the FAQ search box is labelled FAQ_SEARCH_LABEL", () => {
    withQuery(<FaqFilters value={{}} onChange={() => undefined} statuses={[]} categories={[]} />);
    expect(screen.getByLabelText(FAQ_SEARCH_LABEL, { exact: true })).toBeTruthy();
  });

  it("a FAQ row's edit button is named by FAQ_EDIT_BUTTON", () => {
    withQuery(
      <FaqRowActions row={candidateFaq()} onEdit={() => undefined} />,
    );
    expect(screen.getByRole("button", { name: FAQ_EDIT_BUTTON })).toBeTruthy();
  });

  it("FAQ_NON_BUTTON_ACTIONS never render as a row button, even when the server sends them", () => {
    withQuery(
      <FaqRowActions
        row={candidateFaq({ allowed_actions: ["approve", "edit", ...FAQ_NON_BUTTON_ACTIONS] as never })}
        onEdit={() => undefined}
      />,
    );
    const ids = screen.getAllByRole("button").map((b) => b.getAttribute("data-testid") ?? "");
    for (const verb of FAQ_NON_BUTTON_ACTIONS) {
      expect(ids.some((id) => id.startsWith(`faq-action-${verb}-`)), verb).toBe(false);
    }
    expect(ids).toEqual(["faq-action-approve-41", "faq-action-edit-41"]);
  });

  it("kbAdminDocumentPath is the deep link the app produces", () => {
    expect(kbAdminDocumentPath(7)).toBe(`/kb-admin${kbDocumentSearch(7)}`);
  });

  it("the read-only permissions card carries KB_MY_PERMISSIONS_TESTID", () => {
    withQuery(<MyPermissionsCard />);
    expect(screen.getByTestId(KB_MY_PERMISSIONS_TESTID)).toBeTruthy();
  });
});
