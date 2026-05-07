export enum NodeRunningStatus {
  NotStart = 'not-start',
  Waiting = 'waiting',
  Listening = 'listening',
  Running = 'running',
  Succeeded = 'succeeded',
  Failed = 'failed',
  Exception = 'exception',
  Retry = 'retry',
  Stopped = 'stopped',
  Paused = 'paused',
}

export type Severity = 'high' | 'medium' | 'low' | 'negligible';
export type LeadType = 'opportunity' | 'risk' | 'pain' | 'intelligence';
export type BuyingReadiness = 'high' | 'medium' | 'low';
export type PipelineMode = 'industry_first' | 'company_first' | 'product_first';
export type PipelineStatus = 'idle' | 'running' | 'complete' | 'error' | 'cancelled';

// ────────────────────────────────────────────────────────────────────────────
// Pipeline-shape data passed to the canvas
// ────────────────────────────────────────────────────────────────────────────

export interface IndustryScan {
  name: string;
  status: NodeRunningStatus;
  // Public-facing counts derived from real backend logs
  searches: number;          // queries designed
  articles: number;          // headlines/articles read
  recent_articles: number;   // recent (≤180 days) used for trend detection
  companies: number;         // companies identified
  trends: number;            // emerging trends spotted
  // Used by the side-panel for drill-down
  events: IndustryScanEvent[];
}

export interface IndustryScanEvent {
  ts_ms: number;
  message: string;           // one-line, friendly phrasing (set by replay-loader)
}

export interface TrendRecord {
  id: string;
  title: string;
  summary: string;
  severity: Severity;
  level: 'overarching' | 'macro' | 'meso';
  keywords: string[];
  article_count: number;
  industries: string[];
  causal_chain: string[];
  status: NodeRunningStatus;
}

export interface KeyPerson {
  name: string;
  role: string;
}

export interface EnrichedCompany {
  id: string;
  company_name: string;
  domain?: string;
  industry: string;
  // Core dossier (real fields emitted by company_enriched events)
  ceo_name?: string;
  employee_count?: number;
  headquarters?: string;
  revenue?: string;
  founded?: string;
  company_summary?: string;
  buying_readiness?: BuyingReadiness;
  buying_readiness_reason?: string;
  hot_signals?: string[];
  pain_points?: string[];
  key_products?: string[];
  key_people?: KeyPerson[];
  recent_partnerships?: string[];
  expansion_signals?: string[];
  most_recent_event?: string;
  ticker?: string;
  status: NodeRunningStatus;
}

export interface LeadContact {
  contact_name: string;
  contact_role: string;
  email?: string;
  email_confidence: 0 | 50 | 60 | 85 | 95;
  verified: boolean;
}

export interface LeadRecord {
  id: string;
  company_id: string;
  contact: LeadContact;
  trend_id: string;
  trend_title: string;
  lead_type: LeadType;
  hop: 1 | 2;
  confidence: number;
}

export interface EmailDraft {
  id: string;
  lead_id: string;
  subject: string;
  preview: string;
  status: NodeRunningStatus;
}

export interface AutochainState {
  active: boolean;
  status: NodeRunningStatus;
  total: number;
  researched: number;
  emails_generated: number;
  batches_queued: number;
  throttled?: boolean;
  throttled_until_ms?: number;
  degraded?: boolean;
  /** e.g. replay / API when auto-outreach was skipped (profile incomplete) */
  skip_reason?: string;
}

export interface CostState {
  inr: number;
  tokens: number;
  llm_calls: number;
}

export interface PipelineError {
  id: string;
  step: string;
  message: string;
  ts_ms: number;
}

export interface PipelineData {
  runId: string;
  mode: PipelineMode | null;
  status: PipelineStatus;
  current_step: string;
  progress_pct: number;
  articles_count: number;
  started_ms: number;
  industry_scans: IndustryScan[];
  trends: TrendRecord[];
  industries: string[];
  enriched_companies: EnrichedCompany[];
  leads: LeadRecord[];
  emails: EmailDraft[];
  autochain: AutochainState | null;
  cost: CostState;
  errors: PipelineError[];
}

// ────────────────────────────────────────────────────────────────────────────
// Per-node data unions (discriminated by `kind`)
// ────────────────────────────────────────────────────────────────────────────

interface NodeDataBase {
  id: string;
  label: string;
  width: number;
  height: number;
  status: NodeRunningStatus;
}

export type NodeKind =
  | 'root_hub'
  | 'industry_scan'
  | 'trend'
  | 'industry_hub'
  | 'company_skeleton' | 'company_enriched' | 'company_error' | 'company_pool'
  | 'lead' | 'lead_pool'
  | 'email_draft' | 'email_pool'
  | 'autochain';

export interface RootHubData extends NodeDataBase {
  kind: 'root_hub';
  mode: PipelineMode | null;
  current_step: string;
  progress_pct: number;
  runtime_ms: number;
  articles_count: number;
  trends_count: number;
  companies_count: number;
  leads_count: number;
  cost_inr: number;
}

export interface IndustryScanData extends NodeDataBase {
  kind: 'industry_scan';
  industry: string;
  searches: number;
  articles: number;
  recent_articles: number;
  companies: number;
  trends: number;
  events: IndustryScanEvent[];
  trend_titles?: string[];
}

export interface TrendData extends NodeDataBase {
  kind: 'trend';
  trend: TrendRecord;
}

export interface IndustryHubData extends NodeDataBase {
  kind: 'industry_hub';
  industry: string;
  company_count: number;
  trend_count: number;
}

export interface CompanySkeletonData extends NodeDataBase {
  kind: 'company_skeleton';
  company_name: string;
}

export interface CompanyEnrichedData extends NodeDataBase {
  kind: 'company_enriched';
  company: EnrichedCompany;
}

export interface CompanyErrorData extends NodeDataBase {
  kind: 'company_error';
  company_name: string;
  error: string;
}

export interface CompanyPoolData extends NodeDataBase {
  kind: 'company_pool';
  industry: string;
  total: number;
  enriched: number;
  in_progress: number;
  failed: number;
  high_readiness: number;
  sample_names: string[];
  sample_companies: EnrichedCompany[];
}

export interface LeadData extends NodeDataBase {
  kind: 'lead';
  lead: LeadRecord;
}

export interface LeadPoolData extends NodeDataBase {
  kind: 'lead_pool';
  total: number;
  by_type: { opportunity: number; risk: number; pain: number; intelligence: number };
  avg_confidence: number;
  hop1: number;
  hop2: number;
  sample_names: string[];
  sample_leads?: { name: string; role: string; confidence: number; company?: string }[];
}

export interface EmailDraftData extends NodeDataBase {
  kind: 'email_draft';
  email: EmailDraft;
}

export interface EmailPoolData extends NodeDataBase {
  kind: 'email_pool';
  total: number;
  drafted: number;
  pending: number;
  failed: number;
  sample_subjects: string[];
  sample_emails?: { to: string; subject: string; status: NodeRunningStatus }[];
  /** Leads upstream when `total` is 0 — shows the pool is wired, not “broken”. */
  lead_feed_count?: number;
}

export interface AutochainData extends NodeDataBase {
  kind: 'autochain';
  state: AutochainState;
}

export type NodeData =
  | RootHubData
  | IndustryScanData
  | TrendData
  | IndustryHubData
  | CompanySkeletonData | CompanyEnrichedData | CompanyErrorData | CompanyPoolData
  | LeadData | LeadPoolData
  | EmailDraftData | EmailPoolData
  | AutochainData;

// ────────────────────────────────────────────────────────────────────────────
// Edge data
// ────────────────────────────────────────────────────────────────────────────

export interface EdgeData {
  _sourceRunningStatus?: NodeRunningStatus;
  _targetRunningStatus?: NodeRunningStatus;
  _connectedNodeIsHovering?: boolean;
  _hovering?: boolean;
  _waitingRun?: boolean;
  _isTemp?: boolean;
  _dimmed?: boolean;
  source_kind: NodeKind;
  target_kind: NodeKind;
}
