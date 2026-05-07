"""Pilot: Compare current vs new contact waterfall on 15 companies."""
import sys, json, os, time, requests
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

hunter_key = os.getenv("HUNTER_API_KEY", "")
apollo_key = os.getenv("APOLLO_API_KEY", "")

print("=" * 110)
print("PILOT: Current waterfall vs New waterfall on 15 companies")
print("=" * 110)
print(f"  Hunter: {'SET' if hunter_key else 'MISSING'}")
print(f"  Apollo: {'SET' if apollo_key else 'MISSING'}")

test_companies = [
    {"name": "HDFC Bank", "domain_hint": "hdfcbank.com"},
    {"name": "Infosys", "domain_hint": "infosys.com"},
    {"name": "Snowman Logistics", "domain_hint": ""},
    {"name": "Ather Energy", "domain_hint": ""},
    {"name": "Data Patterns", "domain_hint": ""},
    {"name": "Lendingkart", "domain_hint": ""},
    {"name": "Paras Defence", "domain_hint": ""},
    {"name": "Vikram Solar", "domain_hint": ""},
    {"name": "Daikaffil Chemicals", "domain_hint": ""},
    {"name": "Celcius Logistics", "domain_hint": ""},
    {"name": "Cropcoin Technologies", "domain_hint": ""},
    {"name": "WayCool", "domain_hint": ""},
    {"name": "Emiza", "domain_hint": ""},
    {"name": "Ninjacart", "domain_hint": ""},
    {"name": "Safex Chemicals", "domain_hint": ""},
]


def hunter_domain_search(domain, limit=3):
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
                })
        return contacts, pattern
    except Exception as ex:
        return [], ""


def apollo_people_search(company_name, limit=5):
    if not apollo_key:
        return []
    try:
        resp = requests.post("https://api.apollo.io/api/v1/mixed_people/api_search", json={
            "api_key": apollo_key,
            "q_organization_name": company_name,
            "page": 1, "per_page": limit,
            "person_seniorities": ["owner", "founder", "c_suite", "partner", "vp", "head", "director"],
        }, timeout=15)
        contacts = []
        for p in resp.json().get("people", []):
            name = p.get("name") or f"{p.get('first_name','')} {p.get('last_name','')}".strip()
            if name:
                contacts.append({
                    "name": name,
                    "title": p.get("title", ""),
                    "email": p.get("email", ""),
                    "email_status": p.get("email_status", ""),
                    "linkedin": p.get("linkedin_url", ""),
                    "org_domain": p.get("organization", {}).get("primary_domain", "") if isinstance(p.get("organization"), dict) else "",
                })
        return contacts
    except Exception as ex:
        return []


def hunter_email_finder(domain, first, last):
    if not hunter_key or not domain or not first or not last:
        return "", 0
    try:
        resp = requests.get("https://api.hunter.io/v2/email-finder", params={
            "domain": domain, "first_name": first, "last_name": last,
            "api_key": hunter_key,
        }, timeout=15)
        data = resp.json().get("data", {})
        return data.get("email", ""), data.get("score", 0)
    except:
        return "", 0


def guess_domain(company_name):
    slug = company_name.lower().strip()
    for suffix in ["limited", "ltd", "pvt", "inc", "india", "technologies", "tech"]:
        slug = slug.replace(suffix, "")
    slug = slug.replace(" ", "").replace(".", "").replace(",", "").replace("&", "").strip()
    if slug:
        return f"{slug}.com"
    return ""


# ═══════════════════════════════════════════════════════════════
# METHOD A: Current (Hunter first, needs domain)
# ═══════════════════════════════════════════════════════════════
print(f"\n--- METHOD A: Current (Hunter -> Apollo) ---")
method_a = {}
t0 = time.time()
for comp in test_companies:
    name = comp["name"]
    domain = comp["domain_hint"]

    hunter_contacts, pattern = hunter_domain_search(domain)
    apollo_contacts = []
    if not hunter_contacts:
        apollo_contacts = apollo_people_search(name)

    contacts = hunter_contacts or apollo_contacts
    has_email = any(c.get("email") for c in contacts)
    method_a[name] = {"contacts": len(contacts), "has_email": has_email,
                       "source": "Hunter" if hunter_contacts else ("Apollo" if apollo_contacts else "None")}
    tag = "EMAIL" if has_email else "no email"
    print(f"  [{name:35s}] {len(contacts)} contacts, {tag:8s} via {method_a[name]['source']}")
method_a_time = time.time() - t0


# ═══════════════════════════════════════════════════════════════
# METHOD B: New (Apollo first -> domain from Apollo org -> Hunter email finder)
# ═══════════════════════════════════════════════════════════════
print(f"\n--- METHOD B: New (Apollo -> domain -> Hunter email finder) ---")
method_b = {}
t0 = time.time()
for comp in test_companies:
    name = comp["name"]

    # Step 1: Apollo — get people + org domain
    apollo_contacts = apollo_people_search(name, limit=5)

    # Step 2: Domain — from Apollo org data, then hint, then guess
    domain = ""
    for ac in apollo_contacts:
        if ac.get("org_domain"):
            domain = ac["org_domain"]
            break
    if not domain:
        domain = comp.get("domain_hint", "")
    if not domain:
        domain = guess_domain(name)

    # Step 3: For each Apollo contact without email, try Hunter email finder
    enriched = []
    _, pattern = hunter_domain_search(domain, limit=1) if domain else ([], "")

    for ac in apollo_contacts[:5]:
        if ac.get("email"):
            enriched.append({**ac, "email_source": "Apollo"})
            continue

        parts = ac["name"].split()
        if len(parts) >= 2 and domain:
            first, last = parts[0], parts[-1]
            email, score = hunter_email_finder(domain, first, last)
            if email and score > 0:
                enriched.append({**ac, "email": email, "email_confidence": score, "email_source": "Hunter-finder"})
            elif pattern:
                constructed = pattern.replace("{first}", first.lower()).replace("{last}", last.lower())
                constructed = constructed.replace("{f}", first[0].lower()).replace("{l}", last[0].lower())
                if "@" not in constructed:
                    constructed = f"{constructed}@{domain}"
                enriched.append({**ac, "email": constructed, "email_confidence": 35, "email_source": "pattern"})
            else:
                enriched.append({**ac, "email_source": "name-only"})
        else:
            enriched.append({**ac, "email_source": "name-only"})

    has_email = any(c.get("email") for c in enriched)
    emails = [c["email"] for c in enriched if c.get("email")]
    sources = [c.get("email_source", "?") for c in enriched if c.get("email")]

    method_b[name] = {"contacts": len(enriched), "has_email": has_email, "domain": domain,
                       "emails": emails, "sources": sources, "pattern": pattern}

    email_str = ", ".join(f"{e[:30]}({s})" for e, s in zip(emails[:2], sources[:2])) or "no email"
    print(f"  [{name:35s}] {len(enriched)} contacts, domain={domain or '?':20s} | {email_str}")
method_b_time = time.time() - t0


# ═══════════════════════════════════════════════════════════════
# COMPARISON
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*110}")
print("COMPARISON: 15 companies")
print(f"{'='*110}")

a_contacts = sum(v["contacts"] for v in method_a.values())
a_emails = sum(1 for v in method_a.values() if v["has_email"])
b_contacts = sum(v["contacts"] for v in method_b.values())
b_emails = sum(1 for v in method_b.values() if v["has_email"])

print(f"\n  {'':35s} {'METHOD A':>15s} {'METHOD B':>15s}")
print(f"  {'':35s} {'(current)':>15s} {'(new)':>15s}")
print(f"  {'-'*35} {'-'*15} {'-'*15}")
print(f"  {'Total contacts found':35s} {a_contacts:>15d} {b_contacts:>15d}")
print(f"  {'Companies with email':35s} {a_emails:>15d} {b_emails:>15d}")
print(f"  {'Email hit rate':35s} {f'{100*a_emails/15:.0f}%':>15s} {f'{100*b_emails/15:.0f}%':>15s}")
print(f"  {'Time':35s} {f'{method_a_time:.1f}s':>15s} {f'{method_b_time:.1f}s':>15s}")

print(f"\n  PER-COMPANY DETAIL:")
print(f"  {'Company':35s} {'A':>5s} {'A:em':>5s} {'B':>5s} {'B:em':>5s} {'Domain':>20s}")
print(f"  {'-'*35} {'-'*5} {'-'*5} {'-'*5} {'-'*5} {'-'*20}")
for comp in test_companies:
    name = comp["name"]
    a = method_a[name]
    b = method_b[name]
    ae = "Y" if a["has_email"] else "-"
    be = "Y" if b["has_email"] else "-"
    print(f"  {name:35s} {a['contacts']:>5d} {ae:>5s} {b['contacts']:>5d} {be:>5s} {b.get('domain',''):>20s}")
