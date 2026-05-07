"""Personalized email generation engine.

4-layer personalization: trigger event → role-specific pain → sender service → low-friction CTA.
Generates emails for ALL leads using async parallel calls.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


def _get_model() -> str:
    from backend.config import get_settings
    return get_settings().model_email

# ── Role-Pain Mapping ──

ROLE_PAIN_MAP: dict[str, dict[str, str]] = {
    "CEO":            {"focus": "revenue and market position",    "pain": "competitive displacement",    "style": "strategic, max 80 words"},
    "MD":             {"focus": "revenue and market position",    "pain": "competitive displacement",    "style": "strategic, max 80 words"},
    "Managing Director": {"focus": "revenue and market position", "pain": "competitive displacement",    "style": "strategic, max 80 words"},
    "CFO":            {"focus": "financial exposure and margins", "pain": "cost escalation and risk",    "style": "numbers-driven, max 100 words"},
    "COO":            {"focus": "operational efficiency",         "pain": "process disruption",           "style": "practical, max 100 words"},
    "CTO":            {"focus": "scalability and tech debt",      "pain": "architecture limitations",     "style": "technical peer, max 120 words"},
    "VP Engineering": {"focus": "engineering velocity",           "pain": "build vs buy decisions",       "style": "technical peer, max 120 words"},
    "VP Sales":       {"focus": "pipeline and quota",             "pain": "deal velocity",                "style": "metrics-driven, max 100 words"},
    "CMO":            {"focus": "CAC and attribution",            "pain": "campaign ROI",                 "style": "metrics-driven, max 100 words"},
    "Procurement":    {"focus": "supply chain, vendor risk",      "pain": "cost and compliance",          "style": "practical, max 100 words"},
    "default":        {"focus": "business impact",                "pain": "operational challenge",        "style": "consultative, max 100 words"},
}

BANNED_PHRASES = [
    "hope this finds you well", "i wanted to reach out", "synergy",
    "leverage", "just checking in", "leading provider", "game-changer",
    "touch base", "circle back", "low-hanging fruit", "paradigm",
    "best-in-class", "thought leader",
]

# ── Framework Templates ──

FRAMEWORKS: dict[str, str] = {
    "TRIGGER_INSIGHT": (
        "Structure: Cite the trigger event → share a non-obvious observation about what it means "
        "for their role → bridge to how sender can help → end with a question about their priority."
    ),
    "PAS": (
        "Structure: Name a specific problem they face due to this trend → agitate by showing "
        "the cost of inaction → present sender's solution as the bridge → end with a question."
    ),
    "BAB": (
        "Structure: Describe their current situation (Before) → paint the better state (After) → "
        "show how sender bridges the gap → end with a question."
    ),
    "AIDA": (
        "Structure: Open with an attention-grabbing fact → build interest with relevance to their role → "
        "create desire by showing the outcome → call to action as a question."
    ),
    "THREE_WHY": (
        "Structure: Cite the trend → explain why it affects their industry → explain why that matters "
        "for their specific role → present sender's insight → end with a question."
    ),
}


def select_framework(lead_type: str, mode: str) -> str:
    """Deterministic framework selection based on lead type and pipeline mode."""
    if mode == "company_first":
        return "BAB"
    if mode == "product_first":
        return "AIDA"
    if lead_type == "opportunity":
        return "TRIGGER_INSIGHT"
    if lead_type == "risk":
        return "PAS"
    if lead_type == "intelligence":
        return "THREE_WHY"
    return "TRIGGER_INSIGHT"


def _match_role(role: str) -> dict[str, str]:
    """Find the best matching role-pain entry."""
    role_upper = role.upper().strip()
    for key, val in ROLE_PAIN_MAP.items():
        if key == "default":
            continue
        if key.upper() in role_upper or role_upper in key.upper():
            return val
    return ROLE_PAIN_MAP["default"]


def build_email_prompt(
    lead: dict,
    trend: dict | None,
    profile: dict,
    mode: str,
) -> str:
    """Build the full email generation prompt with all 4 personalization layers."""
    contact_name = lead.get("contact_name", "")
    contact_role = lead.get("contact_role", "")
    company_name = lead.get("company_name", "")
    company_desc = lead.get("company_description", "")[:200]
    company_news = lead.get("company_news", [])
    trend_title = lead.get("trend_title", "")
    trigger_event = lead.get("trigger_event", "")[:200]
    pain_point = lead.get("pain_point", "")
    lead_type = lead.get("lead_type", "opportunity")
    reason = lead.get("reason_relevant", "")

    service_pitch  = lead.get("service_pitch", "")
    causal_chain   = lead.get("causal_chain", [])
    buying_signals = lead.get("buying_signals", "")
    trigger_type   = lead.get("trigger_type", "")

    role_info = _match_role(contact_role)
    framework = select_framework(lead_type, mode)
    framework_desc = FRAMEWORKS[framework]

    # Outreach tone from contact seniority (set by lead_generator)
    tone = lead.get("_outreach_tone", "consultative")
    tone_instruction = {
        "executive": "Write at C-suite level: strategic, brief (max 80 words), focus on market position and revenue impact.",
        "consultative": "Write as a knowledgeable peer: show insight, moderate length (max 100 words), focus on solving a specific challenge.",
        "professional": "Write formally and respectfully: concise (max 90 words), focus on operational value and quick wins.",
    }.get(tone, "Write as a consultative peer, max 100 words.")

    # Sender info from profile
    sender_company = profile.get("own_company", "our company")
    sender_products = profile.get("own_products", [])
    sender_name = profile.get("user_name", "")

    # Product matching: use matched product if available, else fall back to service_pitch or generic
    matched_product = lead.get("_matched_product")
    if matched_product and isinstance(matched_product, dict):
        prod_name = matched_product.get("name", "")
        prod_desc = matched_product.get("description", "")[:100]
        prod_diff = matched_product.get("differentiators", [])
        prod_pain = matched_product.get("pain_points_solved", [])
        product_line = prod_name
        product_detail = (
            f"\n- MATCHED PRODUCT: {prod_name}"
            f"\n- What it does: {prod_desc}"
            f"\n- Key differentiators: {', '.join(prod_diff[:3])}" if prod_diff else ""
        )
        if prod_pain:
            product_detail += f"\n- Problems it solves: {', '.join(prod_pain[:3])}"
        product_detail += "\n- IMPORTANT: Pitch ONLY this product. Do not mention other products."
    elif service_pitch:
        product_line = service_pitch
        product_detail = ""
    elif sender_products:
        parts = []
        for p in sender_products[:2]:
            if isinstance(p, dict):
                name = p.get("name", "")
                feat = p.get("features") or p.get("description", "")
                parts.append(f"{name} ({feat[:60]})" if feat else name)
            else:
                parts.append(str(p))
        product_line = "; ".join(p for p in parts if p)
        product_detail = ""
    else:
        product_line = "our services"
        product_detail = ""

    # News context — separate positive/neutral from negative headlines
    _NEGATIVE_SIGNALS = [
        "crash", "drop", "fall", "decline", "loss", "losses", "plunge", "plummet",
        "slump", "tumble", "sink", "worst", "downturn", "layoff", "fired", "slash",
        "cut", "default", "fraud", "scam", "scandal", "probe", "investigation",
        "penalty", "fine", "lawsuit", "debt", "bankrupt", "insolvency", "nclt",
        "52-week low", "all-time low", "downgrade", "sell rating", "underperform",
    ]
    news_text = ""
    if company_news:
        positive_news = []
        negative_news = []
        for n in (company_news if isinstance(company_news[0], dict) else [{"title": str(x)} for x in company_news]):
            title_raw = n.get("title", "") if isinstance(n, dict) else str(n)
            title_lower = title_raw.lower()
            if any(neg in title_lower for neg in _NEGATIVE_SIGNALS):
                negative_news.append(title_raw)
            else:
                positive_news.append(title_raw)

        if positive_news:
            # Lead with positive news
            news_text = "; ".join(positive_news[:2])
        elif negative_news:
            # Only negative news — reframe with empathetic tone instruction
            news_text = (
                f"(Company is facing headwinds: {negative_news[0][:80]}. "
                f"IMPORTANT: Do NOT mention the negative event directly. Instead, "
                f"frame your outreach around helping them navigate a transitional period "
                f"or strengthening operations during market shifts. Show empathy, not awareness of bad news.)"
            )

    # Trend context
    trend_summary = ""
    if trend:
        trend_summary = trend.get("summary", "")[:200]

    # Enrichment context
    chain_text = ""
    if causal_chain:
        chain_text = f"\n- Impact chain: {' → '.join(str(s)[:60] for s in causal_chain[:3])}"
    trigger_type_text = f"\n- Signal type: {trigger_type}" if trigger_type else ""
    signals_text = f"\n- In-market signal: {buying_signals[:150]}" if buying_signals else ""

    # Mode-specific instruction
    mode_instruction = {
        "company_first": "Focus: this company's specific recent trigger (the event in TRIGGER). Show you know their exact situation.",
        "product_first": "Focus: how your product directly solves the buyer's named pain. Lead with use case fit.",
        "industry_first": "Focus: the macro market signal and its specific downstream impact on their sector.",
    }.get(mode, "")

    return f"""ROLE: Elite B2B outreach copywriter. Never sound like AI.

STRUCTURE (follow this exact flow):
1. "Hello {{first_name}}," — always use their first name
2. WHY I'M REACHING OUT — 1-2 sentences showing you researched their company. Reference a specific recent event (news, order, expansion, funding) about THEIR company. Never start with "I" or "My name is".
3. WHAT I NOTICED — 1 sentence connecting their situation to a market trend or challenge specific to their role.
4. PRODUCT BRIDGE — 1 sentence introducing the specific product/service by NAME. Example: "Our [Product Name] helps companies like yours [specific outcome]." You MUST mention the product name from the SENDER section.
5. VALUE BULLETS — 3-4 short bullet points of OUTCOMES (not features) they get from this specific product. Use bullet format: "- Outcome 1"
6. CTA — One low-effort ask. Examples: "Would a quick overview be useful?", "Want me to share how this applies to {{company}}?", "Interested in seeing a sample?" — NOT a meeting request.
7. Sign off: "Best regards,\\n{{sender_name}}\\n{{sender_company}}"

RULES:
- {role_info['style']}
- TONE: {tone_instruction}
- 60-120 words total (excluding greeting and sign-off)
- Bullet points ONLY in the value section (step 5)
- Every email must mention {company_name} by name at least once
- Every email must mention the PRODUCT NAME from the SENDER section at least once
- Reference at least one SPECIFIC fact from their recent news
{f'- FOCUS: {mode_instruction}' if mode_instruction else ''}
BANNED: {', '.join(f'"{p}"' for p in BANNED_PHRASES[:8])}

PROSPECT:
- {contact_name or 'Decision Maker'}, {contact_role or 'Executive'} at {company_name}
- Company: {company_desc or 'N/A'}
- Recent news: {news_text or 'N/A'}
- Role focus: {role_info['focus']} | Pain: {role_info['pain']}{signals_text}

TRIGGER:
- {trend_title}: {trend_summary or trigger_event}{trigger_type_text}{chain_text}
- Specific pain: {pain_point or reason}

SENDER:
- {sender_company}: {product_line}{product_detail}
- Sender: {sender_name or 'Our team'}

OUTPUT JSON: {{"subject_line": "max 8 words, specific to {company_name}", "opening_line": "the WHY I'M REACHING OUT sentence (step 2)", "email_body": "the COMPLETE email including Hello greeting, all 7 steps, and sign-off. MUST name the product."}}"""


_BAD_OPENING = re.compile(
    r'^(However|Although|While|But|Furthermore|Additionally|Moreover|Nevertheless)[,\s]',
    re.IGNORECASE,
)


def validate_email(subject: str, body: str, company_name: str) -> list[str]:
    """Validate email quality. Returns list of issues (empty = pass)."""
    issues: list[str] = []
    words = body.split()
    word_count = len(words)

    if word_count < 30:
        issues.append(f"Too short ({word_count} words, need 30+)")
    if word_count > 150:
        issues.append(f"Too long ({word_count} words, max 150)")

    body_lower = body.lower()
    for phrase in BANNED_PHRASES:
        if phrase in body_lower:
            issues.append(f"Banned phrase: '{phrase}'")

    if body.strip().startswith("I ") or body.strip().startswith("I'"):
        issues.append("Email starts with 'I' — should start about recipient")

    if _BAD_OPENING.match(body.strip()):
        issues.append("Email opens with a conjunction — rewrite to start about recipient")

    # Word-level company name check — normalizes apostrophes/punctuation before comparing
    clean_name = company_name.strip("[]() ")
    if clean_name and len(clean_name) > 3:
        _SKIP = {"limited", "industries", "laboratories", "services", "technologies", "solutions"}
        normalized_body = re.sub(r"[^a-z0-9\s]", "", body_lower)
        significant_words = [
            w for w in re.sub(r"[^a-z0-9\s]", "", clean_name.lower()).split()
            if len(w) > 3 and w not in _SKIP
        ]
        if significant_words and not any(w in normalized_body for w in significant_words):
            issues.append("Company name not mentioned")

    if "?" not in body:
        issues.append("No CTA question found")

    # Personalization check: email should reference something specific, not be generic
    generic_signals = [
        "your company", "your organization", "your business",
        "companies like yours", "businesses like yours",
        "in your industry", "in today's market",
    ]
    generic_count = sum(1 for g in generic_signals if g in body_lower)
    if generic_count >= 2:
        issues.append("Email is too generic — needs specific references to the company")

    # Subject line check
    if subject and len(subject.split()) > 10:
        issues.append("Subject line too long (max 10 words)")
    if subject and subject == subject.upper() and len(subject) > 5:
        issues.append("Subject line is ALL CAPS")

    return issues


async def generate_emails_for_leads(
    leads: list[dict],
    trends: list[dict],
    user_profile: dict,
    mode: str,
    openai_api_key: str,
    max_parallel: int = 10,
    max_leads: int = 0,  # 0 = no cap
) -> list[dict]:
    """Generate personalized emails for all leads using async parallel GPT calls."""
    if not openai_api_key:
        logger.warning("No OpenAI key; skipping email generation")
        return leads

    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=openai_api_key)
    sem = asyncio.Semaphore(max_parallel)

    # Build trend lookup
    trend_lookup: dict[str, dict] = {}
    for t in trends:
        trend_lookup[t.get("title", "")] = t

    async def _call_gpt(prompt: str, company_name: str) -> dict:
        """Call GPT with validate+retry. Returns {subject_line, opening_line, email_body}."""
        resp = await client.chat.completions.create(
            model=_get_model(),
            messages=[
                {"role": "system", "content": "Return valid JSON only. No markdown."},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.6,
            max_tokens=400,
        )
        raw_content = resp.choices[0].message.content or ""
        if not raw_content.strip():
            logger.warning("Email LLM returned empty response for %s", company_name)
            return {"_error": "LLM returned empty response", "subject_line": "", "email_body": ""}
        try:
            result = json.loads(raw_content)
        except json.JSONDecodeError as e:
            logger.error("Email LLM returned invalid JSON for %s: %s", company_name, e)
            return {"_error": f"Invalid JSON: {e}", "subject_line": "", "email_body": ""}
        subject = result.get("subject_line", "")
        body = result.get("email_body", "")

        issues = validate_email(subject, body, company_name)
        if issues:
            retry_prompt = prompt + f"\n\nPREVIOUS ATTEMPT HAD ISSUES: {'; '.join(issues)}\nFix ALL of these and regenerate."
            resp2 = await client.chat.completions.create(
                model=_get_model(),
                messages=[
                    {"role": "system", "content": "Return valid JSON only. No markdown."},
                    {"role": "user", "content": retry_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0.5,
                max_tokens=400,
            )
            try:
                result2 = json.loads(resp2.choices[0].message.content or "{}")
            except json.JSONDecodeError:
                logger.warning("Email retry returned invalid JSON for %s", company_name)
                result2 = {}
            subject2 = result2.get("subject_line", "")
            body2 = result2.get("email_body", "")
            retry_issues = validate_email(subject2, body2, company_name)
            if body2 and len(retry_issues) == 0:
                # Retry fixed everything — use it
                result["subject_line"], result["email_body"] = subject2, body2
            elif body2 and len(retry_issues) < len(issues):
                # Retry improved but didn't fix all — use it but log
                logger.warning("Email for %s still has issues after retry: %s", company_name, retry_issues)
                result["subject_line"], result["email_body"] = subject2, body2
                result["_validation_issues"] = retry_issues

        return result

    async def gen_one(lead: dict) -> None:
        # Skip leads that already have good emails
        if lead.get("email_body") and len(lead.get("email_body", "").split()) > 30:
            return

        async with sem:
            trend = trend_lookup.get(lead.get("trend_title", ""))
            prompt = build_email_prompt(lead, trend, user_profile, mode)
            try:
                result = await _call_gpt(prompt, lead.get("company_name", ""))
                subject = result.get("subject_line", "")
                body = result.get("email_body", "")
                opening = result.get("opening_line", "")

                if subject:
                    lead["email_subject"] = subject
                if body:
                    lead["email_body"] = body
                if opening:
                    lead["opening_line"] = opening

                # Assign email to primary contact only — others get flagged for per-role generation
                primary_role = lead.get("contact_role", "")
                for person in lead.get("_people", []):
                    if person.get("outreach_body"):
                        continue
                    person_role = person.get("role", "")
                    if not person_role or person_role.upper() == primary_role.upper():
                        # Same role as primary — use same email
                        person["outreach_subject"] = subject
                        person["outreach_body"] = body
                    else:
                        # Different role — flag for per-role generation, no fallback copy
                        person.setdefault("outreach_subject", "")
                        person.setdefault("outreach_body", "")
                        person["_needs_email"] = True

            except Exception as e:
                logger.warning(f"Email gen failed for {lead.get('company_name', '?')}: {e}")

    async def gen_person(lead: dict, person: dict) -> None:
        """Generate a role-specific email for a secondary contact with a different role."""
        person.setdefault("outreach_subject", "")
        person.setdefault("outreach_body", "")
        synthetic = {**lead,
                     "contact_name": person.get("person_name", ""),
                     "contact_role": person.get("role", ""),
                     "_outreach_tone": person.get("outreach_tone", "consultative")}
        async with sem:
            trend = trend_lookup.get(lead.get("trend_title", ""))
            prompt = build_email_prompt(synthetic, trend, user_profile, mode)
            try:
                result = await _call_gpt(prompt, lead.get("company_name", ""))
                person["outreach_subject"] = result.get("subject_line", person["outreach_subject"])
                person["outreach_body"] = result.get("email_body", person["outreach_body"])
                person.pop("_needs_email", None)
            except Exception as e:
                logger.warning(f"Per-contact email failed for {person.get('person_name', '?')}: {e}")

    # Generate for all leads (or up to max_leads if set)
    target = leads if not max_leads else leads[:max_leads]
    tasks = [gen_one(lead) for lead in target]
    await asyncio.gather(*tasks, return_exceptions=True)

    # Second pass: role-specific emails for flagged secondary contacts
    person_tasks = [
        gen_person(lead, person)
        for lead in target
        for person in lead.get("_people", [])
        if person.get("_needs_email")
    ]
    if person_tasks:
        await asyncio.gather(*person_tasks, return_exceptions=True)

    generated = sum(1 for l in leads if l.get("email_body") and len(l.get("email_body", "").split()) > 20)
    logger.info(f"Generated personalized emails for {generated}/{len(leads)} leads")
    return leads
