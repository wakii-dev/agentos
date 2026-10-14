import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { QuickStartIntro } from '@/pages-next/teamCreation/EntryModeSelector';

// teams-unified-flow R-01 + OQ-1: the binary entry-mode door was dropped and this
// file's component was repurposed into the quick-start intro at the top of the single
// unified step-1 screen. It is presentation-only (no onSelect, no fork).

function renderIntro() {
  render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <QuickStartIntro />
    </IntlProvider>,
  );
}

describe('QuickStartIntro (teams-unified-flow R-01)', () => {
  it('renders the quick-start orientation card', () => {
    renderIntro();
    expect(screen.getByTestId('quick-start-intro')).toBeInTheDocument();
    expect(screen.getByText('Start building your team')).toBeInTheDocument();
  });

  it('tells the user what to prepare: a document/BRD, a description, and a data source', () => {
    renderIntro();
    expect(screen.getByTestId('quick-start-item-doc')).toHaveTextContent('Document / BRD');
    expect(screen.getByTestId('quick-start-item-describe')).toHaveTextContent('Requirement description');
    expect(screen.getByTestId('quick-start-item-source')).toHaveTextContent('Data source');
  });

  it('is not a binary entry-door selector anymore (no mode cards)', () => {
    renderIntro();
    expect(screen.queryByTestId('entry-mode-selector')).not.toBeInTheDocument();
    expect(screen.queryByTestId('entry-mode-conversational')).not.toBeInTheDocument();
    expect(screen.queryByTestId('entry-mode-wizard')).not.toBeInTheDocument();
  });
});
