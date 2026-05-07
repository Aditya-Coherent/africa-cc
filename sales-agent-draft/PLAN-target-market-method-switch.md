# Target Market Method Switch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a "Customer First" discovery method to Onboarding Step 3 · Target Market, letting users name specific target companies (with optional CSV import) instead of industries, and persist the choice as `target_method` so the dashboard's Run Scan modal opens in the matching tab.

**Architecture:** Zero new primitives. One flag (`target_method`) added to `profile_json` (no SQL migration). The existing `IndustryTagInput` is retargeted via two new props (`max`, `placeholder`) plus a string-shape adapter at the call site. One new `<input type="file">` clones the existing "Import PDF" label-button pattern. Sidebar shows a tiny amber pill when Customer First is active. The Run Scan modal auto-picks its default tab from the active profile's `target_method` via a `useEffect` keyed on `isOpen`.

**Tech Stack:** Next.js 14 (App Router), React, TypeScript, FastAPI, Pydantic, SQLAlchemy (JSONB blob — no schema change).

**Reference spec:** `SPEC-target-market-method-switch.md` at repo root.

---

## File Structure

### Files modified (existing)

| Path | Responsibility | Why it changes |
|---|---|---|
| [backend/accounts/schemas.py](backend/accounts/schemas.py) | `ProfileRequest` Pydantic model (request body for create/update) | Add `target_method` field with default. |
| [backend/api/schemas.py](backend/api/schemas.py) | `ProfileResponse` Pydantic model (response body) | Add `target_method` field with default. |
| [backend/api/profiles.py](backend/api/profiles.py) | `_profile_to_response` serialiser — reads `profile_json` into `ProfileResponse` | Read + normalise `target_method` (legacy smart default). |
| [frontend/lib/types.ts](frontend/lib/types.ts) | `UserProfile` TypeScript interface | Add `target_method` field. |
| [frontend/app/onboarding/page.tsx](frontend/app/onboarding/page.tsx) | Onboarding wizard — all step forms, state, save payloads | Add `target_method` + `accounts` state; render Customer First sub-view; thread `max`/`placeholder` props into `IndustryTagInput`; CSV import; sidebar pill; validation gate; save both arrays. |
| [frontend/contexts/run-modal-context.tsx](frontend/contexts/run-modal-context.tsx) | `RunModalProvider` — holds `selectedMode` state | (Optional, Task 9) Expose a setter that callers can invoke from useEffect. Already exposes `setMode`, so no change needed — keeping the file listed here only so reviewers know it was considered. |
| [frontend/components/dashboard/run-pipeline-modal.tsx](frontend/components/dashboard/run-pipeline-modal.tsx) | Run Scan modal | Add `useEffect` that calls `setMode(resolveDefaultMode(activeProfile))` when the modal transitions to open. |

### Files NOT changed (verified during plan drafting)

- `backend/database.py` — no SQL migration (JSONB blob holds it).
- `backend/accounts/seed.py` — seeds reference data only, not user profiles. The spec mentioned this file speculatively ("if seed profiles are created with a fixed dict"); they aren't.
- Pipeline runner, email brain, persona editor, Step 1, Step 2, Step 4 forms.

### State model inside onboarding

Today: a single `accountText: string` state (newline-joined) at [page.tsx:545](frontend/app/onboarding/page.tsx#L545), read at save time via `accountText.split("\n")…` (lines 869, 984). No UI currently binds to `accountText` — it's dead state maintained only for the save path.

After this plan: **replace** `accountText` with `accounts: string[]` — the Customer First chip input reads and mutates this directly. Save sites use `accounts` directly (no split/join round-trip).

---

## Pre-flight

- [ ] **Step 0a: Confirm you're on the correct branch**

Run: `git branch --show-current`
Expected: `feat/chunk-f-quota-pivot` (or whatever the worktree branch is — just verify it's not `main`/`feature/coherentconnect-v2`).

- [ ] **Step 0b: Confirm spec is committed**

Run: `git log --oneline -- SPEC-target-market-method-switch.md`
Expected: at least one commit touching the spec (most recent: `10cf7e5 docs(spec): revise target-market method-switch spec after review`).

- [ ] **Step 0c: Read the spec top-to-bottom**

Open `SPEC-target-market-method-switch.md` and skim §4 (Design) and §7 (Edge cases) once. Come back to it whenever a decision point isn't obvious in this plan.

---

## Task 1: Backend — add `target_method` to request/response schemas

**Files:**
- Modify: [backend/accounts/schemas.py:186-201](backend/accounts/schemas.py#L186-L201) (`ProfileRequest`)
- Modify: [backend/api/schemas.py:292-312](backend/api/schemas.py#L292-L312) (`ProfileResponse`)
- Modify: [backend/api/profiles.py:58-82](backend/api/profiles.py#L58-L82) (`_profile_to_response`)

### Step 1.1 — Add field to `ProfileRequest`

- [ ] **Add `target_method` literal to the Pydantic request model.**

At [backend/accounts/schemas.py:186](backend/accounts/schemas.py#L186), add after `target_company_sizes` (current last field at line 200):

```python
    target_method: Literal["industry_first", "company_first"] = "industry_first"
```

Also add `Literal` to the existing `typing`/`pydantic` imports at the top of the file. The imports at line 3 are:

```python
from typing import Any
from pydantic import BaseModel, Field
```

Change line 3 to:

```python
from typing import Any, Literal
```

### Step 1.2 — Add field to `ProfileResponse`

- [ ] **Mirror the field on the response model.**

At [backend/api/schemas.py:292](backend/api/schemas.py#L292) (class `ProfileResponse`), add after `icp_lead_persona_id` (line 312):

```python
    target_method: str = "industry_first"
```

(Response model uses plain `str` because old rows can legitimately lack the key and we want to normalise at read time in Task 1.3 — the default keeps uninitialised responses valid.)

### Step 1.3 — Normalise at read time in `_profile_to_response`

- [ ] **Add the legacy-profile smart default to the serialiser.**

At [backend/api/profiles.py:58-82](backend/api/profiles.py#L58-L82), inside `_profile_to_response`, after the existing `data = raw if isinstance(raw, dict) else json.loads(raw)` line, compute a resolved method BEFORE the `ProfileResponse(...)` call:

```python
    stored_method = data.get("target_method")
    if stored_method not in ("industry_first", "company_first"):
        account_list = data.get("account_list") or []
        target_industries = data.get("target_industries") or []
        stored_method = (
            "company_first"
            if account_list and not target_industries
            else "industry_first"
        )
```

Then add `target_method=stored_method,` to the `ProfileResponse(...)` kwargs block (anywhere, but keep the file tidy — put it right after `icp_lead_persona_id=…`).

### Step 1.4 — Run backend tests

- [ ] **Run the existing profile test suite.**

Run: `pytest backend/tests -k profile -v` (or the nearest equivalent in the repo — adjust path if tests live elsewhere).
Expected: all existing tests pass. No new tests yet.

If no profile tests exist, skip this step — we'll add a minimal one in Task 1.5.

### Step 1.5 — Add a smoke test for the legacy normaliser

- [ ] **Write a test that covers the three cases.**

Create or append to a test file (use the nearest existing backend test file — e.g. `backend/tests/test_profiles.py`):

```python
import json

from backend.api.profiles import _profile_to_response
from backend.database import UserProfile


def _make(profile_json: dict) -> UserProfile:
    return UserProfile(
        profile_id="test",
        auth_user_id="u1",
        user_name="t",
        profile_json=json.dumps(profile_json),
    )


def test_target_method_explicit_company_first():
    r = _profile_to_response(_make({"target_method": "company_first"}))
    assert r.target_method == "company_first"


def test_target_method_legacy_accounts_only():
    r = _profile_to_response(_make({
        "account_list": ["Acme"],
        "target_industries": [],
    }))
    assert r.target_method == "company_first"


def test_target_method_legacy_empty_defaults_to_industry_first():
    r = _profile_to_response(_make({}))
    assert r.target_method == "industry_first"
```

- [ ] **Run the new tests.**

Run: `pytest backend/tests/test_profiles.py -v`
Expected: three new tests pass.

### Step 1.6 — Commit backend changes

- [ ] **Commit.**

```bash
git add backend/accounts/schemas.py backend/api/schemas.py backend/api/profiles.py backend/tests/test_profiles.py
git commit -m "$(cat <<'EOF'
feat(profile): add target_method to profile schema + legacy normaliser

- Adds target_method ("industry_first" | "company_first") to
  ProfileRequest/ProfileResponse with "industry_first" default.
- Smart-defaults legacy rows missing the key: if account_list is populated
  and target_industries is empty, resolves to "company_first".
- No SQL migration — stored in profile_json JSONB blob.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 2: Frontend types — add `target_method` to `UserProfile`

**Files:**
- Modify: [frontend/lib/types.ts:530-552](frontend/lib/types.ts#L530-L552)

### Step 2.1 — Extend `UserProfile`

- [ ] **Add the field to the interface.**

At [frontend/lib/types.ts:544](frontend/lib/types.ts#L544), after `path_preference`, add:

```typescript
  target_method: "industry_first" | "company_first"
```

Field is required on the type because the backend always returns it (guaranteed by the normaliser from Task 1.3). Frontend code reading the profile won't need undefined-checks.

### Step 2.2 — Typecheck

- [ ] **Run typecheck to catch any existing call sites that construct `UserProfile` by hand.**

Run: `cd frontend && npx tsc --noEmit`
Expected: any failures should be from places that literally build `UserProfile` objects — fix by adding `target_method: "industry_first"`. Don't mass-edit; address each one thoughtfully.

If there are a lot of failures (>5), investigate whether adding it as `target_method?:` (optional) is more reasonable — but prefer required unless pain is high.

### Step 2.3 — Commit

- [ ] **Commit.**

```bash
git add frontend/lib/types.ts
# Plus any typecheck fixes.
git commit -m "$(cat <<'EOF'
feat(profile): add target_method to UserProfile TS type

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 3: Retarget `IndustryTagInput` — add `max` and `placeholder` props

**Files:**
- Modify: [frontend/app/onboarding/page.tsx:91-177](frontend/app/onboarding/page.tsx#L91-L177) (`IndustryTagInput`)

The component is the exact right shape (confirmed solid chips + Sparkles draft chips + footer counter). Only the hard-coded `5` cap and the hard-coded placeholder strings need parameterising.

### Step 3.1 — Add the two props to the type

- [ ] **Extend the component's prop type.**

Change the prop destructuring + type at [page.tsx:93-102](frontend/app/onboarding/page.tsx#L93-L102):

```typescript
function IndustryTagInput({
  tags, onAdd, onRemove, drafts = [], onConfirmDraft, onDismissDraft,
  max = 5,
  placeholder,
}: {
  tags: IndustryTarget[];
  onAdd: (name: string) => void;
  onRemove: (id: string) => void;
  drafts?: string[];
  onConfirmDraft?: (v: string) => void;
  onDismissDraft?: (v: string) => void;
  max?: number;
  placeholder?: string;
}) {
```

### Step 3.2 — Replace hard-coded `5`s with `max`

- [ ] **Thread `max` through the four usage sites.**

Change each literal `5` to `max` at these lines:

- [page.tsx:108](frontend/app/onboarding/page.tsx#L108) — `if (v && tags.length < max) {`
- [page.tsx:145](frontend/app/onboarding/page.tsx#L145) — `onClick={() => { if (tags.length < max) { … } }}`
- [page.tsx:155](frontend/app/onboarding/page.tsx#L155) — `{tags.length < max && (`
- [page.tsx:167](frontend/app/onboarding/page.tsx#L167) — `{tags.length}/{max} · Press Enter to add`
- [page.tsx:169](frontend/app/onboarding/page.tsx#L169) — inside the "Keep all" onClick: `if (tags.length < max) { … }`

### Step 3.3 — Use `placeholder` prop, with existing copy as fallback

- [ ] **Override the placeholder when provided.**

At [page.tsx:158](frontend/app/onboarding/page.tsx#L158), change:

```typescript
placeholder={tags.length === 0 && activeDrafts.length === 0 ? "Type an industry, press Enter…" : "add industry…"}
```

to:

```typescript
placeholder={
  placeholder
    ? (tags.length === 0 && activeDrafts.length === 0 ? placeholder : "add…")
    : (tags.length === 0 && activeDrafts.length === 0 ? "Type an industry, press Enter…" : "add industry…")
}
```

This way the industry-first call site keeps identical copy (no prop → fallback branch), and the customer-first call site can pass its own placeholder.

### Step 3.4 — Sanity-check the existing Industry First call site still compiles

- [ ] **Run typecheck.**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean. The existing `<IndustryTagInput … />` at [page.tsx:2270-2277](frontend/app/onboarding/page.tsx#L2270-L2277) omits the new props, which default to `max=5` / no placeholder override — identical behaviour.

### Step 3.5 — Commit

- [ ] **Commit.**

```bash
git add frontend/app/onboarding/page.tsx
git commit -m "$(cat <<'EOF'
refactor(onboarding): parameterise IndustryTagInput max + placeholder

Threads the previously hard-coded 5-cap through a `max` prop (default 5)
and adds an optional `placeholder` override. No behavioural change for
existing call sites.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 4: Onboarding state — add `target_method` + replace `accountText` with `accounts`

**Files:**
- Modify: [frontend/app/onboarding/page.tsx](frontend/app/onboarding/page.tsx) — state block around line 545, save payloads at 859-882 and ~979-990, profile-load effects at 938 and 1059.

### Step 4.1 — Add `target_method` state

- [ ] **Declare the new state variable.**

Near [page.tsx:545](frontend/app/onboarding/page.tsx#L545) (where `accountText` lives today), add:

```typescript
const [targetMethod, setTargetMethod] = useState<"industry_first" | "company_first">("industry_first");
```

### Step 4.2 — Replace `accountText` with `accounts: string[]`

- [ ] **Swap the state type.**

Change [page.tsx:545](frontend/app/onboarding/page.tsx#L545) from:

```typescript
const [accountText, setAccountText] = useState("");
```

to:

```typescript
const [accounts, setAccounts] = useState<string[]>([]);
```

- [ ] **Update the save payloads.**

At [page.tsx:869](frontend/app/onboarding/page.tsx#L869) and the second payload around line 984, change:

```typescript
account_list: accountText.split("\n").map(s => s.trim()).filter(Boolean),
```

to:

```typescript
account_list: accounts,
```

Also add `target_method: targetMethod,` to both payloads (put it next to `path_preference`).

- [ ] **Update the profile-load effects.**

At [page.tsx:938](frontend/app/onboarding/page.tsx#L938) and [page.tsx:1059](frontend/app/onboarding/page.tsx#L1059), change:

```typescript
setAccountText((existingProfile.account_list ?? []).join("\n"));
```

to:

```typescript
setAccounts(existingProfile.account_list ?? []);
setTargetMethod(existingProfile.target_method ?? "industry_first");
```

### Step 4.3 — Verify no other references to `accountText` remain

- [ ] **Grep for leftovers.**

Run: `cd frontend && grep -n accountText app/onboarding/page.tsx`
Expected: no output. If any remain, update them to the new `accounts` shape.

### Step 4.4 — Typecheck

- [ ] **Run typecheck.**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean. If `CreateProfileRequest` complains about the missing `target_method` field, add it (this is a derived `Omit<UserProfile, "profile_id">` at types.ts:567, so it should pick it up automatically from Task 2).

### Step 4.5 — Commit

- [ ] **Commit.**

```bash
git add frontend/app/onboarding/page.tsx
git commit -m "$(cat <<'EOF'
feat(onboarding): add targetMethod state + switch accountText to accounts array

Prep for the Customer First sub-view. Replaces the newline-string backing
(no UI ever bound to it) with a clean string[] that the chip input can
mutate directly. No behavioural change for the Industry First path.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 5: Render Customer First sub-view (state branch inside Target market)

**Files:**
- Modify: [frontend/app/onboarding/page.tsx:2253-2314](frontend/app/onboarding/page.tsx#L2253-L2314) (the `if (subStep === 1)` branch inside `StepFindICP`)
- Modify: [page.tsx:1265](frontend/app/onboarding/page.tsx#L1265) — the `<StepFindICP … />` render site (thread new props).
- Modify: [page.tsx:2123-2147](frontend/app/onboarding/page.tsx#L2123-L2147) — component declaration (add new props).

### Step 5.1 — Thread new props through `StepFindICP`

- [ ] **Extend the render site.**

At [page.tsx:1265](frontend/app/onboarding/page.tsx#L1265), add to the props list:

```tsx
targetMethod={targetMethod}
setTargetMethod={setTargetMethod}
accounts={accounts}
setAccounts={setAccounts}
```

- [ ] **Extend the component signature.**

At [page.tsx:2123-2147](frontend/app/onboarding/page.tsx#L2123-L2147), add the four props to both the destructure and the type:

```typescript
function StepFindICP({
  subStep,
  industries, onAddIndustry, onRemoveIndustry,
  companySizes, onToggleSize,
  personas, setPersonas,
  leadStrategy, setLeadStrategy,
  leadPersonaId, setLeadPersonaId,
  suggestedIndustries = [],
  targetMethod, setTargetMethod,
  accounts, setAccounts,
  viewOnly = false,
}: {
  subStep: 1 | 2;
  industries: IndustryTarget[];
  onAddIndustry: (name: string) => void;
  onRemoveIndustry: (id: string) => void;
  companySizes: string[];
  onToggleSize: (val: string) => void;
  personas: ICPPersona[];
  setPersonas: (p: ICPPersona[]) => void;
  leadStrategy: "specific" | "all";
  setLeadStrategy: (s: "specific" | "all") => void;
  leadPersonaId: number | null;
  setLeadPersonaId: (id: number | null) => void;
  suggestedIndustries?: string[];
  targetMethod: "industry_first" | "company_first";
  setTargetMethod: (m: "industry_first" | "company_first") => void;
  accounts: string[];
  setAccounts: (v: string[]) => void;
  viewOnly?: boolean;
}) {
```

### Step 5.2 — Add state + helpers inside `StepFindICP` for the Customer First chip input

- [ ] **Derive an adapter.**

Near the top of `StepFindICP` (just after the existing `const [dismissedIndustryDrafts, …]` at line 2148), add:

```typescript
// Customer First chip-input adapter — IndustryTagInput speaks IndustryTarget[],
// but account_list is stored as string[]. Wrap for display; unwrap for mutation.
const accountTags: IndustryTarget[] = accounts.map(name => ({
  industry_id: name,
  display_name: name,
  order: "both",
  first_order_description: "",
  second_order_description: "",
  use_builtin: false,
}));
const addAccount = (name: string) => {
  const v = name.trim();
  if (!v) return;
  if (accounts.some(a => a.toLowerCase() === v.toLowerCase())) return;
  if (accounts.length >= 50) return;
  setAccounts([...accounts, v]);
};
const removeAccount = (id: string) => {
  setAccounts(accounts.filter(a => a !== id));
};

// CSV import counters — shown as "Imported N · skipped M" below the chip input.
const [importCounts, setImportCounts] = useState<{ imported: number; skipped: number } | null>(null);
```

### Step 5.3 — Branch the sub-step 1 render by `targetMethod`

- [ ] **Split the target-market render.**

Replace the current `if (subStep === 1) { return <div> … </div>; }` block at [page.tsx:2253-2314](frontend/app/onboarding/page.tsx#L2253-L2314) with:

```tsx
if (subStep === 1 && targetMethod === "industry_first") {
  return (
    <div>
      <StepHeader step={3} title="Target Market" subtitle="Define the industries and company sizes you sell into." />
      {/* ── existing Industries input block ── */}
      <div style={fg}>
        <label style={lbl}>Industries you target</label>
        {viewOnly ? (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {industries.length === 0
              ? <span style={{ fontSize: 13, color: "var(--text-muted)" }}>—</span>
              : industries.map(t => (
                  <span key={t.industry_id} style={{ fontSize: 12, padding: "4px 12px", borderRadius: 20, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 500 }}>{t.display_name}</span>
                ))}
          </div>
        ) : (
          <>
            <IndustryTagInput
              tags={industries}
              onAdd={onAddIndustry}
              onRemove={onRemoveIndustry}
              drafts={industryDrafts}
              onConfirmDraft={d => setDismissedIndustryDrafts(prev => { const n = new Set(prev); n.delete(d); return n; })}
              onDismissDraft={d => setDismissedIndustryDrafts(prev => new Set([...prev, d]))}
            />
            {industries.length < 5 && suggestions.filter(s => !industryDrafts.some(d => d.toLowerCase() === s.toLowerCase())).length > 0 && (
              <div style={{ marginTop: 10 }}>
                <span style={{ fontSize: 10, color: "var(--text-xmuted)", display: "block", marginBottom: 5 }}>Quick add:</span>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                  {suggestions.filter(s => !industryDrafts.some(d => d.toLowerCase() === s.toLowerCase())).slice(0, 8).map(s => (
                    <button key={s} onClick={() => onAddIndustry(s)} style={{ padding: "3px 10px", fontSize: 11, borderRadius: 12, border: "1px dashed var(--border)", background: "transparent", color: "var(--text-muted)", cursor: "pointer" }}>
                      + {s}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* ── existing Company size block ── */}
      <div style={fg}>
        <label style={lbl}>Company size (employees)</label>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {viewOnly && companySizes.filter(s => s !== "any").length === 0 && <span style={{ fontSize: 13, color: "var(--text-muted)" }}>—</span>}
          {SIZE_OPTIONS.map(opt => {
            const active = companySizes.includes(opt.value);
            return viewOnly ? (
              active && opt.value !== "any" ? (
                <span key={opt.value} style={{ padding: "7px 16px", borderRadius: 20, fontSize: 12, fontWeight: 500, border: "1.5px solid var(--accent)", background: "var(--accent-light)", color: "var(--accent)" }}>{opt.label}</span>
              ) : null
            ) : (
              <button key={opt.value} onClick={() => onToggleSize(opt.value)} style={{ padding: "7px 16px", borderRadius: 20, fontSize: 12, fontWeight: 500, border: `1.5px solid ${active ? "var(--accent)" : "var(--border)"}`, background: active ? "var(--accent-light)" : "var(--surface)", color: active ? "var(--accent)" : "var(--text-secondary)", cursor: "pointer", transition: "all 150ms" }}>
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* ── Method switch link (new) ── */}
      {!viewOnly && (
        <div style={{ marginTop: 24, paddingTop: 16, borderTop: "1px dashed var(--border)" }}>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>
            Already know the exact companies you want to target?
          </div>
          <button
            type="button"
            onClick={() => setTargetMethod("company_first")}
            aria-label="Switch to Customer First method"
            style={{
              background: "transparent",
              border: "none",
              borderBottom: "1px dotted var(--accent)",
              padding: 0,
              color: "var(--accent)",
              fontSize: 12,
              fontWeight: 500,
              cursor: "pointer",
              fontFamily: "inherit",
            }}
          >
            Do you wish to find your ICP by a different method? →
          </button>
        </div>
      )}
    </div>
  );
}

if (subStep === 1 && targetMethod === "company_first") {
  return <TargetMarketCustomerFirst
    accounts={accounts}
    accountTags={accountTags}
    addAccount={addAccount}
    removeAccount={removeAccount}
    companySizes={companySizes}
    onToggleSize={onToggleSize}
    setTargetMethod={setTargetMethod}
    setAccounts={setAccounts}
    importCounts={importCounts}
    setImportCounts={setImportCounts}
    viewOnly={viewOnly}
  />;
}
```

### Step 5.4 — Add the `TargetMarketCustomerFirst` sub-component

- [ ] **Define the new sub-component in the same file** (just above `StepFindICP` at [page.tsx:2123](frontend/app/onboarding/page.tsx#L2123)):

```tsx
function TargetMarketCustomerFirst({
  accounts, accountTags, addAccount, removeAccount,
  companySizes, onToggleSize,
  setTargetMethod, setAccounts,
  importCounts, setImportCounts,
  viewOnly,
}: {
  accounts: string[];
  accountTags: IndustryTarget[];
  addAccount: (name: string) => void;
  removeAccount: (id: string) => void;
  companySizes: string[];
  onToggleSize: (val: string) => void;
  setTargetMethod: (m: "industry_first" | "company_first") => void;
  setAccounts: (v: string[]) => void;
  importCounts: { imported: number; skipped: number } | null;
  setImportCounts: (v: { imported: number; skipped: number } | null) => void;
  viewOnly: boolean;
}) {
  async function handleCsv(file: File) {
    const text = await file.text();
    const lines = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
    let imported = 0;
    let skipped = 0;
    const existingLower = new Set(accounts.map(a => a.toLowerCase()));
    const nextAccounts = [...accounts];
    for (const line of lines) {
      // Accept either "name" or "name,domain" — pick the name column (first non-empty cell).
      const cells = line.split(",").map(c => c.trim()).filter(Boolean);
      const value = cells[0];
      if (!value) { skipped += 1; continue; }
      if (existingLower.has(value.toLowerCase())) { skipped += 1; continue; }
      if (nextAccounts.length >= 50) { skipped += 1; continue; }
      nextAccounts.push(value);
      existingLower.add(value.toLowerCase());
      imported += 1;
    }
    setAccounts(nextAccounts);
    setImportCounts({ imported, skipped });
  }

  return (
    <div>
      {/* Back control */}
      {!viewOnly && (
        <div style={{ marginBottom: 16 }}>
          <button
            type="button"
            onClick={() => setTargetMethod("industry_first")}
            aria-label="Switch back to Industry First method"
            style={{
              display: "inline-flex", alignItems: "center", gap: 6,
              padding: "5px 10px", borderRadius: 7, fontSize: 11, fontWeight: 500,
              border: "1px solid var(--border)", background: "var(--surface)",
              color: "var(--text-secondary)", cursor: "pointer", fontFamily: "inherit",
            }}
          >
            ← Back to Industry First
          </button>
        </div>
      )}

      {/* Header row: title + method badge + Import CSV button */}
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12, marginBottom: 16 }}>
        <div>
          <div style={{ fontSize: 10, fontWeight: 700, color: "var(--accent)", letterSpacing: "0.1em", textTransform: "uppercase", marginBottom: 10 }}>
            Step 3
          </div>
          <h2 style={{ fontSize: 26, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.025em", marginBottom: 8, lineHeight: 1.2, display: "inline-flex", alignItems: "center", gap: 10 }}>
            Target Market
            <span style={{
              display: "inline-flex", alignItems: "center", gap: 4,
              fontSize: 10, fontWeight: 600, letterSpacing: "0.2px",
              padding: "2px 8px", borderRadius: 999,
              background: "var(--accent-light)", border: "1px solid var(--accent)", color: "var(--accent)",
            }}>
              • Customer First
            </span>
          </h2>
          <p style={{ fontSize: 13, color: "var(--text-muted)", lineHeight: 1.55, marginBottom: 0 }}>
            Name the companies you want to target. We'll enrich them and find buyers on your personas.
          </p>
        </div>
        {!viewOnly && (
          <label htmlFor="csv-accounts-upload" style={{
            flexShrink: 0, display: "flex", alignItems: "center", gap: 6,
            padding: "7px 13px", borderRadius: 8, fontSize: 12, fontWeight: 600,
            border: "1px solid var(--border)", background: "var(--surface)",
            color: "var(--text-muted)", cursor: "pointer", whiteSpace: "nowrap", marginTop: 28,
          }}>
            <FileUp size={12} /> Import CSV
          </label>
        )}
      </div>

      <input id="csv-accounts-upload" type="file" accept=".csv,.txt" style={{ display: "none" }}
        onChange={e => { const f = e.target.files?.[0]; if (f) handleCsv(f); e.target.value = ""; }} />

      {/* Target companies chip input */}
      <div style={fg}>
        <label style={lbl}>Target companies</label>
        {viewOnly ? (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {accounts.length === 0
              ? <span style={{ fontSize: 13, color: "var(--text-muted)" }}>—</span>
              : accounts.map(a => (
                  <span key={a} style={{ fontSize: 12, padding: "4px 12px", borderRadius: 20, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 500 }}>{a}</span>
                ))}
          </div>
        ) : (
          <>
            <IndustryTagInput
              tags={accountTags}
              onAdd={addAccount}
              onRemove={removeAccount}
              max={50}
              placeholder="Type a company name or domain, press Enter…"
            />
            {importCounts && (
              <div style={{ marginTop: 6, fontSize: 11, color: "var(--text-muted)" }}>
                Imported {importCounts.imported} · skipped {importCounts.skipped}
              </div>
            )}
          </>
        )}
      </div>

      {/* Company size block — identical to Industry First */}
      <div style={fg}>
        <label style={lbl}>Company size (employees) <span style={{ fontSize: 10, fontWeight: 400, color: "var(--text-xmuted)" }}>— optional</span></label>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          {SIZE_OPTIONS.map(opt => {
            const active = companySizes.includes(opt.value);
            return viewOnly ? (
              active && opt.value !== "any" ? (
                <span key={opt.value} style={{ padding: "7px 16px", borderRadius: 20, fontSize: 12, fontWeight: 500, border: "1.5px solid var(--accent)", background: "var(--accent-light)", color: "var(--accent)" }}>{opt.label}</span>
              ) : null
            ) : (
              <button key={opt.value} onClick={() => onToggleSize(opt.value)} style={{ padding: "7px 16px", borderRadius: 20, fontSize: 12, fontWeight: 500, border: `1.5px solid ${active ? "var(--accent)" : "var(--border)"}`, background: active ? "var(--accent-light)" : "var(--surface)", color: active ? "var(--accent)" : "var(--text-secondary)", cursor: "pointer", transition: "all 150ms" }}>
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Info note */}
      <div style={{ marginTop: 8, padding: "10px 12px", borderRadius: 8, background: "var(--accent-light)", border: "1px dashed var(--accent)", fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5 }}>
        Customer First uses your list as the seed. We'll enrich each company and find buyers on your personas.
      </div>
    </div>
  );
}
```

### Step 5.5 — Typecheck and hot-reload

- [ ] **Typecheck.**

Run: `cd frontend && npx tsc --noEmit`
Expected: clean.

- [ ] **Start the dev server and click through manually.**

Run: `cd frontend && npm run dev` (background OK).
Visit `/onboarding` → go to Step 3. Verify:
- Industry First looks identical to before, plus the new dashed divider + link at the bottom.
- Clicking the link flips to Customer First view.
- Typing a company name + Enter adds a chip.
- Clicking "← Back to Industry First" returns, industries still intact.

### Step 5.6 — Commit

- [ ] **Commit.**

```bash
git add frontend/app/onboarding/page.tsx
git commit -m "$(cat <<'EOF'
feat(onboarding): Customer First target-market sub-view + CSV import

- Adds a method switch link at the bottom of Industry First and a back
  button on the Customer First view.
- Reuses IndustryTagInput for the company chip list (max=50, custom
  placeholder, string-shape adapter at call site).
- Clones the Import PDF label-button pattern for Import CSV. Parses
  one-per-line or name,domain CSVs client-side; dedupes case-insensitively;
  shows "Imported N · skipped M" summary.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 6: Sidebar pill when Customer First is active

**Files:**
- Modify: [frontend/app/onboarding/page.tsx:1197-1216](frontend/app/onboarding/page.tsx#L1197-L1216) — sub-step rows in the sidebar.

### Step 6.1 — Thread `targetMethod` into scope of the sidebar block

The sidebar block is inside the main wizard component (outside `StepFindICP`), and `targetMethod` is already a state there (from Task 4). No prop threading needed — just read the state directly.

### Step 6.2 — Render the pill inline after the label when `company_first`

- [ ] **Modify the sub-step row render.**

At [page.tsx:1208-1210](frontend/app/onboarding/page.tsx#L1208-L1210), change:

```tsx
<span style={{ fontSize: 11, fontWeight: subActive ? 600 : 400, color: subActive ? "var(--accent)" : subDone ? "var(--text-secondary)" : "var(--text-xmuted)", transition: "all 150ms" }}>
  {sub.label}
</span>
```

to:

```tsx
<span style={{ fontSize: 11, fontWeight: subActive ? 600 : 400, color: subActive ? "var(--accent)" : subDone ? "var(--text-secondary)" : "var(--text-xmuted)", transition: "all 150ms", display: "inline-flex", alignItems: "center", gap: 6 }}>
  {sub.label}
  {targetMethod === "company_first" && (
    <span style={{
      fontSize: 9.5, fontWeight: 600, letterSpacing: "0.2px",
      padding: "1px 6px", borderRadius: 999,
      background: "var(--accent-light)", border: "1px solid var(--accent)", color: "var(--accent)",
    }}>
      • Customer First
    </span>
  )}
</span>
```

### Step 6.3 — Verify in browser

- [ ] **Click through.**

Dev server still running? Re-open `/onboarding`. Toggle to Customer First on Step 3. Confirm:
- Pill appears next to "Target market" label in the sidebar.
- Advance to "Who to reach" — pill persists on "Who to reach" label too.
- Click back to Industry First — pill disappears on both.

### Step 6.4 — Commit

- [ ] **Commit.**

```bash
git add frontend/app/onboarding/page.tsx
git commit -m "$(cat <<'EOF'
feat(onboarding): sidebar "Customer First" pill on Step 3 sub-steps

Persists the method badge next to both "Target market" and "Who to reach"
labels when target_method is company_first, so the user keeps seeing
which method they picked on sub-step 2.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 7: Validation — "Next" gate on Target market respects method

**Files:**
- Modify: [frontend/app/onboarding/page.tsx:728-744](frontend/app/onboarding/page.tsx#L728-L744) — `goNext()` function.

### Step 7.1 — Branch the sub-step-1 rule by method

- [ ] **Replace the current check.**

At [page.tsx:739](frontend/app/onboarding/page.tsx#L739), change:

```typescript
if (step === 3 && icpSubStep === 1 && industries.length === 0) { setError("Add at least one target industry before continuing."); return; }
```

to:

```typescript
if (step === 3 && icpSubStep === 1) {
  if (targetMethod === "industry_first" && industries.length === 0) {
    setError("Add at least one target industry before continuing.");
    return;
  }
  if (targetMethod === "company_first" && accounts.length === 0) {
    setError("Add at least one target company before continuing.");
    return;
  }
}
```

### Step 7.2 — Verify by hand

- [ ] **In the browser:**
  - Industry First with zero industries → clicking Next shows "Add at least one target industry…".
  - Switch to Customer First (industries still zero). Clicking Next shows "Add at least one target company…".
  - Add one company → Next advances to "Who to reach".

### Step 7.3 — Commit

- [ ] **Commit.**

```bash
git add frontend/app/onboarding/page.tsx
git commit -m "$(cat <<'EOF'
feat(onboarding): method-aware validation gate on Target market step

Requires at least one industry in Industry First mode, or at least one
target company in Customer First mode. company_sizes stays optional in
both.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 8: Run Scan modal — auto-open in the method's matching tab

**Files:**
- Modify: [frontend/components/dashboard/run-pipeline-modal.tsx:78-91](frontend/components/dashboard/run-pipeline-modal.tsx#L78-L91) — add a `useEffect` that runs when the modal opens.

### Step 8.1 — Add a helper + effect

- [ ] **Add the resolver.**

Near the top of [run-pipeline-modal.tsx](frontend/components/dashboard/run-pipeline-modal.tsx) (after imports but before `RunPipelineModal`), add:

```typescript
function resolveDefaultMode(profile: UserProfile | null | undefined): "industry_first" | "company_first" {
  if (!profile) return "industry_first";
  if (profile.target_method === "company_first" || profile.target_method === "industry_first") {
    return profile.target_method;
  }
  // Fallback smart default (should not hit now that the backend normalises,
  // but keeps the modal safe if an older profile is cached client-side).
  const accounts = profile.account_list ?? [];
  const industries = profile.target_industries ?? [];
  return accounts.length > 0 && industries.length === 0 ? "company_first" : "industry_first";
}
```

Also add the `UserProfile` type to the existing type imports at the top of the file.

- [ ] **Call it on open.**

Inside `RunPipelineModal`, add a new `useEffect` just after the reset effect at [line 79](frontend/components/dashboard/run-pipeline-modal.tsx#L79):

```typescript
// Open the modal in the method the profile chose (industry_first / company_first).
// Only runs at open-time so we don't fight the user if they manually switch tabs.
// Skipped for product_first because that mode is invoked from a different entry point.
useEffect(() => {
  if (!isOpen) return;
  if (selectedMode === "product_first") return;
  const defaultMode = resolveDefaultMode(activeProfile);
  if (defaultMode !== selectedMode) setMode(defaultMode);
  // Intentionally only depend on isOpen — we want this to fire once per open.
  // eslint-disable-next-line react-hooks/exhaustive-deps
}, [isOpen]);
```

### Step 8.2 — Verify

- [ ] **Click through.**
  - Finish onboarding with Industry First → hit dashboard → open Run Scan. Expected: "Industry First" tab active.
  - Finish onboarding with Customer First → dashboard → Run Scan. Expected: "Customer First" tab active, chips are the target companies you entered.

### Step 8.3 — Commit

- [ ] **Commit.**

```bash
git add frontend/components/dashboard/run-pipeline-modal.tsx
git commit -m "$(cat <<'EOF'
feat(run-scan): open in the profile's target_method tab on first open

Reads profile.target_method when the modal transitions to open and calls
setMode() to the matching tab. Falls back to the smart default
(account_list populated + target_industries empty → company_first) for
any pre-normalisation client cache. No-op for product_first.

Co-Authored-By: Claude Opus 4.7 <noreply@anthropic.com>
EOF
)"
```

---

## Task 9: End-to-end sanity pass

### Step 9.1 — Legacy profile test (manual)

- [ ] **Load an existing account that pre-dates this feature.**

Using a test DB or the local dev DB, open an existing profile. Expected:
- If it has only `account_list` populated (no industries): dashboard Run Scan opens in Customer First tab; onboarding edit opens in Customer First.
- Otherwise: opens in Industry First (today's behaviour).

### Step 9.2 — Edge case: user toggles mid-flow

- [ ] **Confirm data is preserved both ways.**

In a fresh onboarding:
1. Industry First → add 3 industries.
2. Switch to Customer First → add 2 companies.
3. Switch back to Industry First. Expected: 3 industries still there.
4. Submit. Check `GET /api/profiles/{id}` returns both `target_industries: [3 items]` and `account_list: [2 items]`, and `target_method: "industry_first"`.

### Step 9.3 — Edge case: CSV with >50 rows + duplicates

- [ ] **Import a 60-row CSV, with 5 rows that duplicate existing chips.**

Expected: 50 chips total after import, summary shows `Imported N · skipped M` where `imported + skipped == 60`.

### Step 9.4 — Final typecheck + lint

- [ ] **Run both.**

```bash
cd frontend && npx tsc --noEmit && npm run lint
```

Expected: clean.

### Step 9.5 — Push the branch (optional — only if user has asked for a PR)

- [ ] **Check with the user.**

Running anything that touches remote is out of auto-mode scope. Only push if explicitly requested.

---

## Rollback

If something breaks after deployment:

- Backend alone can roll back by reverting Task 1's commit — the frontend gracefully handles a missing `target_method` on the response (would drop it; existing state defaults to `"industry_first"`).
- Frontend alone can roll back by reverting Tasks 2–8 commits — the extra `target_method` key in the saved JSON is ignored by any consumer that doesn't read it.
- No data migration, so rollback is always safe.

---

## Out of scope (explicitly deferred per spec §9)

- Lookalike discovery.
- Signal-shape filters (recent funding, hiring SDRs).
- Geography / revenue / tech-stack profile fields.
- New reusable primitive components (we're retargeting, not rewriting).

---

## Done when

1. A user who knows their target accounts finishes onboarding without typing any industries.
2. A user who doesn't touch the new link sees an onboarding experience byte-identical to today except for the dashed divider + link at the bottom of Target market.
3. Dashboard's Run Scan modal opens in the tab matching `target_method` on the first scan after onboarding.
4. No new backend endpoints. No new frontend primitives. All new UI composed from existing pieces.
