import type { IntlShape } from 'react-intl';
import LiveBrowserCapture from '@/components/LiveBrowserCapture';
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet';
import type { BrowserSession } from './SessionsModel';

export function SessionsBrowserSheet({
  browserSession,
  intl,
  onClose,
  onCaptured,
}: {
  browserSession: BrowserSession | null;
  intl: IntlShape;
  onClose: () => void;
  onCaptured: () => void;
}) {
  return (
    <Sheet open={!!browserSession} onOpenChange={(o) => !o && onClose()}>
      <SheetContent
        side="right"
        className="w-full sm:max-w-[920px] flex flex-col bg-paper p-0"
      >
        <SheetHeader className="px-5 py-4 border-b border-line-soft">
          <SheetTitle>{intl.formatMessage({ id: 'sessions.browser.title' })}</SheetTitle>
          <p className="text-xs text-muted-foreground">
            {intl.formatMessage({ id: 'sessions.browser.hint' })}
          </p>
        </SheetHeader>
        <div className="flex-1 overflow-auto p-4">
          {browserSession && (
            <LiveBrowserCapture
              sessionId={browserSession.id}
              token={browserSession.token}
              targetUrl={browserSession.targetUrl}
              onCaptured={onCaptured}
            />
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
