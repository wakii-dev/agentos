import { FormattedMessage, useIntl } from 'react-intl';
import { Plus, Trash2 } from 'lucide-react';
import type { ReportFormatCapability } from '@/lib/api';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { INPUT_CLS, PickerLabel, SELECT_CLS } from './opChainUi';
import { asStringList, type PickerProps } from './pickerShared';
import { useReportFormats } from './ReportFormatContext';
import { isDeliverableTemplate, ReportTemplateTarget, type DeliverableTemplate } from './ReportTemplateTarget';

interface Deliverable { channel: string; format: string; filename?: string; template?: DeliverableTemplate }

function withTemplate(item: Deliverable, template: DeliverableTemplate | null | undefined): Deliverable {
  const { template: _previous, ...rest } = item;
  void _previous;
  return template ? { ...rest, template } : rest;
}

function asDeliverables(params: Record<string, unknown>): Deliverable[] {
  if (Array.isArray(params.deliverables)) {
    return params.deliverables.flatMap((item) => {
      if (!item || typeof item !== 'object') return [];
      const value = item as Record<string, unknown>;
      if (typeof value.format !== 'string') return [];
      return [{
        channel: typeof value.channel === 'string' ? value.channel : 'download',
        format: value.format,
        ...(typeof value.filename === 'string' ? { filename: value.filename } : {}),
        ...(isDeliverableTemplate(value.template) ? { template: value.template } : {}),
      }];
    });
  }
  if (typeof params.format === 'string') {
    return [{ channel: 'download', format: params.format, ...(typeof params.filename === 'string' ? { filename: params.filename } : {}) }];
  }
  return [];
}

function replaceExtension(filename: string, extension: string): string {
  const base = filename.replace(/\.[^./\\]+$/, '') || 'report';
  return `${base}.${extension.replace(/^\./, '')}`;
}

function filenameParts(filename: string): { stem: string; suffix: string } {
  const match = /^(.*?)(\.[^./\\]+)$/.exec(filename);
  if (!match || !match[1]) return { stem: filename, suffix: '' };
  return { stem: match[1], suffix: match[2] };
}

export function ReportOutputPicker({ index, op, columns, columnLabels, onPatch, agentName }: PickerProps & { agentName?: string }) {
  const intl = useIntl();
  const registryFormats = useReportFormats();
  const formats = registryFormats ?? [];
  const formatById = new Map(formats.map((format) => [format.id, format]));
  const deliverables = asDeliverables(op.params);
  const selected = asStringList(op.params.columns);
  const phantom = selected.filter((column) => !columns.includes(column));
  const unsupported = deliverables.filter((item) => registryFormats && !formatById.has(item.format));
  const label = (format: ReportFormatCapability) => intl.locale.startsWith('vi') ? format.label_vi : format.label_en;

  const patchDeliverables = (next: Deliverable[]) => {
    const { format: _format, filename: _filename, ...rest } = op.params;
    void _format; void _filename;
    onPatch({ ...rest, deliverables: next });
  };
  const updateDeliverable = (at: number, patch: Partial<Deliverable>) => {
    const next = deliverables.map((item, i) => i === at ? { ...item, ...patch } : item);
    patchDeliverables(next);
  };
  const changeFormat = (at: number, formatId: string) => {
    const capability = formatById.get(formatId);
    const current = deliverables[at];
    const extension = capability?.extensions[0];
    const currentStem = filenameParts(current.filename ?? '').stem;
    const nextItem: Deliverable = withTemplate({
      ...current,
      format: formatId,
      ...(capability?.passthrough ? { filename: currentStem || 'report' } : {}),
      ...(current.filename && extension ? { filename: replaceExtension(current.filename, extension) } : {}),
      ...(capability && !capability.channels.includes(current.channel) ? { channel: capability.channels[0] ?? 'download' } : {}),
    }, formatId === 'xlsx' ? current.template : null);
    patchDeliverables(deliverables.map((item, i) => (i === at ? nextItem : item)));
  };
  const toggleColumn = (column: string, checked: boolean) => onPatch({
    ...op.params,
    columns: checked ? [...selected, column] : selected.filter((value) => value !== column),
  });

  return (
    <div className="space-y-3">
      {unsupported.length > 0 && (
        <div className="rounded-md border border-status-warn-border bg-status-warn-bg p-3 text-xs text-status-warn-text" role="alert" data-testid={`report-format-warning-${index}`}>
          <FormattedMessage
            id="team_creation.report.unsupported"
            defaultMessage={'Định dạng đầu ra “{requested}” mà bạn yêu cầu hiện chưa được hỗ trợ. Vui lòng sửa cấu hình output tại {agentName} với các định dạng đang hỗ trợ: {supported}.'}
            values={{ requested: unsupported.map((item) => item.format).join(', '), agentName: agentName ?? 'report agent', supported: formats.map(label).join(', ') }}
          />
        </div>
      )}
      <div className="space-y-2" data-testid={`op-report-deliverables-${index}`}>
        <PickerLabel id="team_creation.report.outputs" defaultMessage="Đầu ra" />
        {deliverables.map((item, at) => {
          const capability = formatById.get(item.format);
          const channels = capability?.channels ?? [];
          const isLockedAttachment = Boolean(capability?.passthrough && capability.extension_locked);
          const { stem, suffix } = filenameParts(item.filename ?? '');
          const sourceFormatLabel = suffix ? suffix.slice(1).toUpperCase() : intl.formatMessage({
            id: 'team_creation.report.source_format', defaultMessage: 'Gốc',
          });
          return (
            <div key={`${at}-${item.format}`} className="grid gap-2 rounded-md border border-line-soft p-2 sm:grid-cols-[1fr_1fr_2fr_auto]">
              <Select value={item.format} onValueChange={(value) => changeFormat(at, value)} disabled={isLockedAttachment}>
                <SelectTrigger className={SELECT_CLS} data-testid={`op-report-format-${index}-${at}`} aria-label={intl.formatMessage({ id: 'team_creation.report.format', defaultMessage: 'Định dạng' })}><SelectValue>{isLockedAttachment ? sourceFormatLabel : undefined}</SelectValue></SelectTrigger>
                <SelectContent>{formats.map((format) => <SelectItem key={format.id} value={format.id}>{label(format)}</SelectItem>)}</SelectContent>
              </Select>
              <Select value={item.channel} onValueChange={(channel) => updateDeliverable(at, { channel })} disabled={isLockedAttachment || channels.length < 2}>
                <SelectTrigger className={SELECT_CLS} data-testid={`op-report-channel-${index}-${at}`} aria-label={intl.formatMessage({ id: 'team_creation.report.channel', defaultMessage: 'Kênh đầu ra' })}><SelectValue /></SelectTrigger>
                <SelectContent>{channels.map((channel) => <SelectItem key={channel} value={channel}>{channel}</SelectItem>)}</SelectContent>
              </Select>
              {isLockedAttachment ? (
                <div className="flex min-w-0 items-center">
                  <input className={`${INPUT_CLS} min-w-0 rounded-r-none`} value={stem} aria-label={intl.formatMessage({ id: 'team_creation.report.filename_stem', defaultMessage: 'Tên tệp không gồm định dạng' })} aria-describedby={`op-report-suffix-help-${index}-${at}`} data-testid={at === 0 ? `op-report-filename-${index}` : `op-report-filename-${index}-${at}`} onChange={(event) => updateDeliverable(at, { filename: `${event.target.value}${suffix}` })} />
                  <span className="flex h-9 shrink-0 items-center rounded-r-md border border-l-0 border-line-soft bg-surface-subtle px-2 text-sm text-muted-foreground" aria-hidden="true" data-testid={`op-report-suffix-${index}-${at}`}>{suffix || sourceFormatLabel}</span>
                  <span id={`op-report-suffix-help-${index}-${at}`} className="sr-only">{intl.formatMessage({ id: 'team_creation.report.locked_suffix', defaultMessage: 'Định dạng gốc được khóa: {suffix}' }, { suffix: suffix || sourceFormatLabel })}</span>
                </div>
              ) : (
                <input className={INPUT_CLS} value={item.filename ?? ''} disabled={item.channel === 'inline'} aria-label={intl.formatMessage({ id: 'team_creation.intake.opChain.reportFilename', defaultMessage: 'Tên tệp kết quả' })} data-testid={at === 0 ? `op-report-filename-${index}` : `op-report-filename-${index}-${at}`} onChange={(event) => updateDeliverable(at, { filename: event.target.value })} />
              )}
              <Button type="button" size="sm" variant="ghost" aria-label={intl.formatMessage({ id: 'team_creation.report.remove', defaultMessage: 'Xóa đầu ra' })} onClick={() => patchDeliverables(deliverables.filter((_, i) => i !== at))}><Trash2 className="h-4 w-4" aria-hidden="true" /></Button>
              {item.template && item.format === 'xlsx' && (
                <ReportTemplateTarget
                  index={index}
                  at={at}
                  template={item.template}
                  onChange={(template) => patchDeliverables(
                    deliverables.map((value, i) => (i === at ? withTemplate(value, template) : value)),
                  )}
                />
              )}
            </div>
          );
        })}
        <Button type="button" size="sm" variant="outline" disabled={formats.length === 0} onClick={() => {
          const first = formats[0];
          if (first) patchDeliverables([...deliverables, { channel: first.channels[0] ?? 'download', format: first.id }]);
        }} data-testid={`op-report-add-output-${index}`}><Plus className="mr-1 h-4 w-4" aria-hidden="true" /><FormattedMessage id="team_creation.report.add" defaultMessage="Thêm đầu ra" /></Button>
      </div>
      <div className="flex flex-col gap-1">
        <PickerLabel id="team_creation.intake.opChain.reportColumns" defaultMessage="Cột xuất ra file kết quả" />
        <div className="flex flex-wrap gap-2" data-testid={`op-report-cols-${index}`}>
          {columns.length === 0 && <span className="text-xs text-muted-foreground">—</span>}
          {columns.map((column) => <label key={column} className="flex items-center gap-1 text-xs text-ink"><input type="checkbox" checked={selected.includes(column)} onChange={(event) => toggleColumn(column, event.target.checked)} data-testid={`op-report-col-${index}-${column}`} /><span>{column}</span>{columnLabels?.[column] && <span className="text-muted-foreground">— {columnLabels[column]}</span>}</label>)}
        </div>
      </div>
      {phantom.length > 0 && <div className="text-xs text-status-warn-text"><FormattedMessage id="team_creation.intake.opChain.reportPhantom" defaultMessage="Cột không có trong dữ liệu (hãy bỏ hoặc thay bằng cột thật)" />: {phantom.join(', ')}</div>}
    </div>
  );
}
