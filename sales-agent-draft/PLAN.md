# CoherentConnect — Implementation Plan & Handoff

> **For colleagues picking this up**: Read the Context section first, then Current State, then the phases in order. Every decision has reasoning. Don't skip the Grilling Notes — they document bugs we confirmed live and the exact fixes.

---

## Context

CoherentConnect is a B2B sales intelligence tool. It discovers companies actively affected by real news trends and generates personalized outreach emails.

### The core pipeline (industry_first mode — the flagship):
```
RSS (104 feeds) → Scrape → Embed → Cluster → Discover Trends
→ Map Affected Industries → Find Companies → Generate Leads + Emails
```

### The problem we're solving with this plan:
- `company_first` and `product_first` modes **skip the RSS pipeline entirely** — they go straight to paid Tavily search. This is backwards and expensive.
- `product_first` has a confirmed **hallucination bug**: the LLM outputs random text (e.g. "Poojan Jain's Post") as industry names — confirmed live in production.
- Confidence scoring is **static**: every hop-1 lead shows exactly 90%, every hop-2 shows 70%. Not real scoring.
- `impact_mapper.py` uses **LangGraph** (which is commented out of `requirements.txt` — hidden broken dependency).
- The pipeline uses **Groq + Gemini + OpenAI** — 3 LLM providers. Goal: OpenAI only.
- Snov.io is in the contact waterfall — user said "Hunter + Apollo ONLY".

### What we confirmed in a live test run (product_first, "ERP Software", 2026-03-31):
- Pipeline runs end-to-end, 0 errors, 65 leads in 5.7 minutes — core works.
- "Poojan Jain's Post" appeared as industry #7 of 13 — hallucination confirmed.
- All 65 leads had confidence=0.9 (hop=1) or 0.7 (hop=2) — static dict confirmed.
- 1/65 leads had an email contact — Hunter.io India coverage is poor for SMEs (data gap, not bug).

---

## Current State (as of 2026-03-31)

### What works
- `industry_first` full 8-step RSS pipeline works correctly
- Email generation (gpt-4o-mini, 4-layer personalization, 5 frameworks)
- Contact waterfall: Hunter.io → Apollo → Snov (Snov being removed)
- Mock mode (`MOCK_MODE=true`) runs in ~2s with no API calls
- Frontend: Next.js 14 dashboard, leads panel, analytics, settings, onboarding
- SQLite + diskcache working, 7 DB tables

### What's broken / to be fixed
| Issue | Severity | Fix Phase |
|-------|----------|-----------|
| `product_first` LLM hallucinates industry names | High | Phase 0D |
| LangGraph commented out of requirements.txt but actively imported | Critical | Phase 0B |
| Groq + Gemini in impact_mapper (3 providers) | Medium | Phase 0B |
| Snov.io in contact waterfall | Medium | Phase 0A |
| Static confidence scoring (all hop-1 = 90%) | Medium | Phase 1E |
| `company_first` skips full pipeline | Medium | Phase 3A |
| `product_first` skips full pipeline | Medium | Phase 3B |
| newspaper3k abandoned, use newspaper4k | Low | Phase 1A |
| 5x hardcoded "India" in impact_mapper prompts | Low | Phase 0B |

---

## Phase 0: Cleanup — Remove Dead Complexity

**Goal**: Fix broken things, remove complexity. No new features.

### 0A. Strip contact waterfall to Hunter + Apollo only
**`backend/pipeline/company_finder.py`** (lines 424-473):
- Remove Snov.io lookup (lines 462-467)
- Remove Tavily contact fallback (lines 469-473)
- Remove `cached_snov_domain` import (line 435)
- Remove `CONTACT_DOMAINS` constant (lines 36-39) — only used by Tavily contact fallback

**`backend/cache.py`**: Delete `cached_snov_domain()` function (~50 lines)

**`backend/config.py`**: Remove `snov_client_id` and `snov_client_secret` (lines 29-30)

### 0B. OpenAI only — remove Groq + Gemini, fix LangGraph dependency
**`backend/pipeline/impact_mapper.py`** — The graph: `START → start → extract_direct → extract_indirect → extract_second_order → verify → save_and_advance → loop`. Currently:
- `extract_direct`, `extract_indirect`, `extract_second_order` → use Groq (`_get_groq_client()`)
- `verify` → uses Gemini (`_get_gemini_client()`)

**Changes:**
- Replace all `_get_groq_client()` calls with `OpenAI(api_key=settings.openai_api_key)` + `gpt-4o-mini`
- **Remove `verify` node entirely** (Gemini-only, was mostly a passthrough). Wire `extract_second_order` → `save_and_advance` directly.
- Delete `_get_groq_client()` and `_get_gemini_client()` helper functions
- Remove `model_impact_groq` and `model_impact` from `config.py` Settings; all 3 nodes use `settings.model_email`
- **CRITICAL BUG FIX**: Uncomment `langgraph>=0.2.0` in `requirements.txt` (line is commented but file imports it)
- Remove `groq>=0.4.0` from `requirements.txt`
- Remove `GROQ_API_KEY`, `GEMINI_API_KEY` from `.env.example` and `config.py` Settings
- Add `country_name: str = "India"` to Settings class; replace 5x hardcoded "India"/"Indian" in the 3 LangGraph node prompts (extract_direct line 214, extract_indirect line 254, extract_second_order line 294, verify line 339) with `get_settings().country_name`

### 0C. Simplify company_first enrichment
**`backend/pipeline/company_first.py`** (lines 80-200+): Currently has 3 overlapping enrichment calls (Tavily general + Tavily finance + OpenAI websearch). Simplify to:
1. Free sources first (yfinance + wptools + gnews) — Phase 1C provides these
2. If description still thin → single Tavily query
3. OpenAI websearch only for strategic intel (not basic description)

### 0D. Fix product_first hallucination — INDUSTRY_LIST constraint
**`backend/pipeline/product_first.py`** (lines 86-112): LLM outputs industry names freely → hallucinates. Fix:

```python
from backend.config import INDUSTRY_LIST
prompt = f"""From this product description, pick 5-12 industries from ONLY this list:
{json.dumps(INDUSTRY_LIST)}

Product: {report_text[:2000]}

Return JSON: {{"target_industries": [{{"name": "<exact name from list>", "priority": "high|medium|low", "reasoning": "..."}}]}}
Only use names that appear exactly in the list above."""
```

Post-process: validate each output name against INDUSTRY_LIST using fuzzy match:
```python
def _is_valid_industry(name: str) -> bool:
    normalized = name.lower().replace("&", "and")
    return any(il.lower().replace("&", "and") in normalized or normalized in il.lower().replace("&", "and")
               for il in INDUSTRY_LIST)
# Discard any entry where _is_valid_industry() returns False
```

**`backend/config.py`** — Add `INDUSTRY_LIST` (~100 curated names):
```python
INDUSTRY_LIST = [
    "Banking & Finance", "NBFC", "Fintech", "Insurance", "Microfinance",
    "IT Services", "SaaS", "Cloud Computing", "Cybersecurity", "Semiconductors",
    "Pharma & Healthcare", "Medical Devices", "Biotech", "Hospitals",
    "Manufacturing", "Automobile", "Auto Components", "EV", "Auto Ancillaries",
    "Steel & Metals", "Cement", "Chemicals", "Specialty Chemicals", "Textiles",
    "FMCG", "Retail", "E-commerce", "Food Processing", "Consumer Goods",
    "Real Estate", "Infrastructure", "Logistics", "Ports & Shipping",
    "Energy", "Renewable Energy", "Solar", "Wind Power", "Oil & Gas",
    "Defence", "Aerospace", "Agriculture", "Agritech", "Dairy & Fisheries",
    "Telecom", "Media & Entertainment", "Education & Edtech",
    "Mining", "Electronics", "Capital Goods", "Engineering",
    "Paints & Coatings", "Adhesives", "Packaging", "Paper & Pulp",
]
```

---

## Phase 1: Enhance RSS + Free Enrichment

### 1A. Replace newspaper3k → newspaper4k
- `requirements.txt`: swap `newspaper3k` → `newspaper4k>=0.9.0`
- `backend/pipeline/scraper.py`: change `from newspaper import Article` → `from newspaper4k import Article` (NOT a drop-in at import level — package name is different)
- newspaper4k is an actively maintained fork, F1=0.949 vs ~0.85

### 1B. Expand RSS feeds in `backend/config.py`
**Currently**: 69 feeds (39 named + 30 Google News keyword). Target: ~104 feeds.

**Add these named feeds** (sector-specific ET vertical sites + PIB):
```python
"ET Healthcare":    "https://health.economictimes.indiatimes.com/rss/topstories",
"ET Telecom":       "https://telecom.economictimes.indiatimes.com/rss/topstories",
"ET CIO":           "https://cio.economictimes.indiatimes.com/rss/topstories",
"ET Energy":        "https://energy.economictimes.indiatimes.com/rss/topstories",
"ET Government":    "https://government.economictimes.indiatimes.com/rss/topstories",
"ET Infra":         "https://infra.economictimes.indiatimes.com/rss/topstories",
"ET Realty":        "https://realty.economictimes.indiatimes.com/rss/topstories",
"ET Retail":        "https://retail.economictimes.indiatimes.com/rss/topstories",
"ET HR":            "https://hr.economictimes.indiatimes.com/rss/topstories",
"ET Startups":      "https://economictimes.indiatimes.com/small-biz/startups/rssfeeds/70568817.cms",
"Inc42":            "https://inc42.com/feed/",
"YourStory":        "https://yourstory.com/feed",
"PIB India":        "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
```

**Add these Google News keyword feeds** (under-covered sectors):
```python
"India+healthcare+pharma+hospital",
"India+startup+SaaS+funding",
"India+telecom+5G+spectrum",
"India+retail+FMCG+consumer",
"India+chemical+specialty+API",
```

**Google News RSS format** (research confirmed):
```
https://news.google.com/rss/search?q=QUERY&hl=en&gl=IN&ceid=IN:en&when:7d
```
- `when:7d` restricts to last 7 days (coarse, but works)
- Max 100 articles per feed
- No authentication required
- Covers all major Indian news sources automatically

### 1C. New module: `backend/pipeline/free_enrichment.py`
Thin wrappers around free data sources for **company enrichment only** (NOT contacts):

```python
def yfinance_enrich(company_name: str) -> dict:
    # Returns: description, sector, industry, market_cap, website,
    #          employee_count, revenue, city, state, news[]
    # Tries .NS (NSE) then .BO (BSE) suffixes
    # Cache TTL_COMPANY (72h)

def wptools_enrich(company_name: str) -> dict:
    # Wikipedia infobox: description, founded, headquarters, industry, website
    # Cache TTL_COMPANY (72h)

def gnews_company_news(company_name: str, max_results: int = 5) -> list[dict]:
    # Google News via gnews lib, country=settings.country
    # Cache TTL_NEWS (6h)

def mca_lookup(company_name: str) -> dict:
    # MCA registry via datagovindia: CIN, registered_state, principal_activity
    # Only called for unlisted companies (when yfinance returns nothing)
    # Cache TTL_COMPANY (72h)

def merge_enrichment(existing: dict, yf: dict, wp: dict, news: list) -> dict:
    # Priority: existing Tavily data > yfinance > wptools
    # Returns unified company block
```

New deps: `yfinance>=0.2.36`, `wptools>=0.4.17`, `gnews>=0.3.7`, `datagovindia>=1.0.0`

### 1D. Integrate free enrichment into pipeline
- **`backend/pipeline/company_finder.py`**: After Tavily finds company name → call `yfinance_enrich()` + `wptools_enrich()` + `gnews_company_news()` → replaces Tavily enrichment queries
- **`backend/pipeline/company_first.py`**: Free sources first → if thin → single Tavily query

### 1E. Multi-factor confidence in `backend/bridge/lead_generator.py`

Replace static `HOP_CONFIDENCE = {1: 0.90, 2: 0.70, 3: 0.45}` (line 172) with:

```python
def compute_confidence(hop: int, contact: dict, company: dict, enrichment: dict) -> float:
    score = {1: 0.40, 2: 0.28, 3: 0.18}.get(hop, 0.15)   # Base (40%)
    if contact.get("email"):                                 # Contact quality (25%)
        score += 0.10
        if contact.get("verified"):          score += 0.08
        elif contact.get("email_confidence", 0) >= 80: score += 0.05
    desc = company.get("description", "")                    # Intel depth (20%)
    if len(desc) > 100:    score += 0.05
    news = company.get("company_news", [])
    if news:               score += 0.05
    if len(news) >= 3:     score += 0.05
    if enrichment.get("causal_chain"): score += 0.05
    return round(min(0.99, max(0.10, score)), 2)
```

---

## Phase 1.5: B2B Signal Sources + Company Universe

### 1.5A. NSE/BSE structured event collectors

Add `_collect_from_nse()` and `_collect_from_bse()` to **`backend/pipeline/collector.py`**.
Wrap both in `if not context.get("_mock"):` (mock mode guard).
Wrap in individual `try/except` (one source failing must not abort collection).

**NSE via `nselib`**:
```python
from nselib import capital_market
# bulk deals → institutional buys/sells (tier-1 buying signal)
# insider trading → promoter activity
# Article text format:
# f"Bulk deal: {broker} {'bought' if buy else 'sold'} {qty:.0f}L shares of {company}
#   at ₹{price:.0f} ({value:.0f}Cr) on {date}. Source: NSE."
```

**BSE via `bse`**:
```python
from bse import BSE
# announcements() → board meetings, acquisitions, fund-raising
# Article text: f"BSE announcement: {company} — {subject}. Category: {cat}. Date: {date}."
```

**Why**: Institutional bulk deal into a company = tier-1 buying signal. Zero LLM cost. Already structured.

New deps: `nselib>=1.0.0`, `bse>=0.8.0`

### 1.5B. Google Trends signal validation

Add `_collect_pytrends()` to **`backend/pipeline/collector.py`**.
Guard with `if not context.get("_mock"):`.

```python
from pytrends.request import TrendReq
pt = TrendReq(hl='en-US', tz=330)  # IST
# For each keyword in KEYWORDS: if score > 60 → save synthetic article
# Article text: f"Google Trends {settings.country_name}: '{keyword}' trending score
#   {score}/100 this week. Rising search interest signals increased attention to this topic."
```

New dep: `pytrends-modern>=0.2.4`

### 1.5C. Company Universe JSON for frontend

**Script**: `scripts/build_company_universe.py` (run ONCE, not a pipeline step)
- Downloads NSE EQUITY_L.csv from `https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv`
- Enriches top 500 with yfinance sector/industry data (rate limited: `time.sleep(0.3)` between calls, batches of 50)
- Outputs `frontend/public/companies_india.json`: `[{name, ticker, exchange, sector, industry}]`
- ~2,300 NSE companies total

Frontend loads this once at startup → instant client-side fuzzy company search.
When user types "bajaj" → shows "Bajaj Finance Ltd (NBFC)", "Bajaj Auto (Auto)", "Bajaj Electricals (Consumer)" → precise company selection → precise Tavily queries → no garbage.

### 1.5D. Global-ready architecture
- RSS feeds: move to `RSS_FEEDS_BY_COUNTRY = {"IN": {...}}` in `config.py`
- NSE/BSE collectors: `if settings.country == "IN":` guard
- `INDUSTRY_LIST` becomes `INDUSTRY_LIST_BY_COUNTRY = {"IN": [...]}` later
- Default: `settings.country = "IN"`, zero behavior change

---

## Phase 2: Qdrant Persistent Embeddings

### 2A. Docker setup
```bash
docker run -d --name qdrant -p 6333:6333 \
  -v ./backend/data/qdrant_storage:/qdrant/storage \
  qdrant/qdrant
```
Add `docker-compose.yml` to project root. Add `QDRANT_URL=http://localhost:6333` to `.env.example` and `config.py` Settings.

### 2B. New module: `backend/pipeline/vector_store.py`
```python
class ArticleVectorStore:
    # Qdrant client wrapping collection "articles" (1536-dim cosine, text-embedding-3-small)

    def add_articles(articles, embeddings) -> int       # upsert, ID = int(fingerprint[:16], 16)
    def query_similar(embedding, n=20) -> list[dict]    # semantic search
    def get_all_embeddings() -> (np.ndarray, list[str]) # export for K-Means
    def deduplicate_check(fingerprints) -> set[str]     # which already exist
    def count() -> int
```

**Point ID format**: `int(fingerprint[:16], 16)` — converts first 8 bytes of SHA-256 hex to uint64. Qdrant requires uint64 or UUID; raw hex fails.

New dep: `qdrant-client>=1.9.0`

### 2C. Modify `backend/pipeline/embedder.py`
- Check Qdrant for existing fingerprints → embed ONLY new → upsert → export `.npy` for K-Means
- Expected: ~95% embedding cost reduction on repeat runs
- Graceful fallback: if Qdrant is unreachable → fall back to current `.npy` flow silently

---

## Phase 3: Unify All Modes — Full Pipeline for Everyone

All 3 modes run the same RSS→trend→impact pipeline. They differ in starting context only.

### 3A. company_first gets full pipeline
**`backend/pipeline/runner.py`** — update `MODE_STEPS`:
```python
"company_first": [
    CollectorStep, ScraperStep, EmbedderStep,
    ClustererStep, TrendDiscovererStep, ImpactMapperStep,
    CompanyFinderStep,      # finds companies from trends
    CompanyEnrichStep,      # ALSO directly enriches user's named companies
    LeadGeneratorStep,
]
```
`CompanyEnrichStep` appends its enriched named-company dicts to `context["companies"]` (same key as `CompanyFinderStep`). `LeadGeneratorStep` processes them uniformly.

### 3B. product_first gets full pipeline
```python
"product_first": [
    ProductDiscoveryStep,   # LLM → target industries (now constrained to INDUSTRY_LIST)
    CollectorStep, ScraperStep, EmbedderStep,
    ClustererStep, TrendDiscovererStep, ImpactMapperStep,
    CompanyFinderStep,
    LeadGeneratorStep,
]
```
`ProductDiscoveryStep` stores `context["target_industries"]` → `CollectorStep` uses them as `dynamic_keywords` (already supported at `collector.py` line 727).

### 3C. Industry intersection filter in CompanyFinderStep
At top of `CompanyFinderStep.run()`, before Tavily queries:
```python
if user_profile.get("target_industries"):
    target_set = {t.lower() for t in user_profile["target_industries"]}
    # Keep only impact entries whose direct/indirect industries fuzzy-match target_set
    impacts_data = [
        imp for imp in context.get("impacts_data", [])
        if any(
            any(t in ind["name"].lower() for t in target_set)
            for ind in imp.get("direct_industries", []) + imp.get("indirect_industries", [])
        )
    ]
```

---

## Phase 4: Industry Auto-Suggest in Frontend

### 4A. Backend endpoint
New **`backend/api/industries.py`**:
```python
@router.get("/industries/suggest")
def suggest(q: str):
    matches = [il for il in INDUSTRY_LIST if q.lower() in il.lower()]
    # + SQLite COUNT(articles) for each match from last 5 days
    return [{"name": m, "recent_articles": count} for m, count in results]
```

### 4B. Frontend auto-suggest
**`frontend/components/dashboard/run-pipeline-modal.tsx`**:
- Debounce 300ms → `GET /industries/suggest?q={text}` → dropdown
- Show: "Banking & Finance — 47 articles" or "Specialty Chemicals — 0 articles (will broaden)"

---

## Data Source Research (2026-03-31)

### Google News RSS (HIGH value — use now)
```
https://news.google.com/rss/search?q=QUERY&hl=en&gl=IN&ceid=IN:en&when:7d
```
- No auth, free, max 100 articles/feed
- Covers all Indian news sources automatically
- Already partially used — expand keyword queries

### Google Alerts RSS (MEDIUM — add manually for key companies)
- Create alerts at google.com/alerts, export as RSS
- Max 20 articles/feed, max 1000 alerts/account
- No programmatic creation API (unofficial Python package `google-alerts` exists but fragile)
- Good for specific company watchlists (HDFC Bank, Infosys, etc.)
- URL format is proprietary (generated per-account per-alert)

### RSSHub (MEDIUM-HIGH — self-host for LinkedIn/social)
- 5000+ routes, supports LinkedIn company pages, Twitter, Reddit
- Self-host via Docker: `docker run -d -p 1200:1200 diygod/rsshub`
- Public instance rate limit: 200 req/IP/hour
- Indian news sources (ET, BS, Moneycontrol) have native RSS — don't need RSSHub for them
- Most value for: LinkedIn company pages, YouTube channels, Screener.in

### NSE/BSE Company Universe (HIGH — one-time dataset)
- NSE EQUITY_L.csv: ~2,500 listed companies, official exchange data, direct download (no auth)
  URL: `https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv`
- Kaggle — 46k Indian companies with industrial classification (free download)
- Use as `companies_india.json` for frontend company search

### MCA Company Registry (VERY HIGH — for unlisted companies)
- data.gov.in: 10M+ registered companies, CIN + sector + director info
- Free bulk download after account creation
- Critical for SMEs and private companies not on NSE/BSE
- `datagovindia` Python package provides API access

### Current feed gaps we're filling
- No pharma/healthcare dedicated feed → adding `ET Healthcare`
- No startup/VC news → adding `Inc42`, `YourStory`
- No government press releases → adding `PIB India`
- No telecom vertical → adding `ET Telecom`

---

## Grilling Notes — All Issues Resolved

| # | Issue | Resolution |
|---|-------|-----------|
| G1 | LangGraph commented out of requirements.txt but imported | Uncomment `langgraph>=0.2.0`; swap Groq nodes to OpenAI; remove Gemini verify node |
| G2 | Industry intersection never specified | Filter `impacts_data` in `CompanyFinderStep` when `target_industries` non-empty |
| G3 | INDUSTRY_LIST names don't map to KEYWORDS keys | Fuzzy case-insensitive match for validation |
| G4 | 5x hardcoded "India" in impact_mapper prompts | Add `country_name` to Settings; replace all instances |
| G5 | Qdrant point IDs must be uint64, not hex | `int(fingerprint[:16], 16)` |
| G6 | NSE/BSE article text format undefined | Explicit templates defined in Phase 1.5A |
| G7 | company_first full pipeline = 5-8min | Acceptable — user gets trend-contextual leads |
| G8 | Two lead streams merge in company_first | CompanyEnrichStep appends to `context["companies"]` |
| G9 | pytrends synthetic articles too short | Richer template with semantic context |
| G10 | GSTIN 20 req/day useless | Removed entirely |
| G11 | newspaper4k import differs from newspaper3k | Update `scraper.py` import statement explicitly |
| G12 | build_company_universe.py no rate limiting | `time.sleep(0.3)` + batches of 50 |
| G13 | No mock mode guards on new collectors | Wrap NSE/BSE/pytrends in `if not context.get("_mock"):` |

---

## Files to Create

| File | Purpose |
|------|---------|
| `backend/pipeline/free_enrichment.py` | yfinance, wptools, gnews, MCA wrappers |
| `backend/pipeline/vector_store.py` | Qdrant client wrapper |
| `backend/pipeline/article_search.py` | Semantic + SQLite article lookup for company_first |
| `backend/api/industries.py` | Industry auto-suggest endpoint |
| `docker-compose.yml` | Qdrant service |
| `scripts/build_company_universe.py` | One-time NSE/BSE → companies_india.json |
| `frontend/public/companies_india.json` | Pre-built company list (output of above script) |

## Files to Modify

| File | Changes |
|------|---------|
| `requirements.txt` | +newspaper4k, yfinance, wptools, gnews, qdrant-client, nselib, bse, pytrends-modern, datagovindia; -newspaper3k, -groq; **uncomment langgraph** |
| `backend/config.py` | +INDUSTRY_LIST, +RSS_FEEDS_BY_COUNTRY, +qdrant_url, +country_name; -snov/-groq/-gemini/-model_impact keys |
| `backend/cache.py` | Delete `cached_snov_domain()` (~50 lines) |
| `backend/main.py` | Mount industries router |
| `backend/bridge/lead_generator.py` | Replace `HOP_CONFIDENCE` dict with `compute_confidence()` |
| `backend/pipeline/impact_mapper.py` | Swap Groq→OpenAI (3 nodes); remove verify node; fix "India" hardcoding |
| `backend/pipeline/company_finder.py` | Remove Snov + Tavily contacts; add free enrichment; add industry intersection filter |
| `backend/pipeline/company_first.py` | Simplify enrichment calls |
| `backend/pipeline/collector.py` | Add NSE/BSE/pytrends collectors (mock-guarded) |
| `backend/pipeline/scraper.py` | `from newspaper4k import Article` |
| `backend/pipeline/embedder.py` | Qdrant upsert + skip already-embedded articles |
| `backend/pipeline/product_first.py` | Constrain LLM to INDUSTRY_LIST |
| `backend/pipeline/runner.py` | Unified MODE_STEPS (company_first: 9 steps, product_first: 8 steps) |
| `frontend/components/dashboard/run-pipeline-modal.tsx` | Industry auto-suggest + company search |
| `.env.example` | +QDRANT_URL; -GROQ_API_KEY, -GEMINI_API_KEY, -SNOV keys |

---

## Implementation Order

```
Phase 0  — Cleanup (1-2 days): Snov removal, Groq+Gemini→OpenAI, hallucination fix
Phase 1  — RSS + enrichment (2-3 days): newspaper4k, new feeds, free_enrichment.py, confidence scoring
Phase 1.5 — B2B signals (2 days): nselib/bse collectors, pytrends, company universe JSON
Phase 2  — Qdrant (1-2 days): Docker setup, vector_store.py, embedder refactor
Phase 3  — Unify modes (2-3 days): runner.py, article_search.py, unified steps
Phase 4  — Frontend (1-2 days): industries endpoint + auto-suggest
```

## Verification Checklist

- [ ] Phase 0: Run `product_first` → no "Poojan Jain's Post" in industry list; no Groq/Gemini in logs
- [ ] Phase 1: `company_first` for "HDFC Bank" → yfinance data in description; confidence varies (not all 0.9)
- [ ] Phase 1.5: NSE bulk deals from last 5 days appear in DB with `source="NSE"`
- [ ] Phase 2: `industry_first` twice → 2nd run logs "0 new articles to embed"
- [ ] Phase 3: `company_first` for "Bajaj Finance" runs full 9 steps, RSS articles about Bajaj Finance in result
- [ ] Phase 4: Typing "bank" in industry field shows "Banking & Finance (47 articles)" dropdown
- [ ] All: `MOCK_MODE=true` completes without errors; no hardcoded "India" in Python files

---