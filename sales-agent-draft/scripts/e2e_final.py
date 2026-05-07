"""Final end-to-end pipeline test — full backend, all layers, complete logs."""
import sys, os, json, time, asyncio
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

from backend.pipeline.runner import execute_pipeline, PipelineRun

t_start = time.time()

def ts():
    return f"[{time.time()-t_start:6.1f}s]"

run = PipelineRun(run_id="e2e_final_test")

async def main():
    print("=" * 100)
    print("FINAL END-TO-END PIPELINE TEST")
    print("=" * 100)

    print(f"\n{ts()} Starting pipeline (industry_first, live mode)...")

    await execute_pipeline(
        run,
        hours=120,
        mock_mode=False,
        mode="industry_first",
    )

    elapsed = time.time() - t_start

    print(f"\n{'='*100}")
    print(f"PIPELINE COMPLETE")
    print(f"{'='*100}")
    print(f"  Status:     {run.status}")
    print(f"  Time:       {elapsed:.0f}s ({elapsed/60:.1f} min)")
    print(f"  Articles:   {run.articles_count}")
    print(f"  Trends:     {run.trends_count}")
    print(f"  Companies:  {run.companies_count}")
    print(f"  Leads:      {run.leads_count}")

    if run.errors:
        print(f"  Errors ({len(run.errors)}):")
        for e in run.errors[:5]:
            print(f"    - {str(e)[:100]}")

    # Analyze results
    if run.result:
        trends = run.result.get("trends", [])
        leads = run.result.get("leads", [])

        print(f"\n{'='*100}")
        print(f"TRENDS ({len(trends)})")
        print(f"{'='*100}")
        for t in trends[:10]:
            sev = t.get("severity", "?")
            score = t.get("trend_score")
            score_str = f"sil={score:.3f}" if score else "no sil"
            print(f"  [{sev:8s}] {t.get('title','')[:60]:60s} ({score_str}, {t.get('article_count',0)} articles)")
        if len(trends) > 10:
            print(f"  ... and {len(trends)-10} more")

        print(f"\n{'='*100}")
        print(f"LEADS ({len(leads)})")
        print(f"{'='*100}")

        # Confidence distribution
        confs = [l.get("confidence", 0) for l in leads]
        if confs:
            print(f"  Confidence: min={min(confs):.2f} max={max(confs):.2f} avg={sum(confs)/len(confs):.2f}")

        # Hop distribution
        hops = {}
        for l in leads:
            h = l.get("hop", 0)
            hops[h] = hops.get(h, 0) + 1
        print(f"  Hops: {hops}")

        # Lead type distribution
        types = {}
        for l in leads:
            t = l.get("lead_type", "?")
            types[t] = types.get(t, 0) + 1
        print(f"  Types: {types}")

        # Trend distribution
        trend_counts = {}
        for l in leads:
            t = l.get("trend_title", "?")[:40]
            trend_counts[t] = trend_counts.get(t, 0) + 1
        print(f"\n  Top trends in leads:")
        for t, n in sorted(trend_counts.items(), key=lambda x: -x[1])[:10]:
            print(f"    [{n:3d}] {t}")

        # Companies with contacts vs without
        with_contacts = sum(1 for l in leads if l.get("contact_name"))
        with_email = sum(1 for l in leads if l.get("contact_email"))
        with_desc = sum(1 for l in leads if l.get("company_description"))
        with_news = sum(1 for l in leads if l.get("company_news") and l["company_news"] != "[]")

        print(f"\n  Data quality:")
        print(f"    With contacts:    {with_contacts}/{len(leads)}")
        print(f"    With email:       {with_email}/{len(leads)}")
        print(f"    With description: {with_desc}/{len(leads)}")
        print(f"    With news:        {with_news}/{len(leads)}")

        # Sample leads
        print(f"\n  Sample leads (top 15 by confidence):")
        sorted_leads = sorted(leads, key=lambda x: -x.get("confidence", 0))
        for i, l in enumerate(sorted_leads[:15]):
            email_tag = "EMAIL" if l.get("contact_email") else "no email"
            people_count = len(l.get("people", l.get("_people", [])))
            print(f"    {i+1:3d}. [{l['confidence']:.2f}] {l.get('company_name','')[:30]:30s} | {l.get('contact_role','')[:20]:20s} | {email_tag:8s} | {people_count} people | {l.get('trend_title','')[:30]}")

    print(f"\n  Cost estimate:")
    print(f"    OpenAI: ~$0.50-0.80 (impact mapping + company discovery)")
    print(f"    Tavily: ~{len([i for i in (run.result or {}).get('leads',[]) if not i])} credits")
    print(f"    Apollo: 0 credits (on-demand only)")
    print(f"    Hunter: 0 requests (removed from pipeline)")

asyncio.run(main())
