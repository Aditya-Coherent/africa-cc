"use client";

import { useState, useRef } from "react";
import { X, ExternalLink, Plus, Check, Trash2 } from "lucide-react";
import type { ProductEntry } from "@/lib/types";

// ── Props ─────────────────────────────────────────────────────────────────────

export interface ProductServiceTableProps {
  items: ProductEntry[];
  onChange: (items: ProductEntry[]) => void;
  viewOnly?: boolean;
  pdfState?: "idle" | "uploading" | "done" | "error";
  importedCount?: number;
  pdfError?: string | null;
  autoFilling?: boolean;
  maxItems?: number;
  onDismissBanner?: () => void;
}

// ── Shared ────────────────────────────────────────────────────────────────────

const INP: React.CSSProperties = {
  width: "100%", padding: "8px 10px", borderRadius: 7,
  border: "1px solid var(--border)", background: "var(--bg)",
  fontSize: 13, color: "var(--text)", outline: "none",
  boxSizing: "border-box", fontFamily: "inherit",
};

function emptyEntry(): ProductEntry {
  return { name: "", value_prop: "", item_type: "product", case_studies: [], target_roles: [], relevant_event_types: [] };
}

function badgeColors(isService: boolean) {
  return isService
    ? { bg: "var(--amber-light, #fef3c7)", fg: "var(--amber, #d97706)" }
    : { bg: "var(--accent-light)", fg: "var(--accent)" };
}

// ── Side Panel ────────────────────────────────────────────────────────────────

function ItemSidePanel({
  item, idx, total, onClose, onChange, onDelete, viewOnly,
}: {
  item: ProductEntry;
  idx: number;
  total: number;
  onClose: () => void;
  onChange: (updated: ProductEntry) => void;
  onDelete?: () => void;
  viewOnly: boolean;
}) {
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const isService = (item.item_type ?? "product") === "service";
  const { bg, fg } = badgeColors(isService);

  function field(key: keyof ProductEntry, val: string) {
    onChange({ ...item, [key]: val });
  }

  function toggleType() {
    onChange({ ...item, item_type: isService ? "product" : "service" });
  }

  // Matching-signals section always renders: in edit mode users fill it in, in
  // view mode we show "—" for empty fields so the user can still see what's
  // configured (or not) without flipping to edit mode.

  const SectionLabel = ({ children }: { children: React.ReactNode }) => (
    <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-xmuted)", letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 8 }}>
      {children}
    </div>
  );

  return (
    <>
      {/* Backdrop */}
      <div
        onClick={onClose}
        style={{ position: "fixed", inset: 0, zIndex: 40, background: "rgba(0,0,0,0.25)" }}
      />

      {/* Drawer */}
      <div style={{
        position: "fixed", top: 0, right: 0, bottom: 0, zIndex: 50,
        width: 400, background: "var(--surface)", borderLeft: "1px solid var(--border)",
        display: "flex", flexDirection: "column", overflow: "hidden",
        boxShadow: "-6px 0 32px rgba(0,0,0,0.1)",
      }}>

        {/* Header */}
        <div style={{ padding: "14px 18px", borderBottom: "1px solid var(--border)", display: "flex", alignItems: "center", gap: 10, flexShrink: 0 }}>
          {/* Type badge — clickable in edit mode */}
          {viewOnly
            ? <span style={{ padding: "3px 9px", borderRadius: 9, fontSize: 9, fontWeight: 800, letterSpacing: "0.05em", textTransform: "uppercase", background: bg, color: fg }}>
                {isService ? "Service" : "Product"}
              </span>
            : <button
                onClick={toggleType}
                style={{ padding: "3px 9px", borderRadius: 9, fontSize: 9, fontWeight: 800, letterSpacing: "0.05em", textTransform: "uppercase", border: `1.5px dashed ${fg}`, cursor: "pointer", background: bg, color: fg, opacity: 0.85, transition: "opacity 120ms" }}
                onMouseEnter={e => { e.currentTarget.style.opacity = "1"; }}
                onMouseLeave={e => { e.currentTarget.style.opacity = "0.85"; }}
              >
                {isService ? "Service" : "Product"}
              </button>
          }
          <span style={{ fontSize: 11, color: "var(--text-muted)", flex: 1 }}>
            {idx + 1} of {total}
          </span>
          {!viewOnly && onDelete && (
            <button
              onClick={() => setConfirmingDelete(true)}
              title="Delete this item"
              style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 4, display: "flex", borderRadius: 6, opacity: 0.45, transition: "opacity 150ms, color 150ms" }}
              onMouseEnter={e => { e.currentTarget.style.opacity = "1"; e.currentTarget.style.color = "var(--red, #dc2626)"; }}
              onMouseLeave={e => { e.currentTarget.style.opacity = "0.45"; e.currentTarget.style.color = "var(--text-muted)"; }}
            >
              <Trash2 size={14} strokeWidth={2} />
            </button>
          )}
          <button onClick={onClose} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 4, display: "flex", borderRadius: 6 }}>
            <X size={16} strokeWidth={2} />
          </button>
        </div>

        {/* Delete confirmation inside panel */}
        {confirmingDelete && (
          <DeleteConfirmDialog
            name={item.name}
            onConfirm={() => { setConfirmingDelete(false); onDelete!(); onClose(); }}
            onCancel={() => setConfirmingDelete(false)}
          />
        )}

        {/* Body */}
        <div style={{ flex: 1, overflowY: "auto", padding: "20px 18px", display: "flex", flexDirection: "column", gap: 18 }}>

          {/* Name */}
          <div>
            <SectionLabel>Name</SectionLabel>
            {viewOnly
              ? <div style={{ fontSize: 18, fontWeight: 700, color: "var(--text)", letterSpacing: "-0.01em", lineHeight: 1.3 }}>{item.name || "—"}</div>
              : <input
                  style={{ ...INP, fontSize: 14, fontWeight: 600 }}
                  value={item.name}
                  onChange={e => field("name", e.target.value)}
                  placeholder="Product or service name"
                  autoFocus
                />
            }
          </div>

          {/* Value prop */}
          <div>
            <SectionLabel>Value Proposition</SectionLabel>
            {viewOnly
              ? <div style={{ fontSize: 13, color: "var(--text-secondary)", lineHeight: 1.7 }}>{item.value_prop || "—"}</div>
              : <textarea
                  value={item.value_prop}
                  onChange={e => field("value_prop", e.target.value)}
                  placeholder="How does this help buyers? (e.g. cuts market entry research time by 60%)"
                  rows={4}
                  style={{ ...INP, resize: "none", lineHeight: 1.65, fontSize: 13, color: "var(--text-secondary)" } as React.CSSProperties}
                />
            }
          </div>


        </div>
      </div>
    </>
  );
}

// ── View mode: read-only table ────────────────────────────────────────────────

function ViewGrid({ items, onOpen }: { items: ProductEntry[]; onOpen: (idx: number) => void }) {
  const visible = items
    .map((o, i) => ({ o, i }))
    .filter(({ o }) => o.name?.trim());

  if (visible.length === 0) return (
    <div style={{ padding: "16px 0", fontSize: 13, color: "var(--text-muted)" }}>—</div>
  );

  const GRID = "32px 1fr 80px 48px";

  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
      {/* Header */}
      <div style={{
        display: "grid", gridTemplateColumns: GRID,
        background: "var(--surface-raised)", borderBottom: "1px solid var(--border)",
        padding: "8px 20px", alignItems: "center",
      }}>
        {["#", "Name · Value Proposition", "Type", ""].map((h, i) => (
          <div key={i} style={{ fontSize: 10, fontWeight: 600, color: "var(--text-xmuted)", letterSpacing: "0.06em", textTransform: "uppercase", paddingLeft: i > 0 ? 16 : 0, textAlign: i === 3 ? "right" : "left" }}>
            {h}
          </div>
        ))}
      </div>

      {/* Rows */}
      {visible.map(({ o, i }, displayIdx) => {
        const isService = (o.item_type ?? "product") === "service";
        const { bg, fg } = badgeColors(isService);

        return (
          <div
            key={i}
            style={{
              display: "grid", gridTemplateColumns: GRID,
              borderBottom: displayIdx < visible.length - 1 ? "1px solid var(--border)" : "none",
              background: "var(--bg)", padding: "14px 20px", alignItems: "center",
              cursor: "pointer", transition: "background 100ms",
            }}
            onClick={() => onOpen(i)}
            onMouseEnter={e => { e.currentTarget.style.background = "var(--surface)"; }}
            onMouseLeave={e => { e.currentTarget.style.background = "var(--bg)"; }}
          >
            {/* # */}
            <div style={{ width: 22, height: 22, borderRadius: 6, background: bg, color: fg, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 800, flexShrink: 0 }}>
              {displayIdx + 1}
            </div>

            {/* Name + value prop stacked */}
            <div style={{ paddingLeft: 16, display: "flex", flexDirection: "column", gap: 4, minWidth: 0 }}>
              <div style={{ fontSize: 15, fontWeight: 600, color: "var(--text)", lineHeight: 1.3 }}>
                {o.name}
              </div>
              {o.value_prop && (
                <div style={{ fontSize: 13, color: "var(--text-muted)", lineHeight: 1.55, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {o.value_prop}
                </div>
              )}
            </div>

            {/* Type badge */}
            <div style={{ paddingLeft: 16 }}>
              <span style={{ padding: "4px 10px", borderRadius: 8, fontSize: 10, fontWeight: 700, letterSpacing: "0.05em", textTransform: "uppercase", background: bg, color: fg }}>
                {isService ? "SVC" : "PROD"}
              </span>
            </div>

            {/* Actions */}
            <div style={{ paddingLeft: 16, display: "flex", justifyContent: "flex-end" }}>
              <ExternalLink size={15} style={{ color: "var(--text-muted)", opacity: 0.4 }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ── Delete confirmation dialog ────────────────────────────────────────────────

function DeleteConfirmDialog({ name, onConfirm, onCancel }: {
  name: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <>
      <div onClick={onCancel} style={{ position: "fixed", inset: 0, zIndex: 60, background: "rgba(0,0,0,0.3)" }} />
      <div style={{
        position: "fixed", top: "50%", left: "50%", transform: "translate(-50%,-50%)", zIndex: 70,
        background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 12,
        padding: "22px 24px", width: 320, boxShadow: "0 8px 40px rgba(0,0,0,0.18)",
      }}>
        <div style={{ fontSize: 15, fontWeight: 700, color: "var(--text)", marginBottom: 8, letterSpacing: "-0.01em" }}>
          Remove item?
        </div>
        <div style={{ fontSize: 13, color: "var(--text-muted)", lineHeight: 1.6, marginBottom: 20 }}>
          <span style={{ fontWeight: 600, color: "var(--text)" }}>&quot;{name || "Untitled"}&quot;</span> will be removed from your list. This can&apos;t be undone.
        </div>
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
          <button
            onClick={onCancel}
            style={{ padding: "8px 18px", borderRadius: 8, border: "1px solid var(--border)", background: "var(--surface-raised)", fontSize: 13, fontWeight: 500, color: "var(--text-secondary)", cursor: "pointer" }}
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            style={{ padding: "8px 18px", borderRadius: 8, border: "none", background: "var(--red, #dc2626)", fontSize: 13, fontWeight: 600, color: "#fff", cursor: "pointer" }}
          >
            Remove
          </button>
        </div>
      </div>
    </>
  );
}

// ── Quick-add row ─────────────────────────────────────────────────────────────

function QuickAddRow({ onAdd }: { onAdd: (name: string) => void }) {
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  function commit() {
    const name = draft.trim();
    if (name) { onAdd(name); setDraft(""); }
  }

  return (
    <div
      style={{
        display: "flex", alignItems: "center", gap: 8, marginTop: 6,
        padding: "7px 10px", borderRadius: 8,
        border: "1.5px dashed var(--border)", background: "transparent",
        cursor: "text", transition: "border-color 150ms",
      }}
      onClick={() => inputRef.current?.focus()}
      onFocus={() => {}}
    >
      <Plus size={15} style={{ color: "var(--text-muted)", opacity: 0.5, flexShrink: 0 }} />
      <input
        ref={inputRef}
        value={draft}
        onChange={e => setDraft(e.target.value)}
        onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); commit(); } }}
        onBlur={commit}
        placeholder="Type a product or service name and press Enter…"
        style={{
          flex: 1, border: "none", outline: "none", background: "transparent",
          fontSize: 14, color: "var(--text-secondary)", fontFamily: "inherit",
          fontWeight: 500,
        }}
      />
    </div>
  );
}

// ── Edit mode: table ──────────────────────────────────────────────────────────

function EditTable({
  items, onChange, onOpen,
}: {
  items: ProductEntry[];
  onChange: (items: ProductEntry[]) => void;
  onOpen: (idx: number) => void;
}) {
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null);

  function updateAt(idx: number, field: keyof ProductEntry, val: string) {
    onChange(items.map((o, i) => i === idx ? { ...o, [field]: val } : o));
  }

  function toggleType(idx: number) {
    onChange(items.map((o, i) =>
      i === idx ? { ...o, item_type: (o.item_type ?? "product") === "service" ? "product" : "service" } : o
    ));
  }

  function removeAt(idx: number) {
    onChange(items.filter((_, i) => i !== idx));
  }

  if (items.length === 0) return null;

  // Single-line grid: # | Name | Value Prop | Type | Actions
  const GRID = "28px 1.4fr 2fr 72px 56px";

  return (
    <>
      <div style={{ border: "1px solid var(--border)", borderRadius: 12, overflow: "hidden" }}>
        {/* Header */}
        <div style={{
          display: "grid", gridTemplateColumns: GRID,
          background: "var(--surface-raised)", borderBottom: "1px solid var(--border)",
          padding: "8px 20px", alignItems: "center",
        }}>
          {["#", "Name", "Value Proposition", "Type", ""].map((h, i) => (
            <div key={i} style={{ fontSize: 10, fontWeight: 600, color: "var(--text-xmuted)", letterSpacing: "0.06em", textTransform: "uppercase", paddingLeft: i > 0 ? 12 : 0, textAlign: i === 4 ? "right" : "left" }}>
              {h}
            </div>
          ))}
        </div>

        {/* Rows */}
        {items.map((o, idx) => {
          const isService = (o.item_type ?? "product") === "service";
          const { bg, fg } = badgeColors(isService);

          return (
            <div
              key={idx}
              style={{
                display: "grid", gridTemplateColumns: GRID,
                borderBottom: idx < items.length - 1 ? "1px solid var(--border)" : "none",
                background: "var(--bg)", padding: "6px 20px", alignItems: "center",
                minHeight: 52, transition: "background 100ms",
              }}
              onMouseEnter={e => { e.currentTarget.style.background = "var(--surface)"; }}
              onMouseLeave={e => { e.currentTarget.style.background = "var(--bg)"; }}
            >
              {/* # */}
              <div style={{ width: 22, height: 22, borderRadius: 6, background: bg, color: fg, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 11, fontWeight: 800, flexShrink: 0 }}>
                {idx + 1}
              </div>

              {/* Name input */}
              <input
                style={{
                  width: "100%", padding: "6px 8px", borderRadius: 6,
                  border: "1px solid transparent", background: "transparent",
                  fontSize: 15, fontWeight: 600, color: "var(--text)", outline: "none",
                  fontFamily: "inherit", boxSizing: "border-box", transition: "border-color 150ms, background 150ms",
                  marginLeft: 8,
                }}
                type="text" value={o.name}
                onChange={e => updateAt(idx, "name", e.target.value)}
                placeholder="Item name"
                title={o.name}
                onFocus={e => { e.currentTarget.style.borderColor = "var(--accent)"; e.currentTarget.style.background = "var(--bg)"; }}
                onBlur={e => { e.currentTarget.style.borderColor = "transparent"; e.currentTarget.style.background = "transparent"; }}
              />

              {/* Value prop input */}
              <input
                style={{
                  width: "100%", padding: "6px 8px", borderRadius: 6,
                  border: "1px solid transparent", background: "transparent",
                  fontSize: 13, color: "var(--text-muted)", outline: "none",
                  fontFamily: "inherit", boxSizing: "border-box", transition: "border-color 150ms, background 150ms",
                  marginLeft: 8,
                }}
                type="text" value={o.value_prop}
                onChange={e => updateAt(idx, "value_prop", e.target.value)}
                placeholder="Value proposition…"
                title={o.value_prop}
                onFocus={e => { e.currentTarget.style.borderColor = "var(--border)"; e.currentTarget.style.background = "var(--bg)"; }}
                onBlur={e => { e.currentTarget.style.borderColor = "transparent"; e.currentTarget.style.background = "transparent"; }}
              />

              {/* Type toggle */}
              <div style={{ paddingLeft: 12 }}>
                <button
                  title="Toggle Product / Service"
                  onClick={() => toggleType(idx)}
                  style={{
                    padding: "4px 10px", borderRadius: 8, fontSize: 10, fontWeight: 800,
                    letterSpacing: "0.05em", textTransform: "uppercase", cursor: "pointer",
                    background: bg, color: fg, border: `1.5px dashed ${fg}`, opacity: 0.85,
                    transition: "opacity 120ms",
                  }}
                  onMouseEnter={e => { e.currentTarget.style.opacity = "1"; }}
                  onMouseLeave={e => { e.currentTarget.style.opacity = "0.85"; }}
                >
                  {isService ? "Svc" : "Prod"}
                </button>
              </div>

              {/* Actions */}
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 4, alignItems: "center" }}>
                <button
                  onClick={() => onOpen(idx)}
                  title="View / edit details"
                  style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: "4px", display: "flex", opacity: 0.4, transition: "opacity 150ms, color 150ms" }}
                  onMouseEnter={e => { e.currentTarget.style.opacity = "1"; e.currentTarget.style.color = "var(--accent)"; }}
                  onMouseLeave={e => { e.currentTarget.style.opacity = "0.4"; e.currentTarget.style.color = "var(--text-muted)"; }}
                >
                  <ExternalLink size={15} strokeWidth={2} />
                </button>
                <button
                  onClick={() => { if (!items[idx]?.name?.trim()) { removeAt(idx); } else { setConfirmDelete(idx); } }}
                  title="Remove"
                  style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: "4px", display: "flex", opacity: 0.3, transition: "opacity 150ms, color 150ms" }}
                  onMouseEnter={e => { e.currentTarget.style.opacity = "1"; e.currentTarget.style.color = "var(--red, #dc2626)"; }}
                  onMouseLeave={e => { e.currentTarget.style.opacity = "0.3"; e.currentTarget.style.color = "var(--text-muted)"; }}
                >
                  <X size={14} strokeWidth={2.5} />
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {confirmDelete !== null && (
        <DeleteConfirmDialog
          name={items[confirmDelete]?.name ?? ""}
          onConfirm={() => { removeAt(confirmDelete); setConfirmDelete(null); }}
          onCancel={() => setConfirmDelete(null)}
        />
      )}
    </>
  );
}

// ── Main export ───────────────────────────────────────────────────────────────

export function ProductServiceTable({
  items,
  onChange,
  viewOnly = false,
  pdfState = "idle",
  importedCount = 0,
  pdfError = null,
  autoFilling = false,
  maxItems = 16,
  onDismissBanner,
}: ProductServiceTableProps) {
  const [panelIdx, setPanelIdx] = useState<number | null>(null);

  function updateItem(idx: number, updated: ProductEntry) {
    onChange(items.map((o, i) => i === idx ? updated : o));
  }

  const panelItem = panelIdx !== null ? items[panelIdx] ?? null : null;

  return (
    <div>
      {/* Status banners */}
      {autoFilling && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 12px", borderRadius: 8, background: "var(--accent-light)", border: "1px solid var(--border)", fontSize: 12, color: "var(--accent)", marginBottom: 8 }}>
          <div style={{ width: 11, height: 11, border: "2px solid var(--accent)", borderTopColor: "transparent", borderRadius: "50%", animation: "spin 0.7s linear infinite", flexShrink: 0 }} />
          Looking up company data…
        </div>
      )}
      {pdfState === "done" && (
        <div style={{ borderRadius: 8, background: "var(--green-light, #f0fdf4)", border: "1px solid var(--green, #16a34a)", marginBottom: 8, overflow: "hidden" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "7px 12px" }}>
            <Check size={12} strokeWidth={3} style={{ color: "var(--green, #16a34a)", flexShrink: 0 }} />
            <span style={{ fontSize: 12, color: "var(--green, #16a34a)", flex: 1 }}>
              <strong>{importedCount} item{importedCount !== 1 ? "s" : ""} extracted</strong> — AI may miss some items. Please review and add anything missing before saving.
            </span>
            <button onClick={onDismissBanner} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--green, #16a34a)", padding: "0 2px", lineHeight: 1, opacity: 0.6, fontSize: 15 }}>×</button>
          </div>
        </div>
      )}
      {pdfState === "error" && pdfError && (
        <div style={{ padding: "7px 12px", borderRadius: 8, background: "var(--red-light, #fff1f0)", border: "1px solid var(--red, #dc2626)", fontSize: 12, color: "var(--red, #dc2626)", marginBottom: 8 }}>
          {pdfError}
        </div>
      )}

      {/* Quick-add — at top so users see it immediately */}
      {!viewOnly && pdfState !== "uploading" && items.length < maxItems && (
        <div style={{ marginBottom: 8 }}>
          <QuickAddRow onAdd={name => onChange([...items, { ...emptyEntry(), name }])} />
        </div>
      )}

      {/* Extracting overlay */}
      {pdfState === "uploading" && !viewOnly && (
        items.filter(o => o.name?.trim()).length === 0 ? (
          <div style={{ textAlign: "center", padding: "40px 24px", border: "1.5px dashed var(--accent)", borderRadius: 10, marginBottom: 8, background: "var(--accent-light)" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 9, marginBottom: 8 }}>
              <div style={{ width: 16, height: 16, border: "2.5px solid var(--accent)", borderTopColor: "transparent", borderRadius: "50%", animation: "spin 0.7s linear infinite", flexShrink: 0 }} />
              <span style={{ fontSize: 14, fontWeight: 600, color: "var(--accent)" }}>Extracting your product catalog…</span>
            </div>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>Reading PDF and analysing with AI — usually 20–40 seconds.</div>
          </div>
        ) : (
          <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "9px 14px", borderRadius: 8, background: "var(--accent-light)", border: "1px solid var(--accent)", fontSize: 13, color: "var(--accent)", marginBottom: 8 }}>
            <div style={{ width: 13, height: 13, border: "2.5px solid var(--accent)", borderTopColor: "transparent", borderRadius: "50%", animation: "spin 0.7s linear infinite", flexShrink: 0 }} />
            <span><strong>Extracting new PDF…</strong> Your existing items are shown below. We&apos;ll compare after.</span>
          </div>
        )
      )}

      {/* Empty state */}
      {(viewOnly ? items.filter(o => o.name?.trim()).length === 0 : items.length === 0) && pdfState !== "uploading" && (
        <div style={{ textAlign: "center", padding: "24px", border: "1.5px dashed var(--border)", borderRadius: 10, background: "var(--surface)" }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text-secondary)", marginBottom: 3 }}>No products or services added</div>
          <div style={{ fontSize: 12, color: "var(--text-muted)", lineHeight: 1.5 }}>
            {viewOnly ? "Click Edit Profile to add your products and services." : "Import a PDF brochure above, or type a name in the field above."}
          </div>
        </div>
      )}

      {/* Content */}
      {(viewOnly ? items.filter(o => o.name?.trim()).length > 0 : items.length > 0) && (
        <div style={{ opacity: pdfState === "uploading" ? 0.45 : 1, pointerEvents: pdfState === "uploading" ? "none" : "auto", transition: "opacity 0.2s" }}>
          {viewOnly
            ? <ViewGrid items={items} onOpen={setPanelIdx} />
            : <EditTable items={items} onChange={onChange} onOpen={setPanelIdx} />}
        </div>
      )}

      {/* Side panel */}
      {panelItem !== null && panelIdx !== null && (
        <ItemSidePanel
          item={panelItem}
          idx={panelIdx}
          total={items.length}
          onClose={() => setPanelIdx(null)}
          onChange={updated => updateItem(panelIdx, updated)}
          onDelete={viewOnly ? undefined : () => { onChange(items.filter((_, i) => i !== panelIdx)); setPanelIdx(null); }}
          viewOnly={viewOnly}
        />
      )}
    </div>
  );
}
