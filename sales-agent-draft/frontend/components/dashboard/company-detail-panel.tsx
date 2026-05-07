"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight, Globe, ExternalLink, Newspaper, Clock,
  MapPin, Users, Calendar, User, TrendingUp,
} from "lucide-react";
import {
  Sheet, SheetContent, SheetHeader, SheetTitle, SheetDescription, SheetFooter,
} from "@/components/ui/sheet";
import { CompanyLogo } from "@/components/ui/company-logo";
import { InlineTagList } from "@/components/ui/tag-list";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/utils";
import type { CompanySearchResult, CompanyNewsArticle } from "@/lib/types";

interface Props {
  company: CompanySearchResult | null;
  onClose: () => void;
}

export function CompanyDetailPanel({ company, onClose }: Props) {
  const router = useRouter();
  const [chromaArticles, setChromaArticles] = useState<CompanyNewsArticle[]>([]);
  const [chromaTotal, setChromaTotal] = useState(0);

  // Fetch ChromaDB cached articles when company changes
  useEffect(() => {
    if (!company?.id) { setChromaArticles([]); setChromaTotal(0); return; }
    api.getCompanyNews(company.id, 1, 10).then((res) => {
      setChromaArticles(res.articles);
      setChromaTotal(res.total);
    }).catch(() => { /* fall back to embedded data */ });
  }, [company?.id]);

  if (!company) return null;

  const hasNews = (company.live_news?.length ?? 0) > 0;
  const hasArticles = (company.recent_articles?.length ?? 0) > 0;
  const totalSignals = (company.live_news?.length ?? 0) + (company.recent_articles?.length ?? 0);

  const viewFull = () => {
    router.push(`/companies/${company.id}`);
    onClose();
  };

  return (
    <Sheet open={!!company} onOpenChange={(v) => !v && onClose()}>
      <SheetContent side="right" showCloseButton className="w-[540px] max-w-[90vw] sm:max-w-[540px] p-0 gap-0 flex flex-col">
        {/* Header */}
        <SheetHeader className="p-3.5 px-4 border-b flex-row items-center gap-2.5 space-y-0">
          <CompanyLogo domain={company.domain} size={40} />
          <div className="flex-1 min-w-0">
            <SheetTitle className="text-[15px] truncate">
              {company.company_name}
            </SheetTitle>
            <SheetDescription className="flex items-center gap-2 text-[11px]">
              {company.domain && (
                <a href={`https://${company.domain}`} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()} className="flex items-center gap-1 no-underline" style={{ color: "var(--blue)" }}>
                  <Globe size={10} /> {company.domain}
                </a>
              )}
              {company.industry && <span>{company.industry}</span>}
            </SheetDescription>
          </div>
          {totalSignals > 0 && (
            <div className="flex items-center gap-1 px-2 py-0.5 bg-primary/10 rounded-lg">
              <Newspaper size={11} className="text-primary" />
              <span className="num text-xs text-primary">{totalSignals}</span>
            </div>
          )}
        </SheetHeader>

        {/* Scrollable body */}
        <div className="flex-1 overflow-y-auto">
          {/* ABOUT section */}
          {(company.description || company.headquarters || company.employee_count || company.ceo) && (
            <div className="p-3 px-4 border-b">
              <div className="text-[10px] font-semibold text-muted-foreground tracking-wider mb-2">ABOUT</div>
              {company.description && (
                <p className="text-xs text-muted-foreground leading-relaxed mb-2.5">{company.description}</p>
              )}
              <div className="grid grid-cols-2 gap-y-2 gap-x-4">
                {company.industry && (
                  <div>
                    <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-0.5">INDUSTRY</div>
                    <div className="text-[11px] text-muted-foreground">{company.industry}</div>
                  </div>
                )}
                {company.headquarters && (
                  <div>
                    <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-0.5">HQ</div>
                    <div className="text-[11px] text-muted-foreground flex items-center gap-1">
                      <MapPin size={10} /> {company.headquarters}
                    </div>
                  </div>
                )}
                {company.employee_count && (
                  <div>
                    <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-0.5">EMPLOYEES</div>
                    <div className="text-[11px] text-muted-foreground flex items-center gap-1">
                      <Users size={10} /> {company.employee_count}
                    </div>
                  </div>
                )}
                {company.founded_year && (
                  <div>
                    <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-0.5">FOUNDED</div>
                    <div className="text-[11px] text-muted-foreground flex items-center gap-1">
                      <Calendar size={10} /> {company.founded_year}
                    </div>
                  </div>
                )}
                {company.ceo && (
                  <div>
                    <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-0.5">CEO</div>
                    <div className="text-[11px] text-muted-foreground flex items-center gap-1">
                      <User size={10} /> {company.ceo}
                    </div>
                  </div>
                )}
                {company.stock_ticker && (
                  <div>
                    <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-0.5">TICKER</div>
                    <div className="text-[11px] font-semibold" style={{ color: "var(--green)" }}>{company.stock_ticker}</div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Enrichment fields */}
          <EnrichmentSection company={company} />

          {/* Reason */}
          {company.reason_relevant && (
            <div className="p-3 px-4 border-b">
              <div className="text-[10px] font-semibold text-muted-foreground/60 tracking-wider mb-1.5">WHY RELEVANT</div>
              <p className="text-xs text-muted-foreground leading-relaxed">{company.reason_relevant}</p>
            </div>
          )}

          {/* Live News */}
          {hasNews && (
            <div className="p-3 px-4 border-b">
              <div className="flex items-center gap-1.5 text-[10px] font-bold text-muted-foreground uppercase tracking-wider mb-2.5">
                <Newspaper size={11} /> Live News ({company.live_news!.length})
              </div>
              <div className="flex flex-col gap-1.5">
                {company.live_news!.map((n, i) => (
                  <a key={i} href={n.url} target="_blank" rel="noopener noreferrer" className="block p-2 px-2.5 bg-muted/50 rounded-lg border no-underline hover:bg-muted transition-colors">
                    <div className="flex items-start gap-1.5">
                      <ExternalLink size={10} className="text-muted-foreground/40 shrink-0 mt-0.5" />
                      <div>
                        <div className="text-[11.5px] font-medium text-foreground leading-snug mb-0.5">{n.title}</div>
                        {n.content && (
                          <div className="text-[10.5px] text-muted-foreground leading-snug line-clamp-2">{n.content}</div>
                        )}
                      </div>
                    </div>
                  </a>
                ))}
              </div>
            </div>
          )}

          {/* Cached Articles */}
          {hasArticles && (
            <div className="p-3 px-4 border-b">
              <div className="flex items-center gap-1.5 text-[10px] font-bold text-muted-foreground uppercase tracking-wider mb-2.5">
                <Clock size={11} /> Cached Intelligence ({company.recent_articles!.length})
              </div>
              <div className="flex flex-col gap-1.5">
                {company.recent_articles!.map((a, i) => (
                  <div key={i} className="p-2 px-2.5 bg-muted/50 rounded-lg border">
                    <div className="flex items-center gap-1.5 mb-0.5">
                      <span className="text-[10px] font-semibold text-primary">{a.source_name}</span>
                      {a.published_at && <span className="text-[9px] text-muted-foreground/40">{formatDate(a.published_at, "short")}</span>}
                    </div>
                    <div className="text-[11px] font-medium text-foreground leading-snug">{a.title}</div>
                    {a.summary && (
                      <div className="text-[10.5px] text-muted-foreground leading-snug mt-0.5 line-clamp-2">{a.summary}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* ChromaDB cached articles */}
          {chromaArticles.length > 0 && (
            <div className="p-3 px-4 border-b">
              <div className="flex items-center justify-between text-[10px] font-bold text-muted-foreground uppercase tracking-wider mb-2.5">
                <div className="flex items-center gap-1.5">
                  <Newspaper size={11} /> Cached Intelligence ({chromaTotal})
                </div>
                <button
                  onClick={() => { router.push(`/companies/${company!.id}`); onClose(); }}
                  className="text-[10px] bg-transparent border-none cursor-pointer font-medium"
                  style={{ color: "var(--blue)" }}
                >
                  View all &rarr;
                </button>
              </div>
              <div className="flex flex-col gap-1.5">
                {chromaArticles.slice(0, 5).map((a, i) => (
                  <div key={i} className="p-2 px-2.5 bg-muted/50 rounded-lg border">
                    <div className="text-[11px] font-medium text-foreground leading-snug">{a.title}</div>
                    {a.summary && (
                      <div className="text-[10.5px] text-muted-foreground leading-snug mt-0.5 line-clamp-2">{a.summary}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* No signals */}
          {!hasNews && !hasArticles && chromaArticles.length === 0 && (
            <div className="py-5 px-4 text-center text-muted-foreground text-xs">
              No news intelligence yet. Visit the full company page to collect articles.
            </div>
          )}
        </div>

        {/* Footer — View Full */}
        <SheetFooter className="p-3 px-4 border-t">
          <button
            onClick={viewFull}
            className="w-full flex items-center justify-center gap-1.5 py-2 px-4 rounded-lg border bg-muted/50 cursor-pointer text-xs font-medium text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
          >
            View Full Company Page <ArrowRight size={13} />
          </button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}

// ── Enrichment fields (sub_industries, key_people, etc.) ────────

function EnrichmentRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between items-baseline gap-2 py-1">
      <span className="text-[10px] text-muted-foreground/60 font-semibold tracking-wide shrink-0">{label}</span>
      <span className="text-[11px] text-muted-foreground text-right">{value}</span>
    </div>
  );
}

function EnrichmentSection({ company }: { company: CompanySearchResult }) {
  const hasFinancials = !!(company.revenue || company.total_funding);
  const hasLists = !!(
    (company.sub_industries?.length) ||
    (company.key_people?.length) ||
    (company.products_services?.length) ||
    (company.competitors?.length) ||
    (company.investors?.length) ||
    (company.tech_stack?.length)
  );

  if (!hasFinancials && !hasLists) return null;

  return (
    <div className="p-3 px-4 border-b">
      <div className="text-[10px] font-semibold text-muted-foreground/60 tracking-wider mb-2">ENRICHMENT</div>

      {/* Financial row */}
      {hasFinancials && (
        <div className={`grid grid-cols-2 gap-y-1 gap-x-4 ${hasLists ? "mb-2.5" : ""}`}>
          {company.revenue && <EnrichmentRow label="REVENUE" value={company.revenue} />}
          {company.total_funding && <EnrichmentRow label="FUNDING" value={company.total_funding} />}
        </div>
      )}

      {/* Tag lists */}
      <div className="flex flex-col gap-2">
        {(company.sub_industries?.length ?? 0) > 0 && (
          <div>
            <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-1">SUB-INDUSTRIES</div>
            <InlineTagList items={company.sub_industries!} />
          </div>
        )}
        {(company.products_services?.length ?? 0) > 0 && (
          <div>
            <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-1">PRODUCTS & SERVICES</div>
            <InlineTagList items={company.products_services!} />
          </div>
        )}
        {(company.key_people?.length ?? 0) > 0 && (
          <div>
            <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-1">KEY PEOPLE</div>
            <InlineTagList items={company.key_people!.map(p => typeof p === 'string' ? p : `${p.name}${p.role ? ` (${p.role})` : ''}`)} color="var(--text)" />
          </div>
        )}
        {(company.competitors?.length ?? 0) > 0 && (
          <div>
            <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-1">COMPETITORS</div>
            <InlineTagList items={company.competitors!} />
          </div>
        )}
        {(company.investors?.length ?? 0) > 0 && (
          <div>
            <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-1">INVESTORS</div>
            <InlineTagList items={company.investors!} color="var(--green)" />
          </div>
        )}
        {(company.tech_stack?.length ?? 0) > 0 && (
          <div>
            <div className="text-[9px] text-muted-foreground/60 font-semibold tracking-wide mb-1">TECH STACK</div>
            <InlineTagList items={company.tech_stack!} color="var(--blue)" />
          </div>
        )}
      </div>

      {company.validation_source && (
        <div className="mt-1.5 text-[9px] text-muted-foreground/40">
          Source: {company.validation_source}
        </div>
      )}
    </div>
  );
}
