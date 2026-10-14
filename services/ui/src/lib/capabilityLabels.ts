/**
 * Capability → Vietnamese label.
 *
 * Mirror of `CAPABILITY_LABEL_VI` in `services/api/app.py`. The BE already
 * resolves and ships this in each AgentWorkNode (`capability_label_vi`), but
 * keep a local lookup so legacy components without a BE round-trip can still
 * render the right text.
 */
export const CAPABILITY_LABEL_VI: Record<string, string> = {
  'fetch.cqt': 'Đọc tờ khai CQT',
  'fetch.einvoice': 'Đọc hoá đơn điện tử',
  'fetch.bi': 'Đọc dữ liệu BI',
  'workflow.coordinate': 'Điều phối luồng',
  'transform.cqt': 'Chuẩn hoá tờ khai CQT',
  'transform.bi': 'Chuẩn hoá BI',
  'map.columns': 'Ánh xạ cột dữ liệu',
  'detect.tax_anomalies': 'Phát hiện bất thường thuế',
  'reconcile.bi_cqt': 'Đối soát BI vs CQT',
  'report.tax_excel': 'Sinh báo cáo Excel',
  'policy.evaluate': 'Đánh giá chính sách',
  'resubmit.einvoice': 'Gửi lại hoá đơn',
  'approve.tax_resubmit': 'Duyệt gửi lại',
};

export function capabilityLabelVi(capability: string | undefined | null): string {
  if (!capability) return '';
  return CAPABILITY_LABEL_VI[capability] ?? capability;
}
