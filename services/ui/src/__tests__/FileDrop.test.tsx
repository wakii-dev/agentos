import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { IntlProvider } from 'react-intl';
import { FileDrop } from '../components/composite/FileDrop';

const messages = { 'filedrop.placeholder': 'Drop files here or click to browse' };

function wrap(ui: React.ReactElement) {
  return <IntlProvider locale="en" messages={messages}>{ui}</IntlProvider>;
}

describe('FileDrop', () => {
  it('renders drop zone text', () => {
    render(wrap(<FileDrop onFiles={vi.fn()} />));
    expect(screen.getByText('Drop files here or click to browse')).toBeInTheDocument();
  });

  it('calls onFiles when file input changes', () => {
    const onFiles = vi.fn();
    render(wrap(<FileDrop onFiles={onFiles} />));
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['test'], 'test.xlsx', { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
    fireEvent.change(input, { target: { files: [file] } });
    expect(onFiles).toHaveBeenCalledWith([file]);
  });

  it('accepts multiple files when multiple prop is true', () => {
    render(wrap(<FileDrop onFiles={vi.fn()} multiple />));
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input.multiple).toBe(true);
  });

  it('applies accept attribute', () => {
    render(wrap(<FileDrop onFiles={vi.fn()} accept=".xlsx,.csv" />));
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input.accept).toBe('.xlsx,.csv');
  });
});
