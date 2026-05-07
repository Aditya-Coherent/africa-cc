# Target Market — Method Switch (Industry First ↔ Customer First)

**Date:** 2026-04-20
**Area:** Onboarding Step 3 — Target Market sub-step
**Scope:** Add a second discovery method ("Customer First") alongside the current Industry First flow, without introducing new primitives, new components, or new data-model fields beyond a single method flag.

---

## 1. Problem

Onboarding Step 3 · Target Market only supports one way of describing who to sell to: pick industries + company size. Some users already know the exact companies they want to target (named accounts) and don't think in terms of industries. Today those users are forced to invent synthetic industries, then re-edit their target list in the dashboard's Run Scan modal (which already supports Customer First mode).

The dashboard and profile already have both modes. Onboarding does not.

## 2. Goal

Let the user, on Step 3 · Target market, choose between:

- **Industry First** (default) — current flow, unchanged.
- **Customer First** (display label) — name specific companies / domains, optionally bulk-import a CSV.

Persist the choice as `target_method` so the dashboard's Run Scan modal opens in the matching tab on first scan.

**Naming note:** The stored value is `"company_first"` to match the existing enum used throughout the codebase (`run-pipeline-modal.tsx:44,87`, `accounts/credits.py:50,373`, `accounts/seed.py:23`, `accounts/schemas.py:25,43`). "Customer First" is the display label only — no new string appears in the backend.

## 3. Non-goals

- No new stored fields beyond `target_method`. No geography filter, no revenue band, no tech stack, no exclusions (none of these exist in the profile model today).
- No changes to Sub-step 2 "Who to reach". Personas are method-agnostic.
- No backend / endpoint changes. Run Scan modal already reads both `target_industries` and `account_list`.
- No new reusable components. Existing primitives may gain trivial props (e.g., a `max` tag cap on `IndustryTagInput`) where retargeting requires it.

## 4. Design

### 4.1 UI layout — Target market sub-step

**Default state (Industry First):** byte-identical to today, plus one addition at the bottom of the form:

```
─── dashed divider ───
Already know the exact companies you want to target?   Do you wish to find your ICP by a different method? →
```

The switch is a `<button type="button">` styled as a link (`color: var(--accent)`, `border-bottom: 1px dotted var(--accent)`, transparent background, no border elsewhere) — **not** a bare `<a>` without `href`. Keeps native keyboard activation (Enter / Space) and focus-ring intact. `aria-label="Switch to Customer First method"`.

**Customer First state** (after clicking the link):

- **Back control** at top: `<button>← Back to Industry First</button>` — 1px border, surface background, same shape as the existing small utility buttons. `aria-label="Switch back to Industry First method"`.
- **Header row:** step label "STEP 3", title "Target Market", and inline method badge `• Customer First` (chip: `accent-light` bg, 1px accent border, 999px radius). On the right: an **"Import CSV"** label-button — identical shape to the existing Step 2 **"Import PDF"** button (`padding: 7px 13px; borderRadius: 8; fontSize: 12; fontWeight: 600; border: 1px solid var(--border); background: var(--surface); color: var(--text-muted)`) with a `FileUp` icon.
- **Target companies** — the existing `IndustryTagInput` component retargeted. Same confirmed-chip shape, same Sparkles draft-chip shape, same `X/N · Press Enter to add` footer. Placeholder: `Type a company name or domain, press Enter…`. Cap: 50 entries.
- **Company size (optional)** — the existing `SIZE_OPTIONS` buttons. Shared with Industry First so the user doesn't re-pick size if they switch back.
- **Info note** — one line of `text-secondary` on `accent-light` background: *"Customer First uses your list as the seed. We'll enrich each company and find buyers on your personas."*

No dropzone. No CSV exclusion field. No geography.

### 4.2 Sidebar behavior

- Labels **stay stable**: "Target market" and "Who to reach" never rename.
- When `target_method === "company_first"`, a small amber pill `• Customer First` appears next to the active sub-step label.
  - Pill: `font-size: 9.5px; padding: 1px 6px; border-radius: 999px; background: var(--accent-light); border: 1px solid var(--accent); color: var(--accent)`.
  - Pill persists on both "Target market" (when active) and later on "Who to reach" (after the user advances), so the user is always reminded which method they chose.
- When `target_method === "industry_first"` (default), no pill appears anywhere — nav is visually identical to today.

### 4.3 Data model changes

The `UserProfile` table (`backend/database.py:214-222`) stores everything except IDs inside a single `profile_json` TEXT blob — `account_list`, `target_industries`, personas, etc. all live there already (see `backend/api/profiles.py:59-70`). There is no schema migration; we just add one new key to the JSON payload.

**Frontend wizard draft** (`frontend/app/onboarding/page.tsx` — existing `PreviewState` / draft type):

```ts
target_method: "industry_first" | "company_first"; // default: "industry_first"
```

**Backend profile schema** (`backend/accounts/schemas.py`):

Add `target_method: Literal["industry_first", "company_first"] = "industry_first"` to `ProfileRequest` (the Pydantic model at `backend/accounts/schemas.py:186`). No SQL migration. Old rows whose `profile_json` omits the key are normalised at read time (see §4.6).

`target_industries` and `account_list` already exist inside `profile_json`. No changes to their shapes.

### 4.4 Validation

"Next" gate on Target market sub-step:
- If `target_method === "industry_first"`: require `industries.length ≥ 1` (existing rule, unchanged).
- If `target_method === "company_first"`: require `account_list.length ≥ 1`.
- `company_sizes` remains optional in both (unchanged).

### 4.5 CSV import

- Same `<input type="file" accept=".csv,.txt">` pattern as the existing PDF catalog upload.
- Parse client-side. Accept two shapes:
  - One value per line (company name OR domain).
  - Two-column `name,domain` CSV.
- Each parsed row becomes a confirmed tag-chip in the `IndustryTagInput`-shaped input (subject to the 50-cap).
- Invalid rows are silently skipped.
- **Duplicates** are skipped (case-insensitive comparison on name OR domain against existing confirmed chips).
- Summary counter below the input: `"Imported N · skipped M"` where `skipped` covers invalid rows, duplicates, and anything truncated by the 50-cap.
- No server roundtrip — all parsing is client-side.

### 4.6 Mode persistence and switching

- `target_method` is set whenever the user toggles the link/back-link.
- Switching modes **does not clear** the other method's data. If the user adds three industries, switches to Customer First, adds two companies, and switches back, the three industries are still there.
- On Submit of Step 3, both arrays are saved; backend accepts both regardless of `target_method`. The flag tells the dashboard which tab to open first, not which data to keep.
- **Legacy profile normalisation:** If `profile_json` omits `target_method`, resolve at read time with a smart default:
  ```
  target_method ?? (account_list.length > 0 && target_industries.length === 0
    ? "company_first"
    : "industry_first")
  ```
  So a pre-existing profile that only has accounts listed correctly opens in the Customer First tab.

## 5. Reuse map

Every UI element maps to an existing component or token:

| New surface | Source |
|---|---|
| Target companies chip input | `IndustryTagInput` at `frontend/app/onboarding/page.tsx:91–177`, retargeted. Minimum viable changes: (a) add a `max` prop (default 5, passed as 50 here) and thread it through the hard-coded `5`s at lines 108, 145, 155, 167; (b) the component consumes items via `t.industry_id` / `t.display_name`, while `account_list` is stored as `string[]` — wrap each string at the call site into `{ industry_id: s, display_name: s }` adapter objects (no stored-shape change). Inline copy ("Type an industry, press Enter…", "add industry…", "…Press Enter to add") is already gated on `tags.length === 0`; override via a simple `placeholder` prop rather than branching inside the component. Same visual shape; still one component — not a generic rewrite. |
| Company size buttons | `SIZE_OPTIONS` constant at `frontend/app/onboarding/page.tsx:36–42` (definition); rendered at `2298–2309` for Industry First. Re-rendered unchanged for Customer First. |
| Import CSV header button | Clone of Import PDF at `frontend/app/onboarding/page.tsx:1755–1757` |
| `• Customer First` method badge | Same chip shape as existing industry-chip `accent-light` pill |
| Info note | Same `accent-light + dashed accent` card used in the "specific persona" warning at `page.tsx:2358–2362` |
| Switch link / back-link | Plain anchor + utility button shapes already used in the step |

## 6. Files expected to change

- `frontend/app/onboarding/page.tsx` — add `target_method` state, render method-aware Target market sub-step, add link/back-link, sidebar pill. Add `max` prop to `IndustryTagInput` and pass `50` for the companies input.
- Profile TypeScript types + API client (wherever `PreviewState` / profile shape lives) — add `target_method` to the JSON shape.
- `backend/accounts/schemas.py` — add `target_method` to `ProfileRequest` (line 186) with default `"industry_first"`.
- `backend/accounts/seed.py` — if seed profiles are created with a fixed dict, include `target_method: "industry_first"`.
- `frontend/components/dashboard/run-pipeline-modal.tsx` — add a `useEffect` keyed on `isOpen` (context state at `contexts/run-modal-context.tsx`) that calls `setMode(resolveDefaultMode(activeProfile))` when the modal transitions to open and the caller didn't set an explicit mode. `resolveDefaultMode` applies the §4.6 smart default. This keeps the existing `setMode()` API untouched — the new logic runs once per open and respects any mode the caller set beforehand.

No changes to: `backend/database.py` (no SQL migration), pipeline runner, email brain, persona editor, Step 1, Step 2, Step 4.

## 7. Edge cases

- User fills Industry First, never clicks the link → Customer First state stays empty; backend validates on the filled side.
- User clicks the link, adds companies, clicks back-link, submits → `target_method: "industry_first"`, industries required, `account_list` still saved (might be empty if they didn't add any). No loss.
- User on Who to reach sub-step clicks "Back" → returns to Target market in the method they chose (pill stays).
- CSV with 60 rows → first 50 kept, remainder counted as `skipped`.
- CSV row matches an existing chip (case-insensitive name or domain) → skipped and counted.
- Profile row predates the new field (`profile_json` has no `target_method`) → resolved by the smart default in §4.6.
- Step 2 PDF extraction is still in-flight when the user reaches Step 3 and clicks the method-switch link → switching is allowed (it's a local toggle on Step 3, doesn't interact with PDF state). CSV import is also allowed; the existing cross-step `pdfState === "uploading"` "Next" gate on Step 2 still applies independently.

## 8. Success criteria

1. A user who knows their target accounts can complete onboarding without typing any industries.
2. A user who doesn't change anything sees an onboarding experience byte-identical to today except for one new link at the bottom of the Target market form.
3. After finishing onboarding, the dashboard's Run Scan modal opens in the tab matching `target_method`.
4. No new backend endpoints. No new frontend primitive components. All new UI is composed from existing pieces.

## 9. Open questions

None blocking. The following are deliberately deferred (not in this spec):

- Lookalike discovery (e.g. "find companies like Acme Corp") — separate method, future work.
- Signal-shape filters (recent funding, hiring SDRs) — orthogonal to the input-shape choice.
- Geography / revenue / tech-stack fields — require new profile fields; revisit when there's a concrete user need.
