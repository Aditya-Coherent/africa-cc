"use client";

import { useState, useEffect, useCallback, useRef, KeyboardEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  X,
  FileUp,
  Plus,
  Loader2,
  AlertCircle,
  Search,
  ScanSearch,
  CircleCheck,
  Package,
  LogOut,
  Pencil,
} from "lucide-react";
import { listProfiles, createProfile, updateProfile, getProfile, api } from "@/lib/api";
import { REGION_OPTIONS, regionLabel } from "@/lib/countries";
import type {
  UserProfile, CreateProfileRequest, IndustryTarget, ProductEntry, ICPPersona, DomainSuggestions,
} from "@/lib/types";
import { LS_KEYS } from "@/lib/config";
import { storage } from "@/lib/storage";
import {
  Dialog, DialogContent, DialogHeader, DialogBody, DialogFooter, DialogTitle,
} from "@/components/ui/dialog";
import { DiscoveryQA } from "@/components/onboarding/discovery-qa";
import { CompanyLogo } from "@/components/ui/company-logo";
import { ProductServiceTable } from "@/components/profile/ProductServiceTable";
import { usePlan } from "@/hooks/usePlan";

const STORAGE_KEY = LS_KEYS.activeProfileId;

// ── Step config ───────────────────────────────────────────────────────────────

const STEPS = [
  { id: 1, title: "You",                   desc: "Identity & region" },
  { id: 2, title: "Products/Services",      desc: "What you sell" },
  { id: 3, title: "Find your ICP/Buyers",  desc: "Target market & personas" },
] as const;

type StepId = 1 | 2 | 3;


import { CMI_DEFAULT_PRODUCTS, CMI_DEFAULT_INDUSTRIES } from "@/lib/tenant-defaults";

const SIZE_OPTIONS = [
  { value: "startup", label: "1–50" },
  { value: "sme",     label: "51–200" },
  { value: "mid",     label: "201–1,000" },
  { value: "large",   label: "1,000+" },
  { value: "any",     label: "Any" },
];




// ── Shared styles ─────────────────────────────────────────────────────────────

const inp: React.CSSProperties = {
  width: "100%", padding: "11px 14px", borderRadius: 8,
  border: "1px solid var(--border)", background: "var(--bg)",
  fontSize: 15, color: "var(--text)", outline: "none",
  boxSizing: "border-box", fontFamily: "inherit",
};

const lbl: React.CSSProperties = {
  fontSize: 12, fontWeight: 700, color: "var(--text-muted)",
  textTransform: "uppercase", letterSpacing: "0.06em",
  display: "block", marginBottom: 7,
};

const fg: React.CSSProperties = { marginBottom: 18 };

/** Profile view-only: same secondary shell as Dashboard / Cancel — not alarm red */
const WIZ_SIGN_OUT_HREF = "/auth/logout?returnTo=/login";
const wizSignOutSecondaryBtn: React.CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  gap: 6,
  padding: "9px 16px",
  fontSize: 13,
  fontWeight: 500,
  borderRadius: 8,
  border: "1px solid var(--border)",
  background: "var(--surface-raised)",
  color: "var(--text-secondary)",
  textDecoration: "none",
  cursor: "pointer",
  fontFamily: "inherit",
  boxSizing: "border-box",
};
const wizSignOutSecondaryBtnMobile: React.CSSProperties = {
  ...wizSignOutSecondaryBtn,
  padding: "8px 12px",
  fontSize: 12,
};

// ── Helpers ───────────────────────────────────────────────────────────────────

function makeIndustry(name: string): IndustryTarget {
  return {
    industry_id: crypto.randomUUID(),
    display_name: name,
    order: "both",
    first_order_description: "",
    second_order_description: "",
    use_builtin: true,
  };
}

function emptyProduct(): ProductEntry {
  return { name: "", value_prop: "", item_type: "product", case_studies: [], target_roles: [], relevant_event_types: [] };
}

/** Fallback: parse likely product names from raw PDF text (used when no profileId available) */
function parseProductNamesFromText(text: string): ProductEntry[] {
  return text.split(/\n+/)
    .map(l => l.replace(/^[\s\-•*·▸→✓\d.]+/, "").trim())
    .filter(l => l.length > 3 && l.length < 80 && /^[A-Z]/.test(l) && !l.includes("@") && !l.includes("http"))
    .filter((l, i, arr) => arr.indexOf(l) === i)
    .slice(0, 6)
    .map(name => ({ ...emptyProduct(), name }));
}

// ── Tag input for industries ──────────────────────────────────────────────────

function IndustryTagInput({
  tags, onAdd, onRemove, drafts = [], onConfirmDraft, onDismissDraft,
  max = 50,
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
  const [input, setInput] = useState("");
  const activeDrafts = drafts.filter(d => !tags.some(t => t.display_name.toLowerCase() === d.toLowerCase()));

  function commit() {
    const v = input.trim();
    if (v) {
      onAdd(v);
      setInput("");
    }
  }

  function handleKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") { e.preventDefault(); commit(); }
    if (e.key === "Backspace" && !input && tags.length > 0) {
      onRemove(tags[tags.length - 1].industry_id);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {/* Suggestions from scan — OUTSIDE the input box */}
      {activeDrafts.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 12, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 4 }}>
              <ScanSearch size={11} style={{ opacity: 0.65 }} /> Suggested from your website scan
            </span>
            <button
              onClick={() => activeDrafts.forEach(d => { onAdd(d); onConfirmDraft?.(d); })}
              style={{ fontSize: 12, fontWeight: 600, color: "var(--accent)", background: "var(--accent-light)", border: "none", cursor: "pointer", padding: "3px 10px", borderRadius: 10 }}
            >
              Keep all
            </button>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
            {activeDrafts.map(d => (
              <span
                key={d}
                onClick={() => { onAdd(d); onConfirmDraft?.(d); }}
                title="Click to add"
                style={{ display: "inline-flex", alignItems: "center", gap: 3, padding: "4px 12px", borderRadius: 20, border: "1px dashed var(--accent)", background: "transparent", fontSize: 13, fontWeight: 500, color: "var(--accent)", cursor: "pointer" }}
              >
                {d}
                <button
                  onClick={e => { e.stopPropagation(); onDismissDraft?.(d); }}
                  style={{ background: "none", border: "none", cursor: "pointer", color: "var(--accent)", display: "flex", padding: "0 0 0 2px", opacity: 0.5 }}
                >
                  <X size={10} />
                </button>
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Confirmed tags + text input */}
      <div style={{
        display: "flex", flexWrap: "wrap", gap: 6, padding: "8px 10px",
        border: "1px solid var(--border)", borderRadius: 8, background: "var(--bg)",
        minHeight: 44, alignItems: "center",
      }}>
        {tags.map(t => (
          <span key={t.industry_id} style={{
            display: "inline-flex", alignItems: "center", gap: 5,
            padding: "4px 12px", borderRadius: 20,
            background: "var(--accent-light)", color: "var(--accent)",
            fontSize: 13, fontWeight: 500,
          }}>
            {t.display_name}
            <button onClick={() => onRemove(t.industry_id)} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--accent)", display: "flex", padding: 0, opacity: 0.7 }}>
              <X size={11} strokeWidth={3} />
            </button>
          </span>
        ))}
        <input
          style={{ border: "none", outline: "none", background: "transparent", fontSize: 15, color: "var(--text)", fontFamily: "inherit", minWidth: 120, flex: 1 }}
          placeholder={
            placeholder
              ? (tags.length === 0 ? placeholder : "add…")
              : (tags.length === 0 ? "Type an industry, press Enter…" : "add industry…")
          }
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKey}
          onBlur={commit}
        />
      </div>
      <span style={{ fontSize: 13, color: "var(--text-muted)" }}>Press Enter to add</span>
    </div>
  );
}

// ── Preview card ──────────────────────────────────────────────────────────────

interface PreviewState {
  userName: string;
  userRole: string;
  ownCompany: string;
  region: string;
  offerings: ProductEntry[];
  industries: IndustryTarget[];
  companySizes: string[];
  targetTitles: string;
  personas: ICPPersona[];
  leadPersonaId: number | null;
  pathPref: UserProfile["path_preference"];
}

function ProfileSummaryModal({ s, open, onClose, onSave, onUpdate, saving, savedOk, existingProfile }: {
  s: PreviewState; open: boolean; onClose: () => void;
  onSave?: () => void;
  onUpdate?: () => void;
  saving?: boolean;
  savedOk?: boolean;
  existingProfile?: UserProfile;
}) {
  const isDiff = !!existingProfile;

  // ── Diff helpers ──────────────────────────────────────────────────────────
  const norm = (v: string) => (v ?? "").trim().toLowerCase();

  // Old state from existingProfile
  const old = existingProfile ? {
    userName:     existingProfile.user_name ?? "",
    ownCompany:   existingProfile.own_company ?? "",
    region:       existingProfile.region ?? "global",
    offerings:    (existingProfile.own_products ?? []).filter(p => (p.name ?? "").trim()),
    industries:   existingProfile.target_industries ?? [],
    companySizes: existingProfile.target_company_sizes ?? ["any"],
    targetTitles: (existingProfile.target_roles ?? []).join(", "),
  } : null;

  // Per-field changed?
  const fc = (oldV: string, newV: string) => isDiff && norm(oldV) !== norm(newV);

  // Products diff
  const newOfferings = s.offerings.filter(o => o.name?.trim());
  const oldNames  = new Set((old?.offerings ?? []).map(o => norm(o.name)));
  const newNames  = new Set(newOfferings.map(o => norm(o.name)));
  const addedOffs    = newOfferings.filter(o => !oldNames.has(norm(o.name)));
  const removedOffs  = (old?.offerings ?? []).filter(o => !newNames.has(norm(o.name)));
  const keptOffs     = newOfferings.filter(o => oldNames.has(norm(o.name)));
  const offsChanged  = isDiff && (addedOffs.length > 0 || removedOffs.length > 0);

  // Industries diff
  const oldIndNames = new Set((old?.industries ?? []).map(i => norm(i.display_name)));
  const newIndNames = new Set(s.industries.map(i => norm(i.display_name)));
  const addedInds   = s.industries.filter(i => !oldIndNames.has(norm(i.display_name)));
  const removedInds = (old?.industries ?? []).filter(i => !newIndNames.has(norm(i.display_name)));
  const keptInds    = s.industries.filter(i => oldIndNames.has(norm(i.display_name)));
  const indsChanged = isDiff && (addedInds.length > 0 || removedInds.length > 0);

  // Sizes diff
  const oldSizeSet = new Set(old?.companySizes ?? ["any"]);
  const newSizeSet = new Set(s.companySizes);
  const addedSizes   = s.companySizes.filter(sz => !oldSizeSet.has(sz));
  const removedSizes = (old?.companySizes ?? ["any"]).filter(sz => !newSizeSet.has(sz));
  const sizesChanged = isDiff && (addedSizes.length > 0 || removedSizes.length > 0);

  // Titles diff
  const titlesChanged = isDiff && norm(old?.targetTitles ?? "") !== norm(s.targetTitles);

  // Personas diff
  const oldPersonasAll: ICPPersona[] = (existingProfile?.icp_personas ?? []) as ICPPersona[];
  const newNamedPersonas = s.personas.filter(p => p.title.trim());
  const personasChanged = isDiff && (
    oldPersonasAll.filter(p => p.title.trim()).length !== newNamedPersonas.length ||
    newNamedPersonas.some(p => {
      const op = oldPersonasAll.find(o => o.id === p.id);
      return !op || op.title !== p.title || op.alt_title !== p.alt_title || JSON.stringify(op.roles) !== JSON.stringify(p.roles);
    }) ||
    oldPersonasAll.some(op => op.title.trim() && !newNamedPersonas.find(p => p.id === op.id))
  );

  const anyChanges = !isDiff || offsChanged || indsChanged || sizesChanged || titlesChanged || personasChanged
    || fc(old?.userName ?? "", s.userName)
    || fc(old?.ownCompany ?? "", s.ownCompany)
    || fc(old?.region ?? "global", s.region);

  // ── Sub-components ────────────────────────────────────────────────────────
  const sL: React.CSSProperties = { fontSize: 10, fontWeight: 800, color: "var(--text-xmuted)", letterSpacing: "0.1em" };

  function SectionHead({ label, changed, status }: { label: string; changed?: boolean; status?: "ok"|"empty" }) {
    const chipBg  = changed ? "var(--amber-light, #fef3c7)" : status === "ok" ? "var(--green-light)" : "var(--surface-raised)";
    const chipCol = changed ? "var(--amber, #d97706)"        : status === "ok" ? "var(--green)"       : "var(--text-muted)";
    const chipTxt = changed ? "~ Changed"                    : status === "ok" ? "✓ Set"              : "Not set";
    return (
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12, paddingBottom: 8, borderBottom: "1px solid var(--border)" }}>
        <span style={sL}>{label}</span>
        <span style={{ fontSize: 10, fontWeight: 600, padding: "2px 9px", borderRadius: 10, background: chipBg, color: chipCol }}>{chipTxt}</span>
      </div>
    );
  }

  function FieldRow({ label, oldVal, newVal }: { label: string; oldVal?: string; newVal?: string }) {
    const changed = isDiff && norm(oldVal ?? "") !== norm(newVal ?? "");
    const display = newVal?.trim() || "—";
    return (
      <div style={{ display: "flex", gap: 8, marginBottom: 7, alignItems: "baseline" }}>
        <span style={{ fontSize: 12, color: "var(--text-muted)", width: 120, flexShrink: 0 }}>{label}</span>
        <span style={{ fontSize: 12, color: display === "—" ? "var(--text-xmuted)" : "var(--text)", fontWeight: display === "—" ? 400 : 500 }}>
          {changed && oldVal?.trim() ? (
            <><span style={{ textDecoration: "line-through", color: "var(--text-muted)", marginRight: 6 }}>{oldVal}</span>→ {display}</>
          ) : display}
        </span>
        {changed && <span style={{ fontSize: 10, fontWeight: 700, color: "var(--amber, #d97706)", flexShrink: 0 }}>~</span>}
      </div>
    );
  }

  function OfferingChip({ o, variant }: { o: ProductEntry; variant: "added" | "removed" | "kept" }) {
    const isService = (o.item_type ?? "product") === "service";
    const bg    = variant === "added"   ? "var(--green-light, #f0fdf4)"   : variant === "removed" ? "var(--red-light, #fff1f0)" : "var(--surface-raised)";
    const bdr   = variant === "added"   ? "1px solid var(--green, #16a34a)" : variant === "removed" ? "1px solid var(--red, #dc2626)" : "1px solid var(--border)";
    const pfx   = variant === "added"   ? "+" : variant === "removed" ? "−" : null;
    const pfxC  = variant === "added"   ? "var(--green, #16a34a)" : "var(--red, #dc2626)";
    const nameC = variant === "removed" ? "var(--text-muted)" : "var(--text)";
    return (
      <div style={{ display: "flex", alignItems: "center", gap: 7, padding: "7px 10px", borderRadius: 8, background: bg, border: bdr, opacity: variant === "removed" ? 0.75 : 1 }}>
        {pfx && <span style={{ fontSize: 13, fontWeight: 700, color: pfxC, flexShrink: 0 }}>{pfx}</span>}
        <span style={{ fontSize: 12, fontWeight: 600, color: nameC, flex: 1, textDecoration: variant === "removed" ? "line-through" : "none" }}>{o.name}</span>
        <span style={{ padding: "1px 6px", borderRadius: 6, fontSize: 8, fontWeight: 800, letterSpacing: "0.05em", textTransform: "uppercase", flexShrink: 0, background: isService ? "var(--amber-light)" : "var(--accent-light)", color: isService ? "var(--amber, #d97706)" : "var(--accent)" }}>
          {isService ? "SVC" : "PRD"}
        </span>
      </div>
    );
  }

  const identityChanged = isDiff && (fc(old?.userName ?? "", s.userName) || fc(old?.ownCompany ?? "", s.ownCompany) || fc(old?.region ?? "global", s.region));
  const icpChanged = indsChanged || sizesChanged || titlesChanged || personasChanged;

  return (
    <Dialog open={open} onOpenChange={v => !v && onClose()}>
      <DialogContent className="sm:max-w-[600px]">
        <DialogHeader>
          <DialogTitle>{isDiff ? "Review Changes" : "Profile Summary"}</DialogTitle>
          {isDiff && !anyChanges && (
            <p style={{ fontSize: 12, color: "var(--text-muted)", margin: "4px 0 0" }}>No changes detected since last save.</p>
          )}
        </DialogHeader>
        <DialogBody className="max-h-[68vh]">

          {/* Identity */}
          <div style={{ marginBottom: 24 }}>
            <SectionHead label="IDENTITY" changed={identityChanged} status={s.userName.trim() ? "ok" : "empty"} />
            <FieldRow label="Name" oldVal={old?.userName} newVal={s.userName} />
            <FieldRow label="Role" oldVal={undefined} newVal={s.userRole} />
            <FieldRow label="Company" oldVal={old?.ownCompany} newVal={s.ownCompany} />
            <FieldRow label="Target market" oldVal={old ? regionLabel(old.region) : undefined} newVal={regionLabel(s.region)} />
          </div>

          {/* Products & Services */}
          <div style={{ marginBottom: 24 }}>
            <SectionHead label="PRODUCTS & SERVICES" changed={offsChanged} status={newOfferings.length > 0 ? "ok" : "empty"} />
            {!isDiff ? (
              /* New profile — just list */
              newOfferings.length === 0 ? (
                <div style={{ fontSize: 13, color: "var(--text-muted)", fontStyle: "italic" }}>No products or services added yet.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {newOfferings.map((o, i) => <OfferingChip key={i} o={o} variant="kept" />)}
                </div>
              )
            ) : (
              /* Diff view */
              addedOffs.length === 0 && removedOffs.length === 0 && keptOffs.length === 0 ? (
                <div style={{ fontSize: 13, color: "var(--text-muted)", fontStyle: "italic" }}>No products or services.</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                  {addedOffs.map((o, i) => <OfferingChip key={`a${i}`} o={o} variant="added" />)}
                  {removedOffs.map((o, i) => <OfferingChip key={`r${i}`} o={o} variant="removed" />)}
                  {keptOffs.map((o, i) => <OfferingChip key={`k${i}`} o={o} variant="kept" />)}
                </div>
              )
            )}
          </div>

          {/* ICP & Targeting */}
          <div style={{ marginBottom: 8 }}>
            <SectionHead label="ICP & TARGETING" changed={icpChanged} status={s.industries.length > 0 ? "ok" : "empty"} />

            {/* Industries */}
            <div style={{ marginBottom: 10 }}>
              <div style={{ fontSize: 11, fontWeight: 600, color: "var(--text-muted)", marginBottom: 6 }}>Industries</div>
              {s.industries.length === 0 && (old?.industries ?? []).length === 0 ? (
                <span style={{ fontSize: 12, color: "var(--text-xmuted)" }}>—</span>
              ) : (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                  {addedInds.map(i => (
                    <span key={i.industry_id} style={{ fontSize: 12, padding: "3px 10px", borderRadius: 20, background: "var(--green-light)", color: "var(--green, #16a34a)", fontWeight: 600, border: "1px solid var(--green, #16a34a)" }}>+ {i.display_name}</span>
                  ))}
                  {removedInds.map(i => (
                    <span key={i.industry_id} style={{ fontSize: 12, padding: "3px 10px", borderRadius: 20, background: "var(--red-light)", color: "var(--red, #dc2626)", fontWeight: 500, border: "1px solid var(--red, #dc2626)", textDecoration: "line-through", opacity: 0.8 }}>− {i.display_name}</span>
                  ))}
                  {keptInds.map(i => (
                    <span key={i.industry_id} style={{ fontSize: 12, padding: "3px 10px", borderRadius: 20, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 500 }}>{i.display_name}</span>
                  ))}
                </div>
              )}
            </div>

            {/* Company sizes */}
            {(() => {
              const allSizes = [...new Set([...s.companySizes, ...(old?.companySizes ?? [])])].filter(sz => sz !== "any");
              const newSzSet = new Set(s.companySizes);
              const oldSzSet2 = new Set(old?.companySizes ?? []);
              if (allSizes.length === 0) return <div style={{ marginBottom: 10 }}><div style={{ fontSize: 11, fontWeight: 600, color: "var(--text-muted)", marginBottom: 6 }}>Company size</div><span style={{ fontSize: 12, color: "var(--text-xmuted)" }}>Any</span></div>;
              return (
                <div style={{ marginBottom: 10 }}>
                  <div style={{ fontSize: 11, fontWeight: 600, color: "var(--text-muted)", marginBottom: 6 }}>Company size</div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                    {allSizes.map(sz => {
                      const inNew = newSzSet.has(sz); const inOld = oldSzSet2.has(sz);
                      const label = SIZE_OPTIONS.find(o => o.value === sz)?.label ?? sz;
                      const isAdded = isDiff && inNew && !inOld;
                      const isRemoved = isDiff && !inNew && inOld;
                      return (
                        <span key={sz} style={{ fontSize: 12, padding: "3px 10px", borderRadius: 20, fontWeight: isAdded ? 600 : 500, border: isAdded ? "1px solid var(--green, #16a34a)" : isRemoved ? "1px solid var(--red, #dc2626)" : "1px solid var(--border)", background: isAdded ? "var(--green-light)" : isRemoved ? "var(--red-light)" : "var(--surface-raised)", color: isAdded ? "var(--green, #16a34a)" : isRemoved ? "var(--red, #dc2626)" : "var(--text)", textDecoration: isRemoved ? "line-through" : "none", opacity: isRemoved ? 0.75 : 1 }}>
                          {isAdded ? "+ " : isRemoved ? "− " : ""}{label}
                        </span>
                      );
                    })}
                  </div>
                </div>
              );
            })()}

            {/* Target titles — derived from personas */}
            {(() => {
              const named = s.personas.filter(p => p.title.trim());
              if (named.length === 0 && !s.targetTitles) return null;
              return (
                <div style={{ marginBottom: 10 }}>
                  <div style={{ fontSize: 11, fontWeight: 600, color: "var(--text-muted)", marginBottom: 8 }}>Buyer personas</div>
                  {named.length === 0
                    ? <span style={{ fontSize: 12, color: "var(--text-xmuted)" }}>—</span>
                    : (
                      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                        {named.map((p, idx) => {
                          const hasDM = p.roles.includes("dm");
                          const hasEU = p.roles.includes("eu");
                          const roleLabel = hasDM && hasEU ? "Decision Maker · End User" : hasDM ? "Decision Maker" : "End User";
                          const roleColor = hasDM && !hasEU ? "var(--accent)" : !hasDM ? "var(--blue)" : "var(--purple)";
                          const roleBg = hasDM && !hasEU ? "var(--accent-light)" : !hasDM ? "var(--blue-light)" : "var(--purple-light)";
                          const oldPersonas: ICPPersona[] = (existingProfile?.icp_personas ?? []) as ICPPersona[];
                          const matchOld = oldPersonas.find(op => op.id === p.id);
                          const isNew = isDiff && !matchOld;
                          const changed = isDiff && matchOld && (matchOld.title !== p.title || matchOld.alt_title !== p.alt_title || JSON.stringify(matchOld.roles) !== JSON.stringify(p.roles));
                          return (
                            <div key={p.id} style={{ display: "flex", alignItems: "center", gap: 8, padding: "7px 10px", borderRadius: 7, border: `1px solid ${isNew ? "var(--green)" : changed ? "var(--amber)" : "var(--border)"}`, background: isNew ? "var(--green-light)" : changed ? "var(--amber-light, #fef3c7)" : "var(--surface-raised)" }}>
                              <span style={{ fontSize: 10, fontWeight: 700, color: "var(--text-xmuted)", minWidth: 14 }}>{idx + 1}</span>
                              <span style={{ flex: 1, fontSize: 12, fontWeight: 600, color: "var(--text)" }}>{p.title}{p.alt_title ? <span style={{ fontWeight: 400, color: "var(--text-muted)" }}> / {p.alt_title}</span> : null}</span>
                              <span style={{ padding: "1px 8px", borderRadius: 20, fontSize: 10, fontWeight: 600, background: roleBg, color: roleColor }}>{roleLabel}</span>
                              {isNew && <span style={{ fontSize: 9, fontWeight: 700, color: "var(--green)" }}>NEW</span>}
                              {changed && <span style={{ fontSize: 9, fontWeight: 700, color: "var(--amber, #d97706)" }}>~</span>}
                            </div>
                          );
                        })}
                        {(() => {
                          const oldPersonas: ICPPersona[] = (existingProfile?.icp_personas ?? []) as ICPPersona[];
                          const newIds = new Set(named.map(p => p.id));
                          const removed = oldPersonas.filter(op => !newIds.has(op.id) && op.title.trim());
                          return removed.map(p => (
                            <div key={p.id} style={{ display: "flex", alignItems: "center", gap: 8, padding: "7px 10px", borderRadius: 7, border: "1px solid var(--red)", background: "var(--red-light)", opacity: 0.75 }}>
                              <span style={{ flex: 1, fontSize: 12, fontWeight: 500, color: "var(--text)", textDecoration: "line-through" }}>{p.title}</span>
                              <span style={{ fontSize: 9, fontWeight: 700, color: "var(--red)" }}>REMOVED</span>
                            </div>
                          ));
                        })()}
                        {s.leadPersonaId !== null && named.length > 1 && (
                          <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
                            Preferred lead: <strong style={{ color: "var(--text)" }}>{named.find(p => p.id === s.leadPersonaId)?.title ?? "—"}</strong>
                          </div>
                        )}
                      </div>
                    )}
                </div>
              );
            })()}
          </div>

        </DialogBody>
        <DialogFooter className="justify-between">
          <button onClick={onClose} style={{ padding: "8px 20px", borderRadius: 8, border: "1px solid var(--border)", background: "transparent", fontSize: 13, fontWeight: 500, color: "var(--text-secondary)", cursor: "pointer" }}>
            Close
          </button>
          {existingProfile ? (
            <button onClick={onUpdate} disabled={saving || savedOk} style={{ display: "flex", alignItems: "center", gap: 6, padding: "8px 22px", borderRadius: 8, fontSize: 13, fontWeight: 600, border: "none", background: savedOk ? "var(--accent)" : saving ? "var(--surface-raised)" : "var(--accent)", color: saving ? "var(--text-muted)" : "var(--text-on-accent)", cursor: saving || savedOk ? "not-allowed" : "pointer" }}>
              {savedOk ? <><Check size={13} strokeWidth={3} /> Saved!</> : saving ? "Saving…" : <><Check size={13} strokeWidth={3} /> Save Changes</>}
            </button>
          ) : onSave ? (
            <button onClick={onSave} disabled={saving} style={{ display: "flex", alignItems: "center", gap: 6, padding: "8px 22px", borderRadius: 8, fontSize: 13, fontWeight: 600, border: "none", background: saving ? "var(--surface-raised)" : "var(--accent)", color: saving ? "var(--text-muted)" : "var(--text-on-accent)", cursor: saving ? "not-allowed" : "pointer" }}>
              {saving ? "Creating…" : <><Check size={13} strokeWidth={3} /> Create Profile</>}
            </button>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ── Main Wizard ───────────────────────────────────────────────────────────────

export function OnboardingWizard({ onComplete, existingProfile, initialViewOnly = false, onBack, backLabel = "Back", showViewOnlySignOut }: {
  onComplete: (profileId: string, companyName?: string) => void;
  existingProfile?: UserProfile;
  initialViewOnly?: boolean;
  onBack?: () => void;
  backLabel?: string;
  /** When viewing profile read-only, show Sign out (e.g. wrong Google account). */
  showViewOnlySignOut?: boolean;
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  // Deep-link support: /profile?step=3 jumps into Buyers step; ?edit=1 opens in edit mode.
  const initialStep: StepId = (() => {
    const raw = searchParams?.get("step");
    const n = raw ? Number(raw) : NaN;
    return (n === 1 || n === 2 || n === 3) ? (n as StepId) : 1;
  })();
  const initialEdit = searchParams?.get("edit") === "1";
  const [step, setStep] = useState<StepId>(initialStep);
  const [saving, setSaving] = useState(false);
  const [savedOk, setSavedOk] = useState(false);
  const [showSummary, setShowSummary] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [isViewOnly, setIsViewOnly] = useState(initialViewOnly && !initialEdit);

  // Step 1 — You
  const [userName, setUserName] = useState("");
  const [userRole, setUserRole] = useState("");
  const [ownCompany, setOwnCompany] = useState("");
  const [region, setRegion] = useState("global");
  const [website, setWebsite] = useState("");
  const [enriching, setEnriching] = useState(false);
  const [enrichError, setEnrichError] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<DomainSuggestions | null>(null);
  const [websiteConfirmed, setWebsiteConfirmed] = useState(false);
  const enrichAbortRef = useRef<AbortController | null>(null);

  // Step 2 — Offerings (products + services)
  const [offerings, setOfferings] = useState<ProductEntry[]>([]);

  // Discovery Q&A (LLM-driven 3-question flow after website scan)
  // discoveryStarted gates the panel: only true after a FRESH scan+confirm in the current session,
  // never on profile re-open with a previously-saved website.
  const [discoveryAnswers, setDiscoveryAnswers] = useState<Array<{ question_id: string; question: string; answer: string }>>([]);
  const [discoveryDone, setDiscoveryDone] = useState(false);
  const [discoveryStarted, setDiscoveryStarted] = useState(false);

  // Step 3 — Your buyers
  const [industries, setIndustries] = useState<IndustryTarget[]>([]);
  const [companySizes, setCompanySizes] = useState<string[]>(["any"]);
  const [targetTitles, setTargetTitles] = useState("");
  const [industryDrafts, setIndustryDrafts] = useState<string[]>([]);
  // Step 3 — ICP personas
  const [icpSubStep, setIcpSubStep] = useState<1 | 2>(1);
  const [icpPersonas, setIcpPersonas] = useState<ICPPersona[]>([
    { id: 1, roles: ["dm", "eu"], title: "", alt_title: "", seniority: [] },
  ]);
  const [icpLeadStrategy, setIcpLeadStrategy] = useState<"specific" | "all">("specific");
  const [icpLeadPersonaId, setIcpLeadPersonaId] = useState<number | null>(1);

  // Step 4 — Mode
  const [pathPref, setPathPref] = useState<UserProfile["path_preference"]>("auto");

  // Step 5 — Mode config (only non-auto)
  const [accounts, setAccounts] = useState<string[]>([]);
  const [targetMethod, setTargetMethod] = useState<"industry_first" | "company_first">("industry_first");
  const [reportTitle, setReportTitle] = useState("");
  const [reportSummary, setReportSummary] = useState("");

  // Step 4 — Outreach (email connection)
  const [emailStatus, setEmailStatus] = useState<{ connected: boolean; email?: string; provider?: string } | null>(null);
  const [emailLoading, setEmailLoading] = useState(false);
  const [emailConnecting, setEmailConnecting] = useState(false);
  const [emailPolling, setEmailPolling] = useState(false);
  const [autoFilling, setAutoFilling] = useState(false);

  // Step 2 — PDF extraction (lifted so state survives step navigation)
  const abortRef = useRef<AbortController | null>(null);
  const [pdfState, setPdfState] = useState<"idle" | "uploading" | "done" | "error">("idle");
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [importedCount, setImportedCount] = useState(0);
  const [mergePreview, setMergePreview] = useState<{
    extracted: ProductEntry[];
    genuinelyNew: ProductEntry[];
    duplicateNames: string[];
  } | null>(null);

  function normName(s: string) { return s.toLowerCase().replace(/[^a-z0-9]/g, ""); }

  function stopExtraction() {
    abortRef.current?.abort();
    abortRef.current = null;
    setPdfState("idle");
    setPdfError(null);
  }

  async function runExtraction(file: File) {
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setPdfState("uploading");
    setPdfError(null);
    setMergePreview(null);
    try {
      const catalog = await api.extractCatalog(file, ownCompany, ctrl.signal);
      const extracted = (catalog.products ?? []).slice(0, 15).map((p: Record<string, unknown>) => ({
        ...emptyProduct(),
        name: (p.name as string) ?? "",
        value_prop: (p.description as string) ?? (p.value_prop as string) ?? "",
        item_type: ((p.type as string) === "service" ? "service" : "product") as "product" | "service",
        target_industries: (p.target_industries as string[]) ?? [],
        target_roles: (p.target_roles as string[]) ?? [],
        pain_points_solved: (p.pain_points_solved as string[]) ?? [],
        use_cases: (p.use_cases as string[]) ?? [],
        differentiators: (p.differentiators as string[]) ?? [],
      }));
      if (extracted.length === 0) {
        setPdfError("No products found in the PDF — try adding them manually.");
        setPdfState("error");
        return;
      }
      const existingNames = new Set(offerings.filter(o => o.name?.trim()).map(o => normName(o.name)));
      if (existingNames.size > 0) {
        const genuinelyNew = extracted.filter((p: ProductEntry) => !existingNames.has(normName(p.name)));
        const duplicateNames = extracted.filter((p: ProductEntry) => existingNames.has(normName(p.name))).map((p: ProductEntry) => p.name);
        setMergePreview({ extracted, genuinelyNew, duplicateNames });
        setPdfState("done");
      } else {
        setOfferings(extracted);
        setImportedCount(extracted.length);
        setPdfState("done");
      }
    } catch (err) {
      if (ctrl.signal.aborted) return;
      setPdfError(err instanceof Error ? err.message : "PDF extraction failed.");
      setPdfState("error");
    }
  }

  function handlePdfUpload(file: File) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setPdfError("Only PDF files are supported.");
      setPdfState("error");
      return;
    }
    runExtraction(file);
  }

  // Auto-dismiss success banner 5s after extraction completes (only when no merge modal open)
  useEffect(() => {
    if (pdfState !== "done" || mergePreview) return;
    const t = setTimeout(() => setPdfState("idle"), 5000);
    return () => clearTimeout(t);
  }, [pdfState, mergePreview]);

  const totalSteps = initialViewOnly ? 3 : 4;
  const visualStep = step;

  function addIndustry(name: string) {
    if (industries.length < 50) {
      setIndustries(prev => [...prev, makeIndustry(name)]);
    }
  }

  function removeIndustry(id: string) {
    setIndustries(prev => prev.filter(i => i.industry_id !== id));
  }

  function updateIndustryCount(id: string, count: number) {
    setIndustries(prev => prev.map(i => i.industry_id === id ? { ...i, max_companies: count } : i));
  }

  function handleWebsiteChange(v: string) {
    // Only invalidate the prior scan if the canonical host actually changed —
    // typing inside the same host (or just adding/removing protocol/www/trailing
    // slash) shouldn't clear the logo, suggestions, or refetch favicons.
    const prevHost = canonicalHost(website);
    const nextHost = canonicalHost(v);
    setWebsite(v);
    if (prevHost === nextHost) return;
    if (suggestions) setSuggestions(null);
    if (enrichError) setEnrichError(null);
    if (websiteConfirmed) setWebsiteConfirmed(false);
    if (industryDrafts.length > 0) setIndustryDrafts([]);
    if (discoveryStarted) { setDiscoveryStarted(false); setDiscoveryAnswers([]); setDiscoveryDone(false); }
  }

  function cancelEnrich() {
    enrichAbortRef.current?.abort();
    enrichAbortRef.current = null;
    setEnriching(false);
    setEnrichError(null);
  }

  function confirmWebsite() {
    setWebsiteConfirmed(true);
    // First persona ALWAYS defaults to both DM + EU columns so the user sees both
    // pickers up front (even when the scrape didn't find any leadership). They
    // can collapse to one bucket later via the toggle.
    const personaSugs = suggestions?.suggested_personas;
    const sugDm = personaSugs?.dm || [];
    const sugEu = personaSugs?.eu || [];
    setIcpPersonas(prev => {
      const [first, ...rest] = prev;
      if (!first) return prev;
      return [
        {
          ...first,
          roles: ["dm", "eu"],
          draft_dm: [...(first.draft_dm || []), ...sugDm].filter((v, i, a) => a.indexOf(v) === i),
          draft_eu: [...(first.draft_eu || []), ...sugEu].filter((v, i, a) => a.indexOf(v) === i),
        },
        ...rest,
      ];
    });

    // Open the discovery Q&A panel — this is what gates the QA component.
    // Reset any prior state so re-confirming a website starts a fresh chain.
    setDiscoveryAnswers([]);
    setDiscoveryDone(false);
    setDiscoveryStarted(true);

    // Extract target industries using company name (fast LLM call, no crawl).
    // This is the FIRST pass — discovery_answers will tune it again when QA completes.
    if (ownCompany.trim()) {
      extractTargetIndustries();
    }
  }

  async function extractTargetIndustries() {
    if (!ownCompany.trim()) return;

    const ctrl = new AbortController();
    try {
      // Prefer user-edited form offerings; fall back to the scraped offerings so the LLM
      // gets actual product context, not just a company name.
      const formOfferings = offerings
        .filter(o => o.name.trim())
        .map(o => ({ name: o.name, description: o.value_prop || undefined }));
      const scrapedOfferings = (suggestions?.offerings || [])
        .filter(o => o.name.trim())
        .map(o => ({ name: o.name, description: o.description || undefined }));
      const offeringsPayload = formOfferings.length ? formOfferings : scrapedOfferings;

      const result = await api.extractTargetIndustries(
        ownCompany,
        suggestions?.company_summary,
        offeringsPayload.length ? offeringsPayload : undefined,
        ctrl.signal,
      );
      if (ctrl.signal.aborted) return;
      setIndustryDrafts(result.suggested_industries || []);
    } catch (e: unknown) {
      console.warn("[Industries] Extraction failed:", e);
    }
  }

  async function runEnrich() {
    const url = website.trim();
    if (!url || enriching || websiteConfirmed) return;
    // Client-side format check — avoid round trips on obvious junk.
    const looksValid = /\./.test(url) && !/\s/.test(url);
    if (!looksValid) {
      setEnrichError("Enter a valid domain like acme.com");
      return;
    }
    setEnrichError(null);
    setSuggestions(null);
    setEnriching(true);
    const ctrl = new AbortController();
    enrichAbortRef.current = ctrl;
    try {
      const result = await api.enrichDomain(url, ctrl.signal);
      if (ctrl.signal.aborted) return;
      setSuggestions(result);
    } catch (e: unknown) {
      if ((e as { name?: string })?.name === "AbortError" || ctrl.signal.aborted) return;
      const msg = e instanceof Error ? e.message : "Could not fetch that domain — check the URL.";
      setEnrichError(msg);
    } finally {
      if (enrichAbortRef.current === ctrl) enrichAbortRef.current = null;
      setEnriching(false);
    }
  }

  function toggleSize(val: string) {
    if (val === "any") {
      setCompanySizes(["any"]);
      return;
    }
    setCompanySizes(prev => {
      const without = prev.filter(v => v !== "any");
      if (without.includes(val)) {
        const next = without.filter(v => v !== val);
        return next.length === 0 ? ["any"] : next;
      }
      return [...without, val];
    });
  }

  function goNext() {
    if (!isViewOnly) {
      if (step === 1) {
        const missing: string[] = [];
        if (!userName.trim()) missing.push("your name");
        if (!userRole.trim()) missing.push("your role");
        if (!ownCompany.trim()) missing.push("your company");
        if (missing.length) { setError(`Please fill in ${missing.join(", ")} to continue.`); return; }
      }
      if (step === 2 && pdfState === "uploading") { setError("PDF extraction in progress — wait for it to finish or click Stop."); return; }
      if (step === 2 && offerings.filter(o => o.name?.trim()).length === 0) { setError("Add at least one product or service before continuing."); return; }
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
    }
    setError(null);
    if (step === 3 && icpSubStep === 1) { setIcpSubStep(2); return; }
    setStep(s => Math.min(4, s + 1) as StepId);
  }

  function goBack() {
    setError(null);
    if (step === 3 && icpSubStep === 2) { setIcpSubStep(1); return; }
    setStep(s => Math.max(1, s - 1) as StepId);
  }

  const isFinalStep = isViewOnly
    ? step === 3
    : (step === 3 && icpSubStep === 2);

  // Warn browser on reload/navigate-away when actively editing (not in view-only mode)
  useEffect(() => {
    if (isViewOnly) return;
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [isViewOnly]);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { /* email status fetch removed — step 4 (Outreach) no longer in STEPS */ }, []);

  // Poll for email connection after user opens the OAuth tab
  useEffect(() => {
    if (!emailPolling) return;
    let attempts = 0;
    const MAX = 90; // 3 min at 2s intervals
    const timer = setInterval(async () => {
      attempts++;
      try {
        const s = await api.getEmailStatus();
        if (s.connected) {
          setEmailStatus(s);
          setEmailPolling(false);
        }
      } catch { /* ignore transient errors */ }
      if (attempts >= MAX) setEmailPolling(false);
    }, 2000);
    return () => clearInterval(timer);
  }, [emailPolling]);

  // Auto-fill products when arriving at step 2 with a company name
  useEffect(() => {
    if (step !== 2 || !ownCompany.trim()) return;
    if (offerings.some(o => o.name.trim())) return; // don't overwrite user data
    let cancelled = false;
    setAutoFilling(true);
    api.searchCompanies(ownCompany.trim())
      .then(res => {
        if (cancelled) return;
        const co = (res.companies as Array<{ products_services?: string[] }>)?.[0];
        const names = co?.products_services ?? [];
        if (names.length > 0) {
          setOfferings(names.slice(0, 5).map(name => ({
            name, value_prop: "", case_studies: [], target_roles: [], relevant_event_types: [],
          })));
        }
      })
      .catch(() => {})
      .finally(() => { if (!cancelled) setAutoFilling(false); });
    return () => { cancelled = true; };
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleConnectEmail(provider?: string) {
    setEmailConnecting(true);
    setError(null);
    try {
      const { oauth_url } = await api.getEmailConnectUrl(provider);
      window.open(oauth_url, "_blank", "noopener,noreferrer");
      // Start polling — detect connection as soon as user finishes OAuth in the new tab
      setEmailPolling(true);
    } catch {
      setError("Could not start email connection. Please try again.");
    } finally {
      setEmailConnecting(false);
    }
  }

  async function handleDisconnectEmail() {
    try {
      await api.disconnectEmail();
      setEmailStatus({ connected: false });
    } catch {
      setError("Could not disconnect email.");
    }
  }

  async function handleSave() {
    if (!userName.trim()) { setError("Your name is required"); return; }

    const validPersonas = icpPersonas
      .filter(p => p.title.trim() || (p.alt_title ?? "").trim())
      .map(({ draft_dm: _d, draft_eu: _e, ...rest }) => rest);  // strip transient drafts
    const personaTitles = validPersonas.flatMap(p => [p.title, p.alt_title].flatMap(t => (t || "").split(",").map(s => s.trim()).filter(Boolean)));

    const validOfferings = offerings
      .filter(o => o.name.trim())
      .map(o => ({
        ...o,
        name: o.name.trim(),
        value_prop: o.value_prop.trim(),
        target_roles: personaTitles,
        relevant_event_types: [],
        case_studies: [],
      }));

    const payload: CreateProfileRequest = {
      user_name: userName.trim(),
      user_role: userRole.trim() || undefined,
      own_company: ownCompany.trim(),
      region,
      website: website.trim() || undefined,
      path_preference: pathPref,
      target_method: targetMethod,
      min_lead_score: 0.5,
      target_industries: industries,
      own_products: validOfferings,
      account_list: accounts,
      report_title: reportTitle.trim(),
      report_summary: reportSummary.trim(),
      contact_hierarchy: [],
      email_config: {
        from_name: emailStatus?.connected ? (userName.trim() || "") : "",
        from_email: emailStatus?.email ?? "",
      },
      target_company_sizes: companySizes,
      target_roles: personaTitles,
      icp_personas: validPersonas,
      icp_lead_strategy: icpLeadStrategy,
      icp_lead_persona_id: icpLeadStrategy === "specific" ? icpLeadPersonaId : null,
    };

    setSaving(true);
    setError(null);
    try {
      const saved = await createProfile(payload);
      onComplete(saved.profile_id, ownCompany);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  // Pre-fill from existing profile (view/edit mode)
  useEffect(() => {
    if (!existingProfile) return;
    const company = existingProfile.own_company ?? "";
    const isCMI = company.toLowerCase().includes("coherent market insights");

    setUserName(existingProfile.user_name ?? "");
    setUserRole(existingProfile.user_role ?? "");
    setOwnCompany(company);
    setRegion(existingProfile.region ?? "global");
    setWebsite(existingProfile.website ?? "");
    setPathPref(existingProfile.path_preference ?? "auto");

    // Use CMI defaults if no industries set
    const industries = existingProfile.target_industries ?? [];
    setIndustries(
      industries.length > 0
        ? industries
        : isCMI
        ? CMI_DEFAULT_INDUSTRIES.map(name => makeIndustry(name))
        : []
    );

    // Use CMI defaults if no products set
    // Normalize: old backend uses product_name/description; new schema uses name/value_prop
    const products = ((existingProfile.own_products ?? []) as unknown as Record<string, unknown>[]).map((p) => ({
      name: (p.name as string) || (p.product_name as string) || "",
      value_prop: (p.value_prop as string) || (p.description as string) || "",
      item_type: ((p.item_type as string) || (p.type as string) || "product") as "product" | "service",
      case_studies: (p.case_studies as string[]) ?? [],
      target_roles: (p.target_roles as string[]) ?? [],
      relevant_event_types: (p.relevant_event_types as string[]) ?? [],
    }));
    setOfferings(
      products.length > 0
        ? products
        : isCMI
        ? CMI_DEFAULT_PRODUCTS
        : []
    );

    setCompanySizes(existingProfile.target_company_sizes ?? ["any"]);
    setAccounts(existingProfile.account_list ?? []);
    setTargetMethod("industry_first"); // always start in industry mode; user can switch to company_first
    setReportTitle(existingProfile.report_title ?? "");
    setReportSummary(existingProfile.report_summary ?? "");

    // ICP personas — load saved personas or derive from legacy target_roles
    const savedPersonas = existingProfile.icp_personas;
    if (savedPersonas?.length) {
      // Migrate old `type` field to new `roles` array if needed
      setIcpPersonas(savedPersonas.map(p => ({
        ...p,
        roles: (p as unknown as { type?: string; roles?: ("dm"|"eu")[] }).roles
          ?? [(p as unknown as { type?: string }).type === "eu" ? "eu" : "dm"],
      })));
      setIcpLeadStrategy(existingProfile.icp_lead_strategy ?? "specific");
      setIcpLeadPersonaId(existingProfile.icp_lead_persona_id ?? savedPersonas[0]?.id ?? null);
    } else {
      const roles = existingProfile.target_roles ?? [];
      setIcpPersonas([{
        id: 1, roles: ["dm", "eu"],
        title: roles[0] ?? "",
        alt_title: roles[1] ?? "",
        seniority: [],
      }]);
      setIcpLeadStrategy("specific");
      setIcpLeadPersonaId(1);
    }
  }, [existingProfile]);

  async function handleUpdate() {
    if (!existingProfile) return;
    if (!userName.trim()) { setError("Your name is required"); return; }
    const validPersonas = icpPersonas
      .filter(p => p.title.trim() || (p.alt_title ?? "").trim())
      .map(({ draft_dm: _d, draft_eu: _e, ...rest }) => rest);  // strip transient drafts
    const personaTitles = validPersonas.flatMap(p => [p.title, p.alt_title].flatMap(t => (t || "").split(",").map(s => s.trim()).filter(Boolean)));
    const validOfferings = offerings
      .filter(o => o.name.trim())
      .map(o => ({ ...o, name: o.name.trim(), value_prop: o.value_prop.trim(), target_roles: personaTitles, relevant_event_types: [], case_studies: [] }));
    const payload = {
      user_name: userName.trim(),
      user_role: userRole.trim() || undefined,
      own_company: ownCompany.trim(),
      website: website.trim() || undefined,
      region,
      path_preference: pathPref, min_lead_score: existingProfile.min_lead_score,
      target_method: targetMethod,
      target_industries: industries, own_products: validOfferings,
      account_list: accounts,
      report_title: reportTitle.trim(), report_summary: reportSummary.trim(),
      contact_hierarchy: existingProfile.contact_hierarchy ?? [],
      email_config: emailStatus?.connected
        ? { from_name: userName.trim(), from_email: emailStatus.email ?? "" }
        : (existingProfile.email_config ?? { from_name: "", from_email: "" }),
      target_company_sizes: companySizes,
      target_roles: personaTitles,
      icp_personas: validPersonas,
      icp_lead_strategy: icpLeadStrategy,
      icp_lead_persona_id: icpLeadStrategy === "specific" ? icpLeadPersonaId : null,
    };
    setSaving(true);
    setError(null);
    try {
      await updateProfile(existingProfile.profile_id, payload);
      setSavedOk(true);
      await new Promise(r => setTimeout(r, 900));
      if (onBack) { onBack(); } else { router.push("/dashboard"); }
      // Don't reset saving — overlay stays visible until component unmounts on navigation
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
      setSaving(false);
    }
  }

  const [showCancelConfirm, setShowCancelConfirm] = useState(false);

  function computeChangedFields(): string[] {
    if (!existingProfile) return [];
    const changes: string[] = [];
    if (userName.trim() !== (existingProfile.user_name ?? "")) changes.push("Name");
    if (ownCompany.trim() !== (existingProfile.own_company ?? "")) changes.push("Company");
    if (region !== (existingProfile.region ?? "global")) changes.push("Target market");
    const savedNames = (existingProfile.own_products ?? []).map(p => (p.name ?? "").trim()).filter(Boolean).sort().join(",");
    const currentNames = offerings.filter(o => o.name.trim()).map(o => o.name.trim()).sort().join(",");
    if (savedNames !== currentNames) changes.push("Products & services");
    const savedInds = (existingProfile.target_industries ?? []).map(i => i.display_name).sort().join(",");
    const currentInds = industries.map(i => i.display_name).sort().join(",");
    if (savedInds !== currentInds) changes.push("Target industries");
    const savedSizes = [...(existingProfile.target_company_sizes ?? ["any"])].sort().join(",");
    if ([...companySizes].sort().join(",") !== savedSizes) changes.push("Company sizes");
    // Personas — check for title, alt_title, or role changes
    const savedPersonas = ((existingProfile.icp_personas ?? []) as ICPPersona[]).filter(p => p.title.trim());
    const currentPersonas = icpPersonas.filter(p => p.title.trim());
    const personasDirty = savedPersonas.length !== currentPersonas.length
      || currentPersonas.some(p => {
          const sp = savedPersonas.find(s => s.id === p.id);
          return !sp || sp.title !== p.title || sp.alt_title !== p.alt_title || JSON.stringify(sp.roles) !== JSON.stringify(p.roles);
        })
      || savedPersonas.some(sp => !currentPersonas.find(p => p.id === sp.id));
    if (personasDirty) changes.push("Buyer personas");
    return changes;
  }

  function discardEdits() {
    if (!existingProfile) return;
    const company = existingProfile.own_company ?? "";
    const isCMI = company.toLowerCase().includes("coherent market insights");
    setUserName(existingProfile.user_name ?? "");
    setOwnCompany(company);
    setRegion(existingProfile.region ?? "global");
    setPathPref(existingProfile.path_preference ?? "auto");
    const savedIndustries = existingProfile.target_industries ?? [];
    setIndustries(savedIndustries.length > 0 ? savedIndustries : isCMI ? CMI_DEFAULT_INDUSTRIES.map(makeIndustry) : []);
    const products = ((existingProfile.own_products ?? []) as unknown as Record<string, unknown>[]).map(p => ({
      name: (p.name as string) || (p.product_name as string) || "",
      value_prop: (p.value_prop as string) || (p.description as string) || "",
      item_type: ((p.item_type as string) || (p.type as string) || "product") as "product" | "service",
      case_studies: (p.case_studies as string[]) ?? [],
      target_roles: (p.target_roles as string[]) ?? [],
      relevant_event_types: (p.relevant_event_types as string[]) ?? [],
    }));
    setOfferings(products.length > 0 ? products : isCMI ? CMI_DEFAULT_PRODUCTS : [emptyProduct()]);
    setCompanySizes(existingProfile.target_company_sizes ?? ["any"]);
    setAccounts(existingProfile.account_list ?? []);
    setTargetMethod(existingProfile.target_method ?? "industry_first");
    setReportTitle(existingProfile.report_title ?? "");
    setReportSummary(existingProfile.report_summary ?? "");
    setUserRole("");
    setTargetTitles("");
    // Reset ICP persona state
    const savedPersonas = existingProfile.icp_personas;
    if (savedPersonas?.length) {
      setIcpPersonas(savedPersonas.map(p => ({
        ...p,
        roles: (p as unknown as { type?: string; roles?: ("dm"|"eu")[] }).roles
          ?? [(p as unknown as { type?: string }).type === "eu" ? "eu" : "dm"],
      })));
      setIcpLeadStrategy(existingProfile.icp_lead_strategy ?? "specific");
      setIcpLeadPersonaId(existingProfile.icp_lead_persona_id ?? savedPersonas[0]?.id ?? null);
    } else {
      setIcpPersonas([{ id: 1, roles: ["dm", "eu"], title: "", alt_title: "", seniority: [] }]);
      setIcpLeadStrategy("specific");
      setIcpLeadPersonaId(1);
    }
    setIcpSubStep(1);
    setShowCancelConfirm(false);
    setIsViewOnly(true);
    setStep(1);
  }

  const preview: PreviewState = {
    userName, userRole, ownCompany, region,
    offerings,
    industries, companySizes,
    targetTitles: icpPersonas.flatMap(p => [p.title, p.alt_title].flatMap(t => (t || "").split(",").map(s => s.trim()).filter(Boolean))).join(", "),
    personas: icpPersonas,
    leadPersonaId: icpLeadPersonaId,
    pathPref,
  };

  const visibleSteps = STEPS;

  // Full-screen overlay while saving an existing profile
  if (saving && existingProfile) {
    return (
      <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", minHeight: "100vh", background: "var(--bg)", gap: 20 }}>
        <img src="/cc-logo.png" alt="CoherentConnect" width={72} height={72} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
        <div style={{ textAlign: "center" }}>
          <div style={{ fontSize: 18, fontWeight: 700, color: "var(--text)", marginBottom: 8, letterSpacing: "-0.02em" }}>
            {savedOk ? "Profile saved!" : "Saving your profile…"}
          </div>
          <div style={{ fontSize: 13, color: "var(--text-muted)", marginBottom: 20 }}>
            {savedOk ? "Taking you to your dashboard…" : "Updating your settings"}
          </div>
          <div style={{ width: 200, height: 4, background: "var(--border)", borderRadius: 2, overflow: "hidden", margin: "0 auto" }}>
            <div style={{ height: "100%", width: "60%", background: "var(--accent)", borderRadius: 2, animation: "progress-indeterminate 1.4s ease-in-out infinite" }} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", height: "100dvh", overflow: "hidden", background: "var(--bg)" }}>
      <style>{`
        @media (max-width: 768px) {
          .wiz-sidebar { display: none !important; }
          .wiz-content-pad { padding: 20px 16px 72px !important; }
          .wiz-footer { display: none !important; }
          .wiz-mobile-nav { display: flex !important; }
        }
        @media (min-width: 769px) {
          .wiz-mobile-nav { display: none !important; }
        }
      `}</style>

      {/* ── Left sidebar ── */}
      <div className="wiz-sidebar" style={{
        width: 220, flexShrink: 0, background: "var(--surface)",
        borderRight: "1px solid var(--border)",
        display: "flex", flexDirection: "column", padding: "28px 18px",
      }}>
        {/* Logo */}
        <div
          onClick={() => router.push("/")}
          style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 32, cursor: "pointer" }}
        >
          <img src="/cc-logo.png" alt="CoherentConnect" width={40} height={40} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
          <span className="font-display" style={{ fontSize: 15 }}>
            <span style={{ color: "var(--text)" }}>Coherent</span><span style={{ color: "var(--accent)" }}>Connect</span>
          </span>
        </div>

        {/* Step list */}
        <div style={{ flex: 1, display: "flex", flexDirection: "column" }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-xmuted)", letterSpacing: "0.08em", marginBottom: 14 }}>
            {isViewOnly ? "PROFILE" : "SETUP"}
          </div>
          {visibleSteps.map((s, idx) => {
            const vNum = idx + 1;
            const done = isViewOnly ? true : visualStep > vNum;
            const active = visualStep === vNum;
            const isLast = idx === visibleSteps.length - 1;
            const showSubSteps = active && s.id === 3 && !isViewOnly;
            return (
              <div key={s.id} onClick={() => setStep(s.id)} style={{ display: "flex", gap: 12, cursor: "pointer" }}>
                {/* Dot + line column */}
                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", flexShrink: 0 }}>
                  <div
                    style={{
                      width: 30, height: 30, borderRadius: "50%", flexShrink: 0, cursor: "pointer",
                      background: done ? "var(--accent)" : active ? "var(--accent)" : "var(--surface-raised)",
                      border: `2px solid ${done || active ? "var(--accent)" : "var(--border)"}`,
                      color: done || active ? "var(--text-on-accent)" : "var(--text-muted)",
                      fontSize: 11, fontWeight: 700,
                      display: "flex", alignItems: "center", justifyContent: "center",
                      transition: "all 150ms",
                      boxShadow: active ? "0 0 0 4px var(--accent-light)" : "none",
                    }}
                  >
                    {done && !active ? <Check size={12} strokeWidth={3} /> : vNum}
                  </div>
                  {!isLast && (
                    <div style={{
                      width: 2, flex: 1, minHeight: showSubSteps ? 56 : 16, marginTop: 4, marginBottom: 4,
                      background: done ? "var(--accent)" : "var(--border)",
                      borderRadius: 1, transition: "background 300ms",
                    }} />
                  )}
                </div>
                {/* Text + sub-steps */}
                <div
                  style={{ paddingBottom: isLast ? 0 : 20, paddingTop: 4, minWidth: 0 }}
                >
                  <div
                    style={{ fontSize: 14, fontWeight: active ? 600 : 500, color: active ? "var(--accent)" : done ? "var(--text)" : "var(--text-muted)", lineHeight: 1.3 }}
                  >
                    {s.title}
                  </div>
                  {!showSubSteps && (
                    <div style={{ fontSize: 12, color: "var(--text-xmuted)", marginTop: 3 }}>{s.desc}</div>
                  )}
                  {showSubSteps && (
                    <div onClick={e => e.stopPropagation()} style={{ display: "flex", flexDirection: "column", marginTop: 8, marginLeft: 1, cursor: "default" }}>
                      {[{ n: 1, label: "Target market" }, { n: 2, label: "Who to reach" }].map(sub => {
                        const subActive = icpSubStep === sub.n;
                        const subDone = icpSubStep > sub.n;
                        return (
                          <div
                            key={sub.n}
                            onClick={e => { e.stopPropagation(); setIcpSubStep(sub.n as 1 | 2); }}
                            style={{ display: "flex", alignItems: "center", gap: 8, padding: "3px 0 3px 10px", cursor: "pointer", borderLeft: `2px solid ${subActive ? "var(--accent)" : "transparent"}`, transition: "border-color 150ms" }}
                          >
                            <span style={{ fontSize: 13, fontWeight: subActive ? 600 : 400, color: subActive ? "var(--accent)" : subDone ? "var(--text-secondary)" : "var(--text-xmuted)", transition: "all 150ms", display: "inline-flex", alignItems: "center", gap: 6 }}>
                              {sub.label}
                            </span>
                            {subDone && <Check size={9} strokeWidth={3} style={{ color: "var(--accent)", flexShrink: 0 }} />}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Bottom section — cancel + progress */}
        <div style={{ marginTop: "auto", paddingTop: 20, display: "flex", flexDirection: "column", gap: 12 }}>
          {showViewOnlySignOut && (
            <a
              href={WIZ_SIGN_OUT_HREF}
              style={{ ...wizSignOutSecondaryBtn, width: "100%" }}
            >
              <LogOut size={14} strokeWidth={2} /> Sign out
            </a>
          )}
          {existingProfile && !isViewOnly && (
            <button
              onClick={() => setShowCancelConfirm(true)}
              style={{
                display: "flex", alignItems: "center", gap: 6,
                padding: "7px 12px", borderRadius: 8, fontSize: 12, fontWeight: 500,
                border: "1px solid var(--border)", background: "var(--surface-raised)",
                color: "var(--text-secondary)", cursor: "pointer", width: "100%",
              }}
            >
              <X size={13} /> Cancel Edit
            </button>
          )}
          {!isViewOnly && (
            <div>
              <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>
                Step {visualStep} of {totalSteps}{step === 3 ? ` · ${icpSubStep}/2` : ""}
              </div>
              <div style={{ height: 4, background: "var(--border)", borderRadius: 2, overflow: "hidden" }}>
                <div style={{ height: "100%", width: `${((visualStep - 1) / (totalSteps - 1)) * 100}%`, background: "var(--accent)", borderRadius: 2, transition: "width 300ms ease" }} />
              </div>
            </div>
          )}
        </div>
      </div>

      {/* ── Right content ── */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0, minHeight: 0, overflow: "hidden" }}>

        {/* Step form + preview */}
        <div style={{ flex: 1, overflowY: "auto", minHeight: 0 }}>
          <div className="wiz-content-pad" style={{ maxWidth: 1680, margin: "0 auto", padding: "36px clamp(24px, 3.5vw, 56px) 64px" }}>
            {!isViewOnly && error && (
              <div style={{ padding: "10px 14px", background: "var(--red-light)", color: "var(--red)", borderRadius: 8, fontSize: 12, marginBottom: 20, display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                {error}
                <button onClick={() => setError(null)} style={{ background: "none", border: "none", color: "var(--red)", cursor: "pointer", fontSize: 16, padding: 0, lineHeight: 1 }}>×</button>
              </div>
            )}
            {step === 1 && <StepYou userName={userName} setUserName={setUserName} userRole={userRole} setUserRole={setUserRole} ownCompany={ownCompany} setOwnCompany={setOwnCompany} region={region} setRegion={setRegion} website={website} setWebsite={handleWebsiteChange} onScan={runEnrich} onCancelScan={cancelEnrich} enriching={enriching} enrichError={enrichError} suggestions={suggestions} websiteConfirmed={websiteConfirmed} setWebsiteConfirmed={setWebsiteConfirmed} confirmWebsite={confirmWebsite} offerings={offerings} discoveryAnswers={discoveryAnswers} discoveryDone={discoveryDone} discoveryStarted={discoveryStarted} onDiscoveryComplete={(ans) => { setDiscoveryAnswers(ans); setDiscoveryDone(true); /* Re-run industry extraction with discovery answers so suggestions get tuned */ if (ownCompany.trim()) { (async () => { try { const offeringsPayload = offerings.filter(o => o.name.trim()).map(o => ({ name: o.name, description: o.value_prop || undefined })); const result = await api.extractTargetIndustries(ownCompany, suggestions?.company_summary, offeringsPayload.length ? offeringsPayload : undefined, undefined, ans); setIndustryDrafts(result.suggested_industries || []); } catch (e) { console.warn("[Industries] Tuned extraction failed:", e); } })(); } }} onDiscoverySkip={() => setDiscoveryDone(true)} viewOnly={isViewOnly} />}
            {step === 2 && <StepOfferings offerings={offerings} setOfferings={setOfferings} viewOnly={isViewOnly} autoFilling={autoFilling} ownCompany={ownCompany} suggestions={suggestions} pdfState={pdfState} pdfError={pdfError} importedCount={importedCount} mergePreview={mergePreview} setMergePreview={setMergePreview} setImportedCount={setImportedCount} onPdfUpload={handlePdfUpload} onStopExtraction={stopExtraction} onDismissBanner={() => setPdfState("idle")} />}
            {step === 3 && <StepFindICP subStep={icpSubStep} industries={industries} onAddIndustry={addIndustry} onRemoveIndustry={removeIndustry} onUpdateIndustryCount={updateIndustryCount} companySizes={companySizes} onToggleSize={toggleSize} personas={icpPersonas} setPersonas={setIcpPersonas} leadStrategy={icpLeadStrategy} setLeadStrategy={setIcpLeadStrategy} leadPersonaId={icpLeadPersonaId} setLeadPersonaId={setIcpLeadPersonaId} suggestedIndustries={industryDrafts} targetMethod={targetMethod} setTargetMethod={setTargetMethod} accounts={accounts} setAccounts={setAccounts} viewOnly={isViewOnly} />}
          </div>
        </div>

        {/* Footer — desktop only */}
        <div className="wiz-footer" style={{ padding: "14px 56px", borderTop: "1px solid var(--border)", background: "var(--surface)", display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          {/* Left side — Back / Previous */}
          <div>
            {isViewOnly ? (
              <button
                onClick={onBack ?? (() => router.push("/dashboard"))}
                style={{
                  display: "flex", alignItems: "center", gap: 5, padding: "9px 16px",
                  fontSize: 13, fontWeight: 500, borderRadius: 8,
                  border: "1px solid var(--border)", background: "var(--surface-raised)",
                  color: "var(--text-secondary)", cursor: "pointer",
                }}
              >
                <ChevronLeft size={14} /> {backLabel || "Dashboard"}
              </button>
            ) : step > 1 ? (
              <button
                onClick={goBack}
                style={{
                  display: "flex", alignItems: "center", gap: 5, padding: "9px 16px",
                  fontSize: 13, fontWeight: 500, borderRadius: 8,
                  border: "1px solid var(--border)", background: "var(--surface-raised)",
                  color: "var(--text-secondary)", cursor: "pointer",
                }}
              >
                <ChevronLeft size={14} /> Previous
              </button>
            ) : null}
          </div>

          {/* Right side — Review + Continue / Save / Edit */}
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            {isViewOnly ? (
              <button onClick={() => setIsViewOnly(false)} style={{ display: "flex", alignItems: "center", gap: 6, padding: "9px 20px", fontSize: 13, fontWeight: 600, borderRadius: 8, border: "none", background: "var(--accent)", color: "var(--text-on-accent)", cursor: "pointer" }}>
                Edit Profile
              </button>
            ) : !isFinalStep ? (
              <button onClick={goNext} style={{ display: "flex", alignItems: "center", gap: 5, padding: "9px 22px", fontSize: 13, fontWeight: 600, borderRadius: 8, border: "none", background: "var(--accent)", color: "var(--text-on-accent)", cursor: "pointer" }}>
                {step === 3 && icpSubStep === 1 ? "Who to Reach" : "Continue"} <ChevronRight size={14} />
              </button>
            ) : existingProfile ? (
              <button onClick={() => setShowSummary(true)} style={{ display: "flex", alignItems: "center", gap: 6, padding: "9px 22px", fontSize: 13, fontWeight: 600, borderRadius: 8, border: "none", background: "var(--accent)", color: "var(--text-on-accent)", cursor: "pointer" }}>
                Review &amp; Save <ChevronRight size={14} />
              </button>
            ) : (
              <button onClick={() => setShowSummary(true)} style={{ display: "flex", alignItems: "center", gap: 6, padding: "9px 22px", fontSize: 13, fontWeight: 600, borderRadius: 8, border: "none", background: "var(--accent)", color: "var(--text-on-accent)", cursor: "pointer" }}>
                Review &amp; Save <ChevronRight size={14} />
              </button>
            )}
          </div>
        </div>

        {/* ── Mobile bottom nav (Option B — refined) ── */}
        <div className="wiz-mobile-nav" style={{
          flexDirection: "column",
          borderTop: "1px solid var(--border)", background: "var(--surface)",
          padding: "10px 14px 12px",
        }}>
          {/* Sign out — centered escape hatch above step circles */}
          {showViewOnlySignOut && (
            <div style={{ display: "flex", justifyContent: "center", marginBottom: 8 }}>
              <a
                href={WIZ_SIGN_OUT_HREF}
                style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 11, fontWeight: 600, color: "var(--accent)", textDecoration: "none" }}
              >
                <LogOut size={11} strokeWidth={2} /> Sign out
              </a>
            </div>
          )}

          {/* Row 1: step circles with labels + connecting lines */}
          <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "center", marginBottom: 10 }}>
            {visibleSteps.map((s, i) => {
              const vNum = i + 1;
              const done = isViewOnly ? true : visualStep > vNum;
              const active = visualStep === vNum;
              const SHORT = ["You", "Products", "Buyers"];
              return (
                <div key={s.id} style={{ display: "flex", alignItems: "flex-start" }}>
                  <div
                    onClick={() => setStep(s.id)}
                    style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 3, cursor: "pointer" }}
                  >
                    <div style={{
                      width: 28, height: 28, borderRadius: "50%", flexShrink: 0,
                      background: done || active ? "var(--accent)" : "var(--surface-raised)",
                      border: `2px solid ${done || active ? "var(--accent)" : "var(--border)"}`,
                      color: done || active ? "var(--text-on-accent)" : "var(--text-muted)",
                      fontSize: 11, fontWeight: 700,
                      display: "flex", alignItems: "center", justifyContent: "center",
                      boxShadow: active ? "0 0 0 3px var(--accent-light)" : "none",
                      transition: "all 150ms",
                    }}>
                      {done && !active ? <Check size={11} strokeWidth={3} /> : vNum}
                    </div>
                    <span style={{
                      fontSize: 11, fontWeight: active ? 700 : 600, whiteSpace: "nowrap",
                      color: done || active ? "var(--accent)" : "var(--text-muted)",
                      opacity: done && !active ? 0.7 : 1,
                    }}>
                      {SHORT[i]}
                    </span>
                  </div>
                  {i < visibleSteps.length - 1 && (
                    <div style={{
                      width: 20, height: 2, borderRadius: 1, marginTop: 12, flexShrink: 0,
                      background: done ? "var(--accent)" : "var(--border)",
                      transition: "background 300ms",
                    }} />
                  )}
                </div>
              );
            })}
          </div>

          {/* Row 2: left btn | center step info | right btn */}
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            {/* Left button */}
            <div style={{ flexShrink: 0, minWidth: 0, display: "flex", flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
              {isViewOnly ? (
                <button
                  onClick={onBack ?? (() => router.push("/dashboard"))}
                  style={{ display: "flex", alignItems: "center", gap: 4, padding: "8px 12px", fontSize: 12, fontWeight: 500, borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface-raised)", color: "var(--text-secondary)", cursor: "pointer" }}
                >
                  <ChevronLeft size={13} /> {backLabel || "Back"}
                </button>
              ) : existingProfile && !isViewOnly ? (
                <button
                  onClick={() => setShowCancelConfirm(true)}
                  style={{ display: "flex", alignItems: "center", gap: 4, padding: "8px 12px", fontSize: 12, fontWeight: 500, borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface-raised)", color: "var(--text-secondary)", cursor: "pointer" }}
                >
                  <X size={12} /> Cancel
                </button>
              ) : step > 1 ? (
                <button
                  onClick={goBack}
                  style={{ display: "flex", alignItems: "center", gap: 4, padding: "8px 12px", fontSize: 12, fontWeight: 500, borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface-raised)", color: "var(--text-secondary)", cursor: "pointer" }}
                >
                  <ChevronLeft size={13} /> {["You", "Products", "Buyers"][step - 2] ?? "Back"}
                </button>
              ) : (
                <div style={{ minWidth: 80 }} />
              )}
            </div>

            {/* Center: step meta + name */}
            <div style={{ flex: 1, textAlign: "center" }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.08em", textTransform: "uppercase" }}>
                Step {visualStep} of {totalSteps}
              </div>
              <div style={{ fontSize: 14, fontWeight: 700, color: "var(--accent)", letterSpacing: "-0.01em", lineHeight: 1.2 }}>
                {["You", "Products", "Buyers"][visualStep - 1]}
              </div>
            </div>

            {/* Right button */}
            <div style={{ flexShrink: 0, minWidth: 80, display: "flex", justifyContent: "flex-end" }}>
              {isViewOnly ? (
                <button
                  onClick={() => setIsViewOnly(false)}
                  style={{ display: "flex", alignItems: "center", gap: 4, padding: "8px 14px", fontSize: 12, fontWeight: 600, borderRadius: 8, border: "none", background: "var(--accent)", color: "var(--text-on-accent)", cursor: "pointer" }}
                >
                  Edit
                </button>
              ) : !isFinalStep ? (
                <button
                  onClick={goNext}
                  style={{ display: "flex", alignItems: "center", gap: 4, padding: "8px 14px", fontSize: 12, fontWeight: 600, borderRadius: 8, border: "none", background: "var(--accent)", color: "var(--text-on-accent)", cursor: "pointer" }}
                >
                  {step === 3 && icpSubStep === 1 ? "Personas" : (["Products", "Buyers"][step - 1] ?? "Next")} <ChevronRight size={13} />
                </button>
              ) : (
                <button
                  onClick={() => setShowSummary(true)}
                  style={{ display: "flex", alignItems: "center", gap: 4, padding: "8px 14px", fontSize: 12, fontWeight: 600, borderRadius: 8, border: "none", background: "var(--green, #16a34a)", color: "#fff", cursor: "pointer" }}
                >
                  Save <Check size={12} strokeWidth={3} />
                </button>
              )}
            </div>
          </div>
        </div>
      </div>

      {showCancelConfirm && (() => {
        const changes = computeChangedFields();
        return (
          <>
            <div onClick={() => setShowCancelConfirm(false)} style={{ position: "fixed", inset: 0, zIndex: 60, background: "rgba(0,0,0,0.3)" }} />
            <div style={{ position: "fixed", top: "50%", left: "50%", transform: "translate(-50%,-50%)", zIndex: 70, background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 12, padding: "22px 24px", width: 340, boxShadow: "0 8px 40px rgba(0,0,0,0.18)" }}>
              <div style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", marginBottom: 6, letterSpacing: "-0.01em" }}>Exit without saving?</div>
              {changes.length > 0 ? (
                <div style={{ marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 8, lineHeight: 1.5 }}>These unsaved changes will be lost — click to jump to that section:</div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                    {changes.map(c => {
                      const stepForChange: Record<string, number> = {
                        "Name": 1, "Company": 1, "Target market": 1,
                        "Products & services": 2,
                        "Target industries": 3, "Company sizes": 3, "Buyer personas": 3,
                      };
                      const targetStep = stepForChange[c] ?? 1;
                      return (
                        <button
                          key={c}
                          onClick={() => { setShowCancelConfirm(false); setStep(targetStep as StepId); }}
                          style={{ padding: "3px 9px", borderRadius: 8, background: "var(--amber-light, #fef3c7)", color: "var(--amber, #d97706)", fontSize: 11, fontWeight: 600, border: "none", cursor: "pointer", textDecoration: "underline", textUnderlineOffset: 2 }}
                        >
                          {c}
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : (
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 16, lineHeight: 1.5 }}>No changes will be lost.</div>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
                <button
                  onClick={() => setShowCancelConfirm(false)}
                  style={{ padding: "8px 18px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface-raised)", fontSize: 13, fontWeight: 500, color: "var(--text-secondary)", cursor: "pointer" }}
                >
                  Keep editing
                </button>
                <button
                  onClick={discardEdits}
                  style={{ padding: "8px 18px", borderRadius: 8, border: "none", background: "var(--accent)", fontSize: 13, fontWeight: 600, color: "var(--text-on-accent)", cursor: "pointer" }}
                >
                  Exit
                </button>
              </div>
            </div>
          </>
        );
      })()}

<ProfileSummaryModal
        s={preview}
        open={showSummary}
        onClose={() => setShowSummary(false)}
        onSave={handleSave}
        onUpdate={handleUpdate}
        saving={saving}
        savedOk={savedOk}
        existingProfile={existingProfile}
      />
    </div>
  );
}

// ── Role suggestions ─────────────────────────────────────────────────────────

const ROLE_SUGGESTIONS = [
  "VP Sales", "Head of BD", "CEO", "Founder", "CMO",
  "VP Marketing", "Director of Sales", "Account Executive",
  "Head of Growth", "CRO",
];

// ── Industry suggestions ────────────────────────────────────────────────────

const INDUSTRY_SUGGESTIONS = [
  "Fintech & BFSI", "IT & Software", "Manufacturing", "Healthcare & Pharma",
  "Logistics & Supply Chain", "Retail & FMCG", "EdTech", "SaaS",
  "Cybersecurity", "Clean Energy", "Real Estate", "Telecom",
];

// Strip protocol/path/www → bare hostname. Used for change-detection so we don't
// re-fetch favicons or invalidate scan results on every keystroke.
function canonicalHost(raw: string): string {
  const trimmed = raw.trim().toLowerCase();
  if (!trimmed) return "";
  let host = trimmed;
  try {
    host = new URL(trimmed.startsWith("http") ? trimmed : `https://${trimmed}`).hostname;
  } catch {
    host = trimmed.replace(/^https?:\/\//, "").split("/")[0];
  }
  return host.replace(/^www\./, "");
}

// ── Step 1: You ───────────────────────────────────────────────────────────────

function StepYou({ userName, setUserName, userRole, setUserRole, ownCompany, setOwnCompany, region, setRegion, website, setWebsite, onScan, onCancelScan, enriching, enrichError, suggestions, websiteConfirmed, setWebsiteConfirmed, confirmWebsite, offerings, discoveryAnswers, discoveryDone, discoveryStarted, onDiscoveryComplete, onDiscoverySkip, viewOnly = false }: {
  userName: string; setUserName: (v: string) => void;
  userRole: string; setUserRole: (v: string) => void;
  ownCompany: string; setOwnCompany: (v: string) => void;
  region: string; setRegion: (v: string) => void;
  website: string; setWebsite: (v: string) => void;
  onScan: () => void;
  onCancelScan: () => void;
  enriching: boolean;
  enrichError: string | null;
  suggestions: DomainSuggestions | null;
  websiteConfirmed: boolean;
  setWebsiteConfirmed: (v: boolean) => void;
  confirmWebsite: () => void;
  offerings: ProductEntry[];
  discoveryAnswers: Array<{ question_id: string; question: string; answer: string }>;
  discoveryDone: boolean;
  discoveryStarted: boolean;
  onDiscoveryComplete: (answers: Array<{ question_id: string; question: string; answer: string }>) => void;
  onDiscoverySkip: () => void;
  viewOnly?: boolean;
}) {
  const roStyle: React.CSSProperties = viewOnly
    ? { ...inp, background: "var(--surface)", color: "var(--text)", pointerEvents: "none", border: "none", padding: "8px 0", fontSize: 16, fontWeight: 500 }
    : inp;

  // Local edit-mode toggle. Default: locked card. User must explicitly click
  // "Edit" to start typing — this prevents accidental edits in the profile view.
  const [editingWebsite, setEditingWebsite] = useState(false);
  // Snapshot of the URL when edit mode opens. Compared against the canonical form
  // so trailing slashes / protocol / "www." don't trigger a needless re-scan.
  const editStartUrlRef = useRef<string>("");
  const hasSavedWebsite = website.trim().length > 0;
  // Lock to card view whenever we have a saved URL and the user hasn't explicitly
  // entered edit mode. This applies to both view-only and edit-the-profile flows.
  // The only times we drop to an input automatically: (a) no URL yet (initial onboarding),
  // (b) a scan is running, (c) suggestions are pending confirmation, (d) there's an error.
  // Show the saved card whenever we have a URL and aren't in an active scan/edit/error
  // OR pending verification. After the user confirms the scan, the card reappears with
  // the scraped logo (suggestions.logo_url).
  const showSavedCard = hasSavedWebsite && !editingWebsite && !enriching && !enrichError && (websiteConfirmed || !suggestions);

  // Canonicalize a URL down to its bare hostname for change detection. So
  // "xyz.com", "www.xyz.com", "https://xyz.com/", "https://www.xyz.com/foo"
  // all reduce to "xyz.com" — preventing spurious re-scans on cosmetic edits.
  function openEdit() {
    editStartUrlRef.current = website.trim();
    setEditingWebsite(true);
  }
  function cancelEdit() {
    // If user typed something different but cancelled, revert to the snapshot.
    if (editStartUrlRef.current && website.trim() !== editStartUrlRef.current) {
      setWebsite(editStartUrlRef.current);
      setWebsiteConfirmed(true);
    }
    setEditingWebsite(false);
  }
  function handleEditScan() {
    const current = website.trim();
    // Smart comparison: same canonical host → no re-scan, just collapse back.
    if (current && canonicalHost(current) === canonicalHost(editStartUrlRef.current)) {
      // Persist whatever the user typed (formatting may be different) but skip re-scan.
      setEditingWebsite(false);
      setWebsiteConfirmed(true);
      return;
    }
    setEditingWebsite(false);
    onScan();
  }

  return (
    <div>
      <StepHeader step={1} title="Tell us about you" subtitle="This helps personalise outreach emails and target the right decision-makers." />
      <div style={fg}>
        <label style={lbl}>Your name</label>
        {viewOnly
          ? <div style={{ fontSize: 24, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.02em" }}>{userName || "—"}</div>
          : <input style={inp} type="text" value={userName} onChange={e => setUserName(e.target.value)} placeholder="e.g. Arjun Sharma" />}
      </div>
      <div style={fg}>
        <label style={lbl}>Role</label>
        {viewOnly ? (
          <div style={{ fontSize: 16, color: "var(--text)" }}>{userRole || "—"}</div>
        ) : (
          <>
            <input
              style={inp} type="text" value={userRole}
              onChange={e => setUserRole(e.target.value)}
              placeholder="e.g. VP Sales"
            />
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
              {ROLE_SUGGESTIONS.filter(r => r !== userRole).map(r => (
                <button key={r} onClick={() => setUserRole(r)} style={{ padding: "6px 12px", fontSize: 13, borderRadius: 14, border: "1px solid var(--border)", background: "var(--surface)", color: "var(--text-secondary)", cursor: "pointer" }}
                  onMouseEnter={e => { e.currentTarget.style.borderColor = "var(--accent)"; e.currentTarget.style.background = "var(--accent-light)"; }}
                  onMouseLeave={e => { e.currentTarget.style.borderColor = "var(--border)"; e.currentTarget.style.background = "var(--surface)"; }}>
                  {r}
                </button>
              ))}
            </div>
          </>
        )}
      </div>
      <div style={fg}>
        <label style={lbl}>Company</label>
        {viewOnly
          ? <div style={{ fontSize: 16, color: "var(--text)" }}>{ownCompany || "—"}</div>
          : <input style={inp} type="text" value={ownCompany} onChange={e => setOwnCompany(e.target.value)} placeholder="e.g. Acme Consulting" />}
      </div>
      <div style={fg}>
        <label style={lbl}>
          Company website
          <span style={{ marginLeft: 6, fontSize: 11, color: "var(--text-muted)", fontWeight: 400, textTransform: "none", letterSpacing: 0 }}>recommended — auto-fills your products &amp; ICP</span>
        </label>
        {(viewOnly || showSavedCard) ? (
          // ── Domain card — locked-by-default whenever a website exists ──
          (() => {
            const raw = website.trim();
            let hostname = raw;
            try { hostname = new URL(raw.startsWith("http") ? raw : `https://${raw}`).hostname; } catch { /* keep raw */ }
            return (
              <div style={{ display: "flex", alignItems: "center", gap: 14, padding: "12px 16px", borderRadius: 12, background: "var(--surface)", border: "1px solid var(--border)" }}>
                {/* CompanyLogo's fallback chain: scraped logo → logo.dev (real corporate DB) → favicon → Building2 icon. */}
                <CompanyLogo domain={hostname} logoUrl={suggestions?.logo_url} size={40} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  {ownCompany && <div style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", lineHeight: 1.2, marginBottom: 2 }}>{ownCompany}</div>}
                  <div style={{ fontSize: 13, color: "var(--text-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{hostname}</div>
                </div>
                {!viewOnly && (
                  <button
                    onClick={openEdit}
                    title="Edit website"
                    style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 12, fontWeight: 600, color: "var(--text-muted)", background: "var(--surface-raised)", border: "1px solid var(--border)", borderRadius: 7, cursor: "pointer", padding: "5px 10px", flexShrink: 0 }}
                    onMouseEnter={e => { e.currentTarget.style.borderColor = "var(--accent)"; e.currentTarget.style.color = "var(--accent)"; }}
                    onMouseLeave={e => { e.currentTarget.style.borderColor = "var(--border)"; e.currentTarget.style.color = "var(--text-muted)"; }}
                  >
                    <Pencil size={12} /> Edit
                  </button>
                )}
              </div>
            );
          })()
        ) : (
          // ── Editable state — user-initiated scan only ──
          (() => {
            const isInlineEdit = editingWebsite && !!editStartUrlRef.current;
            const trimmed = website.trim();
            // Smart change detection: ignore protocol / trailing slash / "www." differences.
            const sameHost = canonicalHost(trimmed) === canonicalHost(editStartUrlRef.current);
            const changed = !sameHost;
            const canSubmit = !!trimmed && !enriching;
            // Only render the logo when the host looks like a complete domain (has a dot,
            // chars both sides), so we don't blast requests on every keystroke while the
            // user is still typing "linear", "linear.", "linear.a", …
            const previewHost = canonicalHost(trimmed);
            const looksLikeCompleteHost = /^[a-z0-9-]+\.[a-z]{2,}$/i.test(previewHost) || /^[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(previewHost);

            // ── Card-shaped edit view: shown when editing an existing URL ──
            if (isInlineEdit) {
              return (
                <div style={{
                  display: "flex", alignItems: "center", gap: 14,
                  padding: "12px 16px", borderRadius: 12,
                  background: "var(--surface)", border: "1px solid var(--accent)",
                  boxShadow: "0 0 0 3px var(--accent-light)",
                }}>
                  {previewHost && looksLikeCompleteHost ? (
                    <CompanyLogo domain={previewHost} logoUrl={suggestions?.logo_url} size={40} />
                  ) : (
                    <div style={{ width: 40, height: 40, borderRadius: 8, background: "var(--surface-raised)", flexShrink: 0 }} />
                  )}
                  <input
                    autoFocus
                    type="text"
                    value={website}
                    onChange={e => setWebsite(e.target.value)}
                    onKeyDown={e => {
                      if (e.key === "Enter" && canSubmit) { e.preventDefault(); handleEditScan(); }
                      else if (e.key === "Escape") { e.preventDefault(); cancelEdit(); }
                    }}
                    disabled={enriching}
                    placeholder="e.g. acmeconsulting.com"
                    style={{
                      flex: 1, minWidth: 0,
                      fontSize: 15, fontWeight: 600, color: "var(--text)",
                      background: "transparent", border: "none", outline: "none",
                      padding: "4px 0",
                    }}
                  />
                  <div style={{ display: "inline-flex", gap: 6, flexShrink: 0 }}>
                    <button
                      type="button"
                      onClick={handleEditScan}
                      disabled={!canSubmit}
                      title={changed ? "Re-scan with the updated URL" : "Save without re-scanning (same domain)"}
                      style={{ padding: "6px 14px", borderRadius: 7, fontSize: 13, fontWeight: 600, background: canSubmit ? "var(--accent)" : "var(--surface-raised)", color: canSubmit ? "var(--text-on-accent)" : "var(--text-muted)", border: "none", cursor: canSubmit ? "pointer" : "not-allowed", display: "inline-flex", alignItems: "center", gap: 5 }}
                    >
                      {changed ? <><Search size={13} /> Re-scan</> : <><CircleCheck size={13} /> Save</>}
                    </button>
                    <button
                      type="button"
                      onClick={cancelEdit}
                      style={{ padding: "6px 12px", borderRadius: 7, fontSize: 13, fontWeight: 500, background: "transparent", color: "var(--text-muted)", border: "1px solid var(--border)", cursor: "pointer" }}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              );
            }

            // ── Initial entry: simple input + Scan button (no saved URL yet) ──
            return (
              <div style={{ display: "flex", gap: 8, alignItems: "stretch", flexWrap: "wrap" }}>
                <input
                  style={{ ...inp, flex: 1, minWidth: 220 }}
                  type="text"
                  value={website}
                  onChange={e => setWebsite(e.target.value)}
                  onKeyDown={e => { if (e.key === "Enter" && canSubmit) { e.preventDefault(); onScan(); } }}
                  disabled={enriching}
                  placeholder="e.g. acmeconsulting.com"
                />
                {enriching ? (
                  <button
                    type="button"
                    onClick={onCancelScan}
                    style={{ padding: "0 16px", borderRadius: 8, fontSize: 14, fontWeight: 600, background: "transparent", color: "var(--text-muted)", border: "1px solid var(--border)", cursor: "pointer", display: "flex", alignItems: "center", gap: 6 }}
                  >
                    <Loader2 size={15} className="spin" /> Cancel
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={onScan}
                    disabled={!canSubmit}
                    style={{ padding: "0 16px", borderRadius: 8, fontSize: 14, fontWeight: 600, background: canSubmit ? "var(--accent)" : "var(--surface-raised)", color: canSubmit ? "var(--text-on-accent)" : "var(--text-muted)", border: "none", cursor: canSubmit ? "pointer" : "not-allowed", display: "flex", alignItems: "center", gap: 6 }}
                  >
                    <Search size={15} /> {suggestions ? "Re-scan" : "Scan"}
                  </button>
                )}
              </div>
            );
          })()
        )}
        {enrichError && (
          <div style={{ fontSize: 13, color: "var(--red)", marginTop: 6, display: "flex", gap: 8, alignItems: "center" }}>
            <span>{enrichError}</span>
            {!enriching && website.trim() && <button type="button" onClick={onScan} style={{ fontSize: 13, color: "var(--accent)", background: "none", border: "none", cursor: "pointer", padding: 0, textDecoration: "underline" }}>Try again</button>}
          </div>
        )}
        {!enriching && !suggestions && !websiteConfirmed && !enrichError && website.trim() && (
          <div style={{ fontSize: 13, color: "var(--text-muted)", marginTop: 6 }}>Click Scan to auto-fill products &amp; ICP from your website.</div>
        )}

        {/* ── Verification card ── shown after scrape, before confirmation */}
        {!enriching && !enrichError && suggestions && !websiteConfirmed && (() => {
          const hasContent = suggestions.company_summary || suggestions.offerings.length > 0 || suggestions.industries.length > 0;
          if (!hasContent) return (
            <div style={{ marginTop: 10, padding: "10px 14px", borderRadius: 8, background: "var(--surface-raised)", border: "1px solid var(--border)", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
              <span style={{ fontSize: 14, color: "var(--text-muted)" }}>Scanned — couldn&apos;t extract details automatically. You can fill them in below.</span>
              <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
                <button onClick={confirmWebsite} style={{ padding: "5px 12px", borderRadius: 7, fontSize: 12, fontWeight: 600, background: "var(--accent)", color: "var(--text-on-accent)", border: "none", cursor: "pointer" }}>Continue</button>
                <button onClick={() => setWebsite("")} style={{ padding: "5px 12px", borderRadius: 7, fontSize: 12, fontWeight: 500, background: "transparent", color: "var(--text-muted)", border: "1px solid var(--border)", cursor: "pointer" }}>Clear</button>
              </div>
            </div>
          );
          return (
            <div style={{ marginTop: 10, padding: "12px 14px", borderRadius: 8, background: "var(--surface-raised)", border: "1px solid var(--border)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 10 }}>
                {suggestions.logo_url && (
                  <img
                    src={suggestions.logo_url}
                    alt=""
                    width={32}
                    height={32}
                    style={{ borderRadius: 6, flexShrink: 0, objectFit: "contain", background: "var(--bg)", padding: 2, border: "1px solid var(--border)" }}
                    onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = "none"; }}
                  />
                )}
                <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.08em" }}>Is this your company?</div>
              </div>
              {suggestions.company_summary && (
                <>
                  <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 4 }}>About</div>
                  <div style={{ fontSize: 14, color: "var(--text-secondary)", lineHeight: 1.6, marginBottom: 10 }}>{suggestions.company_summary}</div>
                </>
              )}
              {suggestions.offerings.length > 0 && (
                <>
                  <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 4 }}>What you sell ({suggestions.offerings.length})</div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4, marginBottom: 10 }}>
                    {suggestions.offerings.slice(0, 6).map((o, i) => (
                      <div key={i} style={{ fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.45 }}>
                        <span style={{ color: "var(--text)", fontWeight: 600 }}>{o.name}</span>
                        {o.description && <span style={{ color: "var(--text-muted)" }}> — {o.description}</span>}
                      </div>
                    ))}
                    {suggestions.offerings.length > 6 && (
                      <div style={{ fontSize: 11, color: "var(--text-muted)", fontStyle: "italic" }}>+ {suggestions.offerings.length - 6} more</div>
                    )}
                  </div>
                </>
              )}
              {suggestions.industries.length > 0 && (
                <>
                  <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 4 }}>Industries detected</div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginBottom: 10 }}>
                    {suggestions.industries.map((ind, i) => (
                      <span key={i} style={{ fontSize: 11, padding: "3px 8px", borderRadius: 10, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 500 }}>{ind}</span>
                    ))}
                  </div>
                </>
              )}
              <div style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 10, fontStyle: "italic" }}>
                We&apos;ll use this to generate your discovery questions. Confirm if it looks right.
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button onClick={confirmWebsite} style={{ padding: "6px 14px", borderRadius: 7, fontSize: 12, fontWeight: 600, background: "var(--accent)", color: "var(--text-on-accent)", border: "none", cursor: "pointer" }}>
                  Yes, this is my company
                </button>
                <button onClick={() => setWebsite("")} style={{ padding: "6px 14px", borderRadius: 7, fontSize: 12, fontWeight: 500, background: "transparent", color: "var(--text-muted)", border: "1px solid var(--border)", cursor: "pointer" }}>
                  No, try again
                </button>
              </div>
            </div>
          );
        })()}

        {websiteConfirmed && (
          <div style={{ fontSize: 13, color: "var(--accent)", marginTop: 8, display: "flex", alignItems: "center", gap: 5 }}>
            <CircleCheck size={12} style={{ flexShrink: 0 }} />
            {suggestions && (suggestions.offerings.length > 0 || suggestions.industries.length > 0)
              ? "Suggestions ready — continue to Steps 2 & 3 to review them."
              : "Website saved — fill in your products and industries in the next steps."}
          </div>
        )}
        {discoveryStarted && websiteConfirmed && !discoveryDone && ownCompany.trim() && !viewOnly && (
          <DiscoveryQA
            companyName={ownCompany}
            companySummary={suggestions?.company_summary}
            offerings={offerings.filter(o => o.name.trim()).map(o => ({ name: o.name, description: o.value_prop || undefined }))}
            onComplete={onDiscoveryComplete}
            onSkipAll={onDiscoverySkip}
          />
        )}
        {discoveryDone && discoveryAnswers.length > 0 && (
          <div style={{ marginTop: 12, padding: "8px 12px", borderRadius: 8, background: "var(--accent-light)", color: "var(--accent)", fontSize: 12, display: "flex", alignItems: "center", gap: 6 }}>
            <CircleCheck size={12} />
            Discovery complete — your suggestions are being tuned to your answers.
          </div>
        )}
      </div>
      <div style={fg}>
        <label style={lbl}>Target Market</label>
        {viewOnly
          ? <div style={{ fontSize: 16, color: "var(--text)" }}>{regionLabel(region)}</div>
          : <select style={{ ...roStyle, cursor: "pointer" }} value={region} onChange={e => setRegion(e.target.value)}>
              {REGION_OPTIONS.map(r => <option key={r.code} value={r.code}>{r.name}</option>)}
            </select>}
      </div>
    </div>
  );
}

// ── Step 2: Your offerings (products & services) ─────────────────────────────

function StepOfferings({
  offerings, setOfferings, viewOnly = false, autoFilling = false, ownCompany, suggestions,
  pdfState, pdfError, importedCount, mergePreview, setMergePreview,
  setImportedCount, onPdfUpload, onStopExtraction, onDismissBanner,
}: {
  offerings: ProductEntry[];
  setOfferings: (v: ProductEntry[]) => void;
  viewOnly?: boolean;
  autoFilling?: boolean;
  ownCompany: string;
  suggestions: import("@/lib/types").DomainSuggestions | null;
  pdfState: "idle" | "uploading" | "done" | "error";
  pdfError: string | null;
  importedCount: number;
  mergePreview: { extracted: ProductEntry[]; genuinelyNew: ProductEntry[]; duplicateNames: string[] } | null;
  setMergePreview: (v: { extracted: ProductEntry[]; genuinelyNew: ProductEntry[]; duplicateNames: string[] } | null) => void;
  setImportedCount: (n: number) => void;
  onPdfUpload: (f: File) => void;
  onStopExtraction: () => void;
  onDismissBanner: () => void;
}) {
  const [filterType, setFilterType] = useState<"all" | "product" | "service">("all");
  const [searchQ, setSearchQ] = useState("");

  const namedCount = offerings.filter(o => o.name?.trim()).length;
  const productCount = offerings.filter(o => o.name?.trim() && o.item_type === "product").length;
  const serviceCount = offerings.filter(o => o.name?.trim() && o.item_type === "service").length;

  // Filtered view — apply only in view-only mode (edit table handles its own rows)
  const filteredOfferings = viewOnly
    ? offerings.filter(o => {
        if (filterType !== "all" && o.item_type !== filterType) return false;
        if (searchQ.trim() && !o.name?.toLowerCase().includes(searchQ.toLowerCase())) return false;
        return true;
      })
    : offerings;

  return (
    <div>
      {/* Header row */}
      <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12, marginBottom: 6 }}>
        <div>
          <div style={{ fontSize: 12, fontWeight: 700, color: "var(--accent)", letterSpacing: "0.1em", textTransform: "uppercase", marginBottom: 10 }}>
            Step 2
          </div>
          <h2 style={{ fontSize: 26, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.025em", marginBottom: 8, lineHeight: 1.2 }}>
            Your products & services
          </h2>
          <p style={{ fontSize: 15, color: "var(--text-muted)", lineHeight: 1.55, marginBottom: 16 }}>
            The pipeline matches market signals to your offerings and personalises outreach emails.
          </p>
        </div>
        {!viewOnly && (
          pdfState === "uploading" ? (
            <button onClick={onStopExtraction} style={{ flexShrink: 0, display: "flex", alignItems: "center", gap: 6, padding: "7px 13px", borderRadius: 8, fontSize: 12, fontWeight: 600, border: "1px solid var(--red, #dc2626)", background: "var(--red-light, #fff1f0)", color: "var(--red, #dc2626)", cursor: "pointer", whiteSpace: "nowrap", marginTop: 28 }}>
              <X size={12} /> Stop
            </button>
          ) : (
            <label htmlFor="pdf-catalog-upload" style={{ flexShrink: 0, display: "flex", alignItems: "center", gap: 6, padding: "7px 13px", borderRadius: 8, fontSize: 12, fontWeight: 600, border: "1px solid var(--border)", background: "var(--surface)", color: "var(--text-muted)", cursor: "pointer", whiteSpace: "nowrap", marginTop: 28 }}>
              <FileUp size={12} /> Import PDF
            </label>
          )
        )}
      </div>

      <input id="pdf-catalog-upload" type="file" accept=".pdf" style={{ display: "none" }}
        onChange={e => { const f = e.target.files?.[0]; if (f) onPdfUpload(f); e.target.value = ""; }} />

      {/* Scraped suggestions from company website */}
      {!viewOnly && suggestions && suggestions.offerings.length > 0 && (() => {
        const existingNames = new Set(offerings.map(o => (o.name || "").toLowerCase()));
        const unseen = suggestions.offerings.filter(s => !existingNames.has(s.name.toLowerCase()));
        if (unseen.length === 0) return null;
        return (
          <div style={{ marginBottom: 16, padding: "12px 14px", borderRadius: 8, background: "var(--accent-light)", border: "1px solid var(--accent)33" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
              <Package size={12} style={{ color: "var(--accent)", flexShrink: 0 }} />
              <span style={{ fontSize: 11, fontWeight: 600, color: "var(--accent)" }}>Suggested Product offerings</span>
              <span style={{ fontSize: 13, color: "var(--text-muted)" }}>· click to add</span>
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {unseen.map((s, i) => (
                <button
                  key={i}
                  onClick={() => {
                    const newEntry: ProductEntry = { name: s.name, value_prop: s.description, item_type: s.item_type, target_industries: [], target_roles: [], pain_points_solved: [], use_cases: [], differentiators: [], case_studies: [], relevant_event_types: [] };
                    setOfferings([...offerings, newEntry]);
                  }}
                  style={{ padding: "4px 10px", borderRadius: 14, fontSize: 11, fontWeight: 500, border: "1px dashed var(--accent)", background: "transparent", color: "var(--accent)", cursor: "pointer" }}
                >
                  + {s.name} <span style={{ opacity: 0.6, fontSize: 12, fontStyle: "italic" }}>({s.item_type})</span>
                </button>
              ))}
            </div>
          </div>
        );
      })()}

      {/* Filter + search bar — shown when there are named items */}
      {namedCount > 0 && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12, flexWrap: "wrap" }}>
          {/* Type filter pills */}
          {(["all", "product", "service"] as const).map(t => {
            const label = t === "all" ? `All (${namedCount})` : t === "product" ? `Products (${productCount})` : `Services (${serviceCount})`;
            const active = filterType === t;
            return (
              <button key={t} onClick={() => setFilterType(t)} style={{ padding: "4px 12px", borderRadius: 20, fontSize: 12, fontWeight: active ? 600 : 400, border: active ? "1.5px solid var(--accent)" : "1px solid var(--border)", background: active ? "var(--accent-light)" : "var(--surface)", color: active ? "var(--accent)" : "var(--text-muted)", cursor: "pointer", transition: "all 0.15s" }}>
                {label}
              </button>
            );
          })}
          {/* Search */}
          <div style={{ flex: 1, minWidth: 160, position: "relative" }}>
            <input
              type="text"
              value={searchQ}
              onChange={e => setSearchQ(e.target.value)}
              placeholder="Search by name…"
              style={{ width: "100%", padding: "4px 10px 4px 28px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface)", fontSize: 12, color: "var(--text)", outline: "none", boxSizing: "border-box" }}
            />
            <svg style={{ position: "absolute", left: 8, top: "50%", transform: "translateY(-50%)", opacity: 0.4 }} width={13} height={13} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.5}><circle cx={11} cy={11} r={8}/><path d="M21 21l-4.35-4.35"/></svg>
            {searchQ && (
              <button onClick={() => setSearchQ("")} style={{ position: "absolute", right: 6, top: "50%", transform: "translateY(-50%)", background: "none", border: "none", cursor: "pointer", padding: 0, color: "var(--text-muted)", fontSize: 14, lineHeight: 1 }}>×</button>
            )}
          </div>
        </div>
      )}

      {/* Smart merge preview modal */}
      {mergePreview && (
        <>
          <div onClick={() => setMergePreview(null)} style={{ position: "fixed", inset: 0, zIndex: 60, background: "rgba(0,0,0,0.4)" }} />
          <div style={{ position: "fixed", top: "50%", left: "50%", transform: "translate(-50%,-50%)", zIndex: 70, background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 14, padding: "24px 26px", width: 420, maxWidth: "calc(100vw - 32px)", boxShadow: "0 12px 48px rgba(0,0,0,0.22)" }}>
            <div style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", marginBottom: 4 }}>PDF import results</div>
            <div style={{ fontSize: 13, color: "var(--text-muted)", marginBottom: 18, lineHeight: 1.55 }}>
              Found <strong>{mergePreview.extracted.length} items</strong> in this PDF — here&apos;s how they compare to your existing list:
            </div>
            {mergePreview.duplicateNames.length > 0 && (
              <div style={{ marginBottom: 14 }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-muted)", letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 6 }}>Already in your list ({mergePreview.duplicateNames.length})</div>
                <div style={{ display: "flex", flexDirection: "column", gap: 3, maxHeight: 120, overflowY: "auto" }}>
                  {mergePreview.duplicateNames.map(n => (
                    <div key={n} style={{ fontSize: 12, color: "var(--text-muted)", padding: "4px 10px", borderRadius: 6, background: "var(--surface-raised)", display: "flex", alignItems: "center", gap: 6 }}>
                      <span style={{ opacity: 0.5 }}>✓</span> {n}
                    </div>
                  ))}
                </div>
              </div>
            )}
            {mergePreview.genuinelyNew.length > 0 ? (
              <div style={{ marginBottom: 20 }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: "var(--accent)", letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 6 }}>New items ({mergePreview.genuinelyNew.length})</div>
                <div style={{ display: "flex", flexDirection: "column", gap: 3, maxHeight: 160, overflowY: "auto" }}>
                  {mergePreview.genuinelyNew.map(p => (
                    <div key={p.name} style={{ fontSize: 12, color: "var(--text)", padding: "4px 10px", borderRadius: 6, background: "var(--accent-light)", display: "flex", alignItems: "center", gap: 6 }}>
                      <span style={{ color: "var(--accent)" }}>+</span> {p.name}
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div style={{ marginBottom: 20, fontSize: 13, color: "var(--text-muted)", padding: "10px 12px", borderRadius: 8, background: "var(--surface-raised)", lineHeight: 1.5 }}>
                No new items — everything in this PDF is already in your list.
              </div>
            )}
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", flexWrap: "wrap" }}>
              <button onClick={() => setMergePreview(null)} style={{ padding: "8px 16px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface-raised)", fontSize: 13, fontWeight: 500, color: "var(--text-secondary)", cursor: "pointer" }}>
                Cancel
              </button>
              <button onClick={() => { setOfferings(mergePreview.extracted); setImportedCount(mergePreview.extracted.length); setMergePreview(null); }} style={{ padding: "8px 16px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface-raised)", fontSize: 13, fontWeight: 500, color: "var(--text-secondary)", cursor: "pointer" }}>
                Replace all ({mergePreview.extracted.length})
              </button>
              {mergePreview.genuinelyNew.length > 0 && (
                <button onClick={() => { setOfferings([...offerings, ...mergePreview.genuinelyNew]); setImportedCount(mergePreview.genuinelyNew.length); setMergePreview(null); }} style={{ padding: "8px 18px", borderRadius: 8, border: "none", background: "var(--accent)", fontSize: 13, fontWeight: 600, color: "var(--text-on-accent)", cursor: "pointer" }}>
                  Add {mergePreview.genuinelyNew.length} new
                </button>
              )}
            </div>
          </div>
        </>
      )}

      <ProductServiceTable
        items={filteredOfferings}
        onChange={setOfferings}
        viewOnly={viewOnly}
        pdfState={pdfState}
        importedCount={importedCount}
        pdfError={pdfError}
        autoFilling={autoFilling}
        onDismissBanner={onDismissBanner}
      />
    </div>
  );
}

// ── Step 3: Find ICP — sub-step 1 (Target Market) + sub-step 2 (Personas) ────

function PersonaCard({
  persona, index, viewOnly,
  onUpdate, onRemove,
}: {
  persona: ICPPersona;
  index: number;
  viewOnly: boolean;
  onUpdate: (changes: Partial<ICPPersona>) => void;
  onRemove?: () => void;
}) {
  // Unified title list — we merge the legacy `title` (DM) + `alt_title` (EU) fields
  // into one display list. Old profiles kept their split storage; we present both
  // together and write back to `title` going forward. `alt_title` is tracked but
  // no longer edited separately.
  const C_SUITE = /\b(ceo|cmo|cfo|cto|coo|cpo|cro|chro|ciso|president|chairman|chairwoman|founder|co-founder|managing director|\bmd\b|general manager|\bgm\b|partner|principal)\b/i;
  const isCsuite = (t: string) => C_SUITE.test(t);
  const titleList = [
    ...(persona.title || "").split(",").map(s => s.trim()).filter(Boolean),
    ...(persona.alt_title || "").split(",").map(s => s.trim()).filter(Boolean),
  ]
    .filter((t, i, a) => a.indexOf(t) === i)
    .sort((a, b) => Number(isCsuite(a)) - Number(isCsuite(b)));

  // Suggestions pool — merge DM + EU drafts into one bucket, C-suite last.
  const suggestions = [
    ...(persona.draft_dm || []),
    ...(persona.draft_eu || []),
  ]
    .filter((t, i, a) => a.indexOf(t) === i && !titleList.includes(t))
    .sort((a, b) => Number(isCsuite(a)) - Number(isCsuite(b)));
  const totalDrafts = (persona.draft_dm || []).length + (persona.draft_eu || []).length;
  const reviewedCount = totalDrafts - suggestions.length;

  const [draft, setDraft] = useState("");

  function saveTitles(next: string[]) {
    // Write the merged list back to `title`; clear `alt_title` so there's a single
    // source of truth going forward. Persona.roles is pinned to "dm" + "eu" so the
    // backend still sees them as both buckets — no downstream code cares about the
    // split anymore.
    onUpdate({ title: next.join(", "), alt_title: "", roles: ["dm", "eu"] });
  }

  function addTitle(t: string) {
    const clean = t.trim();
    if (!clean || titleList.includes(clean)) return;
    saveTitles([...titleList, clean]);
  }
  function removeTitle(t: string) {
    saveTitles(titleList.filter(x => x !== t));
  }
  function confirmDraft(t: string) {
    addTitle(t);
  }
  function dismissDraft(t: string) {
    const nextDm = (persona.draft_dm || []).filter(x => x !== t);
    const nextEu = (persona.draft_eu || []).filter(x => x !== t);
    onUpdate({ draft_dm: nextDm, draft_eu: nextEu });
  }
  function commitDraft() {
    const t = draft.trim();
    if (!t) { setDraft(""); return; }
    addTitle(t);
    setDraft("");
  }

  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: 10, background: "var(--surface)", overflow: "hidden" }}>
      {/* Header — persona label + remove */}
      <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 14px", borderBottom: "1px solid var(--border)" }}>
        <span style={{ fontSize: 12, fontWeight: 700, color: "var(--text-xmuted)", letterSpacing: "0.06em" }}>PERSONA {index + 1}</span>
        <div style={{ flex: 1 }} />
        {onRemove && !viewOnly && (
          <button onClick={onRemove} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 2, lineHeight: 1 }}>
            <X size={12} />
          </button>
        )}
      </div>

      {/* Body — single unified title list */}
      <div style={{ padding: "12px 14px", display: "flex", flexDirection: "column", gap: 7 }}>
        <div>
          <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 2 }}>
            Target titles
            <span style={{ fontSize: 12, color: "var(--text-muted)", fontWeight: 400, marginLeft: 6 }}>add the roles you reach out to</span>
          </div>
          {titleList.length > 0 && !viewOnly && (
            <div style={{ fontSize: 13, color: "var(--text-muted)", lineHeight: 1.4, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {titleList.join(", ")}
            </div>
          )}
        </div>

        {viewOnly ? (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, minHeight: 28 }}>
            {titleList.length === 0
              ? <span style={{ fontSize: 13, color: "var(--text-muted)" }}>—</span>
              : titleList.map(t => (
                  <span key={t} style={{ padding: "5px 11px", borderRadius: 14, fontSize: 13, fontWeight: 500, background: "var(--accent-light)", color: "var(--accent)", border: "1px solid color-mix(in srgb, var(--accent) 35%, var(--border))" }}>{t}</span>
                ))}
          </div>
        ) : (
          <>
            {/* Suggestions from scan — shown OUTSIDE the input box */}
            {suggestions.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span style={{ fontSize: 12, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 4 }}>
                    <ScanSearch size={11} style={{ opacity: 0.65 }} /> Suggested from your website scan
                  </span>
                  <button
                    onClick={() => suggestions.forEach(confirmDraft)}
                    style={{ background: "var(--accent-light)", color: "var(--accent)", border: "none", fontSize: 12, fontWeight: 600, padding: "3px 10px", borderRadius: 10, cursor: "pointer" }}
                  >
                    Keep all
                  </button>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 4 }}>
                  {suggestions.map(t => (
                    <span
                      key={`d-${t}`}
                      onClick={() => confirmDraft(t)}
                      style={{ display: "inline-flex", alignItems: "center", gap: 3, padding: "4px 11px", borderRadius: 14, fontSize: 13, fontWeight: 500, background: "transparent", color: "var(--accent)", border: "1px dashed var(--accent)", cursor: "pointer" }}
                      title="Click to add"
                    >
                      {t}
                      <button
                        onClick={e => { e.stopPropagation(); dismissDraft(t); }}
                        style={{ background: "none", border: "none", cursor: "pointer", padding: 0, color: "var(--accent)", opacity: 0.5, display: "flex" }}
                      >
                        <X size={10} />
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Confirmed titles + text input */}
            <div style={{ display: "flex", flexWrap: "wrap", gap: 4, alignContent: "flex-start", minHeight: 52, padding: 7, background: "var(--surface-raised)", border: "1px solid var(--border)", borderRadius: 8 }}>
              {titleList.map(t => (
                <span key={`c-${t}`} style={{ display: "inline-flex", alignItems: "center", gap: 3, padding: "3px 8px", borderRadius: 14, fontSize: 12, fontWeight: 500, background: "var(--accent)", color: "#fff" }}>
                  {t}
                  <button onClick={() => removeTitle(t)} style={{ background: "none", border: "none", cursor: "pointer", padding: 0, color: "rgba(255,255,255,0.7)", display: "flex" }}>
                    <X size={10} />
                  </button>
                </span>
              ))}
              <input
                value={draft}
                onChange={e => setDraft(e.target.value)}
                onKeyDown={e => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); commitDraft(); } }}
                onBlur={commitDraft}
                placeholder={titleList.length ? "add title…" : "e.g. CMO, Head of Growth, Marketing Manager…"}
                style={{ flex: 1, minWidth: 120, border: "none", outline: "none", background: "transparent", fontSize: 14, color: "var(--text)", padding: "3px 2px" }}
              />
            </div>
          </>
        )}
      </div>

      {/* Whisper footer — provenance, only if drafts existed */}
      {!viewOnly && totalDrafts > 0 && (
        <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 6, padding: "7px 12px", borderTop: "1px solid var(--border)", background: "var(--surface-raised)", fontSize: 12, color: "var(--text-muted)" }}>
          <span style={{ width: 5, height: 5, borderRadius: "50%", background: "var(--accent)", opacity: 0.5 }} />
          {reviewedCount > 0 && suggestions.length > 0
            ? <span>{reviewedCount} of {totalDrafts} suggestions accepted</span>
            : suggestions.length === 0
              ? <span>All {totalDrafts} suggestions from your website reviewed</span>
              : <span>{totalDrafts} suggestions from your website</span>}
        </div>
      )}
    </div>
  );
}

// Plan slug → max companies per pipeline run cap
// Matches the "N companies/month" line in pricing-section.tsx MARKETING_FEATURES
function planCap(plan: { companies_per_month?: number } | null | undefined): number {
  if (!plan) return 60;                          // loading → starter floor
  const limit = plan.companies_per_month ?? 60;
  return limit === 0 ? 99999 : limit;            // 0 = unlimited (enterprise)
}

function IndustryCountControls({ industries, onUpdate }: { industries: IndustryTarget[]; onUpdate: (id: string, count: number) => void }) {
  const plan = usePlan();
  const cap = planCap(plan);

  const n = industries.length;
  // Stable total: derive once from props, don't re-derive on every render to
  // avoid the readout dancing while per-industry updates propagate async.
  const propsTotal = industries.reduce((s, t) => s + (t.max_companies ?? 50), 0);

  const [budget, setBudget] = useState(() => (propsTotal > 0 ? Math.min(propsTotal, cap) : Math.min(60, cap)));

  // Sync budget upward if plan cap loads and current budget exceeds it
  useEffect(() => {
    if (budget > cap) applyBudget(cap);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cap]);

  function distributeEvenly(targetTotal: number) {
    if (n === 0) return;
    const per = Math.max(1, Math.round(targetTotal / n));
    industries.forEach(t => onUpdate(t.industry_id, per));
  }

  function applyBudget(raw: number) {
    const v = Math.max(1, Math.min(cap, raw));
    setBudget(v);
    distributeEvenly(v);
  }

  const isBalanced = industries.every(t => {
    const per = Math.max(1, Math.round(budget / n));
    return Math.abs((t.max_companies ?? per) - per) <= 5;
  });

  const atCap = budget >= cap;
  const PRESETS = [50, 100, 250, 500, 1000, 2500, 5000].filter(p => p <= cap);

  return (
    <div style={{ marginTop: 14 }}>
      <div style={{
        padding: "16px 18px", borderRadius: 12, background: "var(--surface)",
        border: `1px solid ${atCap ? "var(--accent)" : "var(--border)"}`,
        display: "grid", gridTemplateColumns: "1fr auto", gap: 18, alignItems: "center",
      }}>
        <div style={{ minWidth: 0 }}>
          <div style={{ display: "flex", alignItems: "baseline", gap: 8, marginBottom: 10 }}>
            <span style={{ fontSize: 11, color: "var(--text-xmuted)", fontWeight: 700, letterSpacing: "0.06em" }}>
              PIPELINE SIZE
            </span>
            <span style={{ fontSize: 11, color: "var(--text-xmuted)" }}>
              · {isBalanced ? `~${Math.max(1, Math.round(budget / Math.max(n, 1)))} per industry` : "custom mix"}
            </span>
            {plan && (
              <span style={{ fontSize: 11, color: atCap ? "var(--accent)" : "var(--text-xmuted)", marginLeft: "auto" }}>
                {plan.plan_name} · max {cap >= 99999 ? "unlimited" : cap.toLocaleString()}
              </span>
            )}
          </div>
          {atCap && cap < 99999 && (
            <div style={{ marginBottom: 8 }}>
              <span style={{ fontSize: 11, color: "var(--accent)", fontWeight: 600 }}>plan limit reached</span>
            </div>
          )}
          {/* Quick-pick presets */}
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {PRESETS.map(p => (
              <button
                key={p}
                onClick={() => applyBudget(p)}
                style={{
                  padding: "3px 10px", borderRadius: 20, fontSize: 11, cursor: "pointer",
                  border: `1px solid ${budget === p ? "var(--accent)" : "var(--border)"}`,
                  background: budget === p ? "var(--accent)" : "transparent",
                  color: budget === p ? "var(--bg)" : "var(--text-muted)",
                  fontWeight: budget === p ? 700 : 400,
                  transition: "all 0.15s",
                }}
              >
                {p.toLocaleString()}
              </button>
            ))}
          </div>
        </div>

        {/* Live readout */}
        {(() => {
          const perIndustry = Math.max(1, Math.round(budget / Math.max(n, 1)));
          const actualTotal = industries.reduce((s, t) => s + (t.max_companies ?? perIndustry), 0);
          const overCap = actualTotal > cap;
          return (
            <div style={{ textAlign: "right", paddingLeft: 12, borderLeft: `1px solid ${overCap ? "var(--destructive, #e55)" : "var(--border)"}` }}>
              <div style={{ fontSize: 26, fontWeight: 700, lineHeight: 1, fontVariantNumeric: "tabular-nums", color: overCap ? "var(--destructive, #e55)" : "var(--accent)" }}>
                {actualTotal.toLocaleString()}
              </div>
              <div style={{ fontSize: 11, color: overCap ? "var(--destructive, #e55)" : "var(--text-muted)", marginTop: 2 }}>
                {overCap ? `over limit!` : "companies"}
              </div>
            </div>
          );
        })()}
      </div>

      {/* Weight overrides — numeric stepper per industry */}
      <details style={{ marginTop: 14 }} className="weight-industries-section">
        <summary style={{
          fontSize: 13, color: "var(--text)", fontWeight: 600,
          cursor: "pointer", padding: "10px 14px", listStyle: "none",
          display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8,
          background: "var(--surface)", border: "1px solid var(--border)",
          borderRadius: 10, transition: "border-color 0.15s ease, background 0.15s ease",
        }}
          onMouseEnter={e => { e.currentTarget.style.borderColor = "var(--accent)"; e.currentTarget.style.background = "var(--accent-light)"; }}
          onMouseLeave={e => { e.currentTarget.style.borderColor = "var(--border)"; e.currentTarget.style.background = "var(--surface)"; }}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <span aria-hidden="true" className="weight-chev" style={{
              display: "inline-flex", alignItems: "center", justifyContent: "center",
              width: 18, height: 18, borderRadius: 5, background: "var(--accent)", color: "var(--text-on-accent)",
              fontSize: 12, fontWeight: 700, lineHeight: 1,
              transition: "transform 0.15s ease",
            }}>›</span>
            Adjust companies per industry
          </span>
          <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500 }}>
            Click +/- to add or remove
          </span>
        </summary>
        <div style={{
          marginTop: 8, padding: "10px 4px",
          display: "grid", gap: 6,
          gridTemplateColumns: "repeat(auto-fill, minmax(min(100%, 320px), 1fr))",
        }}>
          {industries.map(t => {
            const perIndustry = Math.max(1, Math.round(budget / n));
            const value = t.max_companies ?? perIndustry;
            const isDefault = value === perIndustry;
            const STEP = Math.max(1, Math.round(perIndustry / 4));
            const actualTotal = industries.reduce((s, x) => s + (x.max_companies ?? perIndustry), 0);
            const canIncrease = actualTotal + STEP <= cap;
            return (
              <div key={t.industry_id} className="weight-row" style={{
                display: "flex", alignItems: "center", gap: 10,
                padding: "8px 12px", borderRadius: 8,
                background: isDefault ? "transparent" : "var(--accent-light)",
                border: `1px solid ${isDefault ? "var(--border)" : "var(--accent)"}`,
                transition: "border-color 0.15s ease, background 0.15s ease",
              }}>
                <span style={{
                  fontSize: 13, color: "var(--text)",
                  fontWeight: isDefault ? 500 : 700, flex: 1, minWidth: 0,
                  overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
                }}>
                  {t.display_name}
                </span>
                <div style={{ display: "inline-flex", alignItems: "center", gap: 0, flexShrink: 0, borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface)", overflow: "hidden" }}>
                  <button
                    onClick={() => onUpdate(t.industry_id, Math.max(1, value - STEP))}
                    disabled={value <= 1}
                    title={value <= 1 ? "Minimum reached" : `Remove ${STEP} compan${STEP === 1 ? "y" : "ies"}`}
                    style={{
                      width: 30, height: 30, border: "none", borderRight: "1px solid var(--border)",
                      background: value <= 1 ? "var(--surface)" : "var(--surface-raised)",
                      color: value <= 1 ? "var(--text-xmuted)" : "var(--accent)",
                      fontSize: 18, fontWeight: 700, cursor: value <= 1 ? "not-allowed" : "pointer",
                      display: "flex", alignItems: "center", justifyContent: "center",
                      lineHeight: 1, opacity: value <= 1 ? 0.5 : 1,
                      transition: "background 0.12s ease",
                    }}
                    onMouseEnter={e => { if (value > 1) e.currentTarget.style.background = "var(--accent-light)"; }}
                    onMouseLeave={e => { if (value > 1) e.currentTarget.style.background = "var(--surface-raised)"; }}
                  >−</button>
                  <span style={{
                    fontSize: 13, fontWeight: 700, minWidth: 36, padding: "0 4px",
                    textAlign: "center", color: "var(--text)",
                    fontVariantNumeric: "tabular-nums", lineHeight: "30px",
                  }}>
                    {value}
                  </span>
                  <button
                    onClick={() => canIncrease && onUpdate(t.industry_id, value + STEP)}
                    disabled={!canIncrease}
                    title={!canIncrease ? `Plan limit of ${cap} companies reached` : `Add ${STEP} compan${STEP === 1 ? "y" : "ies"}`}
                    style={{
                      width: 30, height: 30, border: "none", borderLeft: "1px solid var(--border)",
                      background: !canIncrease ? "var(--surface)" : "var(--surface-raised)",
                      color: !canIncrease ? "var(--text-xmuted)" : "var(--accent)",
                      fontSize: 18, fontWeight: 700, cursor: !canIncrease ? "not-allowed" : "pointer",
                      display: "flex", alignItems: "center", justifyContent: "center",
                      lineHeight: 1, opacity: !canIncrease ? 0.5 : 1,
                      transition: "background 0.12s ease",
                    }}
                    onMouseEnter={e => { if (canIncrease) e.currentTarget.style.background = "var(--accent-light)"; }}
                    onMouseLeave={e => { if (canIncrease) e.currentTarget.style.background = "var(--surface-raised)"; }}
                  >+</button>
                </div>
              </div>
            );
          })}
        </div>
        <style>{`
          .weight-industries-section[open] > summary .weight-chev { transform: rotate(90deg); }
        `}</style>
      </details>
    </div>
  );
}

function StepFindICP({
  subStep,
  industries, onAddIndustry, onRemoveIndustry, onUpdateIndustryCount,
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
  onUpdateIndustryCount: (id: string, count: number) => void;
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
  const [dismissedIndustryDrafts, setDismissedIndustryDrafts] = useState<Set<string>>(new Set());
  const [importCounts, setImportCounts] = useState<{ imported: number; skipped: number } | null>(null);
  // "none" → teaser card shown
  // "ask_switch" → Q1 expanded, waiting for yes/no
  // "ask_has_list" → Q1 answered yes, Q2 visible
  // "show_both" → user said yes to both — both industry + customer first visible
  const [icpMethodPrompt, setIcpMethodPrompt] = useState<"none" | "ask_switch" | "ask_has_list" | "show_both">(
    accounts.length > 0 ? "show_both" : targetMethod === "company_first" ? "show_both" : "none"
  );
  // independent on/off for each capability once both are revealed
  const [industryOn, setIndustryOn] = useState(true);
  const [customerOn, setCustomerOn] = useState(accounts.length > 0 || targetMethod === "company_first");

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
  async function handleCsv(file: File) {
    const text = await file.text();
    const lines = text.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
    let imported = 0;
    let skipped = 0;
    const existingLower = new Set(accounts.map(a => a.toLowerCase()));
    const nextAccounts = [...accounts];
    for (const line of lines) {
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

  const confirmedNames = new Set(industries.map(i => (i.display_name ?? "").toLowerCase()).filter(Boolean));
  const industryDrafts = suggestedIndustries.filter(
    s => !confirmedNames.has(s.toLowerCase()) && !dismissedIndustryDrafts.has(s)
  );

  const suggestions = INDUSTRY_SUGGESTIONS.filter(s => !confirmedNames.has(s.toLowerCase()));

  function updatePersona(id: number, changes: Partial<ICPPersona>) {
    setPersonas(personas.map(p => p.id === id ? { ...p, ...changes } : p));
  }
  function addPersona() {
    if (personas.length >= 5) return;
    const newId = Math.max(...personas.map(p => p.id)) + 1;
    setPersonas([...personas, { id: newId, roles: ["eu"], title: "", alt_title: "", seniority: [] }]);
  }
  function removePersona(id: number) {
    const next = personas.filter(p => p.id !== id);
    setPersonas(next);
    if (leadPersonaId === id) setLeadPersonaId(next[0]?.id ?? null);
  }

  /* ── View-only: show everything combined ───────────────────── */
  if (viewOnly) {
    const hasIndustries = industries.length > 0;
    const hasAccounts = accounts.length > 0;
    const hybridTargeting = hasIndustries && hasAccounts;

    return (
      <div>
        <StepHeader step={3} title="ICP & Buyers" subtitle="Your target market and buyer personas." />

        {/* Target Market */}
        <div style={{ marginBottom: 24 }}>
          <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-xmuted)", letterSpacing: "0.08em", marginBottom: 12, paddingBottom: 8, borderBottom: "1px solid var(--border)" }}>TARGET MARKET</div>

          <div style={{ marginBottom: 20, padding: "14px 16px", borderRadius: 10, border: "1px solid var(--border)", background: "var(--surface-raised)" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-xmuted)", letterSpacing: "0.07em", textTransform: "uppercase", marginBottom: 10 }}>How you target</div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", marginBottom: hybridTargeting ? 10 : 0 }}>
              <span style={{
                display: "inline-flex", alignItems: "center", padding: "6px 12px", borderRadius: 20,
                fontSize: 13, fontWeight: 600, background: "var(--accent-light)", color: "var(--accent)", border: "1px solid color-mix(in srgb, var(--accent) 40%, var(--border))",
              }}>
                {targetMethod === "company_first" ? "Primary: named company list" : "Primary: industries & company size"}
              </span>
            </div>
            {hybridTargeting && (
              <p style={{ fontSize: 14, color: "var(--text-secondary)", lineHeight: 1.55, margin: 0 }}>
                You have both <strong style={{ color: "var(--text)", fontWeight: 600 }}>industries</strong> and a <strong style={{ color: "var(--text)", fontWeight: 600 }}>named company list</strong> saved.
                {targetMethod === "company_first"
                  ? " Outreach prioritises your list; industries stay on file for context and enrichment."
                  : " Your industry filters are the main lens; specific companies stay on file if you added them later."}
              </p>
            )}
          </div>

          <div style={fg}>
            <label style={lbl}>Industries</label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {!hasIndustries
                ? <span style={{ fontSize: 14, color: "var(--text-muted)" }}>—</span>
                : industries.map(t => (
                    <span key={t.industry_id} style={{ fontSize: 13, padding: "5px 13px", borderRadius: 20, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 500 }}>{t.display_name}</span>
                  ))}
            </div>
          </div>

          <div style={fg}>
            <label style={lbl}>Target companies</label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {!hasAccounts
                ? <span style={{ fontSize: 14, color: "var(--text-muted)" }}>—</span>
                : accounts.map(a => (
                    <span key={a} style={{ fontSize: 13, padding: "5px 13px", borderRadius: 20, background: "var(--surface)", color: "var(--text)", fontWeight: 500, border: "1px solid var(--border)" }}>{a}</span>
                  ))}
            </div>
          </div>

          <div>
            <label style={lbl}>Company size</label>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
              {companySizes.filter(s => s !== "any").length === 0
                ? <span style={{ fontSize: 14, color: "var(--text-muted)" }}>Any size</span>
                : companySizes.filter(s => s !== "any").map(sz => {
                    const label = SIZE_OPTIONS.find(o => o.value === sz)?.label ?? sz;
                    return <span key={sz} style={{ fontSize: 13, padding: "5px 13px", borderRadius: 20, background: "var(--accent-light)", color: "var(--accent)", fontWeight: 500, border: "1px solid var(--accent)" }}>{label}</span>;
                  })}
            </div>
          </div>
        </div>

        {/* Personas */}
        <div>
          <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-xmuted)", letterSpacing: "0.08em", marginBottom: 12, paddingBottom: 8, borderBottom: "1px solid var(--border)" }}>BUYER PERSONAS</div>
          {personas.filter(p => p.title.trim() || (p.alt_title ?? "").trim()).length === 0
            ? <span style={{ fontSize: 14, color: "var(--text-muted)" }}>No personas defined.</span>
            : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {personas.filter(p => p.title.trim() || (p.alt_title ?? "").trim()).map((p, idx) => {
                  const hasDM = p.roles.includes("dm");
                  const hasEU = p.roles.includes("eu");
                  const dmTitle = p.title.trim();
                  const euTitle = (p.alt_title ?? "").trim();
                  // Primary label: whichever side is populated. If both, DM wins and EU shows as " · {euTitle}".
                  const primary = dmTitle || euTitle;
                  const secondary = dmTitle && euTitle ? euTitle : "";
                  return (
                    <div key={p.id} style={{ padding: "12px 16px", borderRadius: 10, border: "1px solid var(--border)", background: "var(--surface)", display: "flex", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
                      <span style={{ fontSize: 13, fontWeight: 700, color: "var(--text-xmuted)", minWidth: 20, flexShrink: 0, paddingTop: 2 }}>{idx + 1}</span>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <span style={{ fontSize: 15, fontWeight: 600, color: "var(--text)", lineHeight: 1.5 }}>{primary}</span>
                        {secondary && <span style={{ fontSize: 14, color: "var(--text-muted)", fontWeight: 400 }}> · {secondary}</span>}
                      </div>
                      <div style={{ display: "flex", flexDirection: "row", flexWrap: "wrap", gap: 6, alignItems: "center", flexShrink: 0 }}>
                        {hasDM && (
                          <span style={{ padding: "4px 12px", borderRadius: 20, fontSize: 12, fontWeight: 600, background: "var(--accent-light)", color: "var(--accent)" }}>Decision Maker</span>
                        )}
                        {hasEU && (
                          <span style={{ padding: "4px 12px", borderRadius: 20, fontSize: 12, fontWeight: 600, background: "var(--blue-light)", color: "var(--blue)" }}>End User</span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          {leadStrategy === "specific" && personas.filter(p => p.title.trim() || (p.alt_title ?? "").trim()).length > 1 && (
            <div style={{ marginTop: 10, fontSize: 14, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
              <span>Preferred lead:</span>
              <strong style={{ color: "var(--text)" }}>{(() => {
                const lead = personas.find(p => p.id === leadPersonaId);
                return lead?.title.trim() || lead?.alt_title || "—";
              })()}</strong>
              <span style={{ fontSize: 12, color: "var(--text-xmuted)" }}>(contacted first)</span>
            </div>
          )}
        </div>
      </div>
    );
  }

  /* ── Sub-step 1: Target Market ─────────────────────────────── */
  if (subStep === 1) {
    const showBoth = icpMethodPrompt === "show_both";

    // helper: section toggle pill
    const SectionToggle = ({ on, onToggle, label }: { on: boolean; onToggle: () => void; label: string }) => (
      <button
        type="button"
        onClick={onToggle}
        style={{
          display: "inline-flex", alignItems: "center", gap: 8,
          padding: "4px 12px 4px 6px", borderRadius: 999, cursor: "pointer", fontFamily: "inherit",
          border: `1.5px solid ${on ? "var(--accent)" : "var(--border)"}`,
          background: on ? "var(--accent-light)" : "var(--surface-raised)",
          transition: "all 150ms",
        }}
      >
        <div style={{
          width: 28, height: 16, borderRadius: 8, flexShrink: 0,
          background: on ? "var(--accent)" : "var(--border)",
          position: "relative", transition: "background 200ms",
        }}>
          <div style={{
            position: "absolute", top: 2, left: on ? 13 : 2,
            width: 12, height: 12, borderRadius: "50%", background: "#fff",
            transition: "left 200ms", boxShadow: "0 1px 2px rgba(0,0,0,0.2)",
          }} />
        </div>
        <span style={{ fontSize: 12, fontWeight: 600, color: on ? "var(--accent)" : "var(--text-muted)" }}>{label}</span>
      </button>
    );

    return (
      <div>
        <StepHeader step={3} title="Target Market" subtitle="Define who you sell to." />

        {/* ── Industry + Customer cards: side-by-side once both are revealed ── */}
        <div style={{
          display: showBoth ? "grid" : "block",
          gridTemplateColumns: showBoth ? "1fr 1fr" : undefined,
          gap: showBoth ? 16 : 0,
          alignItems: "start",
          marginBottom: 16,
        }}>
        {/* ── Industry Targeting section ── */}
        <div style={{
          borderRadius: 12, border: "1.5px solid var(--accent)",
          marginBottom: showBoth ? 0 : 16, overflow: "hidden",
        }}>
          <div style={{ padding: "12px 16px", background: "var(--surface-raised)", display: "flex", alignItems: "center", gap: 12 }}>
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text)" }}>Industry Targeting</div>
              <div style={{ fontSize: 11, color: "var(--text-xmuted)", marginTop: 2 }}>Filter by sector + company size</div>
            </div>
          </div>
          <div style={{ padding: "14px 16px 18px", borderTop: "1px solid var(--border)" }}>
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
                    {industries.length > 0 && (
                      <IndustryCountControls industries={industries} onUpdate={onUpdateIndustryCount} />
                    )}
                    {industries.length < 5 && suggestions.filter(s => !industryDrafts.some(d => d.toLowerCase() === s.toLowerCase())).length > 0 && (
                      <div style={{ marginTop: 10 }}>
                        <span style={{ fontSize: 12, color: "var(--text-xmuted)", display: "block", marginBottom: 6 }}>Quick add:</span>
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                          {suggestions.filter(s => !industryDrafts.some(d => d.toLowerCase() === s.toLowerCase())).slice(0, 8).map(s => (
                            <button key={s} onClick={() => onAddIndustry(s)} style={{ padding: "5px 12px", fontSize: 13, borderRadius: 12, border: "1px dashed var(--border)", background: "transparent", color: "var(--text-muted)", cursor: "pointer" }}>
                              + {s}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </>
                )}
              </div>
              <div style={{ marginBottom: 0 }}>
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
            </div>
          </div>

        {/* ── Customer First section ── */}
        <div style={{
            borderRadius: 12, border: "1.5px solid var(--border)",
            marginBottom: showBoth ? 0 : 16, overflow: "hidden",
          }}>
            <div style={{ padding: "12px 16px", background: "var(--surface-raised)", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
              <div>
                <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text)" }}>Customer First <span style={{ fontSize: 11, fontWeight: 500, color: "var(--text-xmuted)" }}>— named list</span></div>
                <div style={{ fontSize: 11, color: "var(--text-xmuted)", marginTop: 2 }}>Seed from specific companies</div>
              </div>
              {!viewOnly && (
                <label htmlFor="csv-accounts-upload" style={{ display: "flex", alignItems: "center", gap: 5, padding: "4px 10px", borderRadius: 7, fontSize: 11, fontWeight: 600, border: "1px solid var(--border)", background: "var(--surface)", color: "var(--text-muted)", cursor: "pointer", whiteSpace: "nowrap" }}>
                  <FileUp size={10} /> CSV
                </label>
              )}
            </div>
            <input id="csv-accounts-upload" type="file" accept=".csv,.txt" style={{ display: "none" }}
              onChange={e => { const f = e.target.files?.[0]; if (f) handleCsv(f); e.target.value = ""; }} />
            <div style={{ padding: "14px 16px 18px", borderTop: "1px solid var(--border)" }}>
                <label style={lbl}>Named companies <span style={{ fontSize: 11, fontWeight: 400, color: "var(--text-xmuted)", textTransform: "none", letterSpacing: 0 }}>— up to 50</span></label>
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
                      <div style={{ marginTop: 6, fontSize: 12, color: "var(--text-muted)" }}>
                        Imported {importCounts.imported} · skipped {importCounts.skipped}
                      </div>
                    )}
                  </>
                )}
            </div>
          </div>
        </div>

        {/* ── Question flow (only when not yet in show_both mode) ── */}
        {!viewOnly && !showBoth && (
          <div style={{ marginTop: 24 }}>
            {icpMethodPrompt === "none" ? (
              <button
                type="button"
                onClick={() => setIcpMethodPrompt("ask_switch")}
                style={{
                  width: "100%", boxSizing: "border-box", textAlign: "left",
                  padding: "14px 18px", borderRadius: 12, cursor: "pointer", fontFamily: "inherit",
                  border: "1.5px solid var(--border)", background: "var(--surface-raised)",
                  display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12,
                  transition: "border-color 150ms, background 150ms",
                }}
                onMouseEnter={e => { const b = e.currentTarget; b.style.borderColor = "var(--accent)"; b.style.background = "var(--accent-light)"; }}
                onMouseLeave={e => { const b = e.currentTarget; b.style.borderColor = "var(--border)"; b.style.background = "var(--surface-raised)"; }}
              >
                <span style={{ fontSize: 13, fontWeight: 600, color: "var(--text)" }}>
                  Do you want to find your ICP by a different method? <span style={{ color: "var(--accent)" }}>→</span>
                </span>
              </button>
            ) : (
              <div style={{ borderRadius: 12, border: "1.5px solid var(--accent)", overflow: "hidden" }}>
                {/* Q1 */}
                <div style={{ padding: "16px 18px", background: "var(--accent-light)", borderBottom: icpMethodPrompt === "ask_has_list" ? "1px solid var(--border)" : "none" }}>
                  <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text)", marginBottom: 12, lineHeight: 1.4 }}>
                    Do you want to find your ICP by a different method?
                  </div>
                  {icpMethodPrompt === "ask_switch" ? (
                    <div style={{ display: "flex", gap: 8 }}>
                      <button type="button" onClick={() => setIcpMethodPrompt("ask_has_list")} style={{ padding: "7px 20px", borderRadius: 8, fontSize: 13, fontWeight: 700, border: "none", background: "var(--accent)", color: "#fff", cursor: "pointer" }}>
                        Yes
                      </button>
                      <button type="button" onClick={() => setIcpMethodPrompt("none")} style={{ padding: "7px 20px", borderRadius: 8, fontSize: 13, fontWeight: 500, border: "1px solid var(--border)", background: "var(--surface)", color: "var(--text-muted)", cursor: "pointer" }}>
                        No
                      </button>
                    </div>
                  ) : (
                    <div style={{ display: "inline-flex", alignItems: "center", gap: 7, padding: "6px 12px", borderRadius: 8, background: "var(--surface)", border: "1px solid var(--border)" }}>
                      <Check size={13} strokeWidth={2.5} style={{ color: "var(--accent)" }} />
                      <span style={{ fontSize: 12, fontWeight: 600, color: "var(--text)" }}>Yes</span>
                    </div>
                  )}
                </div>

                {/* Q2 */}
                {icpMethodPrompt === "ask_has_list" && (
                  <div style={{ padding: "16px 18px", background: "var(--surface-raised)" }}>
                    <div style={{ fontSize: 13, fontWeight: 700, color: "var(--text)", marginBottom: 5, lineHeight: 1.4 }}>
                      Do you have a list of companies you want to target?
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 12, lineHeight: 1.5 }}>
                      Your industries stay saved — Customer First adds a named-account layer on top.
                    </div>
                    <div style={{ display: "flex", gap: 8 }}>
                      <button type="button" onClick={() => { setIcpMethodPrompt("show_both"); setCustomerOn(true); setTargetMethod("company_first"); }} style={{ padding: "7px 20px", borderRadius: 8, fontSize: 13, fontWeight: 700, border: "none", background: "var(--accent)", color: "#fff", cursor: "pointer" }}>
                        Yes
                      </button>
                      <button type="button" onClick={() => setIcpMethodPrompt("none")} style={{ padding: "7px 20px", borderRadius: 8, fontSize: 13, fontWeight: 500, border: "1px solid var(--border)", background: "var(--surface)", color: "var(--text-muted)", cursor: "pointer" }}>
                        No
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

      </div>
    );
  }

  /* ── Sub-step 2: People you want to target (Personas) ────────── */
  return (
    <div>
      <StepHeader step={3} title="People you want to target" subtitle="The roles and titles you'd normally reach out to. Tweak, remove, or add more." />

      <div style={{ display: "flex", flexDirection: "column", gap: 12, marginBottom: 14 }}>
        {personas.map((persona, idx) => (
          <PersonaCard
            key={persona.id}
            persona={persona}
            index={idx}
            viewOnly={viewOnly}
            onUpdate={changes => updatePersona(persona.id, changes)}
            onRemove={personas.length > 1 ? () => removePersona(persona.id) : undefined}
          />
        ))}
      </div>

      {!viewOnly && personas.length < 5 && (
        <button onClick={addPersona} style={{ display: "flex", alignItems: "center", gap: 6, padding: "8px 14px", fontSize: 12, fontWeight: 500, borderRadius: 8, border: "1px dashed var(--border)", background: "transparent", color: "var(--text-secondary)", cursor: "pointer" }}>
          <Plus size={13} /> Add persona
        </button>
      )}
    </div>
  );
}

// ── Step 4: Outreach ──────────────────────────────────────────────────────────

const EMAIL_PROVIDERS = [
  {
    id: "microsoft",
    label: "Microsoft Exchange",
    sublabel: "Exchange / Office 365",
    icon: (
      <svg width="22" height="22" viewBox="0 0 48 48" fill="none">
        <rect x="3" y="3" width="42" height="42" rx="6" fill="#0078D4"/>
        <rect x="5" y="5" width="20" height="20" rx="3" fill="#28A8E8"/>
        <rect x="23" y="5" width="20" height="20" rx="3" fill="#50D9FF" fillOpacity="0.9"/>
        <rect x="5" y="23" width="20" height="20" rx="3" fill="#28A8E8" fillOpacity="0.75"/>
        <rect x="23" y="23" width="20" height="20" rx="3" fill="#0078D4"/>
      </svg>
    ),
  },
  {
    id: "google",
    label: "Google",
    sublabel: "Gmail / Workspace",
    icon: (
      <svg width="22" height="22" viewBox="0 0 48 48" fill="none">
        <path d="M44 24.5c0-1.3-.1-2.6-.3-3.8H24v7.2h11.3c-.5 2.7-2 4.9-4.2 6.4v5.3h6.8C41.4 36 44 30.7 44 24.5z" fill="#4285F4"/>
        <path d="M24 45c5.7 0 10.5-1.9 14-5.1l-6.8-5.3c-1.9 1.3-4.3 2-7.2 2-5.5 0-10.2-3.7-11.9-8.8H5.1v5.5C8.6 40.9 15.8 45 24 45z" fill="#34A853"/>
        <path d="M12.1 27.8c-.4-1.3-.7-2.6-.7-4s.3-2.7.7-4v-5.5H5.1C3.8 17 3 20.4 3 24s.8 7 2.1 9.7l7-5.9z" fill="#FBBC05"/>
        <path d="M24 11.2c3.1 0 5.9 1.1 8.1 3.2l6-6C34.5 4.9 29.7 3 24 3 15.8 3 8.6 7.1 5.1 13.8l7 5.5C13.8 14.9 18.5 11.2 24 11.2z" fill="#EA4335"/>
      </svg>
    ),
  },
  {
    id: "icloud",
    label: "iCloud",
    sublabel: "Apple Mail",
    icon: (
      <svg width="22" height="22" viewBox="0 0 48 48" fill="none">
        <rect width="48" height="48" rx="10" fill="#E8F0FE"/>
        <path d="M38 30.5c0 3.6-2.9 6.5-6.5 6.5H16c-4.4 0-8-3.6-8-8 0-3.9 2.8-7.2 6.6-7.9.1-4.8 4-8.6 8.9-8.6 3.3 0 6.2 1.8 7.8 4.5.5-.1 1-.1 1.5-.1 3.9 0 7.2 3.2 7.2 7.1 0 .7-.1 1.4-.3 2-.5-.1-1.1-.2-1.7-.2-3.9 0-7 3.1-7 7" fill="#57A6FF"/>
        <path d="M38 30.5c0 3.6-2.9 6.5-6.5 6.5H31c3.6 0 6.5-2.9 6.5-6.5 0-2.5-1.4-4.6-3.5-5.7.7-1 1.1-2.2 1.1-3.5 0-.7-.1-1.4-.4-2 .1 0 .2 0 .3 0 .6 0 1.2.1 1.7.2.2-.6.3-1.3.3-2 0-3.9-3.3-7.1-7.2-7.1-.5 0-1 .1-1.5.1C26.8 8.8 23.9 7 20.6 7c-.7 0-1.4.1-2.1.3 1.1-.2 2.2-.3 3.4-.3 3.3 0 6.2 1.8 7.8 4.5.5-.1 1-.1 1.5-.1 3.9 0 7.2 3.2 7.2 7.1 0 .7-.1 1.4-.3 2-.5-.1-1.1-.2-1.7-.2-3.9 0-7 3.1-7 7 0 3.6-2.9 6.5-6.5 6.5h.6c3.6 0 6.5-2.9 6.5-6.5 0-3.9 3.1-7 7-7 .6 0 1.2.1 1.7.2.2-.6.3-1.3.3-2 0 2.9 1.7 5.4 4.2 6.7-.2.5-.2 1.1-.2 1.3z" fill="#2B8FFF" fillOpacity="0.4"/>
      </svg>
    ),
  },
  {
    id: "microsoft",
    label: "Microsoft",
    sublabel: "Outlook / Hotmail",
    icon: (
      <svg width="22" height="22" viewBox="0 0 48 48" fill="none">
        <rect x="3" y="3" width="42" height="42" rx="4" fill="#0078D4"/>
        <rect x="6" y="18" width="24" height="18" rx="2" fill="#28A8E8"/>
        <rect x="18" y="6" width="24" height="18" rx="2" fill="#50D9FF" fillOpacity="0.9"/>
        <rect x="18" y="18" width="24" height="6" fill="#0078D4" fillOpacity="0.5"/>
        <ellipse cx="18" cy="30" rx="8" ry="9" fill="white"/>
        <ellipse cx="18" cy="30" rx="5" ry="6" fill="#0078D4"/>
      </svg>
    ),
  },
  {
    id: "imap",
    label: "AOL Mail",
    sublabel: "via IMAP",
    icon: (
      <svg width="22" height="22" viewBox="0 0 48 48" fill="none">
        <rect width="48" height="48" rx="8" fill="#FF0B00"/>
        <text x="24" y="34" textAnchor="middle" fill="white" fontSize="18" fontWeight="bold" fontFamily="serif">Aol.</text>
      </svg>
    ),
  },
  {
    id: "imap",
    label: "IMAP",
    sublabel: "Any IMAP provider",
    icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="var(--text-muted)" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
        <rect x="2" y="4" width="20" height="16" rx="2"/>
        <path d="m2 7 10 6 10-6"/>
      </svg>
    ),
  },
] as const;

function StepOutreach({ emailStatus, emailLoading, emailConnecting, emailPolling, onConnect, onDisconnect, onCancelPolling, viewOnly }: {
  emailStatus: { connected: boolean; email?: string; provider?: string } | null;
  emailLoading: boolean;
  emailConnecting: boolean;
  emailPolling: boolean;
  onConnect: (provider?: string) => void;
  onDisconnect: () => void;
  onCancelPolling: () => void;
  viewOnly?: boolean;
}) {
  return (
    <div>
      <StepHeader step={4} title="Connect your email" subtitle="Choose your provider to send outreach directly from your own inbox." />

      {emailLoading ? (
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "24px 0", fontSize: 15, color: "var(--text-muted)" }}>
          <div style={{ width: 14, height: 14, border: "2px solid var(--border)", borderTopColor: "var(--accent)", borderRadius: "50%", animation: "spin 0.8s linear infinite", flexShrink: 0 }} />
          Checking connection…
        </div>
      ) : emailStatus?.connected ? (
        /* ── Connected ── */
        <div style={{
          display: "flex", alignItems: "center", gap: 12,
          padding: "16px 20px", borderRadius: 10,
          border: "1.5px solid var(--green)", background: "var(--green-light, #f0fdf4)",
        }}>
          <div style={{ width: 10, height: 10, borderRadius: "50%", background: "var(--green)", flexShrink: 0 }} />
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text)" }}>
              Connected{emailStatus.provider ? ` · ${emailStatus.provider}` : ""}
            </div>
            {emailStatus.email && (
              <div style={{ fontSize: 14, color: "var(--text-muted)", marginTop: 2 }}>{emailStatus.email}</div>
            )}
          </div>
          {!viewOnly && (
            <button
              onClick={onDisconnect}
              style={{ padding: "6px 14px", borderRadius: 6, border: "1px solid var(--border)", background: "transparent", fontSize: 13, color: "var(--text-muted)", cursor: "pointer" }}
            >
              Disconnect
            </button>
          )}
        </div>
      ) : emailPolling ? (
        /* ── Waiting for OAuth tab ── */
        <div style={{
          border: "1px solid var(--border)", borderRadius: 10,
          background: "var(--surface)", padding: "32px 24px",
          display: "flex", flexDirection: "column", alignItems: "center", gap: 16, textAlign: "center",
        }}>
          <div style={{ position: "relative", width: 52, height: 52 }}>
            <div style={{
              width: 52, height: 52, borderRadius: "50%",
              border: "3px solid var(--border)", borderTopColor: "var(--accent)",
              animation: "spin 1s linear infinite",
            }} />
            <div style={{ position: "absolute", inset: 0, display: "flex", alignItems: "center", justifyContent: "center" }}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--accent)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <rect x="2" y="4" width="20" height="16" rx="2"/><path d="m2 7 10 6 10-6"/>
              </svg>
            </div>
          </div>
          <div>
            <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text)", marginBottom: 6 }}>
              Waiting for authorization…
            </div>
            <div style={{ fontSize: 14, color: "var(--text-muted)", lineHeight: 1.65 }}>
              Complete the sign-in in the tab that just opened.<br />
              This page updates automatically once connected.
            </div>
          </div>
          <button
            onClick={onCancelPolling}
            style={{ padding: "6px 18px", borderRadius: 8, border: "1px solid var(--border)", background: "transparent", fontSize: 13, color: "var(--text-muted)", cursor: "pointer" }}
          >
            Cancel
          </button>
        </div>
      ) : viewOnly ? (
        <div style={{ padding: "12px 16px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface)", fontSize: 15, color: "var(--text-muted)" }}>
          Go to <strong>Settings → Email</strong> to connect your email account.
        </div>
      ) : (
        /* ── Provider picker ── */
        <div style={{ border: "1px solid var(--border)", borderRadius: 10, background: "var(--surface)", overflow: "hidden" }}>
          {EMAIL_PROVIDERS.map((p, i) => (
            <button
              key={`${p.id}-${i}`}
              onClick={() => onConnect(p.id)}
              disabled={emailConnecting}
              style={{
                display: "flex", alignItems: "center", gap: 14,
                width: "100%", padding: "13px 16px",
                background: "transparent", border: "none",
                borderBottom: i < EMAIL_PROVIDERS.length - 1 ? "1px solid var(--border)" : "none",
                cursor: emailConnecting ? "wait" : "pointer",
                opacity: emailConnecting ? 0.6 : 1,
                transition: "background 120ms", textAlign: "left",
              }}
              onMouseEnter={e => { (e.currentTarget as HTMLButtonElement).style.background = "var(--surface-raised)"; }}
              onMouseLeave={e => { (e.currentTarget as HTMLButtonElement).style.background = "transparent"; }}
            >
              <div style={{ width: 36, height: 36, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
                {p.icon}
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text)" }}>{p.label}</div>
                <div style={{ fontSize: 13, color: "var(--text-muted)", marginTop: 2 }}>{p.sublabel}</div>
              </div>
              {emailConnecting ? (
                <div style={{ width: 14, height: 14, border: "2px solid var(--border)", borderTopColor: "var(--accent)", borderRadius: "50%", animation: "spin 0.8s linear infinite", flexShrink: 0 }} />
              ) : (
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="var(--text-xmuted)" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M9 18l6-6-6-6"/>
                </svg>
              )}
            </button>
          ))}
        </div>
      )}

      {!emailStatus?.connected && !emailPolling && !viewOnly && (
        <div style={{ padding: "10px 12px", background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12, color: "var(--text-muted)", lineHeight: 1.6, marginTop: 14 }}>
          You can skip this for now and connect later in <strong>Settings → Email</strong>.
        </div>
      )}
    </div>
  );
}

// ── Shared step header ────────────────────────────────────────────────────────

function StepHeader({ step, title, subtitle }: { step: number; title: string; subtitle: string }) {
  return (
    <div style={{ marginBottom: 32 }}>
      <div style={{ fontSize: 12, fontWeight: 700, color: "var(--accent)", letterSpacing: "0.1em", textTransform: "uppercase", marginBottom: 10 }}>
        Step {step}
      </div>
      <h2 style={{ fontSize: 26, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.025em", marginBottom: 8, lineHeight: 1.2 }}>
        {title}
      </h2>
      <p style={{ fontSize: 16, color: "var(--text-muted)", lineHeight: 1.65 }}>{subtitle}</p>
    </div>
  );
}

// ── Page entry ────────────────────────────────────────────────────────────────

function OnboardingContent() {
  const router = useRouter();
  const [checking, setChecking] = useState(true);
  const [showWizard, setShowWizard] = useState(false);
  const [existingProfile] = useState<UserProfile | undefined>(undefined);

  const [settingUp, setSettingUp] = useState(false);
  const [setupStep, setSetupStep] = useState("");

  // If user already has a meaningful profile, go to dashboard.
  // If profile exists but is empty (e.g. from an old sync-user), show wizard in edit mode.
  useEffect(() => {
    listProfiles()
      .then(res => {
        const p = res.profiles[0] as UserProfile | undefined;
        if (p) {
          // Any profile = onboarding done — go to dashboard
          storage.set(STORAGE_KEY, p.profile_id);
          router.replace("/dashboard");
        } else {
          setShowWizard(true);
        }
      })
      .catch(() => setShowWizard(true))
      .finally(() => setChecking(false));
  }, [router]);

  const handleComplete = useCallback(async (profileId: string, companyName?: string) => {
    storage.set(STORAGE_KEY, profileId);

    // If a company name was provided, enrich in background
    if (companyName?.trim()) {
      setSettingUp(true);
      setSetupStep("Verifying your company…");
      try {
        const result = await api.searchCompanies(companyName.trim());
        const co = result.companies?.[0];
        if (co) {
          setSetupStep("Pulling products & industry data…");
          const patch: Record<string, unknown> = { profile_id: profileId };
          if (co.products_services && co.products_services.length > 0) {
            const existing = await getProfile(profileId).catch(() => null);
            if (!existing?.own_products?.length) {
              patch.own_products = co.products_services.slice(0, 5).map((name: string) => ({
                name, value_prop: "", case_studies: [], target_roles: [], relevant_event_types: [],
              }));
            }
          }
          if (co.industry) {
            const existing = await getProfile(profileId).catch(() => null);
            if (!existing?.target_industries?.length) {
              patch.target_industries = [{
                industry_id: co.industry.toLowerCase().replace(/[^a-z0-9]+/g, "_"),
                display_name: co.industry, order: "both",
                first_order_description: "", second_order_description: "", use_builtin: false,
              }];
            }
          }
          if (Object.keys(patch).length > 1) {
            setSetupStep("Updating your profile…");
            await updateProfile(profileId, patch as Parameters<typeof updateProfile>[1]).catch(() => {});
          }
        }
      } catch { /* enrichment is best-effort */ }
      setSetupStep("Taking you to your dashboard…");
      await new Promise(r => setTimeout(r, 600));
    }

    router.push("/dashboard");
  }, [router]);

  if (settingUp) {
    return (
      <div style={{
        display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center",
        minHeight: "100vh", background: "var(--bg)", gap: 20,
      }}>
        <img src="/cc-logo.png" alt="CoherentConnect" width={72} height={72} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
        <div style={{ textAlign: "center" }}>
          <div style={{ fontSize: 18, fontWeight: 700, color: "var(--text)", marginBottom: 8, letterSpacing: "-0.02em" }}>
            Setting up your dashboard
          </div>
          <div style={{ fontSize: 13, color: "var(--text-muted)", marginBottom: 20 }}>{setupStep}</div>
          <div style={{ width: 200, height: 4, background: "var(--border)", borderRadius: 2, overflow: "hidden", margin: "0 auto" }}>
            <div style={{ height: "100%", width: "60%", background: "linear-gradient(90deg, var(--accent), var(--accent))", borderRadius: 2, animation: "progress-indeterminate 1.4s ease-in-out infinite" }} />
          </div>
        </div>
      </div>
    );
  }

  if (checking) {
    return (
      <div style={{ display: "flex", alignItems: "center", justifyContent: "center", minHeight: "100vh", background: "var(--bg)" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, color: "var(--text-muted)", fontSize: 13 }}>
          <div style={{ width: 16, height: 16, border: "2px solid var(--border)", borderTopColor: "var(--accent)", borderRadius: "50%", animation: "spin 0.8s linear infinite" }} />
          Loading…
        </div>
      </div>
    );
  }

  if (showWizard) {
    return <OnboardingWizard onComplete={handleComplete} existingProfile={existingProfile} showViewOnlySignOut />;
  }

  return null;
}

export default function OnboardingPage() {
  return <OnboardingContent />;
}
