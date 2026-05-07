"""Pilot: Full sustainable contact flow on Tier A companies.

Flow per company:
  1. Domain guess (free)
  2. Hunter domain search (free) -> contacts + email pattern
  3. Apollo people search (free) -> people with titles + apollo_id + has_email flag
  4. Merge: Apollo people enriched with Hunter emails/pattern
  5. Apollo reveal (1 CREDIT) -> only for #1 pick, only if Hunter didn't find email

Budget: max 2 Apollo reveal credits total.
"""
import sys, os, json, csv, time, requests

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

hunter_key = os.getenv("HUNTER_API_KEY", "")
apollo_key = os.getenv("APOLLO_API_KEY", "")

# Load Tier A companies from scored CSV
scored_path = os.path.join(os.path.dirname(__file__), "..", "backend", "data", "scored_companies.csv")
with open(scored_path, "r", encoding="utf-8") as f:
    scored = list(csv.DictReader(f))

tier_a = [c for c in scored if int(c.get("Score", 0)) >= 90 and c.get("Size") == "mid"]
print(f"Tier A mid-sized companies: {len(tier_a)}")

# Pick 5 diverse ones
test_companies = tier_a[:5]

print("=" * 110)
print(f"PILOT: Sustainable contact flow on {len(test_companies)} Tier A mid-sized companies")
print(f"  Budget: max 2 Apollo reveal credits")
print("=" * 110)

apollo_credits_spent = 0
REVEAL_BUDGET = 2


def guess_domain(name):
    slug = name.lower().strip()
    for w in ["limited", "ltd", "pvt", "inc", "india", "technologies", "private", "energy", "logistics"]:
        slug = slug.replace(w, "")
    slug = slug.replace(" ", "").replace(".", "").replace(",", "").replace("&", "").strip()
    return f"{slug}.com" if slug else ""


def hunter_domain_search(domain, limit=5):
    if not hunter_key or not domain:
        return [], ""
    try:
        resp = requests.get("https://api.hunter.io/v2/domain-search", params={
            "domain": domain, "api_key": hunter_key, "limit": limit,
            "type": "personal", "seniority": "executive,senior",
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
                    "source": "Hunter",
                })
        return contacts, pattern
    except:
        return [], ""


def apollo_search(company_name, limit=5):
    if not apollo_key:
        return [], ""
    try:
        resp = requests.post("https://api.apollo.io/api/v1/mixed_people/api_search",
            headers={"x-api-key": apollo_key, "Content-Type": "application/json"},
            json={
                "q_organization_name": company_name,
                "person_seniorities": ["owner", "founder", "c_suite", "partner", "vp", "head", "director"],
                "page": 1, "per_page": limit,
            }, timeout=15)
        data = resp.json()
        contacts = []
        org_domain = ""
        for p in data.get("people", []):
            first = (p.get("first_name") or "").strip()
            last_obf = (p.get("last_name_obfuscated") or "").strip()
            title = (p.get("title") or "").strip()
            has_email = p.get("has_email", False)
            apollo_id = p.get("id", "")
            org = p.get("organization") or {}
            if isinstance(org, dict) and not org_domain:
                org_domain = org.get("primary_domain", "")
            if first or title:
                contacts.append({
                    "first_name": first,
                    "last_name_hint": last_obf,
                    "title": title,
                    "has_email": has_email,
                    "apollo_id": apollo_id,
                    "source": "Apollo-search",
                })
        return contacts, org_domain
    except:
        return [], ""


def apollo_reveal(apollo_id):
    global apollo_credits_spent
    if not apollo_key or not apollo_id:
        return {}
    try:
        resp = requests.post("https://api.apollo.io/api/v1/people/match",
            headers={"x-api-key": apollo_key, "Content-Type": "application/json"},
            json={"id": apollo_id, "reveal_personal_emails": False},
            timeout=15)
        person = resp.json().get("person", {})
        apollo_credits_spent += 1
        return {
            "name": person.get("name", ""),
            "first_name": person.get("first_name", ""),
            "last_name": person.get("last_name", ""),
            "title": person.get("title", ""),
            "email": person.get("email", ""),
            "email_status": person.get("email_status", ""),
            "linkedin_url": person.get("linkedin_url", ""),
            "city": person.get("city", ""),
            "source": "Apollo-reveal",
        }
    except:
        return {}


# ═══════════════════════════════════════════════════════════════
# RUN
# ═══════════════════════════════════════════════════════════════
all_results = {}

for comp in test_companies:
    name = comp["Company"]
    industry = comp.get("Correct Industry", comp.get("Original Industry", ""))
    score = comp.get("Score", "?")

    print(f"\n{'='*90}")
    print(f"  [{score}] {name} ({industry})")
    print(f"{'='*90}")

    # Step 1: Domain
    domain = guess_domain(name)
    print(f"  1. Domain guess: {domain}")

    # Step 2: Hunter domain search (FREE)
    hunter_contacts, pattern = hunter_domain_search(domain)
    print(f"  2. Hunter: {len(hunter_contacts)} contacts, pattern='{pattern or 'none'}'")

    # Step 3: Apollo people search (FREE)
    apollo_contacts, org_domain = apollo_search(name)
    if org_domain and org_domain != domain:
        print(f"  3. Apollo: {len(apollo_contacts)} people, org_domain={org_domain} (better than guess!)")
        # Re-run Hunter with correct domain
        if org_domain != domain:
            domain = org_domain
            hunter_contacts2, pattern2 = hunter_domain_search(org_domain)
            if hunter_contacts2:
                hunter_contacts = hunter_contacts2
                pattern = pattern2 or pattern
                print(f"     Hunter re-run with {org_domain}: {len(hunter_contacts)} contacts, pattern='{pattern}'")
    else:
        print(f"  3. Apollo: {len(apollo_contacts)} people")

    # Step 4: Merge — build final contact list
    final_contacts = []

    # Add Hunter contacts (already have emails)
    for hc in hunter_contacts:
        final_contacts.append(hc)

    # For Apollo contacts: try to match with Hunter pattern or reveal
    hunter_names = {c["name"].lower() for c in hunter_contacts}
    best_apollo_candidate = None

    for ac in apollo_contacts:
        # Skip if already found by Hunter
        if ac["first_name"].lower() in " ".join(hunter_names):
            continue

        if ac["has_email"] and not best_apollo_candidate:
            best_apollo_candidate = ac  # Save for potential reveal

        # Try pattern construction if we have pattern + first name
        if pattern and ac["first_name"] and domain:
            first = ac["first_name"].lower()
            # Pattern usually needs last name — we only have first + obfuscated
            # Can still construct partial: {first}@domain or {f}@domain patterns
            if "{first}" in pattern and "{last}" not in pattern:
                constructed = pattern.replace("{first}", first)
                if "@" not in constructed:
                    constructed = f"{constructed}@{domain}"
                final_contacts.append({
                    "name": ac["first_name"],
                    "title": ac["title"],
                    "email": constructed,
                    "confidence": 30,
                    "source": "pattern-partial",
                })
            else:
                final_contacts.append({
                    "name": ac["first_name"],
                    "title": ac["title"],
                    "email": "",
                    "has_email": ac["has_email"],
                    "apollo_id": ac["apollo_id"],
                    "source": "Apollo-search (needs reveal for email)",
                })
        else:
            final_contacts.append({
                "name": ac["first_name"],
                "title": ac["title"],
                "email": "",
                "has_email": ac["has_email"],
                "apollo_id": ac["apollo_id"],
                "source": "Apollo-search (needs reveal for email)",
            })

    # Step 5: Apollo reveal — ONLY if Hunter found nothing and we have budget
    has_any_email = any(c.get("email") for c in final_contacts)
    if not has_any_email and best_apollo_candidate and apollo_credits_spent < REVEAL_BUDGET:
        print(f"  5. REVEAL: {best_apollo_candidate['first_name']} ({best_apollo_candidate['title'][:40]}) — spending 1 credit")
        revealed = apollo_reveal(best_apollo_candidate["apollo_id"])
        if revealed.get("email"):
            # Replace the placeholder contact with revealed data
            final_contacts = [c for c in final_contacts if c.get("apollo_id") != best_apollo_candidate["apollo_id"]]
            final_contacts.insert(0, revealed)
            print(f"     REVEALED: {revealed['name']} | {revealed['email']} ({revealed.get('email_status', '?')})")
        else:
            print(f"     Reveal returned no email")
    elif has_any_email:
        print(f"  5. REVEAL: skipped (Hunter already found emails)")
    else:
        print(f"  5. REVEAL: skipped (budget={REVEAL_BUDGET - apollo_credits_spent} remaining)")

    all_results[name] = final_contacts

    # Print final contacts
    print(f"\n  FINAL CONTACTS ({len(final_contacts)}):")
    for c in final_contacts:
        email_str = c.get("email") or ("has_email=True" if c.get("has_email") else "no email")
        conf = c.get("confidence", c.get("email_status", ""))
        print(f"    {c.get('name','?')[:30]:30s} | {c.get('title','')[:35]:35s} | {email_str[:35]:35s} | {c.get('source','?')}")


# ═══════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*110}")
print("SUMMARY")
print(f"{'='*110}")

total_contacts = sum(len(v) for v in all_results.values())
companies_with_email = sum(1 for v in all_results.values() if any(c.get("email") for c in v))
total_emails = sum(sum(1 for c in v if c.get("email")) for v in all_results.values())

print(f"  Companies tested:       {len(test_companies)}")
print(f"  Companies with email:   {companies_with_email}/{len(test_companies)}")
print(f"  Total contacts:         {total_contacts}")
print(f"  Contacts with email:    {total_emails}")
print(f"  Apollo credits spent:   {apollo_credits_spent}/{REVEAL_BUDGET}")
print(f"  Hunter requests used:   ~{len(test_companies) * 2} (domain search + re-runs)")

# Sources
sources = {}
for contacts in all_results.values():
    for c in contacts:
        s = c.get("source", "?")
        sources[s] = sources.get(s, 0) + 1
print(f"\n  Contact sources:")
for s, n in sorted(sources.items(), key=lambda x: -x[1]):
    print(f"    {s:40s}: {n}")

# Projection
print(f"\n  PROJECTION for {len(tier_a)} Tier A mid-sized companies:")
email_rate = companies_with_email / len(test_companies) if test_companies else 0
contacts_per = total_contacts / len(test_companies) if test_companies else 0
print(f"    Contacts per company:  {contacts_per:.1f}")
print(f"    Email hit rate:        {100*email_rate:.0f}%")
print(f"    Hunter (free):         ~{int(len(tier_a) * email_rate)} companies with emails")
print(f"    Apollo reveals needed: ~{int(len(tier_a) * (1-email_rate))} (for companies Hunter missed)")
print(f"    Total Apollo credits:  ~{int(len(tier_a) * (1-email_rate))} out of 50/month")
