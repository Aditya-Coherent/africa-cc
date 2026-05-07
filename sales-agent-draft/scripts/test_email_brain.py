"""Quick harness to exercise the rewired email brain with mock data.

Usage:
    # from repo root, with OPENAI_API_KEY in env or .env
    python -m scripts.test_email_brain

Bypasses scraping / Apollo — feeds the per-stakeholder LLM call directly so
you can eyeball the 4-block (A/B/C/D) email structure the new prompt enforces.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Allow running as a plain script
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.email.brain import (
    _llm_generate_context,
    _llm_generate_single_email,
    load_products,
)

# ── Mock inputs ─────────────────────────────────────────────────────────────
USER_COMPANY = "Coherent Market Insights"
USER_SENDER  = "Aditya Jha"

# Mock a target company with realistic recent signals embedded in a profile.
TARGET_COMPANY = "Tata Motors"
TARGET_INDUSTRY = "Automotive / EV"

COMPANY_BLOCK = """
[google_news]
- Tata Motors Q3 FY25 results: EV volumes grew 28% YoY, PV margins compressed to 6.1% amid aggressive discounting by MG and BYD entering the Indian market (Reuters, Feb 2025).
- Tata Motors announced a ₹18,000 crore capex plan for FY26 focused on EV platform Avinya and battery cell localisation at the Sanand gigafactory (Economic Times, Jan 2025).
- Group CFO commented on Q3 earnings call that working-capital discipline and commodity hedging remain the top priorities given steel and lithium price volatility.
- JLR reported a 19% YoY revenue rise but warned of softer China demand; parent Tata Motors exploring a demerger of CV and PV businesses approved by board in March 2024.

[screener]
- Revenue FY24: ₹4.37 lakh crore. EBITDA margin 13.3%. Net debt reduced by ₹20,000 cr over FY23-FY24.
- Promoter holding: 46.4%. FII holding increased to 19.2% in Q3 FY25.

[yfinance officers]
- Natarajan Chandrasekaran — Chairman
- P. B. Balaji — Group CFO
- Shailesh Chandra — MD, Tata Motors Passenger Vehicles and Tata Passenger Electric Mobility
- Vivek Srivatsa — Chief Commercial Officer, Tata Passenger Electric Mobility

[tofler]
- Director details match yfinance; entity status active; last AGM Aug 2024.
"""

PRODUCTS = load_products([
    {
        "name": "Competitive Intelligence",
        "value_prop": "Continuous monitoring of competitor moves (pricing, launches, capacity, M&A) with weekly briefs.",
        "target_roles": ["CEO", "Strategy Head", "MD", "CMO"],
        "relevant_event_types": ["new entrant", "price war", "product launch", "capacity expansion"],
    },
    {
        "name": "Procurement Intelligence",
        "value_prop": "Category-level supplier intel, price benchmarks and alternative-source maps for direct/indirect spend.",
        "target_roles": ["CFO", "CPO", "Procurement Head", "COO"],
        "relevant_event_types": ["commodity volatility", "supplier consolidation", "localisation"],
    },
    {
        "name": "Market Intelligence",
        "value_prop": "Market sizing, segmentation and 5-year forecasts at SKU / sub-segment granularity.",
        "target_roles": ["CEO", "Strategy Head", "Business Head"],
        "relevant_event_types": ["capex plan", "new market entry", "demerger"],
    },
])

# Two personas to show tone variation
STAKEHOLDERS = [
    {"name": "P. B. Balaji", "role": "Group CFO", "recipient_email": "", "source": "yfinance"},
    {"name": "Shailesh Chandra", "role": "MD, Passenger Vehicles & Electric Mobility", "source": "yfinance"},
]


def main() -> int:
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        # Try loading backend config / .env
        try:
            from backend.config import get_settings
            api_key = get_settings().openai_api_key or ""
        except Exception:
            pass
    if not api_key:
        print("ERROR: OPENAI_API_KEY not set (env or .env).")
        return 1

    print(f"── Context step: {TARGET_COMPANY} ──")
    ctx = _llm_generate_context(
        company_name=TARGET_COMPANY,
        target_industry=TARGET_INDUSTRY,
        company_block=COMPANY_BLOCK,
        user_company=USER_COMPANY,
        api_key=api_key,
    )
    understanding = ctx.get("company_understanding", "")
    signals = ctx.get("tagged_signals", []) or []
    print(understanding)
    print(f"\nTagged signals ({len(signals)}):")
    for s in signals:
        print(f"  • [{','.join(s.get('event_types', []))}] {s.get('signal_summary','')}")
    print()

    for sh in STAKEHOLDERS:
        print("=" * 78)
        print(f"EMAIL → {sh['name']} ({sh['role']})")
        print("=" * 78)
        email = _llm_generate_single_email(
            company_name=TARGET_COMPANY,
            target_industry=TARGET_INDUSTRY,
            company_block=COMPANY_BLOCK,
            company_understanding=understanding,
            tagged_signals=signals,
            stakeholder=sh,
            products=PRODUCTS,
            user_company=USER_COMPANY,
            api_key=api_key,
            user_sender_name=USER_SENDER,
        )
        print(f"\nPersona domain: {email.get('persona_domain','')}")
        print(f"Top matches:")
        for mp in (email.get("matched_products") or [])[:3]:
            print(f"  • {mp.get('product')} — score {mp.get('score')} "
                  f"(role {mp.get('role_fit')}, event {mp.get('event_fit')}, vp {mp.get('value_prop_fit')})")
        print(f"\nLinkage: {email.get('linkage','')}")
        print(f"\nSubject: {email.get('subject','')}")
        print()
        print(email.get("body", ""))
        print()
        print(f"cited_signals: {json.dumps(email.get('cited_signals', []), ensure_ascii=False)}")
        print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
