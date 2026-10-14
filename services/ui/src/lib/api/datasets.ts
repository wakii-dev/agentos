import { call } from './_client';

export interface DatasetCatalogItem {
  dataset_id: string;
  portal: string;
  columns_raw: string[];
}

export interface DatasetCatalogResponse {
  datasets: DatasetCatalogItem[];
}

export interface DatasetSampleValidationRequest {
  rows: Array<Record<string, unknown>>;
  natural_key: string[];
  business_date_field?: string;
  business_date_param?: string;
  date_format?: string;
  timezone?: string;
}

export interface DatasetSampleValidationIssue {
  code: string;
  message: string;
  count?: number;
  columns?: string[];
}

export interface DatasetSampleValidationResponse {
  ok: boolean;
  issues: DatasetSampleValidationIssue[];
  column_signature: string | null;
  columns: string[];
}

export const datasetsApi = {
  listDatasetCatalog: () => call<DatasetCatalogResponse>('/v1/datasets/catalog'),
  validateDatasetSample: (body: DatasetSampleValidationRequest) =>
    call<DatasetSampleValidationResponse>('/v1/datasets/validate-sample', { method: 'POST', body }),
};
