/**
 * Unit coverage for two tiny render helpers:
 *   - runStatus.tsx (StatusBadge + STATUS_META): a status pill whose label comes
 *     from i18n and whose colour class comes from STATUS_META. We assert each
 *     known status renders its localized label + class, and that an UNKNOWN
 *     status falls back to the `cancelled` meta (the `?? STATUS_META.cancelled`
 *     branch).
 *   - agentKindIcon.tsx: a switch mapping an AgentKind string → a lucide icon.
 *     We render each case and assert the right icon is produced (lucide sets a
 *     stable `class` / svg), plus the default Circle branch and the className
 *     pass-through.
 */
import { describe, it, expect } from 'vitest';
import { render } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { StatusBadge, STATUS_META } from '@/lib/runStatus';
import { agentKindIcon } from '@/lib/agentKindIcon';

function renderBadge(status: string) {
  return render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <StatusBadge status={status} />
    </IntlProvider>,
  );
}

describe('runStatus — StatusBadge', () => {
  it.each(Object.keys(STATUS_META))('renders the localized label + colour class for "%s"', (status) => {
    const { container } = renderBadge(status);
    const span = container.querySelector('span');
    expect(span).not.toBeNull();
    // The colour classes from STATUS_META are applied.
    for (const cls of STATUS_META[status].cls.split(' ')) {
      expect(span!.className).toContain(cls);
    }
    // The i18n label (from en.json under the status' labelKey) is rendered.
    const expectedLabel = (enMessages as Record<string, string>)[STATUS_META[status].labelKey];
    expect(span!.textContent).toBe(expectedLabel);
  });

  it('renders the localized "Completed" copy for succeeded', () => {
    const { container } = renderBadge('succeeded');
    expect(container.textContent).toBe('Completed');
  });

  it('falls back to the cancelled meta for an unknown status', () => {
    const { container } = renderBadge('totally_unknown_status');
    const span = container.querySelector('span')!;
    // Same colour + label as the cancelled meta.
    for (const cls of STATUS_META.cancelled.cls.split(' ')) {
      expect(span.className).toContain(cls);
    }
    expect(span.textContent).toBe((enMessages as Record<string, string>)[STATUS_META.cancelled.labelKey]);
  });

  it('always renders a rounded-full pill shell', () => {
    const { container } = renderBadge('running');
    expect(container.querySelector('span')!.className).toContain('rounded-full');
  });
});

describe('agentKindIcon', () => {
  const KINDS = [
    'automation_browser',
    'workflow_runtime',
    'data_transform',
    'ai_reasoning',
    'governance_policy',
    'api_service',
    'human',
  ];

  it.each(KINDS)('renders an svg icon for kind "%s"', (kind) => {
    const { container } = render(<>{agentKindIcon(kind)}</>);
    const svg = container.querySelector('svg');
    expect(svg).not.toBeNull();
    expect(svg!.getAttribute('aria-hidden')).toBe('true');
  });

  it('renders distinct lucide classes per kind (switch arms differ)', () => {
    const cls = (kind: string) =>
      render(<>{agentKindIcon(kind)}</>).container.querySelector('svg')!.getAttribute('class');
    // lucide emits a per-icon class token like "lucide-globe" / "lucide-wrench".
    expect(cls('automation_browser')).not.toBe(cls('data_transform'));
    expect(cls('ai_reasoning')).not.toBe(cls('governance_policy'));
  });

  it('uses the Circle default branch for unknown / null / undefined kinds', () => {
    for (const kind of ['something_else', '', null, undefined]) {
      const { container } = render(<>{agentKindIcon(kind)}</>);
      expect(container.querySelector('svg')).not.toBeNull();
    }
    // The default arm should match the empty-string and unknown arms (same icon).
    const unknownCls = render(<>{agentKindIcon('xyz')}</>).container.querySelector('svg')!.getAttribute('class');
    const nullCls = render(<>{agentKindIcon(null)}</>).container.querySelector('svg')!.getAttribute('class');
    expect(unknownCls).toBe(nullCls);
  });

  it('is case-insensitive on the kind value', () => {
    const lower = render(<>{agentKindIcon('human')}</>).container.querySelector('svg')!.getAttribute('class');
    const upper = render(<>{agentKindIcon('HUMAN')}</>).container.querySelector('svg')!.getAttribute('class');
    expect(upper).toBe(lower);
  });

  it('applies a custom className when provided', () => {
    const { container } = render(<>{agentKindIcon('human', 'h-8 w-8 text-ink')}</>);
    const svg = container.querySelector('svg')!;
    expect(svg.getAttribute('class')).toContain('h-8');
    expect(svg.getAttribute('class')).toContain('w-8');
  });
});
