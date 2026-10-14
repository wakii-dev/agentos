import { useState, useRef, useEffect } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useIntl } from 'react-intl';
import { useLocation } from 'react-router-dom';
import { Bot, Send, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { api } from '@/lib/api';
import { cn } from '@/lib/utils';

interface Message {
  role: 'user' | 'assistant';
  content: string;
}

export function ChatSidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const intl = useIntl();
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const location = useLocation();
  const bottomRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Focus trap when open
  useEffect(() => {
    if (!open || !panelRef.current) return;
    const panel = panelRef.current;
    const focusable = panel.querySelectorAll<HTMLElement>(
      'input, button, textarea, [tabindex]:not([tabindex="-1"])',
    );
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    first.focus();
    const trap = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { onClose(); return; }
      if (e.key !== 'Tab') return;
      if (e.shiftKey) {
        if (document.activeElement === first) { e.preventDefault(); last.focus(); }
      } else {
        if (document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    panel.addEventListener('keydown', trap);
    return () => panel.removeEventListener('keydown', trap);
  }, [open, onClose]);

  const chatMutation = useMutation({
    mutationFn: (msg: string) => api.aiChat({
      message: msg,
      context: { page: location.pathname },
      history: messages.slice(-10),
    }),
    onSuccess: (data: unknown) => {
      const response =
        typeof data === 'object' && data !== null && 'response' in data
          ? String((data as { response: unknown }).response)
          : '';
      setMessages(prev => [...prev, { role: 'assistant', content: response }]);
    },
    onError: (e: Error) => {
      setMessages(prev => [...prev, {
        role: 'assistant',
        content: `${intl.formatMessage({ id: 'chat.error.prefix' })}: ${e.message}`,
      }]);
    },
  });

  const handleSend = () => {
    if (!input.trim()) return;
    const msg = input.trim();
    setMessages(prev => [...prev, { role: 'user', content: msg }]);
    setInput('');
    chatMutation.mutate(msg);
  };

  return (
    <>
      {/* Backdrop scrim — visible on mobile when panel is open */}
      {open && (
        <button
          type="button"
          className="md:hidden fixed inset-0 z-40 bg-black/40"
          onClick={onClose}
          aria-label={intl.formatMessage({ id: 'chat.aria.close' })}
        />
      )}
      <div ref={panelRef} className={cn(
        'fixed inset-y-0 right-0 z-50 w-full md:w-[380px] bg-paper border-l border-line-soft shadow-overlay flex flex-col',
        open ? 'translate-x-0' : 'translate-x-full'
      )} role="dialog" aria-label={intl.formatMessage({ id: 'chat.aria.panel' })} aria-modal="true" style={{ transition: 'transform var(--t-base)' }}>
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-line-soft">
        <div className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-accent" />
          <span className="text-sm font-medium text-ink">{intl.formatMessage({ id: 'chat.title' })}</span>
        </div>
        <Button variant="ghost" size="icon" onClick={onClose} className="h-7 w-7" aria-label={intl.formatMessage({ id: 'chat.aria.close' })}>
          <X className="h-4 w-4" />
        </Button>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
        {messages.length === 0 && (
          <p className="text-sm text-ink-muted text-center py-8">
            {intl.formatMessage({ id: 'chat.empty' })}
          </p>
        )}
        {messages.map((m, i) => (
          <div key={i} className={cn('text-sm', m.role === 'user' ? 'text-right' : 'text-left')}>
            <div className={cn(
              'inline-block px-3 py-2 rounded-lg max-w-[85%]',
              m.role === 'user' ? 'bg-accent text-white' : 'bg-bg text-ink'
            )}>
              {m.content}
            </div>
          </div>
        ))}
        {chatMutation.isPending && (
          <div className="text-sm text-ink-muted">{intl.formatMessage({ id: 'chat.thinking' })}</div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="border-t border-line-soft px-4 py-3">
        <div className="flex gap-2">
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); } }}
            placeholder={intl.formatMessage({ id: 'chat.input.placeholder' })}
            className="flex-1 px-3 py-2 rounded-md border border-line-soft bg-bg text-sm focus:outline-none focus:ring-2 focus:ring-accent"
            aria-label={intl.formatMessage({ id: 'chat.input.placeholder' })}
          />
          <button
            onClick={handleSend}
            disabled={!input.trim() || chatMutation.isPending}
            className="w-9 h-9 rounded-md bg-accent text-white grid place-items-center disabled:opacity-50"
            aria-label={intl.formatMessage({ id: 'chat.send' })}
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
    </>
  );
}
