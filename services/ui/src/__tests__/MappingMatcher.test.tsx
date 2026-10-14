import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import viMessages from '@/i18n/vi.json';
import { MappingMatcher } from '../components/composite/MappingMatcher';

describe('MappingMatcher', () => {
  const sources = [
    { id: 's1', label: 'Source A', aiSuggestion: { targetId: 't1', confidence: 0.95 } },
    { id: 's2', label: 'Source B' },
  ];
  const targets = [
    { id: 't1', label: 'Target X' },
    { id: 't2', label: 'Target Y' },
  ];
  const renderMatcher = (locale: 'en' | 'vi' = 'en') => render(
    <IntlProvider locale={locale} messages={(locale === 'en' ? enMessages : viMessages) as Record<string, string>}>
      <MappingMatcher sources={sources} targets={targets} />
    </IntlProvider>,
  );

  it('renders sources and targets', () => {
    renderMatcher();
    expect(screen.getByText('Source A')).toBeInTheDocument();
    expect(screen.getByText('Source B')).toBeInTheDocument();
    expect(screen.getByText('Target X')).toBeInTheDocument();
    expect(screen.getByText('Target Y')).toBeInTheDocument();
  });

  it('shows AI confidence badge', () => {
    renderMatcher();
    expect(screen.getByText('AI 95%')).toBeInTheDocument();
  });

  it('renders empty state without crash', () => {
    const { container } = render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}><MappingMatcher /></IntlProvider>,
    );
    expect(container).toBeTruthy();
  });

  it.each([
    ['en', 'Sources', 'Targets'],
    ['vi', 'Nguồn', 'Đích'],
  ] as const)('localizes both column labels for %s', (locale, sourcesLabel, targetsLabel) => {
    renderMatcher(locale);
    expect(screen.getByRole('heading', { name: sourcesLabel })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: targetsLabel })).toBeInTheDocument();
  });

  it('renders the latest source props after a preview is refreshed', () => {
    const { rerender } = renderMatcher();
    expect(screen.getByText('Source A')).toBeInTheDocument();
    rerender(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MappingMatcher sources={[{ id: 's3', label: 'Fresh Source' }]} targets={targets} />
      </IntlProvider>,
    );
    expect(screen.queryByText('Source A')).not.toBeInTheDocument();
    expect(screen.getByText('Fresh Source')).toBeInTheDocument();
  });
});
