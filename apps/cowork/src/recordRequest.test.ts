/**
 * R-4 on the window side: what a host-pushed recording request may contain, what
 * the card says, and — the part that matters — who the saved recording is filed
 * under.
 */
import { describe, expect, it } from "vitest";

import { describeRecordFor, readRecordRequest, recordingOwner } from "./recordRequest";

const REQUEST = {
  teach_session_id: "ts_7f3a",
  step_key: "tai_mst_1",
  start_url: "https://thuedientu.gdt.gov.vn/",
  label: "Tải tờ khai",
};

describe("readRecordRequest", () => {
  it("accepts the host's request", () => {
    expect(readRecordRequest(REQUEST)).toEqual({ kind: "request", request: REQUEST });
  });

  it("rejects bad ids and a start address that is not http(s)", () => {
    expect(readRecordRequest({ ...REQUEST, teach_session_id: "ts/../x" })).toBeNull();
    expect(readRecordRequest({ ...REQUEST, step_key: "" })).toBeNull();
    expect(readRecordRequest({ ...REQUEST, step_key: "a".repeat(129) })).toBeNull();
    expect(readRecordRequest({ ...REQUEST, teach_session_id: 7 })).toBeNull();
    expect(readRecordRequest(null)).toBeNull();
    // A non-http start address is dropped (blank tab), never opened.
    const js = readRecordRequest({ ...REQUEST, start_url: "javascript:alert(1)" });
    expect(js).toEqual({ kind: "request", request: { ...REQUEST, start_url: null } });
  });

  it("passes a refused link through as its rule code", () => {
    expect(readRecordRequest({ error: "step_key" })).toEqual({ kind: "refused", code: "step_key" });
  });
});

describe("recordingOwner", () => {
  const capture = { session: "ext-rec-9", source: "thuedientu.gdt.gov.vn" };

  it("files a requested recording under its teach step, not the capture id", () => {
    const owner = recordingOwner(REQUEST, capture);
    expect(owner).toEqual({
      teachStep: { teachSessionId: "ts_7f3a", stepKey: "tai_mst_1" },
      name: "Ghi cho bước: Tải tờ khai — thuedientu.gdt.gov.vn",
    });
    expect(owner).not.toHaveProperty("teamSessionId");
  });

  it("keeps the free recording's provisional pair", () => {
    expect(recordingOwner(null, capture)).toEqual({
      sourceKey: "thuedientu.gdt.gov.vn",
      teamSessionId: "ext-rec-9",
      name: "Ghi trên máy — thuedientu.gdt.gov.vn",
    });
  });

  it("names the step by its label, else by its key", () => {
    expect(describeRecordFor(REQUEST)).toBe("Ghi cho bước: Tải tờ khai");
    expect(describeRecordFor({ ...REQUEST, label: null })).toBe("Ghi cho bước: tai_mst_1");
  });
});
