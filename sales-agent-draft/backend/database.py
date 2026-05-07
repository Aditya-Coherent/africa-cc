"""SQLAlchemy models and session factory — 7 tables matching frontend types.ts."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime, Boolean,
    ForeignKey, create_engine, Index, text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker, relationship

from backend.config import get_settings


class Base(DeclarativeBase):
    pass


# ── Articles (migrated from storage.py) ──
class Article(Base):
    __tablename__ = "articles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(Text, nullable=False)
    url = Column(Text)
    source = Column(String(100))
    feed_name = Column(String(200))
    published_at = Column(String(50))
    collected_at = Column(String(50), nullable=False)
    summary = Column(Text)
    content = Column(Text)
    categories = Column(Text, default="[]")          # JSON array
    matched_keywords = Column(Text, default="[]")     # JSON array
    fingerprint = Column(String(64), unique=True, nullable=False, index=True)
    cluster_id = Column(Integer)
    cluster_label = Column(Text)

    __table_args__ = (
        Index("idx_source", "source"),
        Index("idx_published", "published_at"),
    )


# ── Pipeline Runs ──
class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    id = Column(String(50), primary_key=True)
    status = Column(String(20), default="running")    # running | completed | failed
    current_step = Column(String(50), default="init")
    progress_pct = Column(Integer, default=0)
    articles_collected = Column(Integer, default=0)
    articles_scraped = Column(Integer, default=0)
    articles_embedded = Column(Integer, default=0)
    trends_detected = Column(Integer, default=0)
    companies_found = Column(Integer, default=0)
    leads_generated = Column(Integer, default=0)
    contacts_found = Column(Integer, default=0)
    errors = Column(Text, default="[]")               # JSON array
    run_time_seconds = Column(Float, default=0.0)
    config_json = Column(Text, default="{}")           # JSON of run parameters
    started_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    completed_at = Column(DateTime, nullable=True)

    trends = relationship("Trend", back_populates="run", cascade="all, delete-orphan")
    leads = relationship("Lead", back_populates="run", cascade="all, delete-orphan")

    __table_args__ = (
        Index(
            "idx_pipeline_runs_user_id",
            sa_text("(config_json::json->>'user_id')"),
            postgresql_using="btree",
        ),
    )


# ── Trends ──
class Trend(Base):
    __tablename__ = "trends"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(50), ForeignKey("pipeline_runs.id"), nullable=False, index=True)
    title = Column(String(500))
    summary = Column(Text, default="")
    severity = Column(String(20), default="medium")    # high | medium | low | negligible
    trend_type = Column(String(50), default="")
    trend_level = Column(String(20), default="major")  # major | sub | minor
    article_count = Column(Integer, default=0)
    keywords = Column(Text, default="[]")              # JSON array
    industries = Column(Text, default="[]")            # JSON array
    direct_impact = Column(Text, default="[]")         # JSON array
    indirect_impact = Column(Text, default="[]")       # JSON array
    trend_score = Column(Float, nullable=True)            # silhouette score, NULL if no clustering
    article_snippets = Column(Text, default="[]")      # JSON array
    source_links = Column(Text, default="[]")          # JSON array
    event_5w1h = Column(Text, default="{}")            # JSON object
    causal_chain = Column(Text, default="[]")          # JSON array
    buying_intent = Column(Text, default="{}")         # JSON object
    affected_companies = Column(Text, default="[]")    # JSON array
    actionable_insight = Column(Text, default="")
    midsize_pain_points = Column(Text, default="[]")   # JSON array
    target_roles = Column(Text, default="[]")          # JSON array
    pitch_angle = Column(Text, default="")
    evidence_citations = Column(Text, default="[]")    # JSON array
    who_needs_help = Column(Text, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    run = relationship("PipelineRun", back_populates="trends")


# ── Leads ──
class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(50), ForeignKey("pipeline_runs.id"), nullable=False, index=True)
    company_name = Column(String(300), nullable=False)
    company_cin = Column(String(50), default="")
    company_state = Column(String(100), default="")
    company_city = Column(String(100), default="")
    company_size_band = Column(String(30), default="")
    company_website = Column(String(500), default="")
    company_domain = Column(String(300), default="")
    hop = Column(Integer, default=1)
    lead_type = Column(String(30), default="opportunity")
    trend_title = Column(String(500), default="")
    event_type = Column(String(200), default="")
    reason_relevant = Column(Text, default="")
    contact_name = Column(String(300), default="")
    contact_role = Column(String(200), default="")
    contact_email = Column(String(300), default="")
    contact_linkedin = Column(String(500), default="")
    email_confidence = Column(Integer, default=0)
    company_description = Column(Text, default="")
    email_subject = Column(String(500), default="")
    email_body = Column(Text, default="")
    trigger_event = Column(Text, default="")
    pain_point = Column(Text, default="")
    service_pitch = Column(Text, default="")
    opening_line = Column(Text, default="")
    confidence = Column(Float, default=0.0)
    company_news = Column(Text, default="[]")          # JSON array
    enrichment_json = Column(Text, nullable=True)      # JSON blob: pain_points, target_roles, etc.
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    run = relationship("PipelineRun", back_populates="leads")
    contacts = relationship("LeadContact", back_populates="lead", cascade="all, delete-orphan")


# ── Lead Contacts (people per lead) ──
class LeadContact(Base):
    __tablename__ = "lead_contacts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=False, index=True)
    run_id = Column(String(50), default="")
    person_name = Column(String(300), default="")
    role = Column(String(200), default="")
    seniority_tier = Column(String(30), default="influencer")
    linkedin_url = Column(String(500), default="")
    twitter = Column(String(300), default="")
    phone_number = Column(String(100), default="")
    email = Column(String(300), default="")
    email_confidence = Column(Integer, default=0)
    verified = Column(Boolean, default=False)
    has_email = Column(Boolean, default=False)           # Apollo knows email exists (needs reveal)
    apollo_id = Column(String(100), default="")          # For on-demand reveal
    reach_score = Column(Integer, default=0)
    outreach_tone = Column(String(30), default="consultative")
    outreach_subject = Column(String(500), default="")
    outreach_body = Column(Text, default="")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    lead = relationship("Lead", back_populates="contacts")


# ── Saved Companies (knowledge base) ──
class SavedCompany(Base):
    __tablename__ = "saved_companies"

    id = Column(String(50), primary_key=True)
    company_name = Column(String(300), default="")
    domain = Column(String(300), default="")
    website = Column(String(500), default="")
    industry = Column(String(200), default="")
    description = Column(Text, default="")
    headquarters = Column(String(200), default="")
    employee_count = Column(String(50), default="")
    founded_year = Column(Integer, nullable=True)
    stock_ticker = Column(String(20), default="")
    ceo = Column(String(200), default="")
    funding_stage = Column(String(50), default="")
    wikidata_id = Column(String(50), default="")
    reason_relevant = Column(Text, default="")
    article_count = Column(Integer, default=0)
    recent_articles = Column(Text, default="[]")       # JSON array
    live_news = Column(Text, default="[]")             # JSON array
    sub_industries = Column(Text, default="[]")        # JSON array
    key_people = Column(Text, default="[]")            # JSON array
    products_services = Column(Text, default="[]")     # JSON array
    competitors = Column(Text, default="[]")           # JSON array
    revenue = Column(String(100), default="")
    total_funding = Column(String(100), default="")
    investors = Column(Text, default="[]")             # JSON array
    tech_stack = Column(Text, default="[]")            # JSON array
    validation_source = Column(String(100), default="")
    search_query = Column(String(500), default="")
    search_type = Column(String(50), default="")
    contacts = Column(Text, default="[]")              # JSON array (PersonRecord[])
    contacts_reasoning = Column(Text, default="")
    contacts_generated_at = Column(DateTime, nullable=True)
    last_searched_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    deep_research_json = Column(Text, nullable=True)   # Cached DeepResearchReport JSON
    generated_emails_json = Column(Text, nullable=True)  # Cached OutreachEmailsResponse JSON
    # Per-user freshness+relevance score (0-100). Recomputed lazily when stale (>24h).
    score = Column(Integer, nullable=True)
    score_freshness = Column(Integer, nullable=True)   # 0-50 component
    score_relevance = Column(Integer, nullable=True)   # 0-50 component
    score_updated_at = Column(DateTime, nullable=True)
    most_recent_event_date = Column(String(20), default="")  # YYYY-MM-DD from enrichment
    created_by = Column(String(200), nullable=True)          # user_id of the user who first saved this
    auth_user_id = Column(String(200), index=True, nullable=True)  # owner — tenant scoping


# ── User Profiles ──
class UserProfile(Base):
    __tablename__ = "user_profiles"

    profile_id = Column("user_id", String(100), primary_key=True)
    auth_user_id = Column(String(200), index=True, nullable=True)  # Auth0 sub — tenant scoping
    user_name = Column(String(200), default="")
    profile_json = Column(Text, default="{}")          # Full UserProfile JSON blob
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))


# ── Lead Feedback (Phase 1: store user signals for future learning) ──
class LeadFeedback(Base):
    __tablename__ = "lead_feedback"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=False, index=True)
    run_id = Column(String(50), default="")
    trend_title = Column(String(500), default="")
    industry = Column(String(200), default="")
    company_name = Column(String(300), default="")
    verdict = Column(String(20), nullable=False)         # "good" | "not_relevant"
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


# ── Product Block ──
class Product(Base):
    """User-owned product catalog. Replaces UserProfile.profile_json['own_products']."""
    __tablename__ = "products"

    id = Column(String(64), primary_key=True)
    # NOTE: UserProfile.profile_id maps to DB column "user_id" (legacy naming)
    profile_id = Column(String(100), ForeignKey("user_profiles.user_id"), nullable=False, index=True)
    name = Column(String(300), nullable=False)
    category = Column(String(200), default="")
    description = Column(Text, default="")
    target_industries = Column(JSONB, default=list)
    pain_points_solved = Column(JSONB, default=list)
    use_cases = Column(JSONB, default=list)
    differentiators = Column(JSONB, default=list)
    proof_points = Column(JSONB, default=list)
    target_size_band = Column(String(50), default="")
    target_regions = Column(JSONB, default=list)
    embedding = Column(JSONB, nullable=True)  # list[float] from text-embedding-3-small
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class TrendProductRelevance(Base):
    """Level-1 product matching: did the user's product pass the LLM gate
    against this trend? Computed once per (trend, product, profile)."""
    __tablename__ = "trend_product_relevance"

    # Trends.id is an Integer in the existing schema
    trend_id = Column(Integer, ForeignKey("trends.id"), primary_key=True)
    product_id = Column(String(64), ForeignKey("products.id"), primary_key=True)
    profile_id = Column(String(64), index=True)
    qualified = Column(Boolean, default=False)
    qualification_reason = Column(Text, default="")
    method = Column(String(50), default="llm_gate")
    computed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class CompanyIndustryMap(Base):
    """Structured taxonomy assignment per company. Used by the Trend Linker
    to find which trends apply to which companies via SQL JOIN instead of
    free-text fuzzy matching."""
    __tablename__ = "company_industry_map"

    company_id = Column(String(64), primary_key=True)
    parent_industry = Column(String(200), primary_key=True)
    sub_industry = Column(String(200), primary_key=True, default="")
    region = Column(String(100), default="")
    size_band = Column(String(50), default="")
    confidence = Column(Float, default=0.5)

    __table_args__ = (
        Index("idx_cim_industry", "parent_industry", "sub_industry"),
        Index("idx_cim_region", "region"),
    )


# ── Industry Trend Cache (2-day TTL) ──
class IndustryTrendCache(Base):
    """Cached LLM-synthesised macro trends for an industry.
    TTL: 2 days — one row per industry (keyed by normalised name)."""
    __tablename__ = "industry_trend_cache"

    industry_key    = Column(String(200), primary_key=True)       # lowercased, stripped
    parent_industry = Column(String(200), nullable=False)
    sub_industry    = Column(String(200), default="")
    trends_json     = Column(Text, nullable=False, default="[]")  # JSON array of trend dicts
    headline_count  = Column(Integer, default=0)
    source_queries  = Column(Text, default="[]")                  # JSON array of queries used
    classified_from = Column(String(300), default="")             # company that triggered first classification
    created_at      = Column(DateTime, nullable=False,
                             default=lambda: datetime.now(timezone.utc))
    expires_at      = Column(DateTime, nullable=False)            # created_at + 2 days

    __table_args__ = (
        Index("idx_itc_expires", "expires_at"),
    )


# ── Cost Tracking ──
class CostLog(Base):
    """Per-call cost tracker. Every external API + LLM call writes one row.
    Used to compute per-company / per-run spend."""
    __tablename__ = "cost_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(50), index=True, nullable=False)
    company_id = Column(String(64), default="", index=True)
    company_name = Column(String(300), default="")
    source = Column(String(50), nullable=False)      # 'tavily' | 'openai' | 'apollo' | 'scrapegraph' | 'ddg'
    operation = Column(String(50), nullable=False)   # 'search' | 'extraction' | 'embedding' | ...
    cost_inr = Column(Float, default=0.0, nullable=False)
    tokens_in = Column(Integer, default=0)
    tokens_out = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


# ── Warmup send schedule ──

class WarmupScheduleItem(Base):
    """One email to send via Outlook, with a calculated send time.

    Created server-side when a DesktopEmailBatch is queued.
    Desktop client polls GET /api/desktop/schedule/next, sends via Outlook,
    then reports POST /api/desktop/schedule/{id}/status  → sent | failed.
    No data.json involvement — everything lives in the DB.
    """
    __tablename__ = "warmup_schedule"

    id           = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id      = Column(Text, nullable=False, index=True)
    batch_id     = Column(String(36), nullable=True)   # DesktopEmailBatch.id (soft ref)
    company_name = Column(Text, nullable=False)
    contact_email= Column(Text, nullable=False)
    contact_name = Column(Text)
    contact_role = Column(Text)
    subject      = Column(Text, nullable=False)
    body         = Column(Text, nullable=False)
    status       = Column(String(20), nullable=False, default="pending", index=True)
    # pending | sending | sent | failed | cancelled
    scheduled_for= Column(DateTime(timezone=True), nullable=False, index=True)
    sent_at      = Column(DateTime(timezone=True))
    error        = Column(Text)
    created_at   = Column(DateTime(timezone=True), nullable=False,
                          default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("idx_warmup_user_status", "user_id", "status"),
        Index("idx_warmup_scheduled", "scheduled_for", "status"),
    )


# ── Followup tracking ──

FOLLOWUP_DAYS: int = int(os.getenv("FOLLOWUP_DAYS", "5"))


class OutreachRecord(Base):
    """Tracks every email sent to a contact so follow-ups can be scheduled.

    followup_status lifecycle: pending → sent | dismissed | snoozed
    trigger_signal: the event_type that prompted the original outreach (e.g. 'market_expansion').
    If a new lead for the same company carries a different event_type, the follow-up becomes
    a fresh outreach instead of a thread reply.
    """
    __tablename__ = "outreach_records"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(Text, nullable=False, index=True)
    company_name = Column(Text, nullable=False)
    company_domain = Column(Text)
    contact_email = Column(Text, nullable=False)
    contact_name = Column(Text)
    contact_role = Column(Text)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
    trigger_signal = Column(Text)   # event_type that prompted the original email
    trigger_title = Column(Text)    # human-readable trend/trigger label
    original_subject = Column(Text, nullable=False)
    original_body = Column(Text, nullable=False)
    sent_at = Column(DateTime(timezone=True), nullable=False,
                     default=lambda: datetime.now(timezone.utc))
    followup_due_at = Column(DateTime(timezone=True), nullable=False, index=True)
    followup_status = Column(String(20), nullable=False, default="pending", index=True)
    followup_sent_at = Column(DateTime(timezone=True))
    followup_subject = Column(Text)
    followup_body = Column(Text)
    followup_mode = Column(String(20))              # "same_signal" | "new_signal"
    followup_batch_id = Column(String(36))          # DesktopEmailBatch.id that carried this followup
    followup_matched_products = Column(Text)        # JSON — brain's matched_products list
    followup_cited_signals = Column(Text)           # JSON — brain's cited_signals list
    # Sequence tracking — max 5 followups per contact
    followup_count   = Column(Integer, nullable=False, default=0)   # how many sent so far
    followup_stopped = Column(Boolean, nullable=False, default=False) # True = sequence complete
    # Outlook tracking IDs — captured on send, used for reply detection
    conv_id          = Column(Text)   # Outlook ConversationID
    internet_msg_id  = Column(Text)   # Message-ID header (In-Reply-To match)
    # Reply data — populated when desktop detects a reply
    replied          = Column(Boolean, nullable=False, default=False)
    reply_received_at= Column(DateTime(timezone=True))
    reply_subject    = Column(Text)
    reply_preview    = Column(Text)   # first 300 chars of reply body
    created_at = Column(DateTime(timezone=True), nullable=False,
                        default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("idx_outreach_user_status", "user_id", "followup_status"),
        # Per-day dedup: same user+contact+subject can only be inserted once per
        # UTC calendar day. Backed by scripts/migrate_outreach_dedup_unique.sql
        # in production. The desktop status callback inserts via ON CONFLICT
        # DO NOTHING so duplicate POSTs from a retry storm are silently dropped.
        Index(
            "uq_outreach_dedup",
            "user_id", "contact_email", "original_subject",
            sa_text("((sent_at AT TIME ZONE 'UTC')::date)"),
            unique=True,
        ),
    )


MAX_FOLLOWUPS = 5          # hard cap — never send more than this per contact
FOLLOWUP_GAP_DAYS = 5      # days between each followup in the sequence


class FollowupRecord(Base):
    """One row per followup attempt in the sequence (up to MAX_FOLLOWUPS per OutreachRecord).

    Sequence:
      attempt=1: references original outreach (outreach_record.original_subject/body)
      attempt=2+: references previous followup's subject/body for context chain
    """
    __tablename__ = "followup_records"

    id                = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    outreach_record_id= Column(String(36), ForeignKey("outreach_records.id", ondelete="CASCADE"),
                               nullable=False, index=True)
    user_id           = Column(Text, nullable=False, index=True)
    attempt           = Column(Integer, nullable=False)   # 1-based: 1, 2, 3, 4, 5
    status            = Column(String(20), nullable=False, default="pending")
    # pending | queued | sent | failed
    scheduled_for     = Column(DateTime(timezone=True), nullable=False)
    sent_at           = Column(DateTime(timezone=True))
    subject           = Column(Text)
    body              = Column(Text)
    mode              = Column(String(20))                # "same_signal" | "new_signal"
    batch_id          = Column(String(36))                # DesktopEmailBatch.id
    warmup_item_id    = Column(String(36))                # WarmupScheduleItem.id
    error             = Column(Text)
    created_at        = Column(DateTime(timezone=True), nullable=False,
                               default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("idx_followup_outreach", "outreach_record_id"),
        Index("idx_followup_user_status", "user_id", "status"),
        Index("idx_followup_scheduled", "scheduled_for", "status"),
    )


# ── Engine & Session Factory ──
_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        if not settings.database_url:
            raise ValueError("DATABASE_URL is required. Set it in .env")
        _engine = create_engine(
            settings.database_url,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            echo=False,
        )
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _SessionLocal


def get_session() -> Session:
    factory = get_session_factory()
    return factory()


def create_tables():
    """Create all tables if they don't exist (PostgreSQL)."""
    engine = get_engine()
    Base.metadata.create_all(engine)
    _migrate_saved_companies(engine)
    _migrate_users_desktop_pat(engine)
    _migrate_user_profiles_owner(engine)
    _migrate_subscription_plans_is_popular(engine)
    _migrate_outreach_records(engine)
    _migrate_followup_records(engine)
    # warmup_schedule is created by create_all — no migration needed


def _migrate_user_profiles_owner(engine) -> None:
    """Add auth_user_id to user_profiles for tenant scoping (idempotent)."""
    from sqlalchemy import text, inspect as sa_inspect
    inspector = sa_inspect(engine)
    if "user_profiles" not in inspector.get_table_names():
        return
    existing = {c["name"] for c in inspector.get_columns("user_profiles")}
    with engine.connect() as conn:
        if "auth_user_id" not in existing:
            conn.execute(text("ALTER TABLE user_profiles ADD COLUMN auth_user_id VARCHAR(200)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_user_profiles_auth_user_id ON user_profiles(auth_user_id)"))
            conn.commit()
        # Backfill: legacy profiles where profile_id is an Auth0 sub (contains '|')
        # can safely be claimed by that sub as the owner.
        conn.execute(text(
            "UPDATE user_profiles SET auth_user_id = user_id "
            "WHERE auth_user_id IS NULL AND user_id LIKE '%|%'"
        ))
        conn.commit()


def _migrate_saved_companies(engine) -> None:
    """Add new columns to saved_companies if they don't exist (idempotent)."""
    from sqlalchemy import text, inspect as sa_inspect
    inspector = sa_inspect(engine)
    existing = {c["name"] for c in inspector.get_columns("saved_companies")}
    migrations = [
        ("deep_research_json", "ALTER TABLE saved_companies ADD COLUMN deep_research_json TEXT"),
        ("generated_emails_json", "ALTER TABLE saved_companies ADD COLUMN generated_emails_json TEXT"),
        ("score", "ALTER TABLE saved_companies ADD COLUMN score INTEGER"),
        ("score_freshness", "ALTER TABLE saved_companies ADD COLUMN score_freshness INTEGER"),
        ("score_relevance", "ALTER TABLE saved_companies ADD COLUMN score_relevance INTEGER"),
        ("score_updated_at", "ALTER TABLE saved_companies ADD COLUMN score_updated_at TIMESTAMP"),
        ("most_recent_event_date", "ALTER TABLE saved_companies ADD COLUMN most_recent_event_date VARCHAR(20) DEFAULT ''"),
        ("auth_user_id", "ALTER TABLE saved_companies ADD COLUMN auth_user_id VARCHAR(200)"),
    ]
    with engine.connect() as conn:
        for col, ddl in migrations:
            if col not in existing:
                conn.execute(text(ddl))
                conn.commit()
        # Add index on auth_user_id if column was just added or index missing
        try:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_saved_companies_auth_user_id ON saved_companies(auth_user_id)"))
            conn.commit()
        except Exception:
            pass


def _migrate_subscription_plans_is_popular(engine) -> None:
    """Add is_popular flag to subscription_plans if missing (idempotent)."""
    from sqlalchemy import text, inspect as sa_inspect
    inspector = sa_inspect(engine)
    if "subscription_plans" not in inspector.get_table_names():
        return
    existing = {c["name"] for c in inspector.get_columns("subscription_plans")}
    if "is_popular" in existing:
        return
    with engine.connect() as conn:
        conn.execute(text("ALTER TABLE subscription_plans ADD COLUMN is_popular BOOLEAN NOT NULL DEFAULT false"))
        conn.commit()


def _migrate_outreach_records(engine) -> None:
    """Add followup detail columns to outreach_records if missing (idempotent)."""
    from sqlalchemy import text, inspect as sa_inspect
    inspector = sa_inspect(engine)
    if "outreach_records" not in inspector.get_table_names():
        return
    existing = {c["name"] for c in inspector.get_columns("outreach_records")}
    migrations = [
        ("followup_mode",             "ALTER TABLE outreach_records ADD COLUMN followup_mode VARCHAR(20)"),
        ("followup_batch_id",         "ALTER TABLE outreach_records ADD COLUMN followup_batch_id VARCHAR(36)"),
        ("followup_matched_products", "ALTER TABLE outreach_records ADD COLUMN followup_matched_products TEXT"),
        ("followup_cited_signals",    "ALTER TABLE outreach_records ADD COLUMN followup_cited_signals TEXT"),
        ("followup_count",            "ALTER TABLE outreach_records ADD COLUMN followup_count INTEGER NOT NULL DEFAULT 0"),
        ("followup_stopped",          "ALTER TABLE outreach_records ADD COLUMN followup_stopped BOOLEAN NOT NULL DEFAULT false"),
        ("conv_id",                   "ALTER TABLE outreach_records ADD COLUMN conv_id TEXT"),
        ("internet_msg_id",           "ALTER TABLE outreach_records ADD COLUMN internet_msg_id TEXT"),
        ("replied",                   "ALTER TABLE outreach_records ADD COLUMN replied BOOLEAN NOT NULL DEFAULT false"),
        ("reply_received_at",         "ALTER TABLE outreach_records ADD COLUMN reply_received_at TIMESTAMPTZ"),
        ("reply_subject",             "ALTER TABLE outreach_records ADD COLUMN reply_subject TEXT"),
        ("reply_preview",             "ALTER TABLE outreach_records ADD COLUMN reply_preview TEXT"),
    ]
    with engine.connect() as conn:
        for col, ddl in migrations:
            if col not in existing:
                conn.execute(text(ddl))
                conn.commit()


def _migrate_followup_records(engine) -> None:
    """Create followup_records table if it doesn't exist (idempotent)."""
    from sqlalchemy import text, inspect as sa_inspect
    inspector = sa_inspect(engine)
    if "followup_records" in inspector.get_table_names():
        return
    with engine.connect() as conn:
        conn.execute(text("""
            CREATE TABLE followup_records (
                id                  VARCHAR(36) PRIMARY KEY,
                outreach_record_id  VARCHAR(36) NOT NULL REFERENCES outreach_records(id) ON DELETE CASCADE,
                user_id             TEXT NOT NULL,
                attempt             INTEGER NOT NULL,
                status              VARCHAR(20) NOT NULL DEFAULT 'pending',
                scheduled_for       TIMESTAMPTZ NOT NULL,
                sent_at             TIMESTAMPTZ,
                subject             TEXT,
                body                TEXT,
                mode                VARCHAR(20),
                batch_id            VARCHAR(36),
                warmup_item_id      VARCHAR(36),
                error               TEXT,
                created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """))
        conn.execute(text("CREATE INDEX idx_followup_outreach  ON followup_records (outreach_record_id)"))
        conn.execute(text("CREATE INDEX idx_followup_user_status ON followup_records (user_id, status)"))
        conn.execute(text("CREATE INDEX idx_followup_scheduled ON followup_records (scheduled_for, status)"))
        conn.commit()


def _migrate_users_desktop_pat(engine) -> None:
    """Add desktop_pat columns to users if missing (idempotent)."""
    from sqlalchemy import text, inspect as sa_inspect
    inspector = sa_inspect(engine)
    if "users" not in inspector.get_table_names():
        return
    existing = {c["name"] for c in inspector.get_columns("users")}
    migrations = [
        ("desktop_pat", "ALTER TABLE users ADD COLUMN desktop_pat TEXT UNIQUE"),
        ("desktop_pat_created_at", "ALTER TABLE users ADD COLUMN desktop_pat_created_at TIMESTAMPTZ"),
    ]
    with engine.connect() as conn:
        for col, ddl in migrations:
            if col not in existing:
                conn.execute(text(ddl))
                conn.commit()
