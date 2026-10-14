import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import viMessages from '@/i18n/vi.json';

vi.mock('@/lib/api', () => ({
  api: {
    listTools: vi.fn(),
    getArchetypes: vi.fn(),
  },
}));

import { api } from '@/lib/api';
import { ToolPicker } from '@/components/builder/ToolPicker';
import type { ToolDescriptor, Archetype } from '@/types/api';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

function viWrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="vi" messages={viMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const TOOLS: ToolDescriptor[] = [
  { name: 'http_fetch', description: 'Fetch a URL', version: '1.0.0', input_schema: {}, output_schema: {}, risk_level: 'low', delegation_level: 'L1', display_name: 'Tải dữ liệu từ URL', category: 'data' },
  { name: 'execute_action', description: 'Run a risky action', version: '1.0.0', input_schema: {}, output_schema: {}, risk_level: 'high', delegation_level: 'L4', display_name: 'Chạy hành động', category: 'action' },
];

const TYPES: Archetype[] = [
  { type_id: 'transform', display_name: 'Transform', description: '', config_schema: {}, delegation_level: 2 },
];

describe('ToolPicker', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('renders the tool catalog with risk + delegation badges', async () => {
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(TOOLS);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper });

    expect(screen.getByTestId('tool-picker-loading')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId('tool-picker')).toBeInTheDocument());
    expect(screen.getByTestId('tool-row-http_fetch')).toBeInTheDocument();
    expect(screen.getByTestId('tool-row-execute_action')).toBeInTheDocument();
  });

  it('toggles a tool into the allow-list', async () => {
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(TOOLS);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ToolPicker value={[]} onChange={onChange} archetype="transform" />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('tool-checkbox-http_fetch')).toBeInTheDocument());
    await user.click(screen.getByTestId('tool-checkbox-http_fetch'));
    expect(onChange).toHaveBeenCalledWith(['http_fetch']);
  });

  it('disables a tool whose delegation exceeds the archetype level', async () => {
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(TOOLS);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper });

    // archetype transform = L2; execute_action requires L4 → gated.
    await waitFor(() => expect(screen.getByTestId('tool-gated-execute_action')).toBeInTheDocument());
    expect(screen.getByTestId('tool-checkbox-execute_action')).toBeDisabled();
    // http_fetch is L1 ≤ L2 → enabled.
    expect(screen.getByTestId('tool-checkbox-http_fetch')).not.toBeDisabled();
  });

  it('keeps an already-selected over-level tool removable (fail-open on un-tick)', async () => {
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(TOOLS);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ToolPicker value={['execute_action']} onChange={onChange} archetype="transform" />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('tool-checkbox-execute_action')).toBeInTheDocument());
    // Selected over-level tool must not be disabled, so it can be removed.
    expect(screen.getByTestId('tool-checkbox-execute_action')).not.toBeDisabled();
    await user.click(screen.getByTestId('tool-checkbox-execute_action'));
    expect(onChange).toHaveBeenCalledWith([]);
  });

  // R-5: friendly display_name is the PRIMARY label (normal font); the raw id is a
  // small monospace secondary detail.
  it('renders the friendly display_name as the primary label (not monospace)', async () => {
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(TOOLS);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper });

    await waitFor(() => expect(screen.getByText('Tải dữ liệu từ URL')).toBeInTheDocument());
    // The friendly label is NOT monospace.
    expect(screen.getByText('Tải dữ liệu từ URL').className).not.toContain('font-mono');
    // The raw id is still shown as a secondary (monospace) detail.
    const idDetail = screen.getByTestId('tool-id-http_fetch');
    expect(idDetail).toHaveTextContent('http_fetch');
    expect(idDetail.className).toContain('font-mono');
  });

  it('falls back to the raw name when no friendly label exists (and shows no id detail)', async () => {
    const plain: ToolDescriptor[] = [
      { name: 'raw_only_tool', description: 'x', version: '1.0.0', input_schema: {}, output_schema: {}, risk_level: 'low', delegation_level: 'L1' },
    ];
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(plain);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper });

    await waitFor(() => expect(screen.getByText('raw_only_tool')).toBeInTheDocument());
    // No display_name + no i18n map entry → the name IS the label, so no duplicate id detail.
    expect(screen.queryByTestId('tool-id-raw_only_tool')).not.toBeInTheDocument();
  });

  // R-5: tools are sectioned by category with a (Vietnamese/i18n) header per group.
  it('groups tools by category with a section header per group', async () => {
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(TOOLS);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('tool-picker')).toBeInTheDocument());
    // One section per category id.
    expect(screen.getByTestId('tool-group-data')).toBeInTheDocument();
    expect(screen.getByTestId('tool-group-action')).toBeInTheDocument();
    // The category header is the i18n label (en messages → "Data"/"Actions").
    expect(screen.getByTestId('tool-group-data')).toHaveTextContent('Data');
    expect(screen.getByTestId('tool-group-action')).toHaveTextContent('Actions');
    // Each tool lands under its category section.
    expect(screen.getByTestId('tool-group-data')).toContainElement(screen.getByTestId('tool-row-http_fetch'));
    expect(screen.getByTestId('tool-group-action')).toContainElement(screen.getByTestId('tool-row-execute_action'));
  });

  it('renders a flat ungrouped list when no tool has a category', async () => {
    const plain: ToolDescriptor[] = [
      { name: 'a_tool', description: 'x', version: '1.0.0', input_schema: {}, output_schema: {}, risk_level: 'low', delegation_level: 'L1' },
      { name: 'b_tool', description: 'y', version: '1.0.0', input_schema: {}, output_schema: {}, risk_level: 'low', delegation_level: 'L1' },
    ];
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(plain);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('tool-picker')).toBeInTheDocument());
    // No category sections at all → ungrouped fallback.
    expect(screen.queryByTestId('tool-group-data')).not.toBeInTheDocument();
    expect(screen.getByTestId('tool-row-a_tool')).toBeInTheDocument();
    expect(screen.getByTestId('tool-row-b_tool')).toBeInTheDocument();
  });

  // AC-5.1: the Vietnamese `tool.<id>.desc` i18n key WINS over the raw backend
  // description. GET /v1/tools always returns an ENGLISH description for the
  // builtins, so the i18n key must be probed first or the Vietnamese keys are
  // dead code (English sentence under a Vietnamese name).
  it('renders the Vietnamese i18n description for a builtin even when the BE description is English', async () => {
    const builtin: ToolDescriptor[] = [
      {
        name: 'http_fetch',
        // The exact English sentence the backend serves (builtin_tools.py).
        description: 'Fetch content from an HTTP URL with configurable method and headers.',
        version: '1.0.0',
        input_schema: {},
        output_schema: {},
        risk_level: 'low',
        delegation_level: 'L1',
        display_name: 'Tải dữ liệu từ URL',
        category: 'data',
      },
    ];
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(builtin);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper: viWrapper });

    // The Vietnamese description from vi.json is shown…
    await waitFor(() =>
      expect(
        screen.getByText('Lấy dữ liệu từ một địa chỉ web (URL) để agent xử lý.'),
      ).toBeInTheDocument(),
    );
    // …and the raw English backend description is NOT rendered.
    expect(
      screen.queryByText('Fetch content from an HTTP URL with configurable method and headers.'),
    ).not.toBeInTheDocument();
  });

  // jsx-a11y: the <label> is associated with the Checkbox via htmlFor → id.
  it('associates each row label with its checkbox (htmlFor → id)', async () => {
    (api.listTools as ReturnType<typeof vi.fn>).mockResolvedValue(TOOLS);
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue(TYPES);
    render(<ToolPicker value={[]} onChange={() => {}} archetype="transform" />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('tool-row-http_fetch')).toBeInTheDocument());
    const label = screen.getByTestId('tool-row-http_fetch');
    const checkbox = screen.getByTestId('tool-checkbox-http_fetch');
    expect(label.getAttribute('for')).toBe('tool-cb-http_fetch');
    expect(checkbox.getAttribute('id')).toBe('tool-cb-http_fetch');
  });
});
