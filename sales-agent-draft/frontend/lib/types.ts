// Types mirroring backend Pydantic schemas (app/api/schemas.py)

export type Severity = "high" | "medium" | "low" | "negligible";
export type TrendLevel = "major" | "sub" | "minor";
export type LeadType = "pain" | "opportunity" | "risk" | "intelligence";
export type PipelineStatus = "idle" | "running" | "complete" | "error";
export type SeniorityTier = "decision_maker" | "influencer" | "gatekeeper";
export type OutreachTone = "executive" | "consultative" | "professional";
export type PipelineMode = "industry_first" | "company_first" | "product_first";

// ── Trend (matches backend TrendResponse) ────────

export interface TrendData {
  id: string;
  title: string;
  summary: string;
  severity: Severity;
  trend_type: string;
  industries: string[];
  keywords: string[];
  trend_score: number;
  actionability_score: number;
  trend_level: TrendLevel;
  article_count: number;
  event_5w1h: Record<string, string>;
  causal_chain: string[];
  buying_intent: Record<string, string | string[]>;
  affected_companies: string[];
  actionable_insight: string;
  // Source articles (top evidence snippets from clustered articles)
  article_snippets: string[];
  source_links: (string | { title?: string; url?: string; source?: string })[];
  // Impact analysis (joined from ImpactAnalysis by trend_title)
  direct_impact: string[];
  indirect_impact: string[];
  midsize_pain_points: string[];
  target_roles: string[];
  pitch_angle: string;
  evidence_citations: (string | { source?: string; url?: string; quote?: string; date?: string })[];
  who_needs_help: string;
  council_confidence: number;
}

// ── Company news article (matches backend CompanyNewsArticle schema) ──

export interface CompanyNewsArticle {
  title: string;
  summary: string;
  url: string;
  source_name: string;
  published_at: string;
  sentiment_score?: number;
  source_type?: string;  // "cached" | "live"
}

// ── Person at a company (from people extraction pipeline) ──

export interface PersonRecord {
  person_name: string;
  role: string;
  seniority_tier: SeniorityTier;
  linkedin_url: string;
  twitter: string;
  phone_number: string;
  email: string;
  email_confidence: number;
  verified: boolean;
  reach_score: number;
  outreach_tone: OutreachTone;
  outreach_subject: string;
  outreach_body: string;
}

// ── Lead / Call Sheet (flat — matches backend LeadResponse) ──

export interface LeadRecord {
  id?: number;
  run_id?: string;
  company_name: string;
  company_cin: string;
  company_state: string;
  company_city: string;
  company_size_band: string;
  company_website: string;
  company_domain: string;
  company_description: string;
  reason_relevant: string;
  hop: number;
  lead_type: LeadType;
  trend_title: string;
  event_type: string;
  // Contact enrichment (from Apollo/Hunter via lead_gen)
  contact_name: string;
  contact_role: string;
  contact_email: string;
  contact_linkedin: string;
  email_confidence: number;
  // Personalized outreach (from email_agent)
  email_subject: string;
  email_body: string;
  // Sales content
  trigger_event: string;
  pain_point: string;
  service_pitch: string;
  opening_line: string;
  confidence: number;
  company_news?: CompanyNewsArticle[];
  // Enrichment fields (from impact_mapper enrich_for_sales)
  target_roles?: string[];
  causal_chain?: string[];
  trigger_type?: string;
  buying_signals?: string;
  // People extraction (tiered contacts with per-person outreach)
  people?: PersonRecord[];
}

export interface LeadListResponse {
  total: number;
  leads: LeadRecord[];
}

// ── Pipeline ─────────────────────────────────────

export interface PipelineRunResult {
  run_id: string;
  status: PipelineStatus | "completed" | "failed";
  trends_detected: number;
  companies_found: number;
  leads_generated: number;
  run_time_seconds: number;
  errors: string[];
  trends: TrendData[];
  leads: LeadRecord[];
}

export interface PipelineRunSummary {
  run_id: string;
  status: PipelineStatus | "completed" | "failed";
  current_step: string;
  progress_pct: number;
  trends_detected: number;
  companies_found: number;
  leads_generated: number;
  contacts_found?: number;
  articles_collected?: number;
  errors: string[];
  started_at: string;
  elapsed_seconds: number;
  mode?: PipelineMode;
}

// ── Enriched company (streamed progressively during pipeline) ──

export interface EnrichedCompany {
  id?: number | string;
  company_name: string;
  domain?: string;
  website?: string;
  industry: string;
  target_industry?: string;
  ceo_name: string;
  revenue: string;
  employee_count: string;
  headquarters: string;
  company_summary: string;
  buying_readiness: string;
  buying_readiness_reason?: string;
  key_products: string[];
  key_people?: { name: string; role: string }[];
  hot_signals: string[];
  pain_points: string[];
  funding_info: string;
  founded?: string;
  recent_partnerships?: string[];
  expansion_signals?: string[];
  most_recent_event?: string;
  most_recent_event_date?: string;  // YYYY-MM-DD; empty if no recent event found
  news_headlines?: { title: string; date: string; url: string }[];
  news_count: number;
  articles_extracted: number;
  sources_used: string[];
  data_quality?: string;
  /** Set when a skeleton card is emitted via `company_enriching` before the full
   * enrichment lands. Replaced by the final record on `company_enriched`. */
  _loading?: boolean;
  /** 0-100 per-user score (freshness + product-relevance). Set by the backend
   * on the saved-companies endpoint; undefined for live pipeline results. */
  score?: number;
  score_freshness?: number;
  score_relevance?: number;
  score_updated_at?: string;
}

// ── Deep research report (from OpenAI web search) ──

export interface IndustryTrend {
  trend_title: string;
  trend_summary: string;
  trend_type?: string;
  severity?: "high" | "medium" | "low";
  relevance_to_industry?: string;
  sample_headlines?: string[];
  date_range?: string;
}

export interface DeepResearchReport {
  company_name: string;
  target_industry: string;
  report_markdown: string;
  why_flagged_explanation?: string;
  sources: string[];
  generated_at: string;
  cached: boolean;
  key_products?: string[];
  tagline?: string;
  certifications?: string[];
  leadership?: { name: string; title: string; bio: string }[];
  products_detail?: { name: string; category: string; description: string; features: string[]; pricing: string; target_customers: string }[];
  services_detail?: { name: string; category: string; description: string; target_customers: string }[];
  industry_trends?: IndustryTrend[];
}

// ── Outreach email brain output ──

export interface OutreachEmail {
  stakeholder_name: string;
  stakeholder_role: string;
  matched_products: { product: string; score: number; reason: string }[];
  subject: string;
  body: string;
  cited_signals: string[];
  validation: { passed: boolean; errors: string[] };
  /** Recipient email resolved via Apollo (empty if not found) */
  recipient_email?: string;
  /** 0=none, 50=guessed, 60=probably_valid, 85=likely, 95=verified */
  email_confidence?: number;
  apollo_verified?: boolean;
  /** Persona tags — "decision_maker" (buyer), "end_user" (uses the product
   *  day-to-day), or both for leader-users. Drives email tone. */
  persona_tags?: ("decision_maker" | "end_user")[];
}

export interface InferredInitiative {
  initiative: string;
  narrative: string;
  supporting_signals: string[];
  downstream_needs: string[];
  product_fits: { product: string; fit_reason: string; directness: "direct" | "indirect" }[];
  owning_personas: string[];
}

export interface OutreachEmailsResponse {
  company_name: string;
  target_industry: string;
  user_company: string;
  company_understanding: string;
  tagged_signals: { signal_summary: string; verbatim_phrase: string; event_types: string[] }[];
  inferred_initiatives?: InferredInitiative[];
  emails: OutreachEmail[];
  skipped_stakeholders: { name: string; role: string; reason: string }[];
  validation_summary: {
    total_emails: number;
    passed: number;
    failed: number;
    retry_attempted: boolean;
  };
  stakeholders_found: number;
  products_used: number;
  total_time_sec: number;
  generated_at: string;
  cached: boolean;
  error?: string;
  /** Populated by the backend when emails were auto-transferred to the user's
   *  desktop queue on generation (only fires when a desktop PAT is provisioned). */
  desktop_batch?: {
    batch_id: string;
    queued_emails: number;
    auto: boolean;
  };
}

export interface PipelineStreamEvent {
  event:
    | "progress"
    | "log"
    | "complete"
    | "error"
    | "heartbeat"
    | "company_enriching"
    | "company_enriched"
    | "cancelled"
    // Autochain fan-out events — emitted after pipeline completion
    | "autochain_started"
    | "deep_research_complete"
    | "emails_generated"
    | "desktop_batch_queued"
    | "autochain_throttled"
    | "autochain_degraded"
    | "autochain_skipped"
    | "autochain_complete"
    | "industry_scan_start"
    | "industry_scan_found"
    | "cap_applied"
    | "autochain_company_started"
    | "autochain_company_complete"
    | "autochain_company_failed"
    | "desktop_item_completed";
  step?: string;
  message?: string;
  level?: string;
  progress_pct?: number;
  trends?: number;
  companies?: number;
  leads?: number;
  // industry_scan_start / industry_scan_found payload
  industry?: string;
  index?: number;
  // company_enriched event payload
  company?: EnrichedCompany;
  enriched_count?: number;
  total_companies?: number;
  // Autochain event payload
  run_id?: string;
  company_name?: string;
  cached?: boolean;
  count?: number;
  done?: number;
  total?: number;
  batch_id?: string;
  email_count?: number;
  cooldown_sec?: number;
  trip_count?: number;
  reason?: string;
  researched?: number;
  emails_generated?: number;
  batches_queued?: number;
  errors?: string[];
  elapsed_sec?: number;
  stopped?: boolean;
  mode?: string;
  // cap_applied payload
  discovered?: number;
  cap?: number;
  // autochain_company_failed payload
  error?: string;
  stage?: string;
  // desktop_item_completed payload
  item_id?: string | number;
  status?: string; // "sent" | "failed"
  pending_count?: number;
  // SSE replay marker — server attaches when streaming historical events
  _replay?: boolean;
  summary?: {
    trends: number;
    companies: number;
    leads: number;
    runtime: number;
    replay?: boolean;
    original_run?: string;
  };
}

/** Per-company status inside a run — returned by /pipeline/{run_id}/full-state. */
export interface AutochainCompanyState {
  company_name: string;
  target_industry: string;
  research_status: "pending" | "done";
  emails_status: "pending" | "done";
  batch_status: "pending" | "claimed" | "sent" | "failed" | "discarded";
  email_count: number;
  batch_id: string | null;
}

/** Full-state aggregate — lets a reloaded browser redraw the UI. */
export interface PipelineFullState {
  pipeline: {
    run_id: string;
    status: string;
    current_step: string;
    progress_pct: number;
    trends: number;
    companies: number;
    leads: number;
    errors: string[];
    started_at: string | null;
    completed_at: string | null;
  };
  autochain: {
    active: boolean;
    total?: number;
    researched?: number;
    emails_generated?: number;
    batches_queued?: number;
    stopped?: boolean;
    trip_count?: number;
    errors?: string[];
  };
  companies: AutochainCompanyState[];
  event_log_tail: PipelineStreamEvent[];
}

export interface RunPipelineResponse {
  run_id: string;
  status: string;
  message: string;
}

// ── Health ────────────────────────────────────────

export interface ProviderHealth {
  provider_name: string;
  failure_count: number;
  status: string; // "available" | "degraded" | "broken"
  last_failure_time: string | null;
  backoff_until: string | null;
  last_successful_call: string | null;
}

export interface HealthResponse {
  status: string;
  timestamp: string;
  providers: Record<string, ProviderHealth>;
  config: {
    country: string;
    max_trends: number;
    mock_mode: boolean;
    [key: string]: unknown;
  };
}

// ── Company Search ──────────────────────────────

export interface CompanySearchResult {
  id: string;
  company_name: string;
  domain: string;
  website: string;
  industry: string;
  description: string;
  headquarters: string;
  employee_count: string;
  founded_year: number | null;
  stock_ticker: string;
  ceo: string;
  funding_stage: string;
  reason_relevant: string;
  article_count: number;
  recent_articles: { title: string; summary: string; source_name: string; published_at: string; url: string }[];
  live_news: { title: string; url: string; content: string }[];
  // Enrichment fields from web intelligence
  sub_industries?: string[];
  key_people?: { name: string; role?: string; title?: string; linkedin_url?: string }[];
  products_services?: string[];
  competitors?: string[];
  revenue?: string;
  total_funding?: string;
  investors?: string[];
  tech_stack?: string[];
  validation_source?: string;
}

export interface CompanySearchResponse {
  companies: CompanySearchResult[];
  search_type: string;
  query: string;
  cached_articles_used: number;
  search_duration_ms: number;
}

export interface GenerateLeadsResponse {
  company_name: string;
  contacts: PersonRecord[];
  outreach_count: number;
  reasoning: string;
  duration_ms: number;
}

// ── Saved Company (DB-persisted search result with contacts) ──

export interface SavedCompany {
  id: string;
  company_name: string;
  domain: string;
  website: string;
  industry: string;
  description: string;
  headquarters: string;
  employee_count: string;
  founded_year: number | null;
  stock_ticker: string;
  ceo: string;
  funding_stage: string;
  wikidata_id: string;
  reason_relevant: string;
  article_count: number;
  recent_articles: { title: string; summary: string; source_name: string; published_at: string; url: string }[];
  live_news: { title: string; url: string; content: string }[];
  // Enrichment fields from web intelligence
  sub_industries?: string[];
  key_people?: { name: string; role?: string; title?: string; linkedin_url?: string }[];
  products_services?: string[];
  competitors?: string[];
  revenue?: string;
  total_funding?: string;
  investors?: string[];
  tech_stack?: string[];
  validation_source?: string;
  search_query: string;
  search_type: string;
  contacts: PersonRecord[];
  contacts_reasoning: string;
  contacts_generated_at: string | null;
  last_searched_at: string | null;
  created_at: string | null;
  /** JSON string of DeepResearchReport — present when deep research has been run */
  deep_research_json?: string | null;
  /** JSON string of OutreachEmailsResponse — present when emails have been generated */
  generated_emails_json?: string | null;
  /** 0-100 per-user score; freshness + product-relevance. Null until computed. */
  score?: number | null;
  score_freshness?: number | null;
  score_relevance?: number | null;
  score_updated_at?: string | null;
}

// ── Company News (on-demand from ChromaDB) ──────

export interface CompanyNewsResponse {
  articles: CompanyNewsArticle[];
  total: number;
  page: number;
  per_page: number;
  company_name: string;
}

export interface SavedCompanyListResponse {
  companies: SavedCompany[];
  total: number;
}


// ─── ICP / Personas ─────────────────────────────────────────────────────────

export interface ICPPersona {
  id: number;
  roles: ("dm" | "eu")[];   // Decision Maker, End User, or both
  title: string;            // Primary job title (DM, comma-separated)
  alt_title: string;        // Alternative title (EU, comma-separated)
  seniority: string[];      // kept for data compat, not shown in UI
  // Transient — scraper-drafted titles the user hasn't confirmed yet.
  // Stripped before save. Not persisted to profile_json.
  draft_dm?: string[];
  draft_eu?: string[];
}

// ─── User Profiles ──────────────────────────────────────────────────────────

export interface ProductEntry {
  name: string
  value_prop: string
  item_type?: "product" | "service"
  // AI-extracted metadata (populated from PDF import)
  target_industries?: string[]
  pain_points_solved?: string[]
  use_cases?: string[]
  differentiators?: string[]
  case_studies: string[]
  target_roles: string[]
  relevant_event_types: string[]
}

export interface IndustryTarget {
  industry_id: string
  display_name: string
  order: "1st" | "2nd" | "both"
  first_order_description: string
  second_order_description: string
  use_builtin: boolean
  max_companies?: number
}

export interface ContactHierarchyEntry {
  event_type: string
  company_size: string
  role_priority: string[]
}

export interface EmailConfig {
  from_name: string
  from_email: string
}

export interface UserProfile {
  profile_id: string
  user_name: string
  user_role?: string
  own_company: string
  region: string
  own_products: ProductEntry[]
  target_industries: IndustryTarget[]
  account_list: string[]
  report_title: string
  report_summary: string
  contact_hierarchy: ContactHierarchyEntry[]
  min_lead_score: number
  email_config: EmailConfig
  path_preference: "auto" | "industry_first" | "company_first" | "product_first"
  target_method: "industry_first" | "company_first"
  target_company_sizes?: string[]
  target_roles?: string[]
  // ICP personas (structured — supplements target_roles)
  icp_personas?: ICPPersona[]
  icp_lead_strategy?: "specific" | "all"
  icp_lead_persona_id?: number | null
  website?: string
}

export interface DomainSuggestions {
  domain: string
  company_summary: string
  offerings: { name: string; description: string; item_type: "product" | "service" }[]
  industries: string[]
  suggested_personas: { dm: string[]; eu: string[] }
  logo_url?: string | null
}

export interface ProfileListResponse {
  profiles: UserProfile[]
  total: number
}

export type CreateProfileRequest = Omit<UserProfile, "profile_id">

// ── Modules: Email ────────────────────────────────

export interface EmailStatus {
  connected: boolean
  email?: string
  provider?: string
}

export interface EmailTrackingEvent {
  id: string
  lead_id: number | null
  message_id: string | null
  to_email: string | null
  subject: string | null
  event_type: "sent" | "opened" | "clicked" | "bounced" | "replied" | "failed" | "out_of_office" | "delivery_delayed" | "forwarded"
  error_message: string | null
  created_at: string
}

export interface NylasSendResponse {
  message_id: string
}

// ── Modules: Billing / Plans ─────────────────────

export interface PlanInfo {
  slug: string
  name: string
  price_monthly: number   // cents
  price_yearly: number    // cents per month billed yearly
  features: string[]
  is_popular?: boolean
}

export interface UserPlan {
  plan_slug: string
  plan_name: string
  status: string
  billing_cycle: string
  price_monthly: number
  price_yearly: number
  companies_per_month: number   // 0 = unlimited (enterprise)
  current_period_end: string | null
}

export interface PlanUsage {
  companies_used: number
  companies_limit: number   // 0 = unlimited
  plan_slug: string
  plan_name: string
  period_start: string      // "YYYY-MM-DD"
  period_end: string        // "YYYY-MM-DD"
}

// ── Outreach Tracker ─────────────────────────────

export interface OutreachTrackerContact {
  outreach_record_id: string
  name: string
  role: string
  email: string
  sent_at: string | null
  original_subject: string
  followup_status: string
  followup_count: number
  followups_sent: number
  followup_due_at: string | null
  replied: boolean
}

export interface OutreachTrackerCompany {
  company_name: string
  first_contacted: string | null
  contacts: OutreachTrackerContact[]
  total_contacts: number
  total_followups_sent: number
  next_followup_due: string | null
}

// ── Calendar ─────────────────────────────────────

export interface CalendarEvent {
  id: string
  type: "outreach" | "followup"
  date: string                   // YYYY-MM-DD
  status: "scheduled" | "queued" | "sent" | "failed" | "dismissed" | "pending"
  company_name: string
  contact_name: string
  contact_role: string
  contact_email: string
  trigger_title: string
  trigger_signal: string
  original_subject: string
  original_body: string
  original_sent_at: string | null
  followup_subject: string | null
  followup_body: string | null
  followup_mode: string | null
  followup_due_at: string | null
  followup_sent_at: string | null
}

export interface FollowupRecord {
  id: string
  company_name: string
  company_domain: string | null
  contact_email: string
  contact_name: string | null
  contact_role: string | null
  lead_id: number | null
  trigger_signal: string | null
  trigger_title: string | null
  original_subject: string
  sent_at: string
  followup_due_at: string
  followup_status: string
  followup_sent_at: string | null
  followup_subject: string | null
  followup_body: string | null
  followup_mode: string | null
  followup_batch_id: string | null
  followup_matched_products: string | null
  followup_cited_signals: string | null
  created_at: string
}

