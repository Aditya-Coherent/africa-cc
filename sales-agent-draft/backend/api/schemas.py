"""Pydantic request/response models — mirrors frontend/lib/types.ts."""
from __future__ import annotations

from typing import Any, Optional
from pydantic import BaseModel, Field


# ── Person / Contact ──
class PersonResponse(BaseModel):
    person_name: str = ""
    role: str = ""
    seniority_tier: str = "influencer"
    linkedin_url: str = ""
    twitter: str = ""
    phone_number: str = ""
    email: str = ""
    email_confidence: int = 0
    verified: bool = False
    reach_score: int = 0
    outreach_tone: str = "consultative"
    outreach_subject: str = ""
    outreach_body: str = ""
    has_email: bool = False              # Apollo knows email exists but hasn't revealed it
    apollo_id: str = ""                  # For on-demand reveal (costs 1 credit)


# ── Lead ──
class LeadResponse(BaseModel):
    id: Optional[int] = None
    run_id: Optional[str] = None
    company_name: str = ""
    company_cin: str = ""
    company_state: str = ""
    company_city: str = ""
    company_size_band: str = ""
    company_website: str = ""
    company_domain: str = ""
    reason_relevant: str = ""
    hop: int = 1
    lead_type: str = "opportunity"
    trend_title: str = ""
    event_type: str = ""
    contact_name: str = ""
    contact_role: str = ""
    contact_email: str = ""
    contact_linkedin: str = ""
    email_confidence: int = 0
    company_description: str = ""
    email_subject: str = ""
    email_body: str = ""
    trigger_event: str = ""
    pain_point: str = ""
    service_pitch: str = ""
    opening_line: str = ""
    confidence: float = 0.0
    company_news: list[dict[str, Any]] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)
    causal_chain: list[str] = Field(default_factory=list)
    trigger_type: str = ""
    buying_signals: str = ""
    people: list[PersonResponse] = Field(default_factory=list)


class LeadListResponse(BaseModel):
    total: int = 0
    leads: list[LeadResponse] = Field(default_factory=list)


# ── Trend ──
class TrendResponse(BaseModel):
    id: str = ""
    title: str = ""
    summary: str = ""
    severity: str = "medium"
    severity_source: str = ""                          # "clustering" | "heuristic"
    trend_type: str = ""
    industries: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    trend_score: Optional[float] = None                # silhouette score, None if no clustering
    trend_level: str = "major"
    article_count: int = 0
    event_5w1h: dict[str, str] = Field(default_factory=dict)
    causal_chain: list[str] = Field(default_factory=list)
    buying_intent: dict[str, Any] = Field(default_factory=dict)
    affected_companies: list[str] = Field(default_factory=list)
    actionable_insight: str = ""
    article_snippets: list[str] = Field(default_factory=list)
    source_links: list[Any] = Field(default_factory=list)
    direct_impact: list[str] = Field(default_factory=list)
    indirect_impact: list[str] = Field(default_factory=list)
    midsize_pain_points: list[str] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)
    pitch_angle: str = ""
    evidence_citations: list[Any] = Field(default_factory=list)
    who_needs_help: str = ""


# ── Pipeline ──
class PipelineRunRequest(BaseModel):
    mock_mode: bool = False
    replay_run_id: Optional[str] = None
    disabled_providers: list[str] = Field(default_factory=list)
    country: Optional[str] = None
    max_trends: Optional[int] = None
    mode: Optional[str] = None
    industry: Optional[str] = None
    companies: list[str] = Field(default_factory=list)
    report_text: Optional[str] = None
    profile_id: Optional[str] = None
    hours: Optional[int] = None
    user_profile: Optional[dict] = None
    # Target company size — biases discovery queries + LLM extraction
    # Values: "startup" | "sme" | "mid" | "large" | "any" (default)
    target_size: Optional[str] = None


class RunPipelineResponse(BaseModel):
    run_id: str
    status: str = "started"
    message: str = "Pipeline started"


class PipelineRunSummary(BaseModel):
    run_id: str
    status: str = "running"
    current_step: str = "init"
    progress_pct: int = 0
    trends_detected: int = 0
    companies_found: int = 0
    leads_generated: int = 0
    errors: list[str] = Field(default_factory=list)
    started_at: str = ""
    elapsed_seconds: float = 0.0
    mode: str = ""
    run_name: str = ""


class PipelineRunResult(BaseModel):
    run_id: str
    status: str = "completed"
    trends_detected: int = 0
    companies_found: int = 0
    leads_generated: int = 0
    run_time_seconds: float = 0.0
    errors: list[str] = Field(default_factory=list)
    trends: list[TrendResponse] = Field(default_factory=list)
    leads: list[LeadResponse] = Field(default_factory=list)


# ── Enrich ──
class EnrichResponse(BaseModel):
    success: bool = False
    contacts_found: int = 0
    outreach_generated: int = 0
    people: list[PersonResponse] = Field(default_factory=list)
    error: str = ""


# ── Company Search ──
class CompanyNewsArticle(BaseModel):
    title: str = ""
    summary: str = ""
    url: str = ""
    source_name: str = ""
    published_at: str = ""
    sentiment_score: Optional[float] = None
    source_type: Optional[str] = None


class CompanySearchResult(BaseModel):
    id: str = ""
    company_name: str = ""
    domain: str = ""
    website: str = ""
    industry: str = ""
    description: str = ""
    headquarters: str = ""
    employee_count: str = ""
    founded_year: Optional[int] = None
    stock_ticker: str = ""
    ceo: str = ""
    funding_stage: str = ""
    reason_relevant: str = ""
    article_count: int = 0
    recent_articles: list[dict[str, str]] = Field(default_factory=list)
    live_news: list[dict[str, str]] = Field(default_factory=list)
    sub_industries: list[str] = Field(default_factory=list)
    key_people: list[dict[str, str]] = Field(default_factory=list)
    products_services: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    revenue: str = ""
    total_funding: str = ""
    investors: list[str] = Field(default_factory=list)
    tech_stack: list[str] = Field(default_factory=list)
    validation_source: str = ""


class CompanySearchResponse(BaseModel):
    companies: list[CompanySearchResult] = Field(default_factory=list)
    search_type: str = "web"
    query: str = ""
    cached_articles_used: int = 0
    search_duration_ms: int = 0


class SavedCompanyResponse(BaseModel):
    id: str = ""
    company_name: str = ""
    domain: str = ""
    website: str = ""
    industry: str = ""
    description: str = ""
    headquarters: str = ""
    employee_count: str = ""
    founded_year: Optional[int] = None
    stock_ticker: str = ""
    ceo: str = ""
    funding_stage: str = ""
    wikidata_id: str = ""
    reason_relevant: str = ""
    article_count: int = 0
    recent_articles: list[dict] = Field(default_factory=list)
    live_news: list[dict] = Field(default_factory=list)
    sub_industries: list[str] = Field(default_factory=list)
    key_people: list[dict] = Field(default_factory=list)
    products_services: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    revenue: str = ""
    total_funding: str = ""
    investors: list[str] = Field(default_factory=list)
    tech_stack: list[str] = Field(default_factory=list)
    validation_source: str = ""
    search_query: str = ""
    search_type: str = ""
    contacts: list[PersonResponse] = Field(default_factory=list)
    contacts_reasoning: str = ""
    contacts_generated_at: Optional[str] = None
    last_searched_at: Optional[str] = None
    created_at: Optional[str] = None
    deep_research_json: Optional[str] = None     # Cached DeepResearchReport JSON string
    generated_emails_json: Optional[str] = None  # Cached OutreachEmailsResponse JSON string
    # Per-user relevance score (0-100) — freshness + product-relevance.
    score: Optional[int] = None
    score_freshness: Optional[int] = None
    score_relevance: Optional[int] = None
    score_updated_at: Optional[str] = None


class SavedCompanyListResponse(BaseModel):
    companies: list[SavedCompanyResponse] = Field(default_factory=list)
    total: int = 0


class CompanyNewsResponse(BaseModel):
    articles: list[CompanyNewsArticle] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    per_page: int = 20
    company_name: str = ""


class GenerateLeadsResponse(BaseModel):
    company_name: str = ""
    contacts: list[PersonResponse] = Field(default_factory=list)
    outreach_count: int = 0
    reasoning: str = ""
    duration_ms: int = 0



# ── Feedback ──
class FeedbackRequest(BaseModel):
    feedback_type: str  # "trend" | "lead"
    item_id: str
    rating: str
    metadata: dict[str, Any] = Field(default_factory=dict)


# ── Profile stubs ──
class ProfileResponse(BaseModel):
    profile_id: str = ""
    user_name: str = ""
    user_role: str = ""
    own_company: str = ""
    website: str = ""
    region: str = ""
    own_products: list[dict] = Field(default_factory=list)
    target_industries: list[dict] = Field(default_factory=list)
    account_list: list[str] = Field(default_factory=list)
    report_title: str = ""
    report_summary: str = ""
    contact_hierarchy: list[dict] = Field(default_factory=list)
    min_lead_score: float = 0.0
    email_config: dict[str, str] = Field(default_factory=lambda: {"from_name": "", "from_email": ""})
    path_preference: str = "auto"
    target_company_sizes: list[str] = Field(default_factory=list)
    target_roles: list[str] = Field(default_factory=list)
    icp_personas: list[dict] = Field(default_factory=list)
    icp_lead_strategy: str = "specific"
    icp_lead_persona_id: int | None = None
    target_method: str = "industry_first"


class ProfileListResponse(BaseModel):
    profiles: list[ProfileResponse] = Field(default_factory=list)
    total: int = 0


# ── Email send ──
class SendEmailResponse(BaseModel):
    success: bool
    message_id: str = ""
    recipient: str = ""
    subject: str = ""
    test_mode: bool = False
    sent_at: str = ""
    error: str = ""


# ── Mock mode stub ──
class MockModeResponse(BaseModel):
    enabled: bool = False
    selected_recording: str = ""
    available_recordings: list[dict] = Field(default_factory=list)
    recommendation: str = ""
