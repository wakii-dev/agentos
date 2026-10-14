import { useState } from 'react';
import { useIntl } from 'react-intl';
import { Download } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { api, ApiError } from '@/lib/api';

interface Artifact {
  id: string | number;
  name: string;
  size_bytes: number;
  path: string;
}

interface ArtifactListProps {
  artifacts: Artifact[];
}

/**
 * Unified artifact list for RunDetail V2.
 * Consolidates "Tệp đính kèm" + "File gốc" into a single list.
 *
 * Download flow: fetch a presigned URL as JSON via the LIVE Bearer token, then
 * open it in a new tab. This replaces the old `<a href=…?t=token>` whose token
 * was captured at RENDER time and went stale → 401 (the page's polling 401 then
 * bounced the user to the homepage). On 401/403/404 we surface a clear inline
 * message per artifact and never redirect.
 */
export function ArtifactList({ artifacts }: ArtifactListProps) {
  const intl = useIntl();
  const [errs, setErrs] = useState<Record<string | number, string>>({});

  async function handleDownload(a: Artifact) {
    setErrs((m) => ({ ...m, [a.id]: '' }));
    try {
      const { url } = await api.artifactDownloadInfo(a.id);
      window.open(url, '_blank', 'noopener,noreferrer');
    } catch (e) {
      const s = e instanceof ApiError ? e.status : 0;
      const id =
        s === 401 ? 'run.download.err401'
        : s === 403 ? 'run.download.err403'
        : s === 404 ? 'run.download.err404'
        : 'run.download.errGeneric';
      setErrs((m) => ({ ...m, [a.id]: intl.formatMessage({ id }) }));
    }
  }

  if (artifacts.length === 0) {
    return (
      <p className="text-[13px] leading-[1.5] text-muted-foreground">
        {intl.formatMessage({ id: 'common.noData' })}
      </p>
    );
  }

  return (
    <ul className="space-y-2">
      {artifacts.map((a) => (
        <li
          key={a.id}
          className="rounded-md border border-line-soft p-3"
        >
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0 flex-1">
              <p className="text-[14px] leading-[1.55] font-medium truncate">{a.name}</p>
              <p className="text-[13px] leading-[1.5] font-mono text-muted-foreground">
                {a.size_bytes} bytes
              </p>
            </div>
            <Button
              size="sm"
              variant="ghost"
              aria-label={intl.formatMessage({ id: 'run.download' })}
              onClick={() => handleDownload(a)}
            >
              <Download size={14} strokeWidth={1.5} className="mr-1.5" />
              {intl.formatMessage({ id: 'run.download' })}
            </Button>
          </div>
          {errs[a.id] && (
            <p role="alert" className="mt-1 text-[12px] leading-[1.4] text-destructive">
              {errs[a.id]}
            </p>
          )}
        </li>
      ))}
    </ul>
  );
}
