# Industry-Layer Inventory — Deliverable 1

Read-only audit of where the trend/impact half and the company/enrichment half of the pipeline currently store their outputs, what is reliably populated, and what's missing for a `company → recent industry events` join.

**Method:** Direct file reads of [impact_mapper.py](impact_mapper.py), [trend_discoverer.py](trend_discoverer.py), [embedder.py](embedder.py), [common.py](common.py), [runner.py](runner.py), [free_deep_research.py](free_deep_research.py), [company_enricher.py](company_enricher.py), [../database.py](../database.py), [../bridge/lead_generator.py](../bridge/lead_generator.py), [../cache.py](../cache.py). No code executed. No tables/paths invented — anything I couldn't confirm is flagged as **GAP**.

---

## Q1. Where does `impact_mapper.py` output get persisted?

Three places, in order of authority:

1. **Per-run JSON file on disk** — [impact_mapper.py:447-449](impact_mapper.py#L447-L449)
   `{run_dir}/industry_impacts.json` — full list of `{trend_label, trend_description, trend_depth, direct_industries, indirect_industries, enrichment}` dicts. Written every run.

2. **Shared cross-run cache on disk** — [impact_mapper.py:393-394, 451-457](impact_mapper.py#L393-L457)
   - `{data_dir}/shared_impacts.json` — same shape as above
   - `{data_dir}/shared_enrichments.json` — `{trend_label: enrichment_dict}` map from `enrich_for_sales`
   - `{data_dir}/shared_impacts_cache_key.txt` — md5 of sorted trend labels (cache invalidation key)
   These already exist on your disk: see git status (`shared_impacts.json`, `shared_enrichments.json`, `shared_impacts_cache_key.txt` are all modified).

3. **Postgres `trends` table** — but only after a transform. The raw `impacts_data` from `ImpactMapperStep` is **not** written directly. The flow is:
   - [runner.py:659-678](../bridge/lead_generator.py) — `LeadGeneratorStep.run` calls `transform_trends_for_frontend(tree=trends_tree, impacts=impacts_data)` which produces `trend_dicts` by walking the trends tree and merging in impact data per label ([lead_generator.py:39-104](../bridge/lead_generator.py#L39-L104)).
   - [runner.py:375-403](runner.py#L375-L403) — `_persist_results` then inserts each `trend_dict` into the `trends` table via SQLAlchemy.
   - The `trends` table schema is at [../database.py:71-101](../database.py#L71-L101). Relevant columns: `title`, `summary`, `direct_impact` (JSON), `indirect_impact` (JSON), `causal_chain` (JSON), `target_roles` (JSON), `midsize_pain_points` (JSON), `industries` (JSON), `created_at` (DateTime).

**Verdict:** Impact-mapper output exists in **two queryable places**: (a) the Postgres `trends` table after a successful run, joined to a `run_id`; (b) the JSON files on disk as a fallback / cross-run cache. The disk cache is keyed by trend-label hash, **not** by trend ID, and it loses the run_id linkage.

For `industry_match.py` I will read from the **`trends` table** as the primary source, and treat the JSON files as a reference / fallback. Confirm before I commit to that.

---

## Q2. Which fields are reliably populated vs empty?

From the LLM prompt at [impact_mapper.py:162-175](impact_mapper.py#L162-L175) and the persistence at [lead_generator.py:73-99](../bridge/lead_generator.py#L73-L99):

| Field (in `trends` table) | Source | Populated? |
|---|---|---|
| `title` | trend tree node label | **always** |
| `summary` | trend tree node description | usually present (comes from trend_discoverer LLM) |
| `direct_impact` (JSON list of strings) | `extract_direct` LLM call → name extracted from `IndustryEntry` dicts | **always non-empty** unless LLM call fails (fallback at [impact_mapper.py:244-246](impact_mapper.py#L244-L246) inserts the trend label itself) |
| `indirect_impact` (JSON list of strings) | `extract_indirect` LLM call | usually present, occasionally empty (LLM is told "quality over quantity") |
| `causal_chain` (JSON list) | `enrich_for_sales` enrichment, **only for first 20 trends per run** ([impact_mapper.py:477](impact_mapper.py#L477)) | **partially populated** — top 20 only. Trends 21+ have `causal_chain = []`. |
| `target_roles` | `enrich_for_sales` (top 20 only) | partially populated |
| `midsize_pain_points` | `enrich_for_sales` (top 20 only) | partially populated |
| `event_5w1h`, `buying_intent`, `affected_companies`, `pitch_angle`, `evidence_citations`, `who_needs_help` | trend tree node fields populated by `trend_discoverer` | **GAP** — I have not yet verified these are filled. They appear in the schema and the trend dict copy in [lead_generator.py:85-98](../bridge/lead_generator.py#L85-L98) but I haven't confirmed `trend_discoverer` actually writes them. Will verify before relying on them. |
| `article_snippets` (JSON list) | `sample_titles[:5]` from trend tree leaf nodes | **always present** for leaf trends |
| `source_links` | `node.get("source_links", [])` | **GAP** — I did not find where `source_links` gets attached to tree nodes. May be empty in practice. |

**Honest finding:** The `causal_chain` only exists for the top 20 trends per run. If your match function returns trend #25, the generic causal chain will be empty and you'll have to rely entirely on the per-company chain (Deliverable 3) — which is fine, just a constraint to know.

---

## Q3. Trend → industry mapping shape

- **Two layers**: `direct_industries` and `indirect_industries`. Both produced by separate LLM calls in the LangGraph state machine ([impact_mapper.py:210-292](impact_mapper.py#L210-L292)).
- **Internal shape**: list of `IndustryEntry = {name: str, reasoning: str}` ([impact_mapper.py:34-36](impact_mapper.py#L34-L36)). The reasoning is a single LLM-written sentence per industry.
- **Persisted shape in Postgres**: only the **names** survive — `lead_generator._extract_industry_names` strips reasoning and stores `direct_impact` / `indirect_impact` as flat lists of strings. **The reasoning is dropped.**
- **Volume**: prompt at [impact_mapper.py:227](impact_mapper.py#L227) says "do not artificially limit", capped to 30 entries by the parser ([impact_mapper.py:127](impact_mapper.py#L127)). Indirect is capped to 15 by the prompt.
- **Industry name normalisation / dedup**: handled separately by `industry_filter.py` (not yet read for this report — flagged as a follow-up if names look noisy at match time).

**Implication for matching:** I lose the per-industry reasoning if I read from Postgres. If I want it, I have to read from `shared_impacts.json` instead. Decision needed — see "Open questions" at the bottom.

---

## Q4. Trend → source articles linkage

- The trend tree **does** carry `article_ids` on every leaf node — [trend_discoverer.py:62, 296-335, 599-609](trend_discoverer.py#L62) — and `to_dict()` writes them out for leaf nodes only at [trend_discoverer.py:90-92](trend_discoverer.py#L90-L92). So the persisted `trends_tree.json` and `shared_trends_tree.json` contain `article_ids` per leaf.
- The Postgres `articles` table ([database.py:21-42](../database.py#L21-L42)) has `id, title, url, source, published_at` — exactly what's needed to render "source headlines" with timestamps.
- **Linkage path**: `trend label → leaf node in trends_tree.json → article_ids → SELECT … FROM articles WHERE id = ANY(...)`. This works.
- **Caveat**: the Postgres `trends` table itself does **not** carry `article_ids`. Only `article_snippets` (sample titles, no IDs) and `source_links` (which may be empty per Q2). So the link goes through the **JSON tree on disk**, not through SQL joins.
- **Cross-run question**: trends inserted into Postgres on day 1 have no path back to articles unless `trends_tree.json` from that run is still on disk. The shared cache (`shared_trends_tree.json`) is overwritten on each new full run. **GAP**: trends from runs older than the current shared cache lose their article linkage.

**Implication:** The "source headlines" feature in `industry_match` will be reliable for trends in the current shared cache and degraded for older trends. I'll fall back to `article_snippets` (sample titles, no URLs/dates) when the tree is gone, and I'll label the difference clearly in the return value as you asked.

---

## Q5. Company enrichment output shape & storage

**Shape:** `run_free_deep_research` ([free_deep_research.py:1788-1835](free_deep_research.py#L1788-L1835)) returns:
```python
{
  "company_name": str,
  "target_industry": str,           # the industry it was discovered under
  "ticker": str,
  "report_markdown": str,           # full synthesized report
  "why_flagged_explanation": str,
  "sources": list[dict],
  "model": str,
  "sources_gathered": list[str],    # source names that succeeded
  "sources_data": dict,             # raw per-source dicts (wikipedia, wikidata, news, tofler, yfinance, screener, scrapegraph, smart_crawl, …)
  "generated_at": ISO timestamp,
}
```

**Storage:** This dict is **not persisted as-is anywhere**. What `company_enricher.py` does is squeeze a subset out of it and stash a flattened JSON blob on the lead row at [company_enricher.py:786-806](company_enricher.py#L786-L806):

```python
ld["_enrichment_json"] = json.dumps({
    "ceo_name", "revenue", "employee_count", "headquarters", "founded",
    "key_products", "recent_partnerships", "expansion_signals",
    "funding_info", "buying_readiness", "pain_points", "hot_signals",
    "key_people", "industry", "news_headlines",
    "most_recent_event", "most_recent_event_date", "additional_info",
    "sources_used",
})
```

This blob lands in `leads.enrichment_json` ([database.py:136](../database.py#L136)) at persist time ([runner.py:437](runner.py#L437)).

**Industry tags?** The blob has a single `industry` string and `additional_info` dict — not a normalised list of sub-sectors. The `target_industry` field on the original deep-research dict is more useful (it's the industry the company was discovered under) but it gets dropped. The `key_products` list and `pain_points` list are usable as input to the embedding profile.

**Crucial finding for Deliverable 2:** the spec says "load the company's enrichment dict by `company_id`". The reality is:

- There is **no** `companies` table populated by the pipeline. The `saved_companies` table exists ([database.py:171-206](../database.py#L171-L206)) but is **only written by the API endpoint** [api/companies.py:255](../api/companies.py#L255) when a user clicks "save" in the frontend. The pipeline does not write to it.
- Companies live only in the `leads` table, identified by `(run_id, company_name)` or `lead.id`. The enrichment is in `leads.enrichment_json`.

**This contradicts the original prompt's assumption that `company_id` maps to a company table.** Decision needed below — see Open Questions.

---

## Q6. Recency

- **Articles:** `articles.published_at` (string ISO) — usable. Also `collected_at`.
- **Trends in Postgres:** `trends.created_at` (DateTime, server-side default at [database.py:99](../database.py#L99)) = the moment `_persist_results` ran = end of the pipeline run. **No per-trend timestamp** based on its newest article. The whole trend's "age" is the run age. For a daily-cron pipeline this is fine; for trends imported once a week it overstates freshness slightly.
- **Trends tree on disk:** no timestamp inside the tree — only the file mtime.
- **`shared_impacts.json`:** no timestamp inside, only file mtime.
- **`enrich_for_sales` enrichment:** no timestamp.

**Verdict on recency for the join:** I will use `trends.created_at` from Postgres as the "trend discovery date". It is good enough for the `recency_days` filter. **No new column needed.** The non-negotiable in the spec ("if recency isn't stored, bail with a clear error") is satisfied.

---

## Q7. Embedding storage

- **Article embeddings:**
  - File: `{run_dir}/embeddings.npy` (per-run) and `{data_dir}/shared_embeddings.npy` (cross-run cache) — [embedder.py:92-135](embedder.py#L92-L135). NumPy float32 matrix, shape `(N_articles, 1536)`.
  - ID alignment: `{run_dir}/embeddings_ids.json` — list of article IDs in row order.
  - Cross-run cache key: `shared_embeddings_fps.json` — sorted article fingerprints, used to short-circuit re-embedding.
  - **Not stored in Postgres.** The `articles` table has no embedding column.
- **Industry embeddings:** **none cached anywhere.** No precomputed industry vectors exist. I will need to embed each unique industry name on first use and cache via `backend.cache` (the `diskcache`-backed store at [cache.py:26-33](../cache.py#L26-L33)) keyed by the industry string. With <10k industries this is trivial — single embedding API call per unique industry, then re-use forever.
- **Company embeddings:** **none cached anywhere.** I'll cache per-company by `lead.id` (or by `(run_id, company_name)` — see open question).

---

## Summary of contradictions with the original prompt

1. **`company_id` is not a thing.** Companies have no canonical ID in the pipeline — they live as rows in `leads` table identified by `(run_id, company_name)` or by `lead.id` (auto-incrementing int). `saved_companies.id` (string) only exists for user-saved companies, which is a different population.
   → **I need a decision before writing Deliverable 2.** See open question 1.

2. **`trends` table already has everything I need** (label, direct_impact, indirect_impact, causal_chain, created_at). The original prompt was uncertain whether impact_mapper output was persisted. It is — through the lead_generator transform → `_persist_results` path. Reading from Postgres is the right move; the on-disk JSON files are a fallback.

3. **Causal chain coverage is partial** — top 20 trends per run only. Not a blocker, but the spec implied it was per-trend.

4. **Trend → article linkage is not in Postgres**, only in `trends_tree.json` on disk. Joinable but adds a file dependency. For old trends whose tree file has been overwritten, the join degrades to `article_snippets` (titles only).

5. **Industry reasoning is dropped at persist time.** If I want the LLM's per-industry rationale (which would help embedding quality), I have to read from `shared_impacts.json`, not Postgres.

---

## Open questions — need your call before Deliverable 2

1. **What is `company_id`?** Pick one and I'll wire it:
   - (a) `lead.id` — auto-increment int, scoped to a single run. Re-running the pipeline produces a new `lead.id` for the same company. Simple.
   - (b) `(run_id, company_name)` tuple — a string composite key. Stable within a run, unstable across runs.
   - (c) `company_name` only — match across runs, but ambiguous if two leads have the same name in different states.
   - (d) `saved_companies.id` — only works for companies the user has explicitly saved, which excludes 99% of pipeline output today.

   **My recommendation: (a)** for the first iteration. The agent in the next phase will be called per-lead anyway. We can add a stable cross-run key later if needed.

2. **Read trends from Postgres or from `shared_impacts.json`?**
   - Postgres pros: scoped by `run_id`, has `created_at`, queryable, no file dependency.
   - Postgres cons: industry reasoning is dropped, only top-20 have causal chains.
   - JSON pros: industry reasoning preserved, ImpactMapper full output.
   - JSON cons: no timestamps, no run linkage, single global file shared across runs.

   **My recommendation: Postgres for the canonical join + read `shared_impacts.json` opportunistically for the per-industry reasoning** (used to enrich the embedding text but not load-bearing).

3. **Source headlines fallback when tree file is gone** — confirm: if the per-run `trends_tree.json` has been deleted and `shared_trends_tree.json` no longer matches, I fall back to `trends.article_snippets` and label them `sample_titles` not `source_headlines`. OK?

4. **Industry filter integration** — do I run the matched industries through `industry_filter.py` before embedding, or trust them as stored? (Names like "Cotton yarn exporters in Tamil Nadu" embed fine; names like "Manufacturing" don't.) I'd like to **read industry_filter.py** before answering — flagging now so we don't discover this mid-Deliverable-2.

---

## Evaluation plan (the "evaluate before integrating" requirement)

You said: *"if it performs well then only we will integrate"*. Here's what I'll measure in the test file (Deliverable 2 step 4) before you greenlight integration:

**Quantitative (printed, not asserted):**
- For each of 5 test companies, the **top-5 matched (industry, trend) pairs** with similarity, recency-decay, final score.
- The **min-similarity histogram** across all candidate industries — to show whether the 0.55 threshold is too strict / too loose for real data.
- **Coverage**: how many of the 5 companies got ≥1 result, ≥3 results, 0 results.
- **Per-company-chain confidence distribution**: out of 5 top-trend chains generated, how many came back `high` / `medium` / `low`.

**Qualitative (eyeball, you decide):**
- Print company name + business description + the matched trend titles + headlines side by side. You read it and tell me whether each match is plausible, weak, or wrong.
- Include at least **one company that should produce no good matches** (e.g., a software company in a run dominated by manufacturing trends). Confirm `industry_match` returns `[]` or low scores rather than reaching for spurious connections.
- Verify **at least one** `get_company_specific_chain` call returns `confidence: low, chain: ""` — proves the "do not strain" prompt works. If every company gets a confident chain, the prompt is too loose and I'll tighten it before declaring done.

**Acceptance bar (yours, not mine):** you read the printed output and either say "ship it" or point at specific bad matches. I will not declare success on my own.

---

## Status

Stopping here as instructed. **Not writing `industry_match.py` until you answer the four open questions above and confirm the recommendations.** Specifically blocking on Q1 (the `company_id` decision), because it determines the function signature.
