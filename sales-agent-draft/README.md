# CoherentConnect — AI-Powered B2B Sales Intelligence

CoherentConnect discovers companies actively affected by news trends and generates personalized outreach leads. Built for Indian markets, global-ready.

## How It Works

Three pipeline modes, each producing scored leads with personalized emails:

| Mode | Input | What it does |
|------|-------|-------------|
| `industry_first` | Target industries (e.g. "Pharma", "NBFC") | Collects 120h of RSS news → clusters trends → maps industry impacts → finds companies → generates leads |
| `company_first` | Named companies (e.g. "HDFC Bank") | Enriches specific companies with news context → generates leads |
| `product_first` | Your product (e.g. "ERP Software") | Identifies which industries need your product → runs full pipeline for those industries |

## Stack

- **Backend**: FastAPI + SQLite (SQLAlchemy) + diskcache
- **Frontend**: Next.js 14 (App Router) + Tailwind CSS
- **AI**: OpenAI gpt-4o-mini (trends, impacts, emails) + LangGraph (impact mapping loop)
- **Data**: Tavily search, Hunter.io + Apollo (contacts), 89 RSS feeds

## Quick Start

### Prerequisites

- Python 3.13 (conda recommended)
- Node.js 18+
- API keys: OpenAI, Tavily, Hunter.io (see `.env.example`)

### 1. Backend

```bash
cp .env.example .env
# Fill in your API keys in .env

pip install -r requirements.txt

python -m uvicorn backend.main:app --port 8000 --host 127.0.0.1
```

Backend runs at `http://localhost:8000`. Health check: `GET /health`

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Frontend runs at `http://localhost:3000`

### 3. First Run

Open `http://localhost:3000/onboarding` and fill in your company profile. Then hit **Run Pipeline** from the dashboard.

## Environment Variables

```env
# Required
OPENAI_API_KEY=sk-...
TAVILY_API_KEY=tvly-...
HUNTER_API_KEY=...

# Optional (contacts)
APOLLO_API_KEY=...

# Dev flags
MOCK_MODE=false          # true = use cached mock data (no API calls)
```

## Project Structure

```
backend/
  main.py              # FastAPI app + router mounts
  config.py            # Settings, KEYWORDS, RSS_FEEDS, model names
  database.py          # SQLAlchemy models (7 tables)
  cache.py             # diskcache wrapper (72h company, 24h contact, 6h news, 7d LLM)
  api/                 # REST endpoints: pipeline, leads, companies, profiles, health
  bridge/
    email_engine.py    # 4-layer email personalization (5 frameworks, async parallel)
    lead_generator.py  # Lead scoring + DB persistence
  pipeline/
    collector.py       # RSS + NewsAPI article collection (89 feeds)
    scraper.py         # Full-text scraping (newspaper3k)
    embedder.py        # OpenAI text-embedding-3-small
    clusterer.py       # Hierarchical clustering (Ward linkage)
    trend_discoverer.py# GPT-4o-mini trend labeling + tree
    impact_mapper.py   # LangGraph: industry impact chains (direct/indirect/second-order)
    company_finder.py  # Tavily company discovery per industry
    company_first.py   # company_first mode steps
    product_first.py   # product_first mode steps
    runner.py          # MODE_STEPS declarative step runner
  data/
    MOCK_*/            # Mock data for development (MOCK_MODE=true)

frontend/
  app/                 # Next.js App Router pages
    (dashboard)/       # Dashboard, Leads, Companies, Analytics, Settings
    onboarding/        # First-time setup
  components/
    dashboard/         # Pipeline modal, leads panel, terminal, side panels
    ui/                # Design system components
  contexts/            # Pipeline state, profile, run modal
  lib/                 # API client, types, config constants
```

## Pipeline Modes — Step Details

### industry_first (8 steps)
1. **collect_articles** — 89 RSS feeds + NewsAPI, 120h lookback, keyword-filtered
2. **scrape_articles** — full-text extraction
3. **embed_articles** — OpenAI embeddings, shared cache across runs
4. **cluster_articles** — Ward hierarchical clustering → trend tree
5. **discover_trends** — GPT-4o-mini labels each cluster
6. **map_impacts** — LangGraph: direct → indirect → second-order industry chains
7. **find_companies** — Tavily queries per impacted industry
8. **generate_leads** — score + enrich + save, email drafts

### company_first (2 steps)
1. **enrich_companies** — yfinance + Wikipedia + Tavily per named company
2. **generate_leads** — same as above

### product_first (3 steps)
1. **discover_targets** — GPT-4o-mini: which industries need this product?
2. **find_companies** — Tavily per target industry
3. **generate_leads** — same as above

## Development

### Mock Mode

Set `MOCK_MODE=true` in `.env` (or pass `mock_mode: true` in the API request) to use pre-recorded mock data. No API calls, runs in ~2 seconds. Useful for frontend development.

### Kill backend on Windows

```bash
taskkill //PID <pid> //F
# or
taskkill //IM python.exe //F
```

### Key DB tables

| Table | Purpose |
|-------|---------|
| `UserProfile` | Onboarding data (company, products, industries) |
| `PipelineRun` | Run metadata + status |
| `Article` | Collected + scraped articles |
| `Trend` | Labeled clusters |
| `Lead` | Scored B2B leads |
| `LeadContact` | Contacts per lead (Hunter/Apollo) |
| `SavedCompany` | Manually saved companies |

DB file: `backend/coherent_connect.db`

## Ujjwal's TODO

- [ ] **Credit System** — track usage per user (OpenAI tokens, Tavily credits, Hunter calls)
- [ ] **Email SMTP** — migrate to [Nylas](https://www.nylas.com/) for OAuth-based sending (Gmail/Outlook), open/click tracking
- [ ] **OAuth** — Google OAuth + optional enterprise SSO (NextAuth.js on frontend, JWT on FastAPI backend)
- [ ] **CedarDB Setup** — evaluate as SQLite replacement for analytics queries on large datasets

---

## Roadmap (Planned)

### Phase 0 — Cleanup & Model Unification
- [ ] Replace `newspaper3k` with `newspaper4k` (maintained fork, better extraction)
- [ ] Remove Groq + Gemini from `impact_mapper.py` — swap all 3 LangGraph nodes to OpenAI `gpt-4o-mini`; remove `verify` node (was Gemini-only)
- [ ] Fix hidden LangGraph dependency — currently commented out in `requirements.txt` but actively imported
- [ ] Remove Snov.io from contact waterfall — keep Hunter.io + Apollo only
- [ ] Remove `GROQ_API_KEY`, `GEMINI_API_KEY`, `SNOV_CLIENT_ID/SECRET` from `.env.example` and `config.py`
- [ ] Add `country_name` to Settings; replace 5 hardcoded "India"/"Indian" strings in `impact_mapper.py` prompts

### Phase 1 — Free Data Sources
- [ ] **NSE/BSE collector** — `nselib` + `bse` libraries for bulk deals, insider trades, corporate announcements → saved as article-format text for embedding
- [ ] **pytrends** — Google Trends keyword signals; scores >60 → synthetic "trending signal" articles
- [ ] **BSE company universe** — static `frontend/public/companies_india.json` (~5000 companies) for real-time client-side fuzzy search
- [ ] **Free enrichment** — `yfinance` (financials), `wptools` (Wikipedia), `gnews` (news headlines) in `free_enrichment.py`
- [ ] Replace `newspaper3k` import statement in `scraper.py` (`from newspaper4k import Article`)
- [ ] Remove GSTIN Phase (20 req/day rate limit — unusable)

### Phase 2 — Persistent Embeddings (Qdrant)
- [ ] **Qdrant Docker** on port 6333 for persistent article embedding storage
- [ ] `ArticleVectorStore` class with `add_articles()`, `search_similar()`, `deduplicate_check()`
- [ ] Point IDs: `int(fingerprint[:16], 16)` (uint64 from SHA-256 hex)
- [ ] Graceful fallback to `.npy` if Qdrant is unavailable
- [ ] Deduplication: skip embedding articles already in the vector store

### Phase 3 — Pipeline Mode Unification
- [ ] `company_first` runs full 8-step RSS pipeline first, then enriches user's named companies → richer trend-contextual leads
- [ ] `product_first` LLM output constrained to `INDUSTRY_LIST` (~100 curated names, case-insensitive fuzzy validation) — fixes hallucination bug
- [ ] Industry auto-suggest on frontend: when user types, show matching `INDUSTRY_LIST` entries
- [ ] Two lead streams in `company_first` merge via `context["companies"]` (CompanyEnrichStep appends to same key as CompanyFinderStep)

### Phase 4 — Quality & Scoring
- [ ] **Multi-factor confidence scoring** — replace static `HOP_CONFIDENCE = {1: 0.90, 2: 0.70, 3: 0.45}` with `compute_confidence()`: factors in hop distance, email presence, description depth, news count, causal chain quality
- [ ] **Industry intersection filter** — `CompanyFinderStep`: when `target_industries` is non-empty, filter `impacts_data` to only industries matching user's stated industries before running Tavily queries
- [ ] **Mock mode guards** for new NSE/BSE/pytrends collectors — wrap in `if not context.get("_mock"):`

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/pipeline/run` | Start a pipeline run |
| `GET` | `/api/v1/pipeline/status/{run_id}` | Poll run status |
| `GET` | `/api/v1/pipeline/stream/{run_id}` | SSE progress stream |
| `GET` | `/api/v1/pipeline/result/{run_id}` | Full run result |
| `GET` | `/api/v1/leads` | List all leads |
| `POST` | `/api/v1/leads/{id}/send-email` | Send personalized email |
| `POST` | `/api/v1/companies/search` | Tavily company search |
| `POST` | `/api/v1/profiles` | Create user profile |
| `GET` | `/health` | Provider + config status |
