/**
 * Domain Pack SDK (TypeScript) — core types matching Python SDK.
 */

export interface DomainPack {
  name: string;
  version: string;
  vertical: string;
  description?: string;
  redactor: RedactorConfig;
  templates: WorkflowTemplate[];
  detectors: DetectorConfig[];
  transformers: TransformerConfig[];
  reports: ReportConfig[];
  rbac_roles: string[];
  metadata: Record<string, unknown>;
}

export interface RedactorConfig {
  patterns?: string[];
  entity_types?: string[];
}

export interface WorkflowTemplate {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  template_id?: string;
  metadata?: Record<string, unknown>;
}

export interface WorkflowNode {
  id: string;
  type?: StepKind;
  position?: { x: number; y: number };
  data?: { label?: string; stepType?: StepKind };
}

export interface WorkflowEdge {
  source: string;
  target: string;
  id?: string;
}

export type StepKind =
  | "transform"
  | "fetch"
  | "approval"
  | "notify"
  | "mapping"
  | "reconcile"
  | "rules"
  | "report"
  | "action";

export interface DetectorConfig {
  name: string;
  type: string;
  config: Record<string, unknown>;
}

export interface TransformerConfig {
  name: string;
  type: string;
  config: Record<string, unknown>;
}

export interface ReportConfig {
  name: string;
  type: string;
  config: Record<string, unknown>;
}

export type PackState = "draft" | "testing" | "review" | "published";
