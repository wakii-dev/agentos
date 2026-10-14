import { canonicalHost } from '@/lib/portalHost';

export const RECORDING_LOST_CLOSE_CODE = 4010;
export const RECORDING_FORBIDDEN_CLOSE_CODE = 4003;

export type RecordingStatus = 'init' | 'connecting' | 'connected' | 'stopped';
export type RecordingStartError = 'forbidden' | 'invalid_url' | 'nav_failed' | 'generic';

export interface RecordingSessionOption {
  key: string;
  name?: string;
  source_system?: string;
  status?: string;
  expiry_unknown?: boolean;
}

export interface RecordingPortal {
  display_name?: string;
  login_url?: string;
  success_pattern?: string;
}

interface RecordingErrorMessage {
  id: string;
  defaultMessage: string;
}

export const RECORDING_ERROR_CONTENT: Record<
  RecordingStartError,
  {
    title: RecordingErrorMessage;
    body: RecordingErrorMessage;
    cta: RecordingErrorMessage;
    dismiss: boolean;
  }
> = {
  forbidden: {
    title: {
      id: 'recording.error.forbidden.title',
      defaultMessage: 'Bạn chưa có quyền ghi',
    },
    body: {
      id: 'recording.error.forbidden.body',
      defaultMessage: 'Tài khoản của bạn chưa được cấp quyền ghi màn hình (recording.manage). Liên hệ quản trị viên để được cấp quyền rồi thử lại.',
    },
    cta: {
      id: 'recording.error.forbidden.dismiss',
      defaultMessage: 'Đã hiểu',
    },
    dismiss: true,
  },
  invalid_url: {
    title: {
      id: 'recording.error.invalid_url.title',
      defaultMessage: 'URL không hợp lệ',
    },
    body: {
      id: 'recording.error.invalid_url.body',
      defaultMessage: 'Địa chỉ trang chưa hợp lệ. Nhập URL đầy đủ bắt đầu bằng https:// (ví dụ https://report.frt.vn) rồi thử lại.',
    },
    cta: {
      id: 'recording.error.invalid_url.retry',
      defaultMessage: 'Nhập lại',
    },
    dismiss: true,
  },
  nav_failed: {
    title: {
      id: 'recording.error.nav_failed.title',
      defaultMessage: 'Không mở được trang',
    },
    body: {
      id: 'recording.error.nav_failed.body',
      defaultMessage: 'Trình duyệt không mở được URL này (địa chỉ sai hoặc không truy cập được). Kiểm tra lại URL rồi thử lại.',
    },
    cta: {
      id: 'recording.error.nav_failed.retry',
      defaultMessage: 'Nhập lại',
    },
    dismiss: true,
  },
  generic: {
    title: {
      id: 'recording.error.generic.title',
      defaultMessage: 'Không bắt đầu ghi được',
    },
    body: {
      id: 'recording.error.generic.body',
      defaultMessage: 'Đã xảy ra lỗi khi bắt đầu ghi. Vui lòng thử lại.',
    },
    cta: {
      id: 'recording.error.generic.retry',
      defaultMessage: 'Thử lại',
    },
    dismiss: false,
  },
};

// Canonical login-host helper now lives in the shared `lib/portalHost` module (the single
// FE mirror of BE `_canonical_host`), reused by the Add-portal slug preview too — DRY.
// Re-exported under the domain name existing call sites already import.
export { canonicalHost as recordingHostOf } from '@/lib/portalHost';

/**
 * R-7 (spec portal-catalog-self-service): is `url`'s canonical host absent from the
 * catalog? Uses EXACT canonical-host equality — the SAME rule as the BE `_canonical_host`
 * dedup — deliberately NOT a suffix/subdomain match. A suffix match here would treat a
 * subdomain (`sub.acme.vn`) or parent (`acme.vn`) of a catalogued host as "known" while
 * the BE would insert it as a brand-new portal, hiding the register CTA (R-7 acceptance:
 * "detection dùng cùng canonical-host với BE"). Empty/invalid host → not unknown (no CTA).
 */
export function isUnknownHost(url: string, portals: RecordingPortal[]): boolean {
  const host = canonicalHost(url);
  if (!host) return false;
  return !portals.some((pp) => canonicalHost(pp.login_url || '') === host);
}
