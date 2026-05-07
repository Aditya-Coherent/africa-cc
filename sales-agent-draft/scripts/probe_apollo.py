"""Direct Apollo probe — bypasses the email brain to figure out exactly what
Apollo is (or isn't) returning for a given company + stakeholder.

Run from the project root:
    python scripts/probe_apollo.py "Ajanta Pharma" "Yogesh Agrawal"
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Make sure project root + .env are loaded before importing backend modules
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except Exception:
    pass


def main():
    if len(sys.argv) < 2:
        print("usage: python scripts/probe_apollo.py <company_name> [<full_name>]")
        sys.exit(1)
    company = sys.argv[1]
    full_name = sys.argv[2] if len(sys.argv) > 2 else ""

    api_key = os.getenv("APOLLO_API_KEY", "")
    print(f"APOLLO_API_KEY: {'present (' + api_key[:6] + '…)' if api_key else 'MISSING'}")
    if not api_key:
        sys.exit(2)

    # -- 1. Free people search --
    print(f"\n-- Apollo people search: q_organization_name='{company}' --")
    import requests
    resp = requests.post(
        "https://api.apollo.io/api/v1/mixed_people/api_search",
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        json={
            "q_organization_name": company,
            "person_seniorities": ["c_suite", "vp", "director", "manager"],
            "per_page": 25,
            "page": 1,
        },
        timeout=15,
    )
    print(f"HTTP {resp.status_code}")
    if resp.status_code != 200:
        print(resp.text[:1000])
        sys.exit(3)
    data = resp.json()
    people = data.get("people") or []
    print(f"returned {len(people)} people")
    if not people:
        # Show what Apollo actually thinks the org is — sometimes the issue is
        # that the company name doesn't match anything in their index.
        orgs = data.get("organizations") or []
        if orgs:
            print(f"matched orgs: {[(o.get('name'), o.get('primary_domain')) for o in orgs[:5]]}")
        else:
            print("no orgs matched either — Apollo doesn't recognize this company name")

    # First few results — show what fields Apollo actually populates
    for i, p in enumerate(people[:8]):
        print(f"\n  [{i}] name={p.get('name')!r}")
        print(f"      title={p.get('title')!r}")
        print(f"      seniority={p.get('seniority')!r}")
        print(f"      email={p.get('email')!r}")
        print(f"      email_status={p.get('email_status')!r}")
        print(f"      has_email={p.get('has_email')!r}")
        print(f"      personal_emails={p.get('personal_emails')!r}")
        org = p.get('organization') or {}
        print(f"      org.name={org.get('name')!r}  domain={org.get('primary_domain')!r}")

    # Pull a domain off the first hit (used by people/match below)
    org_domain = ""
    for p in people:
        org_domain = (p.get("organization") or {}).get("primary_domain", "") or ""
        if org_domain:
            break
    print(f"\nResolved org domain: {org_domain or '(none)'}")

    # -- 2. Per-person match — uses one credit --
    if full_name:
        parts = full_name.split()
        first = parts[0]
        last = parts[-1] if len(parts) > 1 else ""
        print(f"\n-- Apollo people/match: first={first!r} last={last!r} domain={org_domain!r} --")
        body = {
            "first_name": first,
            "last_name":  last,
            "reveal_personal_emails": True,
        }
        if org_domain:
            body["domain"] = org_domain
        else:
            body["organization_name"] = company
        resp2 = requests.post(
            "https://api.apollo.io/api/v1/people/match",
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json=body,
            timeout=15,
        )
        print(f"HTTP {resp2.status_code}")
        if resp2.status_code != 200:
            print(resp2.text[:1000])
        else:
            person = (resp2.json() or {}).get("person") or {}
            if not person:
                print("(no person matched)")
                print("full response keys:", list((resp2.json() or {}).keys()))
            else:
                print(f"  name={person.get('name')!r}")
                print(f"  email={person.get('email')!r}")
                print(f"  email_status={person.get('email_status')!r}")
                print(f"  personal_emails={person.get('personal_emails')!r}")
                org = person.get('organization') or {}
                print(f"  org.name={org.get('name')!r}")

    # -- 3. Show plan/credit info if Apollo exposes it --
    print("\n-- Plan / credit usage (if exposed) --")
    try:
        usage = requests.get(
            "https://api.apollo.io/api/v1/usage_stats/api_usage_stats",
            headers={"x-api-key": api_key},
            timeout=10,
        )
        print(f"HTTP {usage.status_code}")
        if usage.status_code == 200:
            print(json.dumps(usage.json(), indent=2)[:2000])
        else:
            print(usage.text[:500])
    except Exception as e:
        print(f"usage check failed: {e}")


if __name__ == "__main__":
    main()
