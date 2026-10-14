import type { IntlShape } from 'react-intl';

/** Format ISO timestamp to localized short date+time (vi-VN). Returns '—' for falsy input. */
export function formatTime(iso: string | undefined | null, opts?: Intl.DateTimeFormatOptions): string {
  if (!iso) return '—';
  try {
    return new Intl.DateTimeFormat('vi-VN', opts ?? {
      day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

/** Format milliseconds to human-readable duration (e.g. "2m 15s"). Returns '—' for falsy/sub-second. */
export function formatDuration(ms: number | undefined | null): string {
  if (!ms || ms < 1000) return '—';
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rs = s % 60;
  if (m < 60) return rs ? `${m}m ${rs}s` : `${m}m`;
  const h = Math.floor(m / 60);
  const rm = m % 60;
  return rm ? `${h}h ${rm}m` : `${h}h`;
}

/** Format ISO timestamp as relative time using i18n keys. Returns '' for falsy/invalid input. */
export function formatRelative(iso: string | undefined | null, intl: IntlShape): string {
  if (!iso) return '';
  const d = new Date(iso).getTime();
  if (Number.isNaN(d)) return '';
  const seconds = Math.floor((Date.now() - d) / 1000);
  if (seconds < 10) return intl.formatMessage({ id: 'common.relative.justNow' });
  if (seconds < 60) return intl.formatMessage({ id: 'common.relative.secondsAgo' }, { n: seconds });
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return intl.formatMessage({ id: 'common.relative.minutesAgo' }, { n: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return intl.formatMessage({ id: 'common.relative.hoursAgo' }, { n: hours });
  const days = Math.floor(hours / 24);
  if (days === 1) return intl.formatMessage({ id: 'common.relative.yesterday' });
  return intl.formatMessage({ id: 'common.relative.daysAgo' }, { n: days });
}

/** Format ISO timestamp as absolute date/time (vi-VN). Returns '' for falsy input. */
export function formatAbsolute(iso: string | undefined | null): string {
  if (!iso) return '';
  try {
    return new Intl.DateTimeFormat('vi-VN', {
      day: '2-digit', month: '2-digit', year: 'numeric',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}
