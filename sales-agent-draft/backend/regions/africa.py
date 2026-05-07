"""Africa region config — keywords, RSS feeds, and Google News queries.

Pan-continental coverage with depth in the three highest-signal English-language
markets: Nigeria, Kenya, South Africa. Secondary coverage: Ghana, Egypt, Ethiopia,
Rwanda, Tanzania, Uganda, Senegal, Côte d'Ivoire, Morocco.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# INDUSTRY LIST — Africa-relevant sectors for LLM output constraint
# ---------------------------------------------------------------------------

INDUSTRY_LIST: list[str] = [
    # ── Financial Services ──
    "Banking & Finance", "Mobile Money", "Fintech", "Insurance", "Microfinance",
    "Digital Payments", "Wealth Management", "Stock Broking", "Asset Management",
    "Credit Rating", "Payment Gateway", "Neobanking", "Lending Tech",
    "Remittances", "Agency Banking",

    # ── Technology & Telecoms ──
    "IT Services", "SaaS", "Cloud Computing", "Cybersecurity", "Semiconductors",
    "Data Centers", "AI & Machine Learning", "Drones & Robotics",
    "Blockchain", "IoT", "Gaming", "IT Consulting", "Edtech",
    "Telecom Infrastructure", "Mobile Networks", "Broadband",

    # ── Healthcare & Life Sciences ──
    "Pharma & Healthcare", "Medical Devices", "Biotech", "Hospitals", "Diagnostics",
    "Nutraceuticals", "Clinical Research", "Telemedicine", "Public Health",
    "Vaccine Manufacturing", "Health Insurance",

    # ── Manufacturing & Industrial ──
    "Manufacturing", "Automobile", "Auto Components", "EV",
    "Capital Goods", "Engineering", "Industrial Automation",
    "Packaging", "Construction Equipment",

    # ── Extractive Industries ──
    "Mining", "Gold Mining", "Copper Mining", "Lithium Mining", "Coal Mining",
    "Oil & Gas", "Oil Exploration", "LNG", "Refining & Petrochemicals",
    "Rare Earth Minerals", "Diamond Mining", "Cobalt & Battery Minerals",
    "Sand & Aggregates", "Marble & Granite",

    # ── Agriculture & Agro-processing ──
    "Agriculture", "Agritech", "Agro-processing", "Dairy & Fisheries",
    "Fertilizers & Pesticides", "Sugar", "Cocoa", "Coffee", "Tea",
    "Horticulture", "Seed Technology", "Farm Equipment", "Organic Farming",
    "Aquaculture", "Food & Grain Storage", "Tobacco", "Cotton & Textiles",
    "Flower & Cut Flowers Export", "Cassava & Staple Crops",

    # ── Energy ──
    "Energy", "Renewable Energy", "Solar", "Wind Power", "Hydropower",
    "Green Hydrogen", "Battery & Energy Storage", "Nuclear Energy",
    "EV Charging", "Power Distribution", "Off-Grid Energy", "Mini-Grid",
    "Biomass Energy",

    # ── Infrastructure & Logistics ──
    "Real Estate", "Infrastructure", "Logistics", "Ports & Shipping", "Warehousing",
    "Railways", "Aviation", "Cold Chain", "Road Construction", "Urban Planning",
    "Smart Cities", "Proptech", "Co-working", "Bridges & Tunnels",
    "Special Economic Zones",

    # ── Consumer & Retail ──
    "FMCG", "Retail", "E-commerce", "Food Processing", "Consumer Goods",
    "Quick Commerce", "Cosmetics & Personal Care", "D2C Brands",
    "Alcoholic Beverages", "Fast Food & QSR",

    # ── Materials & Chemicals ──
    "Steel & Metals", "Cement", "Chemicals", "Specialty Chemicals", "Textiles",
    "Paints & Coatings", "Ceramics & Glass", "Paper & Pulp",
    "Polymers & Plastics", "Petrochemicals", "Rubber",

    # ── Services ──
    "Media & Entertainment", "Education & Edtech", "Hospitality & Tourism",
    "Legal Services", "Consulting", "Staffing & HR",
    "Advertising & Marketing", "Facility Management", "Security Services",

    # ── Environment ──
    "Water Treatment", "Waste Management", "Environmental Services",
    "Recycling", "Carbon Credits", "ESG Consulting",

    # ── Defence & Public Sector ──
    "Defence", "Aerospace", "Government Services", "Development Finance",

    # ── Niche / Emerging ──
    "Space Tech", "Wearable Tech", "Insurtech", "Regtech", "Legaltech",
    "Healthtech", "Cleantech", "Vertical Farming",
]


# ---------------------------------------------------------------------------
# KEYWORDS — Africa-specific business & economy terms
# ---------------------------------------------------------------------------

KEYWORDS: dict[str, list[str]] = {
    "macro_economy": [
        "Africa GDP", "African economy", "inflation", "CPI", "fiscal deficit",
        "current account deficit", "trade deficit", "monetary policy", "interest rate",
        "forex reserves", "bond yield", "sovereign bond", "government borrowing",
        "fiscal policy", "tax reform", "VAT", "corporate tax", "privatization", "capex",
        "capital expenditure", "economic growth", "recession", "credit rating",
        "forex", "foreign exchange", "IMF program", "World Bank loan",
        "African Development Bank", "AfDB", "Eurobond", "debt restructuring",
        "currency devaluation", "naira", "cedi", "rand", "shilling", "birr",
        "kwanza", "franc CFA", "dirham Morocco", "pound Egypt",
        "remittances", "balance of payments", "AfCFTA", "African Continental Free Trade",
        "ECOWAS", "SADC", "EAC", "AU budget", "African Union",
    ],
    "markets_stocks": [
        "JSE", "Johannesburg Stock Exchange", "NSE Nigeria", "NSE Kenya",
        "Ghana Stock Exchange", "EGX", "Egyptian Exchange", "BRVM",
        "Casablanca Stock Exchange", "Nairobi Securities Exchange",
        "stock market Africa", "equity", "shares", "bull market", "bear market",
        "rally", "market crash", "correction", "FII", "market cap",
        "blue chip", "derivatives", "futures", "options", "ETF", "mutual fund",
        "portfolio", "dividend", "buyback", "stock listing", "AUM",
        "fund manager", "retail investor Africa",
    ],
    "ipo_listings": [
        "IPO Africa", "public offering", "listing", "oversubscribed",
        "JSE listing", "NSE listing", "rights issue", "delisting",
        "book building", "price band", "anchor investor", "listing gain",
        "issue size", "subscription", "stock exchange Africa",
        "capital markets Africa", "CMA Kenya", "SEC Nigeria", "FSCA",
    ],
    "funding_investment": [
        "Africa funding", "seed funding", "Series A", "Series B", "Series C",
        "venture capital", "VC Africa", "angel investor", "private equity Africa",
        "African startup", "startup", "valuation", "acquisition", "merger", "M&A",
        "FDI Africa", "foreign direct investment Africa", "PE fund",
        "growth capital", "bridge round", "strategic investment", "joint venture",
        "deal flow Africa", "term sheet", "due diligence",
        "DFI", "development finance institution", "IFC", "OPIC", "BII",
        "Africa50", "impact investment", "blended finance",
    ],
    "mobile_money_fintech": [
        "M-Pesa", "MTN Mobile Money", "Airtel Money", "Orange Money",
        "Flutterwave", "Paystack", "Wave", "Chipper Cash", "PalmPay",
        "Interswitch", "OPay", "MoMo", "mobile wallet", "mobile banking",
        "agent banking", "USSD banking", "digital lending Africa",
        "buy now pay later Africa", "API fintech", "open banking Africa",
        "remittance Africa", "cross-border payments Africa",
        "CBN digital", "Bank of Ghana digital", "SARB fintech",
        "Kenya fintech", "Nigeria fintech", "South Africa fintech",
        "neobank Africa", "crypto Africa", "stablecoin Africa",
    ],
    "banking_finance": [
        "banking Africa", "NBFC Africa", "NPA", "bad loans", "credit growth",
        "lending Africa", "insurance Africa", "microfinance Africa",
        "CBN", "Central Bank of Nigeria", "SARB", "South African Reserve Bank",
        "Central Bank of Kenya", "Bank of Ghana", "Reserve Bank of Zimbabwe",
        "capital adequacy", "net interest margin", "loan", "credit card Africa",
        "bank merger Africa", "deposit rate", "MCLR", "bank licence Africa",
        "small finance bank Africa", "cooperative bank Africa",
        "IRDAI", "life insurance Africa", "general insurance Africa",
        "Stanbic", "Standard Bank", "Absa", "FirstRand", "Nedbank",
        "Access Bank", "Zenith Bank", "GTBank", "UBA", "Equity Bank",
        "KCB Group", "Ecobank", "Attijariwafa", "CIH Bank",
    ],
    "oil_gas_energy": [
        "crude oil Africa", "natural gas Africa", "NNPC", "petroleum Nigeria",
        "refinery Africa", "oil production Nigeria", "Angola oil", "Libya oil",
        "renewable energy Africa", "solar Africa", "wind energy Africa",
        "green hydrogen Africa", "coal South Africa", "Eskom", "power generation Africa",
        "electricity Africa", "energy transition Africa", "battery Africa",
        "LNG Africa", "fuel price Africa", "biofuel Africa", "solar capacity Africa",
        "wind capacity Africa", "hydro power Africa", "off-grid Africa",
        "mini-grid Africa", "KPLC", "TANESCO", "ZESCO", "biomass Africa",
        "carbon credit Africa", "just transition Africa",
    ],
    "mining_extractives": [
        "mining Africa", "gold mining", "South Africa gold", "Ghana gold",
        "copper mining", "DRC copper", "Zambia copper", "Zambia mining",
        "lithium Africa", "Zimbabwe lithium", "cobalt DRC", "battery minerals",
        "rare earth Africa", "diamond mining", "Botswana diamonds",
        "iron ore Africa", "coal mining Mozambique", "titanium Africa",
        "manganese South Africa", "platinum South Africa", "palladium",
        "Anglo American", "Glencore Africa", "De Beers", "Gold Fields",
        "AngloGold Ashanti", "Sibanye-Stillwater", "African Rainbow Minerals",
        "Harmony Gold", "Impala Platinum", "Northam Platinum",
        "KGHM Zambia", "Ivanhoe Mines", "First Quantum",
        "mineral royalties", "mining licence Africa", "artisanal mining",
        "EITI Africa", "mining tax Africa",
    ],
    "agriculture_agro": [
        "agriculture Africa", "agro-processing Africa", "food security Africa",
        "cocoa", "Ghana cocoa", "Côte d'Ivoire cocoa", "coffee Ethiopia",
        "Kenya coffee", "Rwanda coffee", "tea Kenya", "sugar Africa",
        "cotton Africa", "tobacco Africa", "cassava Africa", "maize Africa",
        "wheat Africa", "rice Africa", "horticulture Africa",
        "flower export Kenya", "avocado Kenya", "agritech Africa",
        "fertilizer Africa", "irrigation Africa", "cold chain Africa",
        "food processing Africa", "grain storage Africa",
        "Olam Africa", "Louis Dreyfus Africa", "WFP Africa",
        "AGRA", "African Development Bank agriculture", "smallholder farmer",
        "climate agriculture Africa", "precision farming Africa",
    ],
    "telecom_digital": [
        "MTN", "Safaricom", "Airtel Africa", "Vodacom", "Orange Africa",
        "Econet", "Telkom South Africa", "Glo Nigeria", "9mobile",
        "5G Africa", "spectrum Africa", "broadband Africa", "fibre Africa",
        "data center Africa", "cloud computing Africa",
        "digital economy Africa", "internet penetration Africa",
        "GSMA Africa", "e-commerce Africa", "digital transformation Africa",
        "AI Africa", "artificial intelligence Africa", "startup tech Africa",
        "Silicon Savannah", "Lagos tech", "Cape Town tech", "Nairobi tech hub",
        "Kigali tech", "Accra tech", "Cairo tech", "Tunis tech",
        "BRCK", "Andela", "Jumia", "Konga", "Takealot", "Cellulant",
    ],
    "trade_commerce": [
        "AfCFTA", "African Continental Free Trade Area", "export Africa",
        "import Africa", "trade surplus Africa", "free trade agreement Africa",
        "WTO Africa", "customs duty Africa", "tariff Africa",
        "anti-dumping Africa", "bilateral trade Africa", "trade policy Africa",
        "foreign trade Africa", "merchandise export Africa", "trade balance Africa",
        "AGOA", "EBA", "EU-Africa trade", "China Africa trade",
        "port Africa", "Mombasa port", "Durban port", "Lagos port",
        "Dar es Salaam port", "Djibouti port", "Tangier port",
        "TIPA", "trade mission Africa", "export incentive Africa",
    ],
    "real_estate_infra": [
        "real estate Africa", "property Africa", "housing Africa",
        "affordable housing Africa", "commercial real estate Africa",
        "REIT Africa", "infrastructure Africa", "highway Africa",
        "metro rail Africa", "smart city Africa", "logistics Africa",
        "warehouse Africa", "port Africa", "airport Africa",
        "railway Africa", "road construction Africa",
        "PPP Africa", "public private partnership Africa",
        "Nairobi expressway", "Lagos rail", "Addis rail",
        "Belt and Road Africa", "corridor Africa",
    ],
    "policy_regulation": [
        "SARB", "CBN", "regulation Africa", "compliance Africa",
        "reform Africa", "amendment Africa", "Parliament Africa",
        "notification Africa", "circular Africa", "guidelines Africa",
        "insolvency Africa", "bankruptcy Africa", "arbitration Africa",
        "antitrust Africa", "competition commission Africa",
        "data protection Africa", "POPIA", "Nigeria Data Protection",
        "Kenya Data Protection", "SEC Nigeria", "CMA Kenya", "FSCA",
        "NCA Ghana", "FCA Mauritius", "COMESA competition",
        "company law Africa", "securities law Africa",
    ],
    "employment_labour": [
        "employment Africa", "unemployment Africa", "job market Africa",
        "hiring Africa", "layoff Africa", "gig economy Africa",
        "labour reform Africa", "wage Africa", "skill development Africa",
        "talent Africa", "tech talent Africa", "diaspora Africa",
        "youth employment Africa", "TVET Africa", "apprenticeship Africa",
        "minimum wage South Africa", "NMW", "labour court Africa",
        "strike Africa", "union Africa", "job creation Africa",
    ],
    "healthcare_pharma": [
        "pharma Africa", "pharmaceutical Africa", "drug Africa", "medicine Africa",
        "hospital Africa", "healthcare Africa", "biotech Africa",
        "clinical trial Africa", "FDA Africa", "NAFDAC", "SAHPRA",
        "generic drug Africa", "vaccine Africa", "diagnostics Africa",
        "medical device Africa", "health insurance Africa", "telemedicine Africa",
        "digital health Africa", "universal health coverage Africa",
        "malaria", "HIV Africa", "tuberculosis Africa", "NTD",
        "Aspen Pharmacare", "Cipla Quality Chemical", "Shelys", "mPharma",
        "LifeBank", "Helium Health", "health startup Africa",
    ],
    "key_entities": [
        "Dangote", "Aliko Dangote", "Naspers", "Prosus", "MTN Group",
        "Safaricom", "Equity Bank", "KCB", "Standard Bank", "FirstRand",
        "Absa", "Nedbank", "Access Bank", "Zenith Bank", "GTBank", "UBA",
        "Ecobank", "Old Mutual", "Sanlam", "Discovery", "Vodacom",
        "Airtel Africa", "Jumia", "Flutterwave", "Paystack", "Wave",
        "OPay", "PalmPay", "Interswitch", "Andela", "Chipper Cash",
        "AngloGold Ashanti", "Gold Fields", "Sibanye-Stillwater",
        "Impala Platinum", "Anglo American", "De Beers", "Glencore",
        "Shell Nigeria", "TotalEnergies Africa", "Eskom", "Sasol",
        "Ethiopian Airlines", "Kenya Airways", "South African Airways",
        "Olam", "Tiger Brands", "AVI", "RCL Foods", "Shoprite", "Pick n Pay",
        "Woolworths South Africa", "SPAR Africa", "Massmart",
        "African Development Bank", "AfDB", "IFC Africa", "CDC Group",
        "NITI Aayog Africa", "AU Commission",
        "Lagos", "Nairobi", "Johannesburg", "Cairo", "Accra", "Addis Ababa",
        "Kigali", "Dar es Salaam", "Kampala", "Dakar", "Casablanca",
        "Abidjan", "Luanda", "Lusaka", "Harare", "Maputo",
    ],
    "esg_sustainability": [
        "ESG Africa", "sustainability Africa", "green bond Africa",
        "carbon neutral Africa", "net zero Africa", "climate change Africa",
        "pollution Africa", "CSR Africa", "corporate governance Africa",
        "carbon tax Africa", "emission Africa", "plastic ban Africa",
        "circular economy Africa", "sustainable finance Africa",
        "renewable Africa", "solar Africa", "wind Africa",
        "green energy Africa", "clean energy Africa",
        "environment clearance Africa", "pollution control Africa",
        "waste management Africa", "carbon credit Africa",
        "green building Africa", "water recycling Africa",
        "just transition", "climate finance Africa", "JETP",
    ],
    "startup_vc": [
        "Africa startup", "African startup", "Lagos startup", "Nairobi startup",
        "Cape Town startup", "Cairo startup", "Accra startup", "Kigali startup",
        "Africa venture capital", "Africa VC", "Africa seed round",
        "Africa Series A", "Africa Series B", "Africa unicorn",
        "TechCabal", "Disrupt Africa", "WeeTracker", "Partech Africa",
        "Ventures Platform", "Future Africa", "Catalyst Fund",
        "Novastar Ventures", "4DX Ventures", "Kepple Africa",
        "Africa tech funding", "African tech ecosystem",
        "Y Combinator Africa", "Techstars Africa",
    ],
}

# Flattened set for fast matching
ALL_KEYWORDS: set[str] = set()
for _group in KEYWORDS.values():
    for _kw in _group:
        ALL_KEYWORDS.add(_kw.lower())


# ---------------------------------------------------------------------------
# RSS FEEDS — Pan-African English-language business news
# ---------------------------------------------------------------------------

RSS_FEEDS: dict[str, str] = {
    # ── Pan-African broad (verified working) ──
    "AllAfrica Business":       "https://allafrica.com/tools/headlines/rdf/business/headlines.rdf",
    "BBC Africa":               "https://feeds.bbci.co.uk/news/world/africa/rss.xml",
    "Africanews EN":            "https://www.africanews.com/feed/rss",
    "African Business":         "https://african.business/feed",
    "The Africa Report":        "https://www.theafricareport.com/feed/",
    "Africa News GN":           "https://news.google.com/rss/search?q=(Africa+OR+Nigeria+OR+Kenya+OR+%22South+Africa%22+OR+Ethiopia)+when:2d&hl=en-US&gl=US&ceid=US:en",
    "Sahel GN":                 "https://news.google.com/rss/search?q=(Sahel+OR+Mali+OR+Niger+OR+%22Burkina+Faso%22+OR+ECOWAS)+when:3d&hl=en-US&gl=US&ceid=US:en",

    # ── Pan-African Tech & Startups (verified) ──
    "TechCabal":                "https://techcabal.com/feed/",
    "Disrupt Africa":           "https://disrupt-africa.com/feed/",
    "WeeTracker":               "https://weetracker.com/feed/",
    "Africa Startups GN":       "https://news.google.com/rss/search?q=Africa+startup+funding+OR+%22African+startup%22+when:7d&hl=en-US&gl=US&ceid=US:en",
    "Africa Tech GN":           "https://news.google.com/rss/search?q=(Flutterwave+OR+Paystack+OR+Jumia+OR+Andela+OR+%22Africa+startup%22)+when:7d&hl=en-US&gl=US&ceid=US:en",

    # ── Pan-African Commodities & Mining (verified) ──
    "Mining.com":               "https://www.mining.com/feed/",
    "Africa Mining GN":         "https://news.google.com/rss/search?q=(lithium+OR+%22rare+earth%22+OR+cobalt+OR+mining+Africa)+when:3d&hl=en-US&gl=US&ceid=US:en",

    # ── Nigeria (verified working) ──
    "BusinessDay Nigeria":      "https://businessday.ng/feed/",
    "Nairametrics":             "https://nairametrics.com/feed/",
    "Premium Times":            "https://www.premiumtimesng.com/feed",
    "Vanguard Nigeria":         "https://www.vanguardngr.com/feed/",
    "Channels TV":              "https://www.channelstv.com/feed/",
    "Daily Trust":              "https://dailytrust.com/feed/",
    "ThisDay":                  "https://www.thisdaylive.com/feed",
    "Punch Nigeria":            "https://punchng.com/feed/",

    # ── Kenya / East Africa (verified working) ──
    "Capital Business Kenya":   "https://www.capitalfm.co.ke/business/feed/",
    "TechMoran":                "https://techmoran.com/feed/",
    "East Africa GN":           "https://news.google.com/rss/search?q=East+Africa+business+economy+when:3d&hl=en-KE&gl=KE&ceid=KE:en",

    # ── South Africa (verified working) ──
    "News24 SA":                "https://feeds.news24.com/articles/news24/TopStories/rss",
    "Moneyweb":                 "https://www.moneyweb.co.za/feed/",
    "TechCentral SA":           "https://techcentral.co.za/feed/",
    "Daily Maverick GN":        "https://news.google.com/rss/search?q=site:dailymaverick.co.za+when:3d&hl=en-ZA&gl=ZA&ceid=ZA:en",

    # ── Ghana (verified working) ──
    "Joy Business Ghana":       "https://www.myjoyonline.com/category/business/feed/",
    "B&FT Ghana":               "https://thebftonline.com/feed/",

    # ── Egypt & North Africa (GN replacements — direct feeds unreliable) ──
    "Morocco GN":               "https://news.google.com/rss/search?q=Morocco+business+economy+Casablanca+when:3d&hl=en-US&gl=US&ceid=US:en",
    "Egypt GN":                 "https://news.google.com/rss/search?q=Egypt+business+economy+Cairo+EGX+when:3d&hl=en-US&gl=US&ceid=US:en",

    # ── Ethiopia / Horn of Africa ──
    "The Reporter Ethiopia":    "https://www.thereporterethiopia.com/feed/",
    "Ethiopia GN":              "https://news.google.com/rss/search?q=Ethiopia+business+economy+investment+when:3d&hl=en-US&gl=US&ceid=US:en",

    # ── Rwanda / Great Lakes (GN — direct feed broken) ──
    "Rwanda GN":                "https://news.google.com/rss/search?q=Rwanda+business+economy+Kigali+when:3d&hl=en-US&gl=US&ceid=US:en",

    # ── Tanzania / Uganda (GN — direct feeds broken) ──
    "Tanzania GN":              "https://news.google.com/rss/search?q=Tanzania+business+economy+Dar+when:3d&hl=en-US&gl=US&ceid=US:en",
    "Uganda GN":                "https://news.google.com/rss/search?q=Uganda+business+economy+Kampala+when:3d&hl=en-US&gl=US&ceid=US:en",

    # ── West Africa Francophone (verified) ──
    "Financial Afrik":          "https://www.financialafrik.com/feed/",
    "West Africa GN":           "https://news.google.com/rss/search?q=West+Africa+business+ECOWAS+Abidjan+Dakar+when:3d&hl=en-US&gl=US&ceid=US:en",

    # ── Google News regional business topic feeds (verified) ──
    "Google News ZA Business": (
        "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx6TVdZU0FtVnVHZ0pKVGlnQVAB"
        "?hl=en-ZA&gl=ZA&ceid=ZA:en"
    ),
    "Google News NG Business": (
        "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx6TVdZU0FtVnVHZ0pOVGlnQVAB"
        "?hl=en-NG&gl=NG&ceid=NG:en"
    ),
    "Google News KE Business": (
        "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx6TVdZU0FtVnVHZ0pMVGlnQVAB"
        "?hl=en-KE&gl=KE&ceid=KE:en"
    ),
}


# ---------------------------------------------------------------------------
# GOOGLE NEWS KEYWORD SEARCH FEEDS
# Rotates across ZA/NG/KE country params to maximise regional coverage.
# ---------------------------------------------------------------------------

_GN_SEARCH_QUERIES: list[tuple[str, str]] = [
    # (query, gl/ceid country)

    # ── Pan-African macro ──
    ("Africa+FDI+investment+foreign", "ZA"),
    ("Africa+GDP+economic+growth", "ZA"),
    ("Africa+startup+funding+venture", "ZA"),
    ("AfCFTA+trade+Africa", "ZA"),
    ("Africa+fintech+mobile+money", "NG"),
    ("Africa+infrastructure+project", "ZA"),
    ("Africa+renewable+energy+solar", "ZA"),
    ("Africa+debt+Eurobond+IMF", "ZA"),
    ("Africa+digital+economy+tech", "NG"),
    ("Africa+climate+finance+carbon", "ZA"),

    # ── Nigeria ──
    ("Nigeria+CBN+monetary+policy", "NG"),
    ("Nigeria+NSE+stock+market+listing", "NG"),
    ("Nigeria+oil+gas+NNPC+production", "NG"),
    ("Nigeria+fintech+Flutterwave+Paystack", "NG"),
    ("Nigeria+startup+funding+Series", "NG"),
    ("Nigeria+manufacturing+industry", "NG"),
    ("Nigeria+agriculture+food", "NG"),
    ("Nigeria+telecoms+MTN+Airtel", "NG"),
    ("Nigeria+real+estate+housing", "NG"),
    ("Nigeria+power+electricity+reform", "NG"),
    ("Nigeria+naira+forex+devaluation", "NG"),
    ("Nigeria+Dangote+cement+refinery", "NG"),

    # ── Kenya / East Africa ──
    ("Kenya+NSE+listing+capital+markets", "KE"),
    ("Kenya+CBK+monetary+policy", "KE"),
    ("Kenya+M-Pesa+Safaricom+fintech", "KE"),
    ("Kenya+startup+funding+tech", "KE"),
    ("Kenya+agriculture+tea+horticulture", "KE"),
    ("Kenya+infrastructure+SGR+expressway", "KE"),
    ("Kenya+energy+geothermal+solar", "KE"),
    ("Kenya+manufacturing+industry", "KE"),
    ("East+Africa+trade+EAC+corridor", "KE"),
    ("Rwanda+tech+investment+kigali", "KE"),
    ("Ethiopia+investment+industry+park", "KE"),
    ("Tanzania+mining+gold+investment", "KE"),

    # ── South Africa ──
    ("South+Africa+JSE+stock+market", "ZA"),
    ("South+Africa+SARB+interest+rate", "ZA"),
    ("South+Africa+mining+gold+platinum", "ZA"),
    ("South+Africa+Eskom+energy+loadshedding", "ZA"),
    ("South+Africa+fintech+startup+funding", "ZA"),
    ("South+Africa+FDI+investment", "ZA"),
    ("South+Africa+retail+consumer+goods", "ZA"),
    ("South+Africa+real+estate+property", "ZA"),
    ("South+Africa+manufacturing+industry", "ZA"),
    ("South+Africa+telecoms+Vodacom+MTN", "ZA"),
    ("South+Africa+agriculture+export", "ZA"),
    ("South+Africa+automotive+EV", "ZA"),

    # ── Ghana ──
    ("Ghana+stock+exchange+GSE+listing", "GH"),
    ("Ghana+Bank+of+Ghana+policy", "GH"),
    ("Ghana+cocoa+export+COCOBOD", "GH"),
    ("Ghana+gold+mining+AngloGold", "GH"),
    ("Ghana+fintech+mobile+money", "GH"),
    ("Ghana+startup+Accra+tech", "GH"),

    # ── Egypt / North Africa ──
    ("Egypt+EGX+stock+market", "EG"),
    ("Egypt+CBE+interest+rate", "EG"),
    ("Egypt+FDI+investment+industry", "EG"),
    ("Morocco+investment+FDI+Casablanca", "MA"),
    ("North+Africa+infrastructure+energy", "EG"),

    # ── Sector: Mining & Extractives ──
    ("Africa+mining+lithium+cobalt+DRC", "ZA"),
    ("Africa+gold+mining+production", "ZA"),
    ("Africa+copper+mining+Zambia+DRC", "ZA"),
    ("Africa+oil+gas+Angola+Nigeria", "NG"),
    ("Africa+rare+earth+minerals+battery", "ZA"),

    # ── Sector: Agriculture ──
    ("Africa+cocoa+coffee+agro+processing", "GH"),
    ("Africa+food+security+agriculture", "KE"),
    ("Africa+agritech+farming+startup", "KE"),

    # ── Sector: Telecom & Digital ──
    ("Africa+5G+telecom+spectrum", "ZA"),
    ("Africa+data+center+cloud", "ZA"),
    ("Africa+ecommerce+Jumia+digital", "NG"),

    # ── Sector: Energy ──
    ("Africa+solar+off-grid+mini-grid", "KE"),
    ("Africa+hydropower+dam+energy", "ZA"),
    ("Africa+green+hydrogen+export", "ZA"),

    # ── Sector: Healthcare ──
    ("Africa+pharma+healthcare+startup", "NG"),
    ("Africa+vaccine+manufacturing+AVMA", "ZA"),
    ("Africa+health+insurance+fintech", "NG"),

    # ── Algeria ──
    ("Algeria+economy+investment+FDI", "DZ"),
    ("Algeria+industry+manufacturing+Algiers", "DZ"),
    ("Algeria+startup+tech+funding", "DZ"),

    # ── Angola ──
    ("Angola+oil+gas+investment+Luanda", "AO"),
    ("Angola+economy+business+FDI", "AO"),

    # ── Cameroon ──
    ("Cameroon+economy+business+Douala", "CM"),
    ("Cameroon+industry+manufacturing", "CM"),

    # ── Côte d'Ivoire ──
    ("Ivory+Coast+economy+Abidjan+business", "CI"),
    ("Cote+Ivoire+investment+startup", "CI"),

    # ── DRC ──
    ("DRC+Congo+mining+investment+Kinshasa", "CD"),
    ("Congo+economy+business+cobalt", "CD"),

    # ── Tunisia ──
    ("Tunisia+economy+business+Tunis", "TN"),
    ("Tunisia+startup+tech+investment", "TN"),

    # ── Senegal ──
    ("Senegal+economy+Dakar+investment", "SN"),
    ("Senegal+startup+tech+West+Africa", "SN"),

    # ── Libya ──
    ("Libya+economy+business+Tripoli", "LY"),
    ("Libya+investment+oil+reconstruction", "LY"),

    # ── Sudan ──
    ("Sudan+economy+business+Khartoum", "SD"),

    # ── Mali ──
    ("Mali+economy+business+Bamako", "ML"),
    ("Mali+mining+gold+investment", "ML"),

    # ── Mauritius ──
    ("Mauritius+economy+business+Port+Louis", "MU"),
    ("Mauritius+fintech+startup+investment", "MU"),
    ("Mauritius+manufacturing+industry", "MU"),
]

GOOGLE_NEWS_KEYWORD_FEEDS: dict[str, str] = {}
for _q, _gl in _GN_SEARCH_QUERIES:
    _label = f"GN-AF: {_q.replace('+', ' ')[:45]}"
    _ceid_map = {
        "ZA": "ZA:en", "NG": "NG:en", "KE": "KE:en",
        "GH": "GH:en", "EG": "EG:en", "MA": "MA:en",
        "ET": "ET:en", "TZ": "TZ:en", "UG": "UG:en",
        "RW": "RW:en", "ZM": "ZM:en", "MZ": "MZ:en",
        "BW": "BW:en", "SN": "SN:fr", "TN": "TN:fr",
        "CM": "CM:en", "CD": "CD:fr", "CI": "CI:fr",
        "DZ": "DZ:fr", "AO": "AO:pt", "ML": "ML:fr",
        "MU": "MU:en", "LY": "LY:en", "SD": "SD:en",
        "ZW": "ZW:en",
    }
    _ceid = _ceid_map.get(_gl, "ZA:en")
    GOOGLE_NEWS_KEYWORD_FEEDS[_label] = (
        f"https://news.google.com/rss/search?q={_q}+when:5d"
        f"&hl=en-{_gl}&gl={_gl}&ceid={_ceid}"
    )


def get_keywords() -> dict[str, list[str]]:
    return KEYWORDS


def get_all_keywords() -> set[str]:
    return ALL_KEYWORDS


def get_rss_feeds() -> dict[str, str]:
    return RSS_FEEDS


def get_google_news_feeds() -> dict[str, str]:
    return GOOGLE_NEWS_KEYWORD_FEEDS
