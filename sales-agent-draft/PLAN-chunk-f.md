# PLAN — Chunk F: Credit → Company-Quota Pivot

Branch: `feat/chunk-f-quota-pivot`
Base: `feat/chunk-d-customer-first`

> Note: root `PLAN.md` already exists for the broader project. Using `PLAN-chunk-f.md`
> to avoid clobbering it. Reviewer should open this file.

---

## Executive summary

Pivot from per-mode credit costs (`industry_first=100`, `company_first=50`, `product_first=75`) to a per-cycle
**`companies_per_month`** quota counted by **companies attributable to the current user's runs in the current
billing cycle**. Keep the pipeline byte-identical. Only the gate + usage tracking changes.

---

## BLOCKING FINDING — reconciling the scout brief with reality

The brief says usage is tracked as "rows inserted into `SavedCompany` during the run, owner-scoped by
`auth_user_id`". **Neither of those is true in this repo today**:

1. `SavedCompany` (`backend/database.py:172`) has **no `auth_user_id` column**. Its primary key is a hash
   of the company name; rows are **global and deduplicated** across all users. Two different users who
   run `industry_first` over "fintech" write to (and re-find) the **same row** (see
   `backend/api/companies.py:333` — `session.get(SavedCompany, comp.id)` guard skips re-insert).
2. The pipeline's `_persist_results` (`backend/pipeline/runner.py:422`) **does not write `SavedCompany`
   at all**. It writes `Lead`, `LeadContact`, `Trend`. `SavedCompany` is only written by the standalone
   `/companies/search` endpoint and the deep-research endpoint in `backend/api/companies.py`.
3. Ownership for a pipeline run is not stored on `Lead` — it's indirected via
   `PipelineRun.config_json.profile_id` → `UserProfile.auth_user_id`
   (`backend/database.py:216-217`).

### Resolution

Add `auth_user_id VARCHAR(200)` to `pipeline_runs` (nullable, indexed). Populate at `/api/v1/pipeline/run`
time from the authenticated user. Usage query becomes a simple, indexable aggregate:

```sql
SELECT COALESCE(SUM(companies_found), 0)
FROM pipeline_runs
WHERE auth_user_id = :uid
  AND status = 'completed'
  AND started_at >= :cycle_start
```

`pipeline_runs.companies_found` already exists (`backend/database.py:58`) and is populated by
`_persist_results` → `db_run.companies_found = companies_count` (`runner.py:442`). That's the authoritative
per-run company count the user already sees in the dashboard.

**Why this is correct vs the brief's "count SavedCompany rows" intent:**
- SavedCompany is global/deduped. Counting it would undercharge returning users (2nd run of same industry
  would cost 0).
- `pipeline_runs.companies_found` is per-run. Each run of the same industry charges again — which is
  correct: the user spent LLM tokens, Tavily calls, news fetches. They paid for the work.
- Truncation to `remaining_quota` still works: we pass `max_companies=remaining` into the pipeline context
  and the `CompanyFinder`/`CompanyIntelligence` steps cap their output before enrichment fans out.

**Trade-off accepted:** if we ever switch SavedCompany to be owner-scoped + owner-persisted from the
pipeline, we can revisit. For now, `pipeline_runs.companies_found` is the single source of truth.

---

## Edge cases (seed list expanded)

| # | Case | Resolution |
|---|------|------------|
| 1 | Industry discovers 80, user has 5 left. | Pre-truncate: pass `max_companies=remaining` into pipeline context; `CompanyFinderStep` caps total discovered before enrichment. Saves LLM/Tavily spend. |
| 2 | `company_first` with more inputs than quota. | **Soft truncate**: clamp `req.companies[:remaining]` at gate and surface a warning via SSE log ("N of M companies skipped; N remaining in cycle"). Adds parity with industry mode. **Inverted from brief's hard-reject recommendation — flagged for reviewer.** |
| 3 | Cycle boundary. | `cycle_start` resolved in this priority order (mirrors existing `billing.credits_ledger`): `user_subscriptions.current_period_end - 30d` if period_end set, else `user_subscriptions.created_at`, else `user_credits.free_credits_reset_at`, else `users.created_at`, else `now()`. `cycle_end`: `current_period_end` or `cycle_start + 30d`. |
| 4 | Concurrent runs double-spend. | Documented. Existing credit system has the same TOCTOU window between gate and reserve. Accept parity; do not fix in this PR. Filed as follow-up. |
| 5 | Run fails mid-way. | `pipeline_runs.companies_found` is only set on successful `_persist_results`. Failed-before-persist runs contribute 0 to usage — user gets a free retry. Failed-after-persist: user has the data, fair to charge. No refund logic. |
| 6 | Free user, run 11. | Hard 402 at gate with `error_code: "insufficient_quota"`, upgrade CTA. |
| 7 | Enterprise unlimited sentinel. | `companies_per_month = 0` means unlimited (already matches enterprise seed). `NULL` would complicate SQL; `0 → unlimited` is simpler. |
| 8 | Duplicate companies across runs. | Counted per-run via `companies_found`. Re-running same industry re-charges, which is desired — fresh work was done. |
| 9 | Legacy `users.credits_balance > 0`. | Ignored. Nothing reads it for quota decisions. Log once at gate: "stale credit balance detected" for observability. |
| 10 | Admin / bypass paths. | Searched `backend/admin*`: no admin pipeline runner exists. Nothing to patch. |
| 11 | Pricing card text parity. | Frontend seed already reads "150 companies/month" etc. Quota seed values (10/100/150/250/0) match. Audit during Commit 5. |
| 12 | `credit_transactions` writes. | Stop emitting new rows. Leave table intact as history. |
| 13 | `tests/test_credits.py`. | Rename → `tests/test_quotas.py`, rewrite assertions. |
| 14 | Frontend 402 shape. | New `error_code: "insufficient_quota"` alongside existing `insufficient_credits`. Existing handlers keep working; add quota-specific copy path. |
| 15 | Quota check → persist race. | Documented; not fixing this PR. |
| 16 | Month boundary mid-run. | `pipeline_runs.started_at` determines cycle attribution. Accepted. |
| 17 | Pipeline runs with empty `profile_id`. | Addressed via the `auth_user_id` column on `pipeline_runs` — we capture from `Depends(get_current_user)` at `/run` time, independent of profile_id. |
| 18 | `industry_targeted` mode (no credit cost today). | Counted same as `industry_first` — uses same step chain. |
| 19 | Mode-specific quota limits. | Single pool per cycle. Brief confirms this. |
| 20 | `max_companies` threading for `product_first`. | ProductDiscoveryStep → CompanyFinderStep. Cap applied at CompanyFinderStep output (same as industry_first). |
| 21 | Zero-config dev runs without auth. | If `user["user_id"]` is empty (shouldn't happen with `Depends(get_current_user)`), run is not gated and `auth_user_id` is NULL; that run doesn't count against anyone. Dev-only edge case, acceptable. |
| 22 | Backfill of legacy pipeline_runs rows. | Leave `auth_user_id = NULL`. They don't match the usage filter, so they contribute 0. Matches "clean break from pivot day" semantic in the brief. |

---

## Ownership model (decision)

**Add `auth_user_id VARCHAR(200)` to `pipeline_runs`** (nullable, indexed).

- Populated in `backend/api/pipeline.py` at `/run` from `user["user_id"]`.
- Usage query is a simple, indexable aggregate.
- No JSON-path queries. No cross-table joins for hot-path gate.
- Legacy rows stay NULL, contribute nothing to any user's usage.

Index: `CREATE INDEX IF NOT EXISTS ix_pipeline_runs_auth_user_started ON pipeline_runs(auth_user_id, started_at)`.

---

## Files to touch

### Backend

| File | Change |
|------|--------|
| `backend/database.py` | Add `auth_user_id` to `PipelineRun` SQLAlchemy model. Add idempotent migration `_migrate_pipeline_runs_owner(engine)` called from `init_db()`. |
| `backend/accounts/models.py` | Add `companies_per_month = Column(Integer, nullable=True)` to `SubscriptionPlan`. Keep `credits_per_month` untouched (one-way door per brief). |
| `backend/accounts/seed.py` | Update `_SUBSCRIPTION_PLANS` tuples with companies_per_month: free=10, starter=100, professional=150, growth=250, enterprise=0 (unlimited). Extend upsert SQL. Add idempotent column migration (ALTER TABLE if missing). |
| `backend/accounts/quota.py` | **NEW**. `get_cycle_bounds(db, user_id) -> (start, end)`, `get_usage(db, auth_user_id, cycle_start) -> int`, `get_quota_allowance(db, user_id) -> int | None`, `quota_gate(db, user_id, auth_user_id, requested_min=1) -> int  # returns remaining`, `QuotaResponse` read endpoint. Mirrors the shape of `credits.py` for familiarity. |
| `backend/api/pipeline.py` | Replace `credit_gate` + `reserve` with `quota_gate`. Compute `remaining`, pass `max_companies=remaining` into `execute_pipeline`. For `company_first`, clamp `req.companies[:remaining]`. Persist `auth_user_id` on the new PipelineRun row. |
| `backend/pipeline/runner.py` | Accept `auth_user_id` kwarg; set on PipelineRun DB row at init. Remove `deduct` and `release` calls. Thread `max_companies` through `context`. **MODE_STEPS and step order unchanged.** |
| `backend/enrichment/company_finder.py` | `CompanyFinderStep.run`: if `context.get("max_companies")` is an int, cap the total company set across industries at that number (in addition to existing per-industry cap). |
| `backend/enrichment/company_first.py` | `CompanyIntelligenceStep.run`: honour `context.get("max_companies")` — truncate `input_companies` before enrichment. |
| `backend/accounts/billing.py` | `/billing/ledger`: repoint body to quota shape (companies_used / remaining / cycle_start / cycle_end). Keep URL stable for frontend. |
| `backend/accounts/schemas.py` | Add `QuotaResponse`. Keep `BalanceResponse`, `CreditSummary`, `PlanResponse`. |
| `backend/accounts/credits.py` | Leave gate/reserve/deduct intact as dead code (one-release grace). Endpoints at `/credits/balance`, `/credits/summary` can keep returning synthesized quota-shaped balance for one release. |

### Frontend

| File | Change |
|------|--------|
| `frontend/lib/useCredits.ts` | Add companion `useQuota` export (new hook). Keep legacy hook exporting for one release. |
| `frontend/lib/types.ts` | Add `Quota`, `QuotaLedger` types. |
| `frontend/components/credits/CreditBadge.tsx` | Display "X / Y companies" when quota API responds; fallback to credits if absent. |
| `frontend/components/credits/LowCreditBanner.tsx` | String swap "credits" → "companies" user-visible text. |
| `frontend/components/credits/CreditsLedger.tsx` | Show companies_used / remaining / cycle dates from new body shape. |
| Pricing pages (already show "X companies/month"). | Verify parity. |
| 402 handlers | Branch on `error_code === "insufficient_quota"` with quota-specific copy. |

### Tests

| File | Change |
|------|--------|
| `tests/test_credits.py` → `tests/test_quotas.py` | Rewrite around `quota_gate` semantics. Test: gate allows under quota, gate rejects over quota, cycle boundary, sentinel 0 = unlimited, `companies_found` aggregation. |

---

## Commit plan

1. **c1**: `PLAN-chunk-f.md` (this file).
2. **c2**: Schema layer — `companies_per_month` on SubscriptionPlan, `auth_user_id` on PipelineRun, idempotent migrations, seed update.
3. **c3**: `backend/accounts/quota.py` + schemas + billing ledger body-swap + `/credits/quota` endpoint.
4. **c4**: Wire quota_gate into `/api/v1/pipeline/run`; remove `deduct`/`release` from runner; thread `max_companies`; apply caps in `company_finder.py` + `company_first.py`.
5. **c5**: Frontend — `useQuota` hook; badge/banner/ledger string swaps; 402 `insufficient_quota` handler.
6. **c6**: Tests — rename + rewrite.
7. **c7**: Sweep / cleanup if needed.

---

## Verification per commit

- `py -m pytest tests/ -q` — baseline: 70 passed, 2 pre-existing failures, 69 pre-existing env errors. Don't regress.
- `cd frontend && npm run lint` — 0 errors.
- `cd frontend && npm run build` — clean.

---

## Invariants (must hold)

- `backend/pipeline/runner.py` MODE_STEPS + step order — byte-identical.
- `backend/email/brain.py` — byte-identical.
- Mode keys (`industry_first`, `company_first`, `product_first`, `industry_targeted`) unchanged.
- All new endpoints: `Depends(get_current_user)`, owner-scoped by `auth_user_id`.
- Idempotent migrations only.
- Log server-side, generic message to client on 5xx.
- No vendor names in user-visible strings.

---

## Open questions for reviewer

1. **Edge #2** (company_first overflow): chose soft-truncate for parity with industry mode. Brief said hard reject. Flip if desired.
2. **credit_transactions writes**: chose silent (no new rows). OK?
3. **Free plan**: 500 credits → 10 companies is a meaningful shift. OK per "clean break".
4. **`/billing/ledger`**: repoint body shape without changing URL. OK?
5. **`pipeline_runs.auth_user_id`**: acceptable schema addition vs JSON path query on config_json? I think yes (simpler, indexable, correct).
