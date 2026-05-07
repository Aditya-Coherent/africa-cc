"""Pydantic Settings — single source of truth for all configuration."""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings
from pydantic import Field

# Root of the feature_email project (one level up from backend/)
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Ensure project root is on sys.path for imports
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


class Settings(BaseSettings):
    # ── API Keys ──
    openai_api_key: str = ""
    tavily_api_key: str = ""
    hunter_api_key: str = ""
    apollo_api_key: str = ""
    newsapi_key: str = ""
    gnews_api_key: str = ""
    mediastack_api_key: str = ""

    # ── Pipeline Defaults ──
    target_article_count: int = 2000
    lookback_days: int = 5
    country: str = ""
    max_trends: int = 50

    # ── Trend Discovery Tuning ──
    trends_use_tuning: bool = True
    trends_min_cluster_size: int = 6
    trends_stop_threshold: float = 0.16

    # ── Paths ──
    data_dir: str = str(PROJECT_ROOT / "backend" / "data")

    # ── Database (PostgreSQL) ──
    database_url: str = ""  # postgresql://user:pass@host:5432/dbname

    # ── Server ──
    # Stored as a raw string so pydantic-settings doesn't try to JSON-parse the
    # env var. Access via `cors_origins` (the property below) to get a list.
    # Accepted input shapes: JSON (["https://a.com"]) OR comma-separated
    # ("https://a.com,https://b.com"). Render / most PaaS env vars only reliably
    # supply plain strings, so the comma-separated form is the default for prod.
    # Alias keeps the env var name as CORS_ORIGINS (not CORS_ORIGINS_RAW) so
    # existing deploy configs don't need to rename anything.
    cors_origins_raw: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        validation_alias="CORS_ORIGINS",
    )

    @property
    def cors_origins(self) -> list[str]:
        s = (self.cors_origins_raw or "").strip()
        if not s:
            return ["http://localhost:3000", "http://127.0.0.1:3000"]
        if s.startswith("["):
            import json as _json
            try:
                parsed = _json.loads(s)
                if isinstance(parsed, list):
                    return [str(x).strip() for x in parsed if str(x).strip()]
            except _json.JSONDecodeError:
                pass  # fall through to comma-split
        return [part.strip() for part in s.split(",") if part.strip()]

    # ── Deep enrichment ──
    deep_enrichment_enabled: bool = True
    max_contacts_per_company: int = 5
    max_companies_per_industry: int = 80

    # ── Autochain (post-pipeline fan-out: research → emails → desktop queue) ──
    # Fires automatically on pipeline success. Each downstream step is cache-first
    # so a re-run never re-spends vendor budget on the same company.
    autochain_enabled: bool = True
    deep_research_concurrency: int = 2       # autochain now runs the FULL per-persona pipeline (research + synth + brain) per company; concurrency 2 gives synth+brain enough headroom to succeed under load
    email_brain_concurrency: int = 2         # ditto — concurrency 2 lets long prompts complete reliably without saturating TPM
    deep_research_ttl_days: int = 14         # cached deep_research_json is fresh for this long
    autochain_rate_limit_window_sec: int = 60
    autochain_rate_limit_threshold: int = 5  # errors in window that trip the breaker
    autochain_cooldown_sec: int = 30         # pause after a trip before resuming
    autochain_max_trips: int = 3             # after this many trips in 5 min, give up remaining queue

    # ── LLM Model Selection (override via env vars) ──
    model_email: str = "gpt-4o-mini"              # email_engine email generation + retry
    model_trend: str = "gpt-4o-mini"              # trend_discoverer labelling
    model_product: str = "gpt-4o-mini"            # product_first industry discovery
    model_impact: str = "gpt-4o-mini"             # impact_mapper industry analysis

    # ── Country (used in LLM prompts for industry mapping) ──
    country_name: str = "India"

    # ── Region slug (drives keyword/feed/industry selection) ──
    # Supported: "india" (default), "africa"
    region: str = "india"

    # ── Razorpay ──
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""

    # ── Mock mode — run full pipeline with zero API credits ──
    mock_mode: bool = False

    # ── Runtime overrides (mutable in memory via POST /settings) ──
    # These are stored separately and merged at read time
    class Config:
        env_file = str(PROJECT_ROOT / ".env")
        env_file_encoding = "utf-8"
        extra = "ignore"
        env_ignore_empty = True


# ---------------------------------------------------------------------------
# INDUSTRY_LIST — curated names for constraining LLM output in product_first
# ---------------------------------------------------------------------------
INDUSTRY_LIST: list[str] = [
    # ── Financial Services ──
    "Banking & Finance", "NBFC", "Fintech", "Insurance", "Microfinance",
    "Digital Payments", "Wealth Management", "Stock Broking", "Asset Management",
    "Credit Rating", "Payment Gateway", "Neobanking", "Lending Tech",

    # ── Technology ──
    "IT Services", "SaaS", "Cloud Computing", "Cybersecurity", "Semiconductors",
    "Electronics", "Data Centers", "AI & Machine Learning", "Drones & Robotics",
    "Blockchain", "IoT", "AR & VR", "Gaming", "IT Consulting",

    # ── Healthcare & Life Sciences ──
    "Pharma & Healthcare", "Medical Devices", "Biotech", "Hospitals", "Diagnostics",
    "Animal Health", "Nutraceuticals", "Clinical Research", "Telemedicine",
    "Genomics", "Ayurveda & Wellness",

    # ── Manufacturing & Industrial ──
    "Manufacturing", "Automobile", "Auto Components", "EV", "Auto Ancillaries",
    "Capital Goods", "Engineering", "Heavy Engineering", "Power Equipment",
    "Construction Equipment", "Machine Tools", "Industrial Automation",
    "3D Printing", "Precision Engineering", "Foundry & Forging",

    # ── Materials & Chemicals ──
    "Steel & Metals", "Cement", "Chemicals", "Specialty Chemicals", "Textiles",
    "Paints & Coatings", "Adhesives", "Ceramics & Glass", "Paper & Pulp",
    "Polymers & Plastics", "Biopolymers", "Petrochemicals", "Rubber",
    "Refractories", "Composites", "Rare Earth Minerals",

    # ── Consumer & Retail ──
    "FMCG", "Retail", "E-commerce", "Food Processing", "Consumer Goods",
    "Quick Commerce", "Cosmetics & Personal Care", "Luxury Goods",
    "D2C Brands", "Alcoholic Beverages", "Tobacco",

    # ── Infrastructure & Logistics ──
    "Real Estate", "Infrastructure", "Logistics", "Ports & Shipping", "Warehousing",
    "Railways", "Aviation", "Cold Chain", "Shipping & Maritime",
    "Smart Cities", "Proptech", "Co-working",
    "Road Construction", "Urban Planning", "Bridges & Tunnels",

    # ── Energy ──
    "Energy", "Renewable Energy", "Solar", "Wind Power", "Oil & Gas",
    "Green Hydrogen", "Battery & Energy Storage", "Nuclear Energy",
    "EV Charging", "Power Distribution", "Coal",

    # ── Defence & Aerospace ──
    "Defence", "Aerospace", "Shipbuilding", "Ammunition",
    "Defence Electronics", "Unmanned Systems",

    # ── Agriculture & Allied ──
    "Agriculture", "Agritech", "Dairy & Fisheries", "Fertilizers & Pesticides",
    "Sugar", "Cotton & Jute", "Horticulture", "Seed Technology",
    "Farm Equipment", "Organic Farming", "Aquaculture",
    "Food & Grain Storage", "Spices & Plantation",

    # ── Services ──
    "Telecom", "Media & Entertainment", "Education & Edtech",
    "Hospitality & Tourism", "Legal Services", "Consulting", "Staffing & HR",
    "Advertising & Marketing", "Event Management", "Facility Management",
    "Security Services", "Cleaning & Sanitation",

    # ── Environment ──
    "Water Treatment", "Waste Management", "Environmental Services",
    "Recycling", "Carbon Credits", "ESG Consulting",

    # ── Niche / Emerging ──
    "Jewellery & Gems", "Leather & Footwear", "Packaging",
    "Tyres", "Shipbreaking", "Space Tech", "Quantum Computing",
    "Wearable Tech", "Electric Aviation", "Vertical Farming",
    "Insuretech", "Regtech", "Legaltech", "Healthtech", "Cleantech",

    # ── Mining & Extraction ──
    "Mining", "Sand & Aggregates", "Marble & Granite", "Oil Exploration",
]


def validate_industry_name(name: str) -> bool:
    """Check if an industry name matches INDUSTRY_LIST (case-insensitive, fuzzy).

    Requires at least 3 chars to avoid substring false positives.
    """
    normalized = name.lower().replace("&", "and").strip()
    if len(normalized) < 3:
        return False
    for il in INDUSTRY_LIST:
        il_norm = il.lower().replace("&", "and")
        if il_norm == normalized or il_norm in normalized or normalized in il_norm:
            return True
    return False


# Runtime settings that can be changed via POST /settings without restart
_runtime_overrides: dict[str, Any] = {}

# ---------------------------------------------------------------------------
# Per-run country context — set by the pipeline runner from the user profile.
# Any pipeline step or enrichment function can call get_active_country_name()
# instead of reading settings.country_name directly. This lets each user's
# profile region flow through the pipeline without env var changes.
# ---------------------------------------------------------------------------
import threading as _threading
_run_country: threading.local = _threading.local()


def set_run_country(country_name: str, country_code: str = "") -> None:
    """Called once by the pipeline runner when a run starts."""
    _run_country.name = country_name or ""
    _run_country.code = country_code or ""


def get_active_country_name() -> str:
    """Returns the country name for the current pipeline run.

    Priority: per-run profile value → COUNTRY_NAME env var → 'Africa' fallback.
    """
    name = getattr(_run_country, "name", None)
    if name:
        return name
    return get_settings().country_name or "Africa"


def get_active_country_code() -> str:
    """Returns the ISO country code for the current pipeline run (for gl= params)."""
    code = getattr(_run_country, "code", None)
    if code:
        return code.upper()
    return (get_settings().country or "US").upper()


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    """Clear the lru_cache and reload Settings from .env / environment.

    Call this after changing .env at runtime (e.g. switching REGION).
    """
    get_settings.cache_clear()
    return get_settings()


def get_runtime_setting(key: str) -> Any:
    """Get a setting value, checking runtime overrides first."""
    if key in _runtime_overrides:
        return _runtime_overrides[key]
    settings = get_settings()
    return getattr(settings, key, None)


def update_runtime_settings(updates: dict[str, Any]) -> dict[str, Any]:
    """Update runtime settings (non-persistent, in-memory only)."""
    applied: dict[str, Any] = {}
    for key, value in updates.items():
        _runtime_overrides[key] = value
        applied[key] = value
    return applied


# ---------------------------------------------------------------------------
# KEYWORD BIBLE — India-specific business & economy keywords (~650+ terms)
# An article is relevant if its title or summary contains at least one keyword.
# ---------------------------------------------------------------------------

KEYWORDS: dict[str, list[str]] = {
    "macro_economy": [
        "GDP", "India GDP", "inflation", "CPI", "WPI", "fiscal deficit",
        "current account deficit", "trade deficit", "monetary policy", "repo rate",
        "reverse repo", "CRR", "SLR", "interest rate", "forex reserves",
        "rupee", "INR", "bond yield", "sovereign bond", "government borrowing",
        "union budget", "fiscal policy", "tax reform", "GST", "income tax",
        "corporate tax", "disinvestment", "privatization", "capex",
        "capital expenditure", "economic growth", "recession", "credit rating",
        "forex", "foreign exchange", "Finance Minister", "RBI policy",
        "Monetary Policy Committee", "MPC", "direct tax", "indirect tax",
        "revenue deficit", "primary deficit", "FRBM", "finance commission",
        "state finances", "central excise", "customs", "service tax",
        "demonetisation", "note ban", "currency circulation",
    ],
    "markets_stocks": [
        "Sensex", "Nifty", "Nifty 50", "Nifty Bank", "BSE", "NSE",
        "stock market", "equity", "shares", "Indian stock", "bull market",
        "bear market", "rally", "market crash", "correction", "FII", "FPI",
        "DII", "market cap", "blue chip", "derivatives", "futures", "options",
        "index fund", "ETF", "mutual fund", "SIP", "portfolio", "dividend",
        "buyback", "stock split", "bonus shares", "circuit breaker", "block deal",
        "bulk deal", "midcap", "smallcap", "largecap", "Nifty Midcap",
        "India VIX", "volatility", "delivery volume", "turnover", "premium",
        "discount", "strike price", "expiry", "weekly expiry", "monthly expiry",
        "AMFI", "AUM", "fund house", "asset manager", "retail investor",
    ],
    "ipo_listings": [
        "IPO", "Indian IPO", "public offering", "listing", "DRHP", "prospectus",
        "oversubscribed", "allotment", "grey market premium", "SME IPO",
        "mainboard IPO", "OFS", "QIP", "rights issue", "FPO", "delisting",
        "SEBI approval", "book building", "price band", "anchor investor",
        "listing gain", "listing day", "issue size", "subscription",
        "retail quota", "QIB", "NII", "draft red herring", "RHP",
        "BSE SME", "NSE Emerge", "IPO allotment", "refund", "listing date",
    ],
    "funding_investment": [
        "funding", "seed funding", "Series A", "Series B", "Series C",
        "venture capital", "VC", "angel investor", "private equity", "unicorn",
        "Indian startup", "startup", "valuation", "acquisition", "merger", "M&A",
        "buyout", "takeover", "FDI", "foreign direct investment", "institutional investor",
        "PE fund", "growth capital", "bridge round", "down round",
        "strategic investment", "joint venture", "India investment",
        "deal flow", "term sheet", "due diligence", "exit", "IPO exit",
        "secondary sale", "pre-money", "post-money", "cap table",
    ],
    "defence_sector": [
        "defence", "defense", "Indian defence", "military", "HAL", "BEL", "DRDO",
        "missile", "warship", "fighter jet", "ammunition", "arms deal",
        "defence procurement", "Make in India defence", "defence budget",
        "defence export", "BrahMos", "Tejas", "INS", "defence corridor",
        "ordnance", "defence offset", "Kaveri engine", "LCA", "Pinaka", "Akash",
        "defence indigenisation", "Indian Army", "Indian Navy", "Indian Air Force",
        "defence PSU", "OFB", "ordnance factory", "Rafale", "S-400",
        "defence corridor Tamil Nadu", "defence corridor Uttar Pradesh",
        "defence manufacturing", "defence FDI", "strategic partnership",
    ],
    "banking_finance": [
        "banking", "Indian banking", "NBFC", "NPA", "bad loans", "credit growth",
        "lending", "fintech", "UPI", "digital payment", "insurance", "microfinance",
        "PSU bank", "private bank", "RBI circular", "capital adequacy",
        "net interest margin", "CASA ratio", "loan waiver", "credit card",
        "MUDRA loan", "priority sector lending", "bank merger", "deposit rate",
        "base rate", "MCLR", "RBI", "Reserve Bank", "bank licence", "small finance bank",
        "payment bank", "cooperative bank", "RRB", "regional rural bank",
        "IRDAI", "life insurance", "general insurance", "premium", "claim",
        "RuPay", "IMPS", "NEFT", "RTGS", "AEPS", "banking sector",
    ],
    "industry_manufacturing": [
        "manufacturing", "Indian manufacturing", "PLI scheme", "production linked incentive",
        "factory output", "IIP", "PMI", "industrial production", "semiconductor",
        "electronics", "automobile", "auto sales", "steel", "cement", "pharma",
        "chemical", "textile", "FMCG", "consumer goods", "EV", "electric vehicle",
        "capacity expansion", "greenfield", "brownfield", "SEZ", "special economic zone",
        "industrial corridor", "Delhi Mumbai corridor", "DMIC", "DMICDC",
        "mobile manufacturing", "laptop PLI", "AC PLI", "pharma PLI",
        "textile PLI", "food processing", "white goods", "component", "ancillary",
        "OEM", "original equipment", "Make in India", "domestic production",
    ],
    "trade_commerce": [
        "export", "import", "India export", "India import", "trade surplus",
        "free trade agreement", "FTA", "RCEP", "WTO", "customs duty", "tariff",
        "anti-dumping", "safeguard duty", "bilateral trade", "trade policy",
        "foreign trade", "merchandise export", "services export", "trade balance",
        "CEPA", "most favoured nation", "trade war", "sanctions", "export incentive",
        "PLI export", "Sagarmala", "trade deficit", "current account",
        "India UAE FTA", "India Australia ECTA", "UK India trade",
        "DGFT", "export quota", "import licence", "trade mission",
    ],
    "real_estate_infra": [
        "real estate", "Indian real estate", "property", "housing", "RERA",
        "affordable housing", "commercial real estate", "REIT", "infrastructure",
        "highway", "metro", "smart city", "logistics", "warehouse", "port",
        "airport", "railway", "road construction", "Bharatmala", "Sagarmala",
        "PPP", "public private partnership", "smart city mission", "AMRUT",
        "housing for all", "PMAY", "metro rail", "bullet train", "Vande Bharat",
        "dedicated freight corridor", "DFC", "port development", "inland waterway",
        "NHAI", "NHIDCL", "real estate sector", "property market",
    ],
    "energy_resources": [
        "crude oil", "natural gas", "ONGC", "petroleum", "refinery", "Indian Oil",
        "renewable energy", "solar energy", "wind energy", "green hydrogen",
        "coal", "power generation", "electricity", "EV charging", "battery",
        "energy transition", "carbon credit", "NTPC", "power grid", "energy storage",
        "LNG", "fuel price", "ethanol blending", "biofuel", "solar capacity",
        "wind capacity", "hydro power", "nuclear power", "coal India", "CIL",
        "REC", "PFC", "discom", "power sector", "petrol price", "diesel price",
        "LPG price", "renewable capacity", "India renewable",
    ],
    "agriculture_rural": [
        "agriculture", "Indian agriculture", "MSP", "minimum support price",
        "crop", "monsoon", "kharif", "rabi", "procurement", "food inflation",
        "fertilizer", "agritech", "dairy", "fisheries", "rural economy",
        "farm income", "food processing", "cold chain", "horticulture",
        "farm loan", "agricultural export", "APMC", "e-NAM", "FCI",
        "mandi", "crop insurance", "PMFBY", "soil health", "irrigation",
        "sugar", "wheat", "rice", "pulses", "oilseed", "cotton",
        "rural demand", "agri export", "farm law", "farmer",
    ],
    "technology_digital": [
        "IT sector", "Indian IT", "SaaS", "cloud computing", "artificial intelligence",
        "data center", "5G", "telecom", "digital India", "cybersecurity",
        "blockchain", "cryptocurrency", "e-commerce", "deeptech", "IoT",
        "machine learning", "generative AI", "open source", "digital public infrastructure",
        "ONDC", "UPI", "API economy", "software export", "IT services",
        "TRAI", "spectrum", "broadband", "digital payment", "digital lending",
        "India stack", "Aadhaar", "DigiLocker", "CoWin", "GeM",
    ],
    "policy_regulation": [
        "SEBI", "RBI", "regulation", "compliance", "reform", "amendment",
        "ordinance", "Parliament", "Lok Sabha", "Rajya Sabha", "notification",
        "circular", "guidelines", "NCLT", "insolvency", "IBC", "bankruptcy",
        "arbitration", "antitrust", "CCI", "competition commission", "data protection",
        "DPDP", "MCA", "Ministry of Corporate Affairs", "Ministry of Finance",
        "CBDT", "CBIC", "DGCA", "TRAI", "IRDAI", "PFRDA", "pension regulator",
        "company law", "securities law", "takeover code", "listing norms",
    ],
    "employment_labour": [
        "employment", "unemployment", "job market", "hiring", "layoff",
        "gig economy", "labour reform", "wage", "salary hike", "skill development",
        "apprenticeship", "H1B", "talent shortage", "attrition", "mass recruitment",
        "Indian workforce", "labour code", "minimum wage", "EPFO", "PF",
        "employee provident fund", "job creation", "campus placement",
        "IT hiring", "tech layoff", "reskilling", "NEP", "National Education Policy",
    ],
    "healthcare_pharma": [
        "pharma", "pharmaceutical", "drug", "medicine", "hospital", "healthcare",
        "biotech", "biosimilar", "clinical trial", "FDA", "CDSCO", "API",
        "active pharmaceutical ingredient", "generic drug", "vaccine", "diagnostics",
        "medical device", "health insurance", "telemedicine", "digital health",
        "Ayushman Bharat", "PMJAY", "Apollo Hospitals", "Fortis", "Max Healthcare",
        "Sun Pharma", "Dr Reddy", "Cipla", "Lupin", "Biocon", "Natco Pharma",
        "pharma export", "drug pricing", "NLEM", "clinical research", "CRO",
        "nutraceutical", "wellness", "medical tourism", "healthcare startup",
    ],
    "chemicals_materials": [
        "specialty chemicals", "agrochemical", "petrochemical", "dye", "pigment",
        "polymer", "plastic", "rubber", "adhesive", "paint", "coating",
        "surfactant", "catalyst", "solvent", "resin", "fluorochemical",
        "Aarti Industries", "Deepak Nitrite", "SRF", "Vinati Organics", "UPL",
        "PI Industries", "Navin Fluorine", "BASF India", "chemical export",
        "China plus one", "chemical park", "PCPIR", "green chemistry",
    ],
    "logistics_supply_chain": [
        "logistics", "supply chain", "warehouse", "cold chain", "freight",
        "shipping", "container", "port", "cargo", "last mile delivery",
        "third party logistics", "3PL", "fleet management", "trucking",
        "Delhivery", "Blue Dart", "Gati", "TCI", "Allcargo", "Snowman",
        "e-commerce logistics", "Shiprocket", "courier", "express delivery",
        "supply chain disruption", "logistics park", "multimodal", "DFC",
    ],
    "auto_ev": [
        "automobile", "auto sales", "car", "SUV", "EV", "electric vehicle",
        "electric scooter", "electric bus", "EV charging", "battery",
        "lithium ion", "auto component", "OEM", "Maruti", "Tata Motors",
        "Hyundai India", "Mahindra", "Hero", "Bajaj Auto", "TVS",
        "Ather", "Ola Electric", "auto expo", "FAME", "PLI auto",
        "autonomous vehicle", "connected car", "two wheeler", "commercial vehicle",
    ],
    "textiles_apparel": [
        "textile", "garment", "apparel", "cotton", "yarn", "fabric",
        "fashion", "readymade", "denim", "silk", "jute", "wool",
        "textile export", "textile PLI", "Tirupur", "Surat", "Ludhiana",
        "spinning mill", "weaving", "dyeing", "processing",
        "Vardhman", "Raymond", "Arvind", "KPR Mill", "Welspun",
        "sustainable fashion", "technical textile", "home textile",
    ],
    "food_beverage": [
        "food processing", "food safety", "FSSAI", "packaged food",
        "dairy", "milk", "ice cream", "confectionery", "bakery",
        "meat processing", "seafood", "frozen food", "ready to eat",
        "beverage", "soft drink", "juice", "beer", "spirit", "wine",
        "organic food", "health food", "protein", "snack",
        "Nestle India", "Britannia", "Dabur", "ITC Foods", "Amul",
        "Godrej Agrovet", "Marico", "Tata Consumer", "Haldiram",
        "cold storage", "food park", "food export", "spice export",
    ],
    "esg_sustainability": [
        "ESG", "sustainability", "green bond", "carbon neutral", "net zero",
        "climate change", "pollution", "CSR", "corporate governance", "BRSR",
        "carbon tax", "emission", "plastic ban", "circular economy", "sustainable finance",
        "renewable", "solar", "wind", "green energy", "clean energy",
        "environment clearance", "pollution control", "waste management",
        "carbon credit", "green building", "GRIHA", "LEED", "water recycling",
    ],
    "cement_construction": [
        "cement", "construction", "ready mix concrete", "building material",
        "UltraTech", "Ambuja", "ACC", "Shree Cement", "Dalmia Bharat",
        "JK Cement", "Ramco Cement", "India Cements", "Star Cement",
        "housing construction", "commercial construction", "infrastructure project",
        "sand", "aggregate", "steel rebar", "TMT bar", "tile", "sanitaryware",
    ],
    "mining_metals": [
        "mining", "mineral", "iron ore", "coal mining", "bauxite", "copper",
        "zinc", "lead", "gold mining", "limestone", "manganese",
        "Coal India", "NMDC", "Vedanta", "Hindustan Zinc", "NALCO",
        "SAIL", "Tata Steel", "JSW Steel", "Hindalco", "MOIL",
        "mineral auction", "mining lease", "MMDR Act", "mine safety",
    ],
    "key_entities": [
        "Adani", "Ambani", "Tata", "Reliance", "Infosys", "TCS", "Wipro",
        "HDFC", "ICICI", "SBI", "LIC", "Bajaj", "Mahindra", "Larsen Toubro",
        "L&T", "Vedanta", "JSW", "Hindalco", "Bharti Airtel", "Jio", "Paytm",
        "Zomato", "Swiggy", "NITI Aayog", "DPIIT", "Atmanirbhar Bharat",
        "Startup India", "Ola", "PhonePe", "Razorpay", "CRED", "Zerodha", "Groww",
        "Kotak", "Axis Bank", "IndusInd", "Bandhan", "PNB", "Bank of Baroda",
        "Sun Pharma", "Dr Reddy", "Cipla", "Lupin", "Biocon", "Divis Labs",
        "Maruti", "Tata Motors", "M&M", "Hero", "Bajaj Auto", "TVS",
        "Asian Paints", "HUL", "Nestle India", "Britannia", "Dabur", "ITC",
        "Coal India", "Power Grid", "GAIL", "BPCL", "HPCL", "IOC",
        "DLF", "Godrej Properties", "Prestige", "Brigade", "Sobha",
        "Nykaa", "Meesho", "Flipkart", "Amazon India", "Mumbai", "Delhi", "Bengaluru",
    ],
}

# Flattened set for fast matching (lowercased)
ALL_KEYWORDS: set[str] = set()
for _group in KEYWORDS.values():
    for _kw in _group:
        ALL_KEYWORDS.add(_kw.lower())

RSS_FEEDS: dict[str, str] = {
    # --- Economic Times ---
    "ET Economy": "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms",
    "ET Markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "ET Industry": "https://economictimes.indiatimes.com/industry/rssfeeds/13352306.cms",
    "ET Companies": "https://economictimes.indiatimes.com/news/company/rssfeeds/2143429.cms",
    "ET Finance": "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "ET Policy": "https://economictimes.indiatimes.com/news/economy/policy/rssfeeds/1373401.cms",
    "ET Indicators": "https://economictimes.indiatimes.com/news/economy/indicators/rssfeeds/1373402.cms",
    
    # --- Livemint ---
    "Mint Economy": "https://www.livemint.com/rss/economy",
    "Mint Companies": "https://www.livemint.com/rss/companies",
    "Mint Markets": "https://www.livemint.com/rss/markets",
    "Mint Industry": "https://www.livemint.com/rss/industry",
    "Mint Money": "https://www.livemint.com/rss/money",
    "Mint Technology": "https://www.livemint.com/rss/technology",
    
    # --- Business Standard (403 blocked — removed) ---
    
    # --- Moneycontrol ---
    "MC Business": "https://www.moneycontrol.com/rss/business.xml",
    "MC Economy": "https://www.moneycontrol.com/rss/economy.xml",
    "MC Markets": "https://www.moneycontrol.com/rss/marketreports.xml",
    "MC MF": "https://www.moneycontrol.com/rss/mutualfunds.xml",
    
    # --- NDTV ---
    "NDTV Business": "https://feeds.feedburner.com/ndtvprofit-latest",
    # NDTV Economy 404 — removed
    
    # --- The Hindu Business Line ---
    "TH BL Economy": "https://www.thehindubusinessline.com/economy/feeder/default.rss",
    "TH BL Markets": "https://www.thehindubusinessline.com/markets/feeder/default.rss",
    "TH BL Companies": "https://www.thehindubusinessline.com/companies/feeder/default.rss",
    
    # --- Additional India-targeted feeds (task-specific: business, economy, sectors) ---
    # --- Firstpost (403 blocked — removed) ---
    "ToI Business": "https://timesofindia.indiatimes.com/rssfeeds/1898055.cms",
    "ToI India Business": "https://timesofindia.indiatimes.com/rssfeeds/1221656.cms",
    "MC Stocks": "https://www.moneycontrol.com/rss/latestnews.xml",
    "ET Auto": "https://economictimes.indiatimes.com/industry/auto/rssfeeds/4149969.cms",
    "ET Tech": "https://economictimes.indiatimes.com/technology/rssfeeds/13357510.cms",
    
    # --- Google News India Business ---
    "Google News IN Business": "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx6TVdZU0FtVnVHZ0pKVGlnQVAB?hl=en-IN&gl=IN&ceid=IN:en",

    # --- ET Sector Verticals (from email-agent — fills pharma, telecom, realty gaps) ---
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

    # --- Startup / VC ---
    "Inc42":            "https://inc42.com/feed/",
    "YourStory":        "https://yourstory.com/feed",

    # --- Government ---
    "PIB India":        "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3",
}

# Google News keyword search feeds — India-only (gl=IN, ceid=IN:en)
_GN_SEARCH_QUERIES = [
    "India+defence+sector", "India+IPO+listing", "India+FDI+investment",
    "India+startup+funding", "India+free+trade+agreement",
    "India+manufacturing+PLI", "India+infrastructure+project",
    "India+renewable+energy", "India+banking+NPA",
    "India+stock+market+Sensex+Nifty", "India+GDP+growth",
    "India+fiscal+deficit+budget", "India+export+import+tariff",
    "India+real+estate+housing", "India+agriculture+MSP",
    "India+semiconductor+electronics", "India+EV+electric+vehicle",
    "India+fintech+UPI+digital", "India+pharma+healthcare",
    "RBI+monetary+policy+rate", "India+mutual+fund+SIP",
    "India+unicorn+funding", "India+QIP+OFS+capital",
    "India+defence+export+HAL", "India+green+hydrogen+renewable",
    "India+textile+PLI+export", "India+food+processing+FDI",
    "India+logistics+warehouse", "India+data+center+cloud",
    "India+insurance+IRDAI", "India+NCLT+IBC+insolvency",
    "India+railway+DFC+freight", "India+port+Sagarmala",
    "India+cement+steel+demand", "India+auto+sales+EV",
    "India+IT+software+export", "India+agri+export+MSP",
    "India+power+discom+NTPC", "India+petrol+diesel+price",
    # Healthcare & Pharma
    "India+pharma+drug+manufacturing",
    "India+hospital+healthcare+expansion",
    "India+medical+device+diagnostic",
    "India+biotech+biosimilar+clinical",
    # Chemicals & Materials
    "India+specialty+chemicals+export",
    "India+chemical+manufacturing+PLI",
    "India+petrochemical+polymer+plastic",
    # Logistics & Supply Chain
    "India+logistics+warehouse+cold+chain",
    "India+shipping+port+freight+container",
    "India+ecommerce+delivery+logistics",
    # Auto & EV
    "India+electric+vehicle+EV+charging",
    "India+automobile+sales+production",
    "India+auto+component+export",
    # Textiles & Apparel
    "India+textile+garment+export",
    "India+cotton+yarn+fabric+mill",
    # Food & Beverage
    "India+food+processing+dairy+FMCG",
    "India+packaged+food+beverage+company",
    # Startups & Funding
    "India+startup+SaaS+funding",
    "India+unicorn+venture+capital+Series",
    "India+D2C+brand+ecommerce+startup",
    # Telecom & Digital
    "India+telecom+5G+spectrum",
    "India+data+center+cloud+computing",
    "India+cybersecurity+digital+India",
    # Retail & Consumer
    "India+retail+FMCG+consumer+goods",
    "India+quick+commerce+Zepto+Blinkit",
    # Construction & Cement
    "India+cement+construction+housing",
    "India+real+estate+builder+RERA",
    # Mining & Metals
    "India+steel+production+export",
    "India+mining+coal+iron+ore",
    # Insurance & Financial Services
    "India+insurance+IRDAI+life+health",
    "India+NBFC+microfinance+lending",
]

GOOGLE_NEWS_KEYWORD_FEEDS: dict[str, str] = {}
for _q in _GN_SEARCH_QUERIES:
    _label = f"GN: {_q.replace('+', ' ')[:40]}"
    GOOGLE_NEWS_KEYWORD_FEEDS[_label] = (
        f"https://news.google.com/rss/search?q={_q}+when:5d&hl=en-IN&gl=IN&ceid=IN:en"
    )


def get_keywords() -> dict[str, list[str]]:
    return KEYWORDS


def get_all_keywords() -> set[str]:
    return ALL_KEYWORDS


def get_rss_feeds() -> dict[str, str]:
    return RSS_FEEDS


def get_google_news_feeds() -> dict[str, str]:
    return GOOGLE_NEWS_KEYWORD_FEEDS


# ---------------------------------------------------------------------------
# Region-aware getters — use these in the pipeline instead of the bare ones
# above so that switching REGION=africa just works.
# ---------------------------------------------------------------------------

def get_region_keywords() -> dict[str, list[str]]:
    from backend.regions import load_region
    return load_region(get_settings().region).get_keywords()


def get_region_all_keywords() -> set[str]:
    from backend.regions import load_region
    return load_region(get_settings().region).get_all_keywords()


def get_region_rss_feeds() -> dict[str, str]:
    from backend.regions import load_region
    return load_region(get_settings().region).get_rss_feeds()


def get_region_google_news_feeds() -> dict[str, str]:
    from backend.regions import load_region
    return load_region(get_settings().region).get_google_news_feeds()


def get_region_industry_list() -> list[str]:
    from backend.regions import load_region
    mod = load_region(get_settings().region)
    return getattr(mod, "INDUSTRY_LIST", INDUSTRY_LIST)


def generate_industry_keywords(target_industries: list[dict]) -> set[str]:
    """LLM generates search keywords for user's target industries.

    Returns dynamic keywords merged with any matching hardcoded ones.
    Falls back to ALL hardcoded keywords if LLM fails or no industries given.
    """
    region_all_keywords = get_region_all_keywords()

    if not target_industries:
        return region_all_keywords

    industry_names = [
        i.get("display_name", i.get("name", ""))
        for i in target_industries if i.get("display_name") or i.get("name")
    ]
    if not industry_names:
        return region_all_keywords

    from backend.cache import cache_key, cached_get, cached_set, TTL_LLM

    settings = get_settings()
    key = cache_key("industry_keywords_v2", settings.region, sorted(industry_names))
    cached = cached_get(key)
    if cached is not None:
        return set(cached)

    if not settings.openai_api_key:
        return region_all_keywords

    try:
        import json
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.model_email,
            response_format={"type": "json_object"},
            messages=[{
                "role": "user",
                "content": f"""Generate 30-50 specific search keywords for monitoring news about these industries in {settings.country_name}: {industry_names}
Include: company types, product categories, regulatory bodies, key terms, trade terms, technology terms.
Return JSON: {{"keywords": ["keyword1", "keyword2", ...]}}""",
            }],
            temperature=0.3,
            max_tokens=500,
        )
        llm_keywords = json.loads(resp.choices[0].message.content).get("keywords", [])
    except Exception:
        return region_all_keywords

    # Merge with matching hardcoded keywords
    relevant_hardcoded = {
        kw for kw in region_all_keywords
        if any(ind.lower() in kw.lower() for ind in industry_names)
    }
    result = {kw.lower() for kw in llm_keywords} | relevant_hardcoded
    cached_set(key, list(result), TTL_LLM)
    return result
