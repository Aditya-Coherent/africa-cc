"use client";

import { useState, useEffect, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import { Zap, Building2, TrendingUp, Upload, X, File, Database, AlertCircle, UserCog } from "lucide-react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription,
} from "@/components/ui/dialog";
import { useRunModal } from "@/contexts/run-modal-context";
import { usePipelineContext } from "@/contexts/pipeline-context";
import { useProfile } from "@/contexts/profile-context";
import { api } from "@/lib/api";
import { DEFAULT_LOOKBACK_HOURS } from "@/lib/config";
import { profileCompleteness, describeMissing } from "@/lib/profile-completeness";
import type { UserProfile } from "@/lib/types";

function resolveDefaultMode(profile: UserProfile | null | undefined): "industry_first" | "company_first" {
  if (!profile) return "industry_first";
  if (profile.target_method === "company_first" || profile.target_method === "industry_first") {
    return profile.target_method;
  }
  const accounts = profile.account_list ?? [];
  const industries = profile.target_industries ?? [];
  return accounts.length > 0 && industries.length === 0 ? "company_first" : "industry_first";
}

interface ModePrefill {
  label: string;
  description: string;
  icon: React.ReactNode;
}

// Mock data samples — shown when mock mode is enabled so user sees what's available
const MOCK_SAMPLES = {
  industry_first: {
    industries: "Renewable Energy / Solar Developers, Capital Markets / Investment Banking, Energy Storage & Battery Technology",
    region: "IN",
  },
  company_first: {
    companies: "Greenko Energy Holdings, ReNew Energy Global, Adani Green Energy, Deepak Nitrite, SRF Limited, Delhivery",
    region: "IN",
  },
};

function buildModePrefills(isMock: boolean): Record<string, ModePrefill> {
  return {
    industry_first: {
      label: "Industry First",
      description: isMock
        ? "Demo mode — will replay pre-recorded data for India's clean energy, capital markets, and trade sectors."
        : "You know your target customers industries",
      icon: <TrendingUp size={18} />,
    },
    company_first: {
      label: "Customer First",
      description: isMock
        ? "Demo mode — will replay pre-recorded data for 6 Indian customers across energy, chemicals, and logistics."
        : "You know your Customers",
      icon: <Building2 size={18} />,
    },
  };
}

export function RunPipelineModal() {
  const { isOpen, closeModal, selectedMode, setMode } = useRunModal();
  const { run: runPipeline } = usePipelineContext();
  const { activeProfile } = useProfile();
  const router = useRouter();
  const profileStatus = useMemo(() => profileCompleteness(activeProfile), [activeProfile]);
  const [isMock, setIsMock] = useState(false);
  const [mockChecked, setMockChecked] = useState(false);
  const [uploadedFile, setUploadedFile] = useState<{ name: string; type: string; content: string } | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  // Per-run chip selection — lets the user target a subset of their profile
  // industries/accounts without editing the profile itself.
  const [selectedTargets, setSelectedTargets] = useState<Set<string>>(new Set());


  const isProduct = selectedMode === "product_first";

  const isSubmitting = useRef(false);

  // Reset submission guard when modal opens
  useEffect(() => { if (isOpen) { isSubmitting.current = false; setValidationError(null); } }, [isOpen]);

  // Open in the method the profile chose on first scan. Fires once per open so
  // we don't fight the user if they manually switch tabs. Skipped for product_first.
  useEffect(() => {
    if (!isOpen) return;
    if (selectedMode === "product_first") return;
    const defaultMode = resolveDefaultMode(activeProfile);
    if (defaultMode !== selectedMode) setMode(defaultMode);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  // Default: select all profile industries/accounts on open or mode switch.
  useEffect(() => {
    if (!isOpen) return;
    const mode = selectedMode;
    const all = mode === "industry_first"
      ? (activeProfile?.target_industries ?? []).map(i => i.display_name).filter(Boolean)
      : mode === "company_first"
        ? (activeProfile?.account_list ?? []).filter(Boolean)
        : [];
    setSelectedTargets(new Set(all));
  }, [isOpen, selectedMode, activeProfile]);

  // Check mock mode every time modal opens
  useEffect(() => {
    if (isOpen) {
      api.getMockMode()
        .then(s => { setIsMock(s.enabled); setMockChecked(true); })
        .catch(() => setMockChecked(true));
    }
  }, [isOpen]);

  const modePrefills = useMemo(
    () => buildModePrefills(isMock),
    [isMock],
  );
  const prefill = modePrefills[selectedMode] ?? modePrefills.industry_first;

  useEffect(() => {
    if (!mockChecked) return;
    if (isProduct && !uploadedFile && isMock) {
      fetch("/sample_products.csv")
        .then(r => r.text())
        .then(content => {
          setUploadedFile({ name: "sample_products.csv", type: "text/csv", content: content.slice(0, 4000) });
        })
        .catch(() => {});
    }
    // Clear auto-loaded sample when mock is disabled
    if (isProduct && uploadedFile?.name === "sample_products.csv" && !isMock) {
      setUploadedFile(null);
    }
  }, [isProduct, isMock, mockChecked]);

  const [uploading, setUploading] = useState(false);

  const handleFile = async (file: File) => {
    if (!file) return;
    const isPdf = file.name.toLowerCase().endsWith(".pdf") || file.type === "application/pdf";

    if (isPdf) {
      // PDF: send to backend for server-side extraction via pdfplumber
      setUploading(true);
      try {
        const formData = new FormData();
        formData.append("file", file);
        const res = await fetch(
          `${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"}/api/v1/pipeline/extract-pdf`,
          { method: "POST", body: formData },
        );
        if (!res.ok) throw new Error(`Upload failed: ${res.status}`);
        const data = await res.json();
        setUploadedFile({ name: file.name, type: file.type, content: data.text || "" });
      } catch (err) {
        console.error("PDF extraction failed:", err);
        setUploadedFile({ name: file.name, type: file.type, content: "" });
      } finally {
        setUploading(false);
      }
    } else {
      // CSV/TXT: read as text client-side
      const reader = new FileReader();
      reader.onload = (e) => {
        const content = e.target?.result as string;
        setUploadedFile({ name: file.name, type: file.type, content });
      };
      reader.readAsText(file);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files[0];
    if (file) handleFile(file);
  };

  const handleRun = async () => {
    if (isSubmitting.current) return;
    setValidationError(null);

    // Profile-completeness guard — skipped in mock mode so demos still work.
    if (!isMock && !profileStatus.ok) {
      setValidationError(
        `Finish your profile first — missing: ${describeMissing(profileStatus.missing)}.`,
      );
      return;
    }

    // ── Profile-sourced scan targets ─────────────────────────────────────────
    // Industry/companies now come from profile (not the modal form). The modal
    // is just a confirmation step — edit via the Profile wizard.
    const profileIndustries = (activeProfile?.target_industries ?? [])
      .map(i => i.display_name)
      .filter(n => n && n.trim().length > 0);
    const profileAccounts = (activeProfile?.account_list ?? []).filter(Boolean);

    // Apply per-run chip selection — if user deselected some chips, run only the rest.
    const runIndustries = profileIndustries.filter(n => selectedTargets.has(n));
    const runAccounts = profileAccounts.filter(n => selectedTargets.has(n));

    if (!isMock && selectedMode === "industry_first" && profileIndustries.length === 0) {
      setValidationError("Add at least one target industry to your profile first.");
      return;
    }
    if (!isMock && selectedMode === "industry_first" && runIndustries.length === 0) {
      setValidationError("Select at least one industry to scan.");
      return;
    }
    if (!isMock && selectedMode === "company_first" && profileAccounts.length === 0) {
      setValidationError("Add at least one target customer to your profile first.");
      return;
    }
    if (!isMock && selectedMode === "company_first" && runAccounts.length === 0) {
      setValidationError("Select at least one customer to scan.");
      return;
    }

    isSubmitting.current = true;
    closeModal();
    const mode = selectedMode as "company_first" | "industry_first" | "product_first";
    // In mock mode, use the canned samples (backend replays pre-recorded data);
    // in live mode, use profile values.
    const mockInd = MOCK_SAMPLES.industry_first;
    const mockComp = MOCK_SAMPLES.company_first;
    // Size bias: pull the user's saved target_company_sizes from profile and pass the first
    // non-"any" value so niche discovery biases queries toward that scale instead of defaulting
    // to "any" (which surfaces the largest famous names).
    const profileSizes = (activeProfile?.target_company_sizes ?? [])
      .map(s => (s || "").toLowerCase().trim())
      .filter(s => s && s !== "any");
    const targetSize = (profileSizes[0] ?? "any") as "any" | "startup" | "sme" | "mid" | "large";
    try {
      await runPipeline(isMock, {
        mode,
        hours: DEFAULT_LOOKBACK_HOURS,
        region: isMock ? mockInd.region : (activeProfile?.region || undefined),
        industry: mode === "industry_first"
          ? (isMock ? mockInd.industries : runIndustries.join(", "))
          : undefined,
        companies: mode === "company_first"
          ? (isMock ? mockComp.companies.split(",").map(s => s.trim()).filter(Boolean) : runAccounts)
          : undefined,
        reportText: isProduct ? uploadedFile?.content : undefined,
        targetSize,
      });
    } catch (err) {
      console.error("Failed to start scan:", err);
    } finally {
      isSubmitting.current = false;
    }
  };

  return (
    <Dialog open={isOpen} onOpenChange={(v) => !v && closeModal()}>
      <DialogContent className="sm:max-w-[580px]" style={{ background: "var(--surface)", border: "1px solid var(--border)", padding: 0, gap: 0, display: "flex", flexDirection: "column", height: "min(640px, 92vh)" }}>
        {/* Header — plain div so we control spacing precisely; paddingRight clears Radix's absolute close button */}
        <div style={{ padding: "20px 24px 14px", paddingRight: "44px", borderBottom: "1px solid var(--border)" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
            <Zap size={16} style={{ color: "var(--accent)" }} />
            <span className="font-display" style={{ fontSize: 17, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.02em" }}>
              Run Scan
            </span>
            {mockChecked && isMock && (
              <span style={{
                fontSize: 9, fontWeight: 700, padding: "3px 8px", borderRadius: 4,
                background: "var(--amber-light)", color: "var(--amber)",
                border: "1px solid var(--amber)33", letterSpacing: "0.06em",
                display: "inline-flex", alignItems: "center", gap: 4,
              }}>
                <Database size={9} /> DEMO DATA
              </span>
            )}
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)", paddingLeft: 24 }}>
            {isMock
              ? "Mock mode is on — fields are pre-filled with available demo data. Toggle in Settings."
              : "Select a mode and configure your target."}
          </div>
        </div>
        {/* Hidden radix DialogHeader/Title/Desc for accessibility only */}
        <DialogHeader className="sr-only">
          <DialogTitle>Run Scan</DialogTitle>
          <DialogDescription>Select a mode and configure your target.</DialogDescription>
        </DialogHeader>

        {/* Mode selector tabs */}
        <div style={{ padding: "12px 24px", borderBottom: "1px solid var(--border)", background: "var(--surface-raised)" }}>
          <div style={{ display: "flex", gap: 6 }}>
            {Object.entries(modePrefills).map(([id, mode]) => (
              <button
                key={id}
                onClick={() => { setMode(id); setUploadedFile(null); }}
                style={{
                  flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 4,
                  padding: "10px 8px", borderRadius: 8, fontSize: 11, fontWeight: 600,
                  border: selectedMode === id ? "1.5px solid var(--accent)" : "1px solid var(--border)",
                  background: selectedMode === id ? "var(--accent-light)" : "var(--surface)",
                  color: selectedMode === id ? "var(--accent)" : "var(--text-secondary)",
                  cursor: "pointer", transition: "all 150ms",
                }}
              >
                <span style={{ opacity: selectedMode === id ? 1 : 0.5 }}>{mode.icon}</span>
                {mode.label}
                {!isMock && mode.description && (
                  <span style={{ fontSize: 9.5, fontWeight: 400, color: selectedMode === id ? "var(--accent)" : "var(--text-xmuted)", opacity: 0.85, marginTop: 1 }}>
                    ({mode.description})
                  </span>
                )}
              </button>
            ))}
          </div>
        </div>

        {/* Mode description box — mock mode only; live mode shows subtitle inside card */}
        {isMock && prefill.description && (
          <div style={{ padding: "14px 24px 0", flexShrink: 0 }}>
            <div style={{
              padding: "10px 14px", borderRadius: 8,
              background: isMock ? "var(--amber-light)" : "var(--accent-light)",
              border: `1px solid ${isMock ? "var(--amber)22" : "var(--border)"}`,
              fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5,
            }}>
              {prefill.description}
            </div>
          </div>
        )}

        {/* Profile-completeness banner — shown when profile is missing required fields.
            Hidden in mock mode (demos should still run). */}
        {!isMock && !profileStatus.ok && (
          <div style={{ padding: "12px 24px 0", flexShrink: 0 }}>
            <div style={{
              display: "flex", alignItems: "flex-start", gap: 10,
              padding: "10px 14px", borderRadius: 8,
              background: "var(--amber-light)",
              border: "1px solid var(--amber)44",
              fontSize: 12, color: "var(--text-secondary)", lineHeight: 1.5,
            }}>
              <UserCog size={14} style={{ color: "var(--amber)", flexShrink: 0, marginTop: 1 }} />
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 600, color: "var(--text)", marginBottom: 2 }}>
                  Finish your profile to run a scan
                </div>
                <div>Missing: {describeMissing(profileStatus.missing)}.</div>
              </div>
              <button
                onClick={() => {
                  // Deep-link to the wizard step that owns the first missing field.
                  const stepByField = { own_company: 1, own_products: 2, icp_personas: 3 } as const;
                  const target = profileStatus.missing[0];
                  const step = target ? stepByField[target] : 1;
                  closeModal();
                  router.push(`/profile?step=${step}&edit=1`);
                }}
                style={{
                  padding: "5px 10px", borderRadius: 6, fontSize: 11, fontWeight: 600,
                  background: "var(--amber)", color: "var(--text-on-accent)",
                  border: "none", cursor: "pointer", flexShrink: 0, whiteSpace: "nowrap",
                }}
              >
                Complete profile
              </button>
            </div>
          </div>
        )}

        {/* Scan target summary — hidden when profile is incomplete (banner shows what to do instead).
            flex:1 fills remaining space so modal never resizes. */}
        <div
          style={{
            padding: "16px 24px", display: !isMock && !profileStatus.ok ? "none" : "flex",
            flexDirection: "column", gap: 14, flex: 1, overflowY: "auto",
          }}
        >
          {/* CSV/PDF upload — Product mode only */}
          {isProduct && (
            <div>
              <label style={{
                display: "flex", alignItems: "center", gap: 6, fontSize: 11, fontWeight: 600,
                color: "var(--text-muted)", textTransform: "uppercase",
                letterSpacing: "0.05em", marginBottom: 5,
              }}>
                <Upload size={11} />
                Upload Product Document
                <span style={{ fontSize: 9, fontWeight: 500, textTransform: "none", letterSpacing: "0.02em", padding: "1px 6px", borderRadius: 4, background: "var(--surface-raised)", border: "1px solid var(--border)", color: "var(--text-muted)" }}>
                  optional
                </span>
              </label>
              {uploading ? (
                <div style={{
                  display: "flex", alignItems: "center", gap: 10, padding: "10px 14px",
                  borderRadius: 8, background: "var(--surface-raised)", border: "1px solid var(--border)",
                }}>
                  <div style={{ width: 16, height: 16, border: "2px solid var(--text-muted)", borderTopColor: "transparent", borderRadius: "50%", animation: "spin 0.8s linear infinite", flexShrink: 0 }} />
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Extracting text from PDF...</div>
                </div>
              ) : uploadedFile ? (
                <div style={{
                  display: "flex", alignItems: "center", gap: 10, padding: "10px 14px",
                  borderRadius: 8, background: "var(--green-light)", border: "1px solid var(--green)44",
                }}>
                  <File size={16} style={{ color: "var(--green)", flexShrink: 0 }} />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{uploadedFile.name}</div>
                    <div style={{ fontSize: 10, color: "var(--text-muted)" }}>{uploadedFile.content.length} chars extracted</div>
                  </div>
                  <button onClick={() => setUploadedFile(null)} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 2 }}>
                    <X size={14} />
                  </button>
                </div>
              ) : (
                <div
                  onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={handleDrop}
                  onClick={() => document.getElementById("product-file-input")?.click()}
                  style={{
                    padding: "20px", borderRadius: 8, border: `2px dashed ${dragOver ? "var(--accent)" : "var(--border)"}`,
                    background: dragOver ? "var(--accent-light)" : "var(--surface-raised)",
                    textAlign: "center", cursor: "pointer", transition: "all 150ms",
                  }}
                >
                  <Upload size={18} style={{ color: dragOver ? "var(--accent)" : "var(--text-xmuted)", margin: "0 auto 6px", display: "block" }} />
                  <div style={{ fontSize: 12, color: "var(--text-secondary)", fontWeight: 500 }}>Drop your product brochure or deck here</div>
                  <div style={{ fontSize: 11, color: "var(--text-xmuted)", marginTop: 2 }}>CSV or PDF</div>
                </div>
              )}
              <input
                id="product-file-input"
                type="file"
                accept=".csv,.pdf,.txt"
                style={{ display: "none" }}
                onChange={(e) => { const f = e.target.files?.[0]; if (f) handleFile(f); }}
              />
            </div>
          )}

          {/* Scan target summary — chips toggle per-run selection; edit full list via Profile. */}
          {!isProduct && (() => {
            const mode = selectedMode as "industry_first" | "company_first";
            const items = mode === "industry_first"
              ? (activeProfile?.target_industries ?? []).map(i => i.display_name).filter(Boolean)
              : (activeProfile?.account_list ?? []).filter(Boolean);
            const labelText = mode === "industry_first" ? "Target industries" : "Target customers";
            const selectedCount = items.filter(i => selectedTargets.has(i)).length;
            const toggle = (item: string) => {
              setSelectedTargets(prev => {
                const next = new Set(prev);
                if (next.has(item)) next.delete(item); else next.add(item);
                return next;
              });
            };
            const selectAll = () => setSelectedTargets(new Set(items));
            const selectNone = () => setSelectedTargets(new Set());
            return (
              <div>
                {/* Header row */}
                <div style={{
                  display: "flex", alignItems: "center", justifyContent: "space-between",
                  marginBottom: 8,
                }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                    <span style={{ fontSize: 11, fontWeight: 700, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.07em" }}>
                      {labelText}
                    </span>
                    {items.length > 0 && (
                      <span style={{
                        fontSize: 10, fontWeight: 600, padding: "1px 6px", borderRadius: 4,
                        background: selectedCount === items.length ? "var(--accent-light)" : "var(--surface-raised)",
                        color: selectedCount === items.length ? "var(--accent)" : "var(--text-muted)",
                        border: "1px solid var(--border)",
                      }}>
                        {selectedCount}/{items.length}
                      </span>
                    )}
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                    {items.length > 1 && (
                      <>
                        <button onClick={selectAll} style={{ fontSize: 11, color: "var(--text-muted)", background: "none", border: "none", cursor: "pointer", padding: 0, fontFamily: "inherit" }}>all</button>
                        <button onClick={selectNone} style={{ fontSize: 11, color: "var(--text-muted)", background: "none", border: "none", cursor: "pointer", padding: 0, fontFamily: "inherit" }}>none</button>
                      </>
                    )}
                    <button
                      onClick={() => { closeModal(); router.push("/profile?step=3&edit=1"); }}
                      style={{ fontSize: 11, color: "var(--accent)", background: "none", border: "none", cursor: "pointer", padding: 0, fontFamily: "inherit", opacity: 0.8 }}
                    >
                      edit →
                    </button>
                  </div>
                </div>

                {/* Chips — no wrapper box, just inline */}
                {items.length === 0 ? (
                  <p style={{ fontSize: 12, color: "var(--text-muted)", fontStyle: "italic", margin: 0 }}>
                    None set — add in your profile first.
                  </p>
                ) : (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
                    {items.map(item => {
                      const on = selectedTargets.has(item);
                      return (
                        <button
                          key={item}
                          type="button"
                          onClick={() => toggle(item)}
                          style={{
                            fontSize: 12, padding: "4px 10px", borderRadius: 999, cursor: "pointer",
                            fontFamily: "inherit", lineHeight: 1.4,
                            background: on ? "var(--accent-light)" : "transparent",
                            color: on ? "var(--accent)" : "var(--text-muted)",
                            border: `1px solid ${on ? "color-mix(in srgb, var(--accent) 35%, transparent)" : "var(--border)"}`,
                            opacity: on ? 1 : 0.6,
                            transition: "all 100ms",
                          }}
                        >
                          {item}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })()}
        </div>

        {/* Spacer — only visible when form is hidden (profile incomplete) so the footer stays pinned */}
        {!isMock && !profileStatus.ok && <div style={{ flex: 1 }} />}

        {/* Footer — flexShrink:0 keeps it pinned at the bottom */}
        <div style={{
          padding: "14px 24px", borderTop: "1px solid var(--border)",
          display: "flex", alignItems: "center", justifyContent: "space-between",
          background: "var(--surface-raised)", flexDirection: "column", gap: 8,
          flexShrink: 0,
        }}>
          {/* Validation error — always rendered to reserve space; hidden when empty */}
          <div style={{
            width: "100%", display: "flex", alignItems: "center", gap: 8,
            padding: "8px 12px", borderRadius: 7,
            background: validationError ? "var(--red-light)" : "transparent",
            border: validationError ? "1px solid var(--red)44" : "1px solid transparent",
            fontSize: 12, color: "var(--red)",
            visibility: validationError ? "visible" : "hidden",
          }}>
            <AlertCircle size={13} style={{ flexShrink: 0 }} />
            {validationError ?? "placeholder"}
          </div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "flex-end", width: "100%", gap: 8 }}>
            <button
              onClick={closeModal}
              style={{
                padding: "8px 16px", borderRadius: 7, fontSize: 13, fontWeight: 500,
                border: "1px solid var(--border)", background: "var(--surface)",
                color: "var(--text-secondary)", cursor: "pointer",
              }}
            >
              Cancel
            </button>
            {(() => {
              const blocked = !isMock && !profileStatus.ok;
              const label = blocked ? "Finish Profile First" : isMock ? "Run Demo" : "Run Scan";
              return (
                <button
                  onClick={handleRun}
                  disabled={blocked}
                  style={{
                    display: "inline-flex", alignItems: "center", gap: 6,
                    padding: "8px 20px", borderRadius: 7, fontSize: 13, fontWeight: 600,
                    background: blocked ? "var(--surface-raised)" : isMock ? "var(--amber)" : "var(--accent)",
                    color: blocked ? "var(--text-muted)" : "var(--text-on-accent)",
                    border: blocked ? "1px solid var(--border)" : "none",
                    cursor: blocked ? "not-allowed" : "pointer",
                    opacity: blocked ? 0.6 : 1,
                    transition: "all 150ms",
                  }}
                >
                  <Zap size={13} />
                  {label}
                </button>
              );
            })()}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
