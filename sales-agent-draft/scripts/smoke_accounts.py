"""
Smoke test for the backend/accounts layer.

Exercises both unauthenticated public endpoints and the proxy-header auth
fallback path. Does NOT exercise Auth0 JWT verification (requires live Auth0).

Run against a running backend:
    python scripts/smoke_accounts.py --base http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

TEST_USER_ID = "smoke|verify-2026-04-06"
TEST_EMAIL = "smoke@example.com"
TEST_NAME = "Smoke Verify"


def request(
    base: str,
    method: str,
    path: str,
    *,
    auth: bool = False,
    headers: dict[str, str] | None = None,
    body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any] | str]:
    url = f"{base}{path}"
    hdrs: dict[str, str] = dict(headers or {})
    data: bytes | None = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    if auth:
        proxy_secret = os.environ.get("PROXY_SECRET", "")
        if not proxy_secret:
            raise RuntimeError("PROXY_SECRET not set in .env")
        hdrs["X-User-Id"] = TEST_USER_ID
        hdrs["X-User-Email"] = TEST_EMAIL
        hdrs["X-User-Name"] = TEST_NAME
        hdrs["X-Proxy-Secret"] = proxy_secret
    req = urllib.request.Request(url=url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, raw


def check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    line = f"  [{mark}] {name}"
    if detail:
        line += f" -- {detail}"
    print(line)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8765")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    print(f"-- Smoke test: CoherentConnect accounts layer @ {base}")
    results: list[bool] = []

    # 1. Pipeline side (host backend) still healthy
    status, body = request(base, "GET", "/health")
    results.append(check("GET /health", status == 200, f"status={status}"))

    # 2. Public billing endpoints -- no auth required
    status, body = request(base, "GET", "/api/v1/billing/plans")
    ok = status == 200 and isinstance(body, list) and len(body) >= 1
    results.append(check("GET /api/v1/billing/plans (public)", ok,
                         f"status={status} plans={len(body) if isinstance(body, list) else 'n/a'}"))

    status, body = request(base, "GET", "/api/v1/billing/packs")
    ok = status == 200 and isinstance(body, list)
    results.append(check("GET /api/v1/billing/packs (public)", ok,
                         f"status={status} packs={len(body) if isinstance(body, list) else 'n/a'}"))

    # 3. Auth is enforced on protected routes
    status, _ = request(base, "GET", "/api/v1/credits/balance")
    results.append(check("GET /api/v1/credits/balance without auth -> 401", status == 401,
                         f"status={status}"))

    status, _ = request(base, "GET", "/api/v1/email/status")
    results.append(check("GET /api/v1/email/status without auth -> 401", status == 401,
                         f"status={status}"))

    # 4. Proxy-header with WRONG secret is rejected
    status, _ = request(
        base, "GET", "/api/v1/credits/balance",
        headers={
            "X-User-Id": TEST_USER_ID,
            "X-User-Email": TEST_EMAIL,
            "X-User-Name": TEST_NAME,
            "X-Proxy-Secret": "nope-wrong-secret",
        },
    )
    results.append(check("Bad X-Proxy-Secret -> 401", status == 401, f"status={status}"))

    # 5. sync-user via proxy auth
    status, body = request(base, "POST", "/api/v1/auth/sync-user", auth=True)
    ok = status == 200 and isinstance(body, dict) and body.get("ok") is True
    results.append(check("POST /api/v1/auth/sync-user (proxy auth)", ok,
                         f"status={status} body={body}"))

    # 6. Balance after sync -- should be the free monthly grant
    status, body = request(base, "GET", "/api/v1/credits/balance", auth=True)
    balance_after_sync = 0
    if status == 200 and isinstance(body, dict):
        balance_after_sync = int(body.get("balance", 0))
    ok = status == 200 and balance_after_sync > 0
    results.append(check("GET /api/v1/credits/balance after sync", ok,
                         f"status={status} balance={balance_after_sync}"))

    # 7. Idempotent re-sync does not double-grant
    status, _ = request(base, "POST", "/api/v1/auth/sync-user", auth=True)
    _, body2 = request(base, "GET", "/api/v1/credits/balance", auth=True)
    balance_after_resync = int(body2.get("balance", 0)) if isinstance(body2, dict) else -1
    results.append(check("Re-sync is idempotent (same balance)",
                         balance_after_resync == balance_after_sync,
                         f"before={balance_after_sync} after={balance_after_resync}"))

    # 8. Summary endpoint
    status, body = request(base, "GET", "/api/v1/credits/summary", auth=True)
    ok = status == 200 and isinstance(body, dict) and "balance" in body
    results.append(check("GET /api/v1/credits/summary", ok, f"status={status}"))

    # 9. Usage endpoint returns the credit-transaction history for the user
    status, body = request(base, "GET", "/api/v1/credits/usage", auth=True)
    ok = status == 200 and isinstance(body, list) and any(
        isinstance(r, dict) and r.get("type") == "free_grant" for r in body
    )
    results.append(check("GET /api/v1/credits/usage (has free_grant row)", ok,
                         f"status={status} rows={len(body) if isinstance(body, list) else 'n/a'}"))

    # 10. Email status (no grant connected yet)
    status, body = request(base, "GET", "/api/v1/email/status", auth=True)
    ok = status == 200 and isinstance(body, dict) and body.get("connected") is False
    results.append(check("GET /api/v1/email/status (unconnected)", ok,
                         f"status={status} connected={body.get('connected') if isinstance(body, dict) else 'n/a'}"))

    # 11. Billing current plan for the synced user
    status, body = request(base, "GET", "/api/v1/billing/current", auth=True)
    ok = status == 200 and isinstance(body, dict)
    results.append(check("GET /api/v1/billing/current", ok, f"status={status}"))

    # 12. OpenAPI spec exposes all accounts routers
    status, body = request(base, "GET", "/openapi.json")
    tags: set[str] = set()
    if status == 200 and isinstance(body, dict):
        for path_item in body.get("paths", {}).values():
            for op in path_item.values():
                for tag in op.get("tags", []) or []:
                    tags.add(tag)
    expected = {"Auth", "Credits", "Email", "Billing"}
    ok = expected.issubset(tags)
    results.append(check("OpenAPI exposes Auth/Credits/Email/Billing tags", ok,
                         f"found={sorted(tags & expected)}"))

    passed = sum(results)
    total = len(results)
    print(f"-- {passed}/{total} checks passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
