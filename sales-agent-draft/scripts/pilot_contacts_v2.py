"""Pilot v2: New waterfall on 5 companies — max 5 Apollo credits."""
import sys, json, os, time, requests

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

hunter_key = os.getenv("HUNTER_API_KEY", "")
apollo_key = os.getenv("APOLLO_API_KEY", "")

print("=" * 110)
print("PILOT v2: 5 companies, new waterfall (Apollo -> domain -> Hunter)")
print(f"  Apollo key: {'SET' if apollo_key else 'MISSING'}")
print(f"  Hunter key: {'SET' if hunter_key else 'MISSING'}")
print(f"  Budget: max 5 Apollo credits")
print("=" * 110)

# 5 companies: 1 large, 2 mid-sized, 2 SME/niche — from our 1623 list
test_companies = [
    "Snowman Logistics",       # mid-sized, cold chain
    "Ather Energy",            # mid-sized, EV
    "Data Patterns",           # mid-sized, defence electronics
    "Ninjacart",               # startup, agritech
    "Vikram Solar",            # mid-sized, renewable
]

apollo_credits_used = 0


def apollo_people_search(company_name, limit=5):
    """Apollo free people search. Returns contacts + org domain."""
    global apollo_credits_used
    if not apollo_key:
        print(f"    [Apollo] No key")
        return [], ""
    try:
        resp = requests.post(
            "https://api.apollo.io/api/v1/mixed_people/api_search",
            json={
                "api_key": apollo_key,
                "q_organization_name": company_name,
                "page": 1,
                "per_page": limit,
                "person_seniorities": ["owner", "founder", "c_suite", "partner", "vp", "head", "director"],
            },
            timeout=15,
        )
        apollo_credits_used += 1
        data = resp.json()

        # Extract org domain from first person's organization
        org_domain = ""
        contacts = []
        for p in data.get("people", []):
            name = p.get("name") or ""
            if not name:
                first = (p.get("first_name") or "").strip()
                last = (p.get("last_name") or "").strip()
                name = f"{first} {last}".strip()
            if not name:
                continue

            # Get org domain
            org = p.get("organization") or {}
            if isinstance(org, dict) and not org_domain:
                org_domain = org.get("primary_domain", "") or org.get("website_url", "")
                if org_domain and org_domain.startswith("http"):
                    from urllib.parse import urlparse
                    org_domain = urlparse(org_domain).netloc.replace("www.", "")

            contacts.append({
                "name": name,
                "title": (p.get("title") or "").strip(),
                "email": p.get("email") or "",
                "email_status": (p.get("email_status") or "").lower(),
                "linkedin": p.get("linkedin_url") or "",
                "first_name": (p.get("first_name") or "").strip(),
                "last_name": (p.get("last_name") or "").strip(),
            })

        print(f"    [Apollo] {len(contacts)} people, org_domain={org_domain or 'none'}")
        return contacts, org_domain
    except Exception as ex:
        print(f"    [Apollo] Error: {ex}")
        return [], ""


def hunter_domain_search(domain, limit=3):
    """Hunter domain search — get contacts + email pattern."""
    if not hunter_key or not domain:
        return [], ""
    try:
        resp = requests.get("https://api.hunter.io/v2/domain-search", params={
            "domain": domain, "api_key": hunter_key, "limit": limit,
            "type": "personal", "seniority": "executive,senior",
            "department": "executive,it,finance,sales",
        }, timeout=15)
        data = resp.json().get("data", {})
        pattern = data.get("pattern", "")
        contacts = []
        for e in data.get("emails", []):
            first = (e.get("first_name") or "").strip()
            last = (e.get("last_name") or "").strip()
            if first or last:
                contacts.append({
                    "name": f"{first} {last}".strip(),
                    "title": e.get("position", ""),
                    "email": e.get("value", ""),
                    "confidence": e.get("confidence", 0),
                    "verified": (e.get("verification") or {}).get("status") == "valid",
                })
        print(f"    [Hunter domain] {len(contacts)} contacts, pattern={pattern or 'none'}")
        return contacts, pattern
    except Exception as ex:
        print(f"    [Hunter domain] Error: {ex}")
        return [], ""


def hunter_email_finder(domain, first_name, last_name):
    """Hunter email finder — find email for a specific person."""
    if not hunter_key or not domain or not first_name or not last_name:
        return "", 0
    try:
        resp = requests.get("https://api.hunter.io/v2/email-finder", params={
            "domain": domain,
            "first_name": first_name,
            "last_name": last_name,
            "api_key": hunter_key,
        }, timeout=15)
        data = resp.json().get("data", {})
        email = data.get("email", "")
        score = data.get("score", 0)
        if email:
            print(f"    [Hunter finder] Found: {email} (score={score})")
        return email, score
    except:
        return "", 0


def guess_domain(name):
    slug = name.lower().strip()
    for w in ["limited", "ltd", "pvt", "inc", "india", "technologies", "tech", "private"]:
        slug = slug.replace(w, "")
    slug = slug.replace(" ", "").replace(".", "").replace(",", "").replace("&", "").strip()
    return f"{slug}.com" if slug else ""


# ═══════════════════════════════════════════════════════════════
# RUN NEW WATERFALL
# ═══════════════════════════════════════════════════════════════
results = {}

for company_name in test_companies:
    print(f"\n{'='*80}")
    print(f"  {company_name}")
    print(f"{'='*80}")

    # Step 1: Apollo people search (1 credit)
    apollo_contacts, org_domain = apollo_people_search(company_name)

    # Step 2: Get domain — Apollo org > guess
    domain = org_domain or guess_domain(company_name)
    print(f"    [Domain] {domain}")

    # Step 3: Hunter domain search — get pattern + any direct contacts
    hunter_contacts, pattern = hunter_domain_search(domain)

    # Step 4: Enrich Apollo contacts with Hunter email finder
    final_contacts = []

    # First add any Hunter direct contacts (already have emails)
    for hc in hunter_contacts:
        final_contacts.append({
            "name": hc["name"],
            "title": hc["title"],
            "email": hc["email"],
            "confidence": hc["confidence"],
            "source": "Hunter-domain",
        })

    # Then process Apollo contacts
    seen_names = {c["name"].lower() for c in final_contacts}
    for ac in apollo_contacts:
        if ac["name"].lower() in seen_names:
            continue
        seen_names.add(ac["name"].lower())

        if ac.get("email"):
            final_contacts.append({
                "name": ac["name"],
                "title": ac["title"],
                "email": ac["email"],
                "confidence": 90 if ac.get("email_status") == "verified" else 60,
                "source": "Apollo",
            })
            continue

        # Try Hunter email finder
        if domain and ac.get("first_name") and ac.get("last_name"):
            email, score = hunter_email_finder(domain, ac["first_name"], ac["last_name"])
            if email:
                final_contacts.append({
                    "name": ac["name"],
                    "title": ac["title"],
                    "email": email,
                    "confidence": score,
                    "source": "Hunter-finder",
                })
                continue

        # Try pattern construction
        if pattern and ac.get("first_name") and ac.get("last_name"):
            first = ac["first_name"].lower()
            last = ac["last_name"].lower()
            constructed = pattern
            constructed = constructed.replace("{first}", first).replace("{last}", last)
            constructed = constructed.replace("{f}", first[0]).replace("{l}", last[0])
            if "@" not in constructed:
                constructed = f"{constructed}@{domain}"
            print(f"    [Pattern] {constructed} (from pattern={pattern})")
            final_contacts.append({
                "name": ac["name"],
                "title": ac["title"],
                "email": constructed,
                "confidence": 35,
                "source": "pattern",
            })
            continue

        # Name + LinkedIn only (no email)
        final_contacts.append({
            "name": ac["name"],
            "title": ac["title"],
            "email": "",
            "linkedin": ac.get("linkedin", ""),
            "confidence": 0,
            "source": "name-only",
        })

    results[company_name] = final_contacts

    # Print results for this company
    print(f"\n    RESULT: {len(final_contacts)} contacts")
    for c in final_contacts:
        email_str = c.get("email", "") or "no email"
        print(f"      {c['name'][:30]:30s} | {c['title'][:30]:30s} | {email_str[:35]:35s} | {c['source']} (conf={c.get('confidence',0)})")


# ═══════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*110}")
print("SUMMARY")
print(f"{'='*110}")

total_contacts = 0
total_with_email = 0
total_companies_with_email = 0
email_sources = {}

for company, contacts in results.items():
    total_contacts += len(contacts)
    emails_found = [c for c in contacts if c.get("email")]
    total_with_email += len(emails_found)
    if emails_found:
        total_companies_with_email += 1
    for c in contacts:
        src = c.get("source", "?")
        email_sources[src] = email_sources.get(src, 0) + 1

print(f"\n  Companies tested:        {len(test_companies)}")
print(f"  Companies with contacts: {sum(1 for v in results.values() if v)}/{len(test_companies)}")
print(f"  Companies with email:    {total_companies_with_email}/{len(test_companies)}")
print(f"  Total contacts:          {total_contacts}")
print(f"  Contacts with email:     {total_with_email}")
print(f"  Apollo credits used:     {apollo_credits_used}")

print(f"\n  Email sources:")
for src, cnt in sorted(email_sources.items(), key=lambda x: -x[1]):
    print(f"    {src:20s}: {cnt}")

print(f"\n  PROJECTION for 1623 companies:")
rate = total_with_email / max(total_contacts, 1)
avg_contacts = total_contacts / len(test_companies)
print(f"    Avg contacts/company:  {avg_contacts:.1f}")
print(f"    Email hit rate:        {100*rate:.0f}%")
print(f"    Estimated total contacts: {int(1623 * avg_contacts)}")
print(f"    Estimated with email:     {int(1623 * avg_contacts * rate)}")
print(f"    Apollo credits needed:    {1623} (1 per company)")
