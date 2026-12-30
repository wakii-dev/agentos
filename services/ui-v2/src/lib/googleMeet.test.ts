import { afterEach, describe, expect, it, vi } from "vitest";
import {
  createGoogleMeetSpace,
  extractMeetUrl,
  isSafeMeetUrl,
  MeetAuthExpiredError,
} from "./googleMeet";

describe("googleMeet helpers", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("extracts and validates official https://meet.google.com links", () => {
    expect(extractMeetUrl("Mời họp ngay:\nhttps://meet.google.com/abc-defg-hij")).toBe(
      "https://meet.google.com/abc-defg-hij",
    );
    expect(extractMeetUrl("Link giả: https://evil.example/abc-defg-hij")).toBeNull();
    expect(isSafeMeetUrl("https://meet.google.com/abc-defg-hij")).toBe(true);
    expect(isSafeMeetUrl("javascript:alert(1)")).toBe(false);
    expect(isSafeMeetUrl("http://meet.google.com/abc-defg-hij")).toBe(false);
  });

  it("creates a real Meet space via REST v2 POST with bearer token", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        name: "spaces/xyz123",
        meetingUri: "https://meet.google.com/abc-defg-hij",
        meetingCode: "abc-defg-hij",
      }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const space = await createGoogleMeetSpace("tok_abc");
    expect(space).toEqual({
      name: "spaces/xyz123",
      meetingUri: "https://meet.google.com/abc-defg-hij",
      meetingCode: "abc-defg-hij",
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "https://meet.googleapis.com/v2/spaces",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({
          Authorization: "Bearer tok_abc",
        }),
      }),
    );
  });

  it("throws MeetAuthExpiredError on 401/403 or missing token", async () => {
    await expect(createGoogleMeetSpace("")).rejects.toBeInstanceOf(MeetAuthExpiredError);

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        text: async () => "Unauthorized",
      }),
    );
    await expect(createGoogleMeetSpace("expired_tok")).rejects.toBeInstanceOf(MeetAuthExpiredError);
  });
});
