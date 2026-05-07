# Resume instructions for chunk-f quota pivot

Reviewer decisions on the blocking questions raised in `PLAN-chunk-f.md`:

1. **Ownership model pivot accepted.** Use `pipeline_runs.auth_user_id` + `SUM(pipeline_runs.companies_found)`. Skip SavedCompany entirely. The scout brief was wrong about SavedCompany being per-user; trust the agent's finding. Add `auth_user_id VARCHAR(200)` (nullable, indexed) to `pipeline_runs` via idempotent migration. Backfill only where `user_id` is already populated on the row (if it is).

2. **`company_first` overflow = HARD REJECT.** Return a 402 with a structured body: `{"error_code": "insufficient_quota", "companies_remaining": N, "companies_requested": M}`. Frontend will render a clear "You have N slots this cycle; reduce your list or upgrade." Silent truncation surprises users and is un-reversible — reject.

3. **`credit_transactions` writes: STOP on pivot day.** Keep the table as read-only history. No migration/drop. Don't write new rows. `GET /billing/ledger` may still include historical rows for display, but post-pivot runs don't generate new ones.

4. **`/billing/ledger` = repoint, same URL.** Swap the response body to quota-shaped. Frontend is changing anyway.

5. **`POST /credits/charge` for `email_send=1 credit`: NEUTRALIZE.** If this is invoked by the pipeline/autochain flow for email sends, change that call site to no-op (email sends are covered by the company slot). Keep the endpoint alive for any other features that may still depend on it, but audit: in the current pipeline/autochain code, email sending should not charge quota.

6. **Cap industry discovery at `remaining_quota`.** Thread `max_companies = remaining_quota` through the pipeline context so `CompanyFinderStep` and `CompanyIntelligenceStep` truncate at discovery, not at persist. Saves vendor calls.

7. **Concurrency/race on gate:** accept the small race window where two runs pass the gate simultaneously and exceed quota by one run's worth. Document in PLAN, don't fix. Same race existed in credit system.

8. **Sentinel for unlimited plans:** `companies_per_month = 0` means unlimited. Document in the column comment.

## Non-negotiables for all remaining commits

- `backend/pipeline/runner.py` MODE_STEPS byte-identical. Only the gate line changes.
- `backend/email/brain.py` generation logic byte-identical.
- Every new endpoint: `Depends(get_current_user)` + owner-scoped.
- Migrations idempotent.
- No raw exception text in 500 bodies.

## Proceed order

Commit 2 → 7 as already planned in `PLAN-chunk-f.md`. Commit hashes go in the final report when done.
