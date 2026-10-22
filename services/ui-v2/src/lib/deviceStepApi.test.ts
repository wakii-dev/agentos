/**
 * Biên `deviceStepApi` ↔ `services/api` cho loại thao tác của bản ghi (TD-0674, hợp
 * đồng C-1): đúng path / method / body, và `effect` của từng dòng phiên đi nguyên văn.
 * Chỉ `call` bị stub.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { call } from "@/lib/http";
import { coworkTeachLink, deviceStepApi } from "@/lib/deviceStepApi";

vi.mock("@/lib/http", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/http")>();
  return { ...actual, call: vi.fn() };
});

const mockCall = vi.mocked(call);

beforeEach(() => {
  vi.clearAllMocks();
});

describe("deviceStepApi — effect (TD-0674)", () => {
  it("setRecordingEffect = PUT /devices/recordings/{id}/effect {effect}", async () => {
    mockCall.mockResolvedValue({ recording_id: "rec 1", effect: "read" } as never);
    await expect(deviceStepApi.setRecordingEffect("rec 1", "read"))
      .resolves.toEqual({ recording_id: "rec 1", effect: "read" });
    expect(mockCall).toHaveBeenCalledWith("/devices/recordings/rec%201/effect", {
      method: "PUT", body: { effect: "read" },
    });
  });

  it("dòng phiên giữ nguyên effect read / write / null", async () => {
    const steps = [
      { step_key: "a", recording_id: "r1", recorded_here: true, step_count: 3, effect: "read" },
      { step_key: "b", recording_id: "r2", recorded_here: true, step_count: 3, effect: null },
    ];
    mockCall.mockResolvedValue({ steps } as never);
    const rows = await deviceStepApi.listSessionRecordings("ts_1");
    expect(rows.map((row) => row.effect)).toEqual(["read", null]);
  });
});

describe("coworkTeachLink — mở cùng phiên trên Cowork (R-1)", () => {
  it("đúng hợp đồng rai-cowork://teach?id=<session_id>", () => {
    expect(coworkTeachLink("ts_ab12-CD")).toBe("rai-cowork://teach?id=ts_ab12-CD");
  });

  it("mã ngoài mẫu Cowork nhận ⇒ không đưa link (Cowork sẽ từ chối cả link)", () => {
    expect(coworkTeachLink("ts 1")).toBeNull();
    expect(coworkTeachLink("")).toBeNull();
    expect(coworkTeachLink("a".repeat(129))).toBeNull();
  });
});
