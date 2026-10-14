// @vitest-environment jsdom
//
// ArtifactList download UX (the 401 + homepage-bounce fix). The component fetches
// a presigned URL as JSON via the LIVE Bearer token, then opens it. On 401/403/404
// it must render a CLEAR inline message (role=alert) and NEVER open a tab or
// redirect. We spy on api.artifactDownloadInfo + window.open (no real network).
import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { ArtifactList } from '@/components/RunDetail/ArtifactList';
import { api, ApiError } from '@/lib/api';

const artifacts = [
  { id: 66, name: 'report.xlsx', size_bytes: 81000, path: 'tenants/t1/runs/r1/dl/abc.xlsx' },
];

function wrap(ui: React.ReactNode) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {ui}
    </IntlProvider>
  );
}

describe('ArtifactList download', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('success → opens the presigned URL in a new tab, no error shown', async () => {
    // jsdom window.open is unimplemented — spy so we can assert the call.
    const openSpy = vi.spyOn(window, 'open').mockReturnValue(null);
    const url = 'https://s3-sgn10.example.com/signed?sig=1';
    vi.spyOn(api, 'artifactDownloadInfo').mockResolvedValue({ url, filename: 'report.xlsx' });

    render(wrap(<ArtifactList artifacts={artifacts} />));
    fireEvent.click(screen.getByRole('button', { name: 'Download' }));

    await waitFor(() => {
      expect(openSpy).toHaveBeenCalledWith(url, '_blank', 'noopener,noreferrer');
    });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it.each<[number, string]>([
    [401, 'Your session has expired. Please sign in again.'],
    [403, 'You do not have permission to download this file.'],
    [404, 'File not found or has been removed.'],
  ])('ApiError %i → renders the clear message, does NOT open a tab', async (status, msg) => {
    const openSpy = vi.spyOn(window, 'open').mockReturnValue(null);
    vi.spyOn(api, 'artifactDownloadInfo').mockRejectedValue(new ApiError(status, 'err', ''));

    render(wrap(<ArtifactList artifacts={artifacts} />));
    fireEvent.click(screen.getByRole('button', { name: 'Download' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(msg);
    expect(openSpy).not.toHaveBeenCalled();
  });

  it('non-ApiError (network) → generic message, no tab', async () => {
    const openSpy = vi.spyOn(window, 'open').mockReturnValue(null);
    vi.spyOn(api, 'artifactDownloadInfo').mockRejectedValue(new Error('network down'));

    render(wrap(<ArtifactList artifacts={artifacts} />));
    fireEvent.click(screen.getByRole('button', { name: 'Download' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Could not download the file. Please try again.');
    expect(openSpy).not.toHaveBeenCalled();
  });
});
