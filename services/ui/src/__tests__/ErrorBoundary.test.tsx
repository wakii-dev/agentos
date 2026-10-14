import { useState } from 'react';
import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { IntlProvider } from 'react-intl';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { attemptChunkReload, isChunkLoadError } from '../lib/chunkReload';

const messages = {
  'error.boundary.title': 'Đã xảy ra lỗi khi tải trang',
  'error.boundary.description': 'Trang không tải được. Vui lòng tải lại.',
  'error.boundary.reload': 'Tải lại trang',
};

function wrap(ui: React.ReactElement) {
  return (
    <IntlProvider locale="vi" messages={messages} defaultLocale="vi">
      {ui}
    </IntlProvider>
  );
}

/** A child that throws synchronously during render. */
function Boom({ message = 'kaboom' }: { message?: string }): React.ReactElement {
  throw new Error(message);
}

describe('ErrorBoundary', () => {
  // React logs caught errors to console.error; silence it so test output stays
  // readable, but still let us assert the boundary's own logging fired.
  let errSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    errSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
    try {
      window.sessionStorage.clear();
    } catch {
      /* no sessionStorage in this env */
    }
  });

  afterEach(() => {
    errSpy.mockRestore();
    vi.restoreAllMocks();
  });

  it('renders the localized fallback when a child throws', () => {
    render(wrap(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    ));

    const alert = screen.getByRole('alert');
    expect(alert).toBeInTheDocument();
    expect(screen.getByText('Đã xảy ra lỗi khi tải trang')).toBeInTheDocument();
    expect(screen.getByText('Trang không tải được. Vui lòng tải lại.')).toBeInTheDocument();
    // The fallback exposes a real reload button.
    expect(screen.getByRole('button', { name: 'Tải lại trang' })).toBeInTheDocument();
    // The boundary logged with its stable prefix.
    expect(errSpy).toHaveBeenCalledWith(
      '[ErrorBoundary]',
      expect.any(Error),
      expect.anything(),
    );
  });

  it('clears the error and re-renders children when resetKey changes', () => {
    // Drive resetKey + whether the child throws from a parent harness so a
    // rerender simulates a route change (new pathname) onto a healthy page.
    function Harness() {
      const [routeKey, setRouteKey] = useState('/a');
      return (
        <>
          <button type="button" onClick={() => setRouteKey('/b')}>
            navigate
          </button>
          <ErrorBoundary resetKey={routeKey}>
            {routeKey === '/a' ? <Boom /> : <div>healthy page</div>}
          </ErrorBoundary>
        </>
      );
    }

    render(wrap(<Harness />));

    // Initially the crashed page shows the fallback.
    expect(screen.getByRole('alert')).toBeInTheDocument();
    expect(screen.queryByText('healthy page')).not.toBeInTheDocument();

    // "Navigate" → resetKey changes → boundary clears the error and renders the
    // now-healthy children instead of staying stuck on the fallback.
    fireEvent.click(screen.getByRole('button', { name: 'navigate' }));

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByText('healthy page')).toBeInTheDocument();
  });

  it('reload button calls window.location.reload', () => {
    const reload = vi.fn();
    const original = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...original, reload },
    });

    try {
      render(wrap(
        <ErrorBoundary>
          <Boom />
        </ErrorBoundary>,
      ));
      fireEvent.click(screen.getByRole('button', { name: 'Tải lại trang' }));
      expect(reload).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(window, 'location', {
        configurable: true,
        value: original,
      });
    }
  });

  it('auto-reloads once (no manual click) when a child throws a stale-chunk error', () => {
    // AC-1.2 at the boundary layer: a chunk-shaped render error caught by the
    // boundary must drive `attemptChunkReload` via componentDidCatch →
    // isChunkLoadError, i.e. recover WITHOUT the user pressing the button.
    const reload = vi.fn();
    const original = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...original, reload },
    });

    try {
      render(wrap(
        <ErrorBoundary>
          <Boom message="Failed to fetch dynamically imported module: /assets/Page-9f3a1c2b.js" />
        </ErrorBoundary>,
      ));
      // No fireEvent — the boundary itself triggered the guarded reload.
      expect(reload).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(window, 'location', {
        configurable: true,
        value: original,
      });
    }
  });

  it('does NOT auto-reload when a child throws a non-chunk render error', () => {
    // Complements AC-1.2/AC-1.3: only chunk errors auto-reload; a generic render
    // error shows the fallback and waits for an explicit user reload click.
    const reload = vi.fn();
    const original = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...original, reload },
    });

    try {
      render(wrap(
        <ErrorBoundary>
          <Boom message="kaboom" />
        </ErrorBoundary>,
      ));
      expect(reload).not.toHaveBeenCalled();
      // Fallback is shown for the user to act on instead.
      expect(screen.getByRole('alert')).toBeInTheDocument();
    } finally {
      Object.defineProperty(window, 'location', {
        configurable: true,
        value: original,
      });
    }
  });
});

describe('isChunkLoadError', () => {
  it('returns true for dynamic-import / chunk failures', () => {
    expect(
      isChunkLoadError(new Error('Failed to fetch dynamically imported module: /assets/Foo.js')),
    ).toBe(true);
    expect(isChunkLoadError(new Error('error loading dynamically imported module'))).toBe(true);
    expect(isChunkLoadError(new Error('Failed to import ./Bar'))).toBe(true);
    expect(isChunkLoadError(new Error('Loading chunk 42 failed'))).toBe(true);
    expect(isChunkLoadError('Failed to fetch dynamically imported module')).toBe(true);
    // A hashed JS asset reference embedded in the message.
    expect(isChunkLoadError(new Error('GET /assets/TeamCreation-a1b2c3d4.js 404'))).toBe(true);
    // Error whose name is ChunkLoadError, regardless of message.
    const named = new Error('whatever');
    named.name = 'ChunkLoadError';
    expect(isChunkLoadError(named)).toBe(true);
  });

  it('returns false for a normal error', () => {
    expect(isChunkLoadError(new Error('something unrelated broke'))).toBe(false);
    expect(isChunkLoadError(new TypeError('cannot read properties of undefined'))).toBe(false);
    expect(isChunkLoadError(null)).toBe(false);
    expect(isChunkLoadError(undefined)).toBe(false);
  });

  it('does NOT misread ordinary kebab-case .js filenames as chunk errors', () => {
    // The hashed-asset fallback is anchored to `/assets/` + a real >=8-char
    // content hash, so a non-chunk render error that merely mentions a
    // kebab-case bundle name must NOT be treated as a stale-chunk error.
    expect(isChunkLoadError(new Error('crash in react-router.js'))).toBe(false);
    expect(isChunkLoadError(new Error('use-callback.js threw'))).toBe(false);
    expect(isChunkLoadError(new Error('long-running-handler.js failed'))).toBe(false);
    expect(
      isChunkLoadError(new Error('Error loading the long-task-controller.js bundle')),
    ).toBe(false);
  });
});

describe('attemptChunkReload guard', () => {
  let reload: ReturnType<typeof vi.fn>;
  let original: Location;

  beforeEach(() => {
    window.sessionStorage.clear();
    reload = vi.fn();
    original = window.location;
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...original, reload },
    });
  });

  afterEach(() => {
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: original,
    });
    window.sessionStorage.clear();
  });

  it('reloads once and suppresses an immediate second attempt', () => {
    // First attempt: no guard set yet → reloads and records a timestamp.
    expect(attemptChunkReload()).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);

    // Second immediate attempt: guard is fresh (within window) → suppressed,
    // so we do not loop the page.
    expect(attemptChunkReload()).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('reloads again once the guard window has elapsed', () => {
    // Seed a stale timestamp (older than the ~10s window) so a fresh stale-chunk
    // error after a later deploy is allowed to reload once more.
    window.sessionStorage.setItem('ag_chunk_reload', String(Date.now() - 60_000));
    expect(attemptChunkReload()).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
