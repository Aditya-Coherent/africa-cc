"""Regen emails — each company gets its own asyncio.run() call."""
import os, json, asyncio, sys
from dotenv import load_dotenv; load_dotenv()
import psycopg2; from psycopg2.extras import RealDictCursor

def p(s): sys.stdout.buffer.write((str(s)+'\n').encode('utf-8','replace')); sys.stdout.flush()

# ── Load profile ──────────────────────────────────────────────────────────────
conn = psycopg2.connect(os.getenv('DATABASE_URL'), cursor_factory=RealDictCursor)
cur = conn.cursor()
cur.execute("SELECT profile_json FROM user_profiles WHERE user_name='Aditya' ORDER BY updated_at DESC LIMIT 1")
pj = cur.fetchone()['profile_json']
pj = pj if isinstance(pj, dict) else json.loads(pj)
PRODUCTS = pj.get('own_products', [])
SENDER = (pj.get('email_config') or {}).get('from_name') or pj.get('user_name') or 'Aditya'
USER_CO = pj.get('own_company', 'Tashikka Trade Fair')
ICP = [t.strip() for persona in pj.get('icp_personas', [])
       for t in str(persona.get('title', '')).split(',') if t.strip()]
p(f'Profile: {SENDER} | {USER_CO} | {len(PRODUCTS)} products | {len(ICP)} ICP titles')

# ── Companies needing emails ──────────────────────────────────────────────────
cur.execute("""
    SELECT company_name, industry, domain, deep_research_json
    FROM saved_companies
    WHERE deep_research_json IS NOT NULL
    AND (
        generated_emails_json IS NULL
        OR NOT EXISTS (
            SELECT 1 FROM jsonb_array_elements(generated_emails_json::jsonb->'emails') e
            WHERE TRIM(e->>'recipient_email') != ''
        )
    )
    ORDER BY company_name
""")
COMPANIES = [dict(r) for r in cur.fetchall()]
conn.close()
p(f'Companies to regen: {len(COMPANIES)}')

# ── Per-company async runner ──────────────────────────────────────────────────
async def generate(name, industry, sources, md, icp, scraped):
    from backend.email.brain import run_email_brain
    return await run_email_brain(
        company_name=name, target_industry=industry,
        user_products=PRODUCTS, user_company=USER_CO, user_sender_name=SENDER,
        deep_research_data=sources if sources else {},
        report_markdown=md, icp_persona_titles=icp,
        scraped_contact_emails=scraped,
    )

# ── Main loop — one asyncio.run per company ───────────────────────────────────
total = len(COMPANIES)
for i, row in enumerate(COMPANIES):
    name = row['company_name']
    industry = row['industry'] or ''
    domain = row['domain'] or ''
    p(f'[{i+1}/{total}] {name}')

    try:
        dr = json.loads(row['deep_research_json'])
        md = dr.get('report_markdown', '')
        sources = dr.get('sources_data') or {}

        if not md or 'Report generation failed' in md or len(md) < 100:
            p(f'  skip — bad report (len={len(md)})')
            continue

        # Hunter domain search
        scraped = []
        if domain:
            try:
                from backend.cache import cached_hunter_domain_search
                h = cached_hunter_domain_search(domain, limit=10)
                scraped = [x['email'] for x in h if x.get('email')]
                if scraped: p(f'  Hunter: {len(scraped)} emails from {domain}')
            except Exception as he: p(f'  Hunter err: {he}')

        # Generate emails
        result = asyncio.run(generate(name, industry, sources, md, ICP, scraped))
        emails = result.get('emails', [])

        if not emails:
            p(f'  0 emails — {result.get("error", "no stakeholders")}')
            continue

        with_body = sum(1 for e in emails if len((e.get('body') or '').strip()) > 20)
        with_addr = sum(1 for e in emails if (e.get('recipient_email') or '').strip())
        hunter_ct = sum(1 for e in emails if e.get('_email_source') in ('hunter','hunter_fallback','scraped'))

        # Persist — always write since regen is the authoritative source
        # (it has Hunter emails, autochain doesn't)
        import psycopg2 as _pg
        _c = _pg.connect(os.getenv('DATABASE_URL'))
        _c.cursor().execute(
            "UPDATE saved_companies SET generated_emails_json = %s WHERE company_name = %s",
            (json.dumps(result), name)
        )
        _c.commit(); _c.close()
        p(f'  {len(emails)} emails | body={with_body} addr={with_addr} hunter={hunter_ct}')

    except Exception as ex:
        p(f'  ERROR: {type(ex).__name__}: {str(ex)[:200]}')

# ── Final stats ───────────────────────────────────────────────────────────────
c3 = psycopg2.connect(os.getenv('DATABASE_URL'), cursor_factory=RealDictCursor)
cur3 = c3.cursor()
cur3.execute('SELECT COUNT(*) as c FROM saved_companies WHERE generated_emails_json IS NOT NULL')
e = cur3.fetchone()['c']
cur3.execute("SELECT COUNT(*) as c FROM saved_companies WHERE generated_emails_json IS NOT NULL AND EXISTS(SELECT 1 FROM jsonb_array_elements(generated_emails_json::jsonb->'emails') e WHERE TRIM(e->>'recipient_email')!='')")
a = cur3.fetchone()['c']
c3.close()
p(f'\nDone: emailed={e} with_addr={a}')
