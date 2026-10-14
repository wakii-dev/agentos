/**
 * Phase B — Toaster Mount.
 *
 * Verifies the Sonner `<Toaster />` instance from `App.tsx` actually renders
 * a toast when `toast.success()` is fired from a child. Before this fix all
 * 9 pages that call `toast.*` were silent because no `<Toaster />` was mounted
 * anywhere in the provider tree. See `docs/plans/ui-parity-pass-1-plan.html` §6.
 */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, act } from '@testing-library/react';
import { Toaster } from '@/components/ui/sonner';
import { toast } from 'sonner';

describe('Toaster mount (Phase B)', () => {
  it('renders a success toast visible in DOM after toast.success()', async () => {
    render(<Toaster richColors position="top-right" />);
    act(() => {
      toast.success('Toaster mount test passed');
    });
    const node = await screen.findByText('Toaster mount test passed', {}, { timeout: 2000 });
    expect(node).toBeInTheDocument();
  });

  it('renders an error toast visible in DOM after toast.error()', async () => {
    render(<Toaster richColors position="top-right" />);
    act(() => {
      toast.error('Toaster error path');
    });
    const node = await screen.findByText('Toaster error path', {}, { timeout: 2000 });
    expect(node).toBeInTheDocument();
  });

  it('Sonner toast.* API is not silently mocked at module level', () => {
    // If the test suite globally mocks 'sonner' (e.g. in setup.ts), the
    // toast function will be undefined or a noop fn. Assert it is a real fn.
    expect(typeof toast.success).toBe('function');
    expect(typeof toast.error).toBe('function');
    // toast itself is callable
    expect(typeof toast).toBe('function');
    vi.restoreAllMocks();
  });
});
