import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import { IntlProvider, useIntl } from 'react-intl';
import { AddPortalForm } from './AddPortalForm';

const mockAddPortal = vi.fn();
vi.mock('@/lib/api', () => ({
  api: { addPortal: (...a: unknown[]) => mockAddPortal(...a) },
}));

const mockToastError = vi.fn();
const mockToastSuccess = vi.fn();
vi.mock('sonner', () => ({
  toast: {
    error: (...a: unknown[]) => mockToastError(...a),
    success: (...a: unknown[]) => mockToastSuccess(...a),
  },
}));

function Harness({ onAdded, prefillUrl }: { onAdded?: (s: string) => void; prefillUrl?: string }) {
  const intl = useIntl();
  return (
    <AddPortalForm open onOpenChange={() => {}} intl={intl} prefillUrl={prefillUrl} onAdded={onAdded} />
  );
}

function renderForm(props: { onAdded?: (s: string) => void; prefillUrl?: string } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="vi" messages={{}} onError={() => {}}>
        <Harness {...props} />
      </IntlProvider>
    </QueryClientProvider>,
  );
}

describe('AddPortalForm', () => {
  beforeEach(() => {
    mockAddPortal.mockReset();
    mockToastError.mockReset();
    mockToastSuccess.mockReset();
  });

  it('R-8: shows a read-only slug preview derived from the login host', async () => {
    const user = userEvent.setup();
    renderForm();
    await user.type(screen.getByLabelText(/portal.add.url.label/i), 'https://portal.acme.vn/login');
    const slug = screen.getByLabelText(/portal.add.slug.label/i) as HTMLInputElement;
    await waitFor(() => expect(slug.value).toBe('portal_acme_vn'));
    expect(slug).toHaveAttribute('readonly');
  });

  it('R-2/R-5: submits with omitted source_system, null pattern and empty entities', async () => {
    const user = userEvent.setup();
    mockAddPortal.mockResolvedValue({ ok: true, source_system: 'portal_acme_vn' });
    const onAdded = vi.fn();
    renderForm({ onAdded });

    await user.type(screen.getByLabelText(/portal.add.name.label/i), 'ACME Portal');
    await user.type(screen.getByLabelText(/portal.add.url.label/i), 'https://portal.acme.vn/login');
    await user.click(screen.getByRole('button', { name: /portal.add.submit/i }));

    await waitFor(() => expect(mockAddPortal).toHaveBeenCalledTimes(1));
    expect(mockAddPortal).toHaveBeenCalledWith({
      display_name: 'ACME Portal',
      login_url: 'https://portal.acme.vn/login',
      success_pattern: null,
      entities: [],
    });
    await waitFor(() => expect(onAdded).toHaveBeenCalledWith('portal_acme_vn'));
  });

  it('R-6: a non-https URL is blocked client-side (no API call)', async () => {
    const user = userEvent.setup();
    renderForm();
    await user.type(screen.getByLabelText(/portal.add.name.label/i), 'Insecure');
    await user.type(screen.getByLabelText(/portal.add.url.label/i), 'http://plain.example.com');
    await user.click(screen.getByRole('button', { name: /portal.add.submit/i }));
    expect(mockAddPortal).not.toHaveBeenCalled();
  });

  it('R-5: entity chips are added on Enter and included in the payload', async () => {
    const user = userEvent.setup();
    mockAddPortal.mockResolvedValue({ ok: true, source_system: 'x_vn' });
    renderForm();
    await user.type(screen.getByLabelText(/portal.add.name.label/i), 'Multi');
    await user.type(screen.getByLabelText(/portal.add.url.label/i), 'https://x.vn/login');
    const entityInput = screen.getByLabelText(/portal.add.entities.label/i);
    await user.type(entityInput, 'HNI{Enter}');
    await user.type(entityInput, 'HCM{Enter}');
    await user.click(screen.getByRole('button', { name: /portal.add.submit/i }));
    await waitFor(() => expect(mockAddPortal).toHaveBeenCalledTimes(1));
    expect(mockAddPortal.mock.calls[0][0].entities).toEqual(['HNI', 'HCM']);
  });

  it('R-4: a rejected add surfaces an error toast (conflict)', async () => {
    const user = userEvent.setup();
    mockAddPortal.mockRejectedValue(new Error('conflict'));
    renderForm();
    await user.type(screen.getByLabelText(/portal.add.name.label/i), 'Dup');
    await user.type(screen.getByLabelText(/portal.add.url.label/i), 'https://dup.example.com/login');
    await user.click(screen.getByRole('button', { name: /portal.add.submit/i }));
    await waitFor(() => expect(mockToastError).toHaveBeenCalledTimes(1));
  });
});
