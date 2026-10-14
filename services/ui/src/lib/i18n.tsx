import { IntlProvider } from 'react-intl';
import { useState, type ReactNode } from 'react';
import vi from '@/i18n/vi.json';
import en from '@/i18n/en.json';

const messages: Record<string, Record<string, string>> = { vi, en };

function getInitialLocale(): string {
  // Vietnamese is the default per UX strategy §9. Browser auto-detection only
  // kicks in if the user has explicitly opted into English via localStorage.
  const stored = typeof localStorage !== 'undefined' ? localStorage.getItem('aops.locale') : null;
  if (stored === 'vi' || stored === 'en') return stored;
  return 'vi';
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale] = useState(getInitialLocale);
  return (
    <IntlProvider locale={locale} messages={messages[locale]} defaultLocale="vi">
      {children}
    </IntlProvider>
  );
}
