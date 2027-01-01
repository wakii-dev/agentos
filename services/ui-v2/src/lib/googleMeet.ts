import { defineMessages, t } from "@/lib/i18n";

const meetMsgs = defineMessages({
  errAuthExpired: {
    id: "shell.meet.err-auth-expired",
    defaultMessage: "Phiên cấp quyền Google Meet đã hết hạn. Vui lòng kết nối lại.",
    description: "Lỗi phiên Google Meet OAuth hết hạn",
  },
  errCreateFailed: {
    id: "shell.meet.err-create-failed",
    defaultMessage: "Không tạo được phòng Google Meet ({status}){detail}",
    description: "Lỗi API tạo phòng Google Meet",
  },
  errInvalidSpaceUrl: {
    id: "shell.meet.err-invalid-space-url",
    defaultMessage: "Phản hồi từ Google Meet không chứa đường dẫn phòng họp hợp lệ.",
    description: "Lỗi URL phòng họp trả về không hợp lệ",
  },
  errInvalidSpaceName: {
    id: "shell.meet.err-invalid-space-name",
    defaultMessage: "Mã phòng họp Google Meet không hợp lệ.",
    description: "Lỗi mã phòng Google Meet sai định dạng",
  },
  errReadFailed: {
    id: "shell.meet.err-read-failed",
    defaultMessage: "Không đọc được thông tin phòng họp ({status}).",
    description: "Lỗi đọc metadata phòng Google Meet",
  },
  errInvalidUri: {
    id: "shell.meet.err-invalid-uri",
    defaultMessage: "Đường dẫn phòng họp không hợp lệ.",
    description: "Lỗi URI phòng họp Google Meet không hợp lệ",
  },
});

const MEET_URL_RE = /https:\/\/meet\.google\.com\/[a-z]{3}-[a-z]{4}-[a-z]{3}/i;
const MEET_SPACE_NAME_RE = /^spaces\/[a-zA-Z0-9_-]{3,128}$/;

export interface GoogleMeetSpace {
  name: string;
  meetingUri: string;
  meetingCode: string;
}

export class MeetAuthExpiredError extends Error {
  constructor(message = t(meetMsgs.errAuthExpired)) {
    super(message);
    this.name = "MeetAuthExpiredError";
  }
}

export function extractMeetUrl(text: string): string | null {
  const match = text.match(MEET_URL_RE);
  if (!match) return null;
  const candidate = match[0];
  try {
    const u = new URL(candidate);
    if (u.protocol !== "https:" || u.hostname !== "meet.google.com") return null;
    return u.toString();
  } catch {
    return null;
  }
}

export function isSafeMeetUrl(raw: string): boolean {
  try {
    const u = new URL(raw.trim());
    return u.protocol === "https:" && u.hostname === "meet.google.com";
  } catch {
    return false;
  }
}

/**
 * Creates a real Google Meet space using the user's in-memory Workspace OAuth access token.
 */
export async function createGoogleMeetSpace(accessToken: string): Promise<GoogleMeetSpace> {
  if (!accessToken.trim()) {
    throw new MeetAuthExpiredError();
  }
  const res = await fetch("https://meet.googleapis.com/v2/spaces", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({}),
  });

  if (res.status === 401 || res.status === 403) {
    throw new MeetAuthExpiredError();
  }

  if (!res.ok) {
    const errText = await res.text().catch(() => "");
    throw new Error(
      t(meetMsgs.errCreateFailed, {
        status: res.status,
        detail: errText ? `: ${errText.slice(0, 120)}` : "",
      }),
    );
  }

  const data = (await res.json()) as {
    name?: unknown;
    meetingUri?: unknown;
    meetingCode?: unknown;
  };
  const meetingUri = typeof data.meetingUri === "string" ? data.meetingUri : "";
  const meetingCode = typeof data.meetingCode === "string" ? data.meetingCode : "";
  const name = typeof data.name === "string" ? data.name : "";

  if (!meetingUri || !isSafeMeetUrl(meetingUri)) {
    throw new Error(t(meetMsgs.errInvalidSpaceUrl));
  }

  return { name, meetingUri, meetingCode };
}

/**
 * Fetches metadata for a Google Meet space previously created by this app.
 */
export async function getGoogleMeetSpace(
  accessToken: string,
  spaceName: string,
): Promise<GoogleMeetSpace> {
  if (!accessToken.trim()) {
    throw new MeetAuthExpiredError();
  }
  if (!MEET_SPACE_NAME_RE.test(spaceName)) {
    throw new Error(t(meetMsgs.errInvalidSpaceName));
  }
  const res = await fetch(`https://meet.googleapis.com/v2/${spaceName}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
  if (res.status === 401 || res.status === 403) {
    throw new MeetAuthExpiredError();
  }
  if (!res.ok) {
    throw new Error(t(meetMsgs.errReadFailed, { status: res.status }));
  }
  const data = (await res.json()) as {
    name?: unknown;
    meetingUri?: unknown;
    meetingCode?: unknown;
  };
  const meetingUri = typeof data.meetingUri === "string" ? data.meetingUri : "";
  if (!meetingUri || !isSafeMeetUrl(meetingUri)) {
    throw new Error(t(meetMsgs.errInvalidUri));
  }
  return {
    name: typeof data.name === "string" ? data.name : spaceName,
    meetingUri,
    meetingCode: typeof data.meetingCode === "string" ? data.meetingCode : "",
  };
}
