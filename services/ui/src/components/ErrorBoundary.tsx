import { Component, type ErrorInfo, type ReactNode } from 'react';
import { useIntl } from 'react-intl';
import { useLocation } from 'react-router-dom';
import { attemptChunkReload, isChunkLoadError } from '@/lib/chunkReload';

/**
 * Presentational fallback shown when a child render throws. Kept as a separate
 * function component (not inlined in the class `render`) so it can use the
 * `useIntl` hook — class components cannot call hooks. Vietnamese-first copy via
 * react-intl with `defaultMessage` fallbacks so it renders even if a locale
 * bundle is missing the keys.
 */
function ErrorFallback() {
  const intl = useIntl();
  return (
    <div
      role="alert"
      className="mx-auto my-16 max-w-md rounded-xl border border-line bg-card p-6 text-center"
    >
      <h2 className="text-base font-semibold text-foreground">
        {intl.formatMessage({
          id: 'error.boundary.title',
          defaultMessage: 'Đã xảy ra lỗi khi tải trang',
        })}
      </h2>
      <p className="mt-2 text-sm text-muted-foreground">
        {intl.formatMessage({
          id: 'error.boundary.description',
          defaultMessage: 'Trang không tải được. Vui lòng tải lại.',
        })}
      </p>
      <button
        type="button"
        onClick={() => window.location.reload()}
        className="mt-4 inline-flex items-center justify-center rounded-lg bg-accent px-4 py-2 text-sm font-medium text-accent-ink"
      >
        {intl.formatMessage({
          id: 'error.boundary.reload',
          defaultMessage: 'Tải lại trang',
        })}
      </button>
    </div>
  );
}

interface Props {
  children: ReactNode;
  /**
   * When this value changes, a previously-captured error is cleared so the
   * boundary re-renders its children. Wire it to `location.pathname` (see
   * `AppErrorBoundary`) so navigating to another route recovers from a page
   * that crashed, without remounting the surrounding shell.
   */
  resetKey?: unknown;
}

interface State {
  error: Error | null;
}

/**
 * Catches render errors in the subtree (incl. failed `React.lazy` chunk loads)
 * so a single page failure does not unmount the entire app → blank white page.
 *
 * On a stale-chunk error we attempt a one-time guarded reload (the real fix for
 * deploy version-skew); for any other error we show a localized fallback with a
 * manual reload button. The `resetKey` prop clears the error on navigation.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Always log with a stable prefix so it's greppable in production consoles.
    // eslint-disable-next-line no-console -- intentional, sole error log path for caught render errors
    console.error('[ErrorBoundary]', error, info.componentStack);
    // A stale-chunk failure (e.g. navigating after a deploy) is recoverable by
    // a single full reload that re-fetches a fresh index.html. The guard inside
    // attemptChunkReload prevents an infinite reload loop on a broken build.
    if (isChunkLoadError(error)) {
      attemptChunkReload();
    }
  }

  componentDidUpdate(prevProps: Props): void {
    // Reset the error when the route (resetKey) changes so clicking another nav
    // item recovers a crashed page. We deliberately do NOT key/remount the
    // boundary itself — that would remount the shell and lose its state. Only
    // the error is cleared here; the shell stays mounted throughout.
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  render(): ReactNode {
    if (this.state.error) {
      return <ErrorFallback />;
    }
    return this.props.children;
  }
}

/**
 * Convenience wrapper that derives `resetKey` from the current route so the
 * boundary auto-recovers on navigation. Must be rendered inside a Router
 * (it calls `useLocation`). Use this — not the raw `ErrorBoundary` — when
 * wrapping routed content.
 */
export function AppErrorBoundary({ children }: { children: ReactNode }) {
  const location = useLocation();
  return <ErrorBoundary resetKey={location.pathname}>{children}</ErrorBoundary>;
}

export default AppErrorBoundary;
