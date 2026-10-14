import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

import { ChatThread, type ChatThreadMessage } from '@/components/chat';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const MESSAGES: ChatThreadMessage[] = [
  { role: 'user', text: 'Tách hoá đơn theo tháng' },
  { role: 'assistant', text: 'Đã hiểu — tách theo tháng phát hành.' },
];

describe('ChatThread — shared chat surface (T-1.4a)', () => {
  beforeEach(() => { vi.clearAllMocks(); });
  afterEach(() => { vi.restoreAllMocks(); });

  it('renders bubbles for both roles + the composer', () => {
    render(
      <ChatThread messages={MESSAGES} pending={false} onSend={() => {}} />,
      { wrapper },
    );
    expect(screen.getByText('Tách hoá đơn theo tháng')).toBeInTheDocument();
    expect(screen.getByText('Đã hiểu — tách theo tháng phát hành.')).toBeInTheDocument();
    // user bubble aligned right (ml-8), assistant left (mr-8)
    expect(screen.getByTestId('chat-thread-msg-0').className).toContain('ml-8');
    expect(screen.getByTestId('chat-thread-msg-1').className).toContain('mr-8');
    expect(screen.getByTestId('chat-thread-input')).toBeEnabled();
    // Send stays disabled until there is text
    expect(screen.getByTestId('chat-thread-send')).toBeDisabled();
  });

  it('shows the empty hint when there are no messages', () => {
    render(
      <ChatThread messages={[]} pending={false} onSend={() => {}} emptyHint="Hỏi gì cũng được" />,
      { wrapper },
    );
    expect(screen.getByTestId('chat-thread-empty')).toHaveTextContent('Hỏi gì cũng được');
  });

  it('sends on Enter (trimmed) and clears the input; Shift+Enter does NOT send', async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    render(
      <ChatThread messages={[]} pending={false} onSend={onSend} />,
      { wrapper },
    );
    const input = screen.getByTestId('chat-thread-input');

    await user.type(input, '  xin chào  ');
    // Shift+Enter → newline, no send
    await user.keyboard('{Shift>}{Enter}{/Shift}');
    expect(onSend).not.toHaveBeenCalled();

    await user.keyboard('{Enter}');
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onSend).toHaveBeenCalledWith('xin chào');
    expect((input as HTMLTextAreaElement).value).toBe('');
  });

  it('does not send empty/whitespace-only input', async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    render(
      <ChatThread messages={[]} pending={false} onSend={onSend} />,
      { wrapper },
    );
    await user.type(screen.getByTestId('chat-thread-input'), '   ');
    await user.keyboard('{Enter}');
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByTestId('chat-thread-send')).toBeDisabled();
  });

  it('locks input + send + chips while pending and shows the typing indicator (no double-send)', () => {
    const onSend = vi.fn();
    render(
      <ChatThread
        messages={MESSAGES}
        pending
        suggestedReplies={['Theo quý']}
        onSend={onSend}
      />,
      { wrapper },
    );
    const input = screen.getByTestId('chat-thread-input');
    expect(input).toBeDisabled();
    expect(screen.getByTestId('chat-thread-send')).toBeDisabled();
    expect(screen.getByTestId('chat-thread-chip-0')).toBeDisabled();
    expect(screen.getByTestId('chat-thread-typing')).toBeInTheDocument();

    // Even a synthetic Enter on the (disabled) textarea must not double-send —
    // the lock inside the submit door guards the in-flight request.
    fireEvent.keyDown(input, { key: 'Enter' });
    expect(onSend).not.toHaveBeenCalled();
  });

  it('suggested-reply chips send their text on click', async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    render(
      <ChatThread
        messages={MESSAGES}
        pending={false}
        suggestedReplies={['Theo quý', 'Theo tháng']}
        onSend={onSend}
      />,
      { wrapper },
    );
    await user.click(screen.getByTestId('chat-thread-chip-1'));
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onSend).toHaveBeenCalledWith('Theo tháng');
  });

  it('auto-scrolls (scrollIntoView) when a new message arrives', () => {
    const scrollSpy = vi.spyOn(Element.prototype, 'scrollIntoView');
    const { rerender } = render(
      <ChatThread messages={MESSAGES} pending={false} onSend={() => {}} />,
      { wrapper },
    );
    const before = scrollSpy.mock.calls.length;
    rerender(
      <ChatThread
        messages={[...MESSAGES, { role: 'assistant', text: 'Một tin mới' }]}
        pending={false}
        onSend={() => {}}
      />,
    );
    expect(scrollSpy.mock.calls.length).toBeGreaterThan(before);
  });

  it('renders an error row with a retry button that re-sends the failed user turn', async () => {
    const onSend = vi.fn();
    const user = userEvent.setup();
    const msgs: ChatThreadMessage[] = [
      { role: 'user', text: 'Câu hỏi bị lỗi' },
      { role: 'assistant', text: 'Mạng chập chờn, gửi lại nhé.', error: true },
    ];
    render(
      <ChatThread messages={msgs} pending={false} onSend={onSend} />,
      { wrapper },
    );
    expect(screen.getByRole('alert')).toHaveTextContent('Mạng chập chờn, gửi lại nhé.');
    await user.click(screen.getByTestId('chat-thread-retry-1'));
    expect(onSend).toHaveBeenCalledWith('Câu hỏi bị lỗi');
  });

  it('hides retry when no preceding user turn exists', () => {
    render(
      <ChatThread
        messages={[{ role: 'assistant', text: 'Lỗi khởi tạo', error: true }]}
        pending={false}
        onSend={() => {}}
      />,
      { wrapper },
    );
    expect(screen.queryByTestId('chat-thread-retry-0')).not.toBeInTheDocument();
  });

  it('shows the mock badge on mock replies and the cursor on the streaming bubble', () => {
    const msgs: ChatThreadMessage[] = [
      { role: 'assistant', text: 'Trả lời đóng hộp', mock: true },
      { role: 'assistant', text: 'Đang gõ từng chữ', streaming: true },
    ];
    render(
      <ChatThread messages={msgs} pending={false} onSend={() => {}} />,
      { wrapper },
    );
    expect(screen.getByTestId('chat-thread-mock-0')).toHaveTextContent('Automatic reply (AI not enabled)');
    expect(screen.getByTestId('chat-thread-cursor-1')).toBeInTheDocument();
    // the non-streaming bubble has no cursor
    expect(screen.queryByTestId('chat-thread-cursor-0')).not.toBeInTheDocument();
  });

  it('hard-disables the composer via the disabled prop', () => {
    render(
      <ChatThread messages={[]} pending={false} disabled onSend={() => {}} />,
      { wrapper },
    );
    expect(screen.getByTestId('chat-thread-input')).toBeDisabled();
    expect(screen.getByTestId('chat-thread-send')).toBeDisabled();
  });
});
