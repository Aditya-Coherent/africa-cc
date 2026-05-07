"use client";

import { useEffect } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

export default function DashboardError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    if (process.env.NODE_ENV !== "production") {
      console.error("[dashboard] error boundary caught:", error);
    }
  }, [error]);

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        gap: 16,
        minHeight: "100vh",
        padding: 32,
        textAlign: "center",
        background: "var(--bg, #faf9f7)",
      }}
    >
      <div
        style={{
          width: 48,
          height: 48,
          borderRadius: 12,
          background: "var(--accent-light, rgba(232, 121, 79, 0.10))",
          color: "var(--accent, #e8794f)",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
        }}
      >
        <AlertTriangle size={22} strokeWidth={2} />
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 6, maxWidth: 380 }}>
        <h2 style={{ fontSize: 16, fontWeight: 600, color: "var(--text, #1a1a1a)", margin: 0 }}>
          We hit a snag loading this page
        </h2>
        <p style={{ fontSize: 13, color: "var(--text-muted, #6b6b6b)", lineHeight: 1.5, margin: 0 }}>
          Something didn&apos;t load the way it should. Try again, or head back
          to the dashboard. If this keeps happening, get in touch and we&apos;ll
          take a look.
        </p>
      </div>
      <div style={{ display: "flex", gap: 8, marginTop: 4 }}>
        <button
          onClick={reset}
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
            padding: "8px 16px",
            borderRadius: 8,
            fontSize: 13,
            fontWeight: 500,
            border: "1px solid var(--accent, #e8794f)",
            background: "var(--accent, #e8794f)",
            color: "#fff",
            cursor: "pointer",
            transition: "background 120ms",
          }}
          onMouseEnter={(e) => { e.currentTarget.style.background = "var(--accent-dark, #d96a40)"; }}
          onMouseLeave={(e) => { e.currentTarget.style.background = "var(--accent, #e8794f)"; }}
        >
          <RefreshCw size={13} />
          Try again
        </button>
        <a
          href="/dashboard"
          style={{
            display: "inline-flex",
            alignItems: "center",
            padding: "8px 16px",
            borderRadius: 8,
            fontSize: 13,
            fontWeight: 500,
            border: "1px solid var(--border, #e5e3df)",
            background: "var(--surface, #fff)",
            color: "var(--text, #1a1a1a)",
            textDecoration: "none",
          }}
        >
          Back to Dashboard
        </a>
      </div>
      {process.env.NODE_ENV !== "production" && error?.message && (
        <details style={{ marginTop: 16, fontSize: 11, color: "var(--text-muted, #6b6b6b)", maxWidth: 480 }}>
          <summary style={{ cursor: "pointer", userSelect: "none" }}>Developer details</summary>
          <pre style={{
            marginTop: 8,
            padding: 10,
            background: "var(--surface-raised, #f4f2ee)",
            border: "1px solid var(--border, #e5e3df)",
            borderRadius: 6,
            textAlign: "left",
            overflow: "auto",
            whiteSpace: "pre-wrap",
            fontFamily: "var(--font-mono, ui-monospace, monospace)",
            fontSize: 11,
          }}>{error.message}{error.digest ? `\n\nDigest: ${error.digest}` : ""}</pre>
        </details>
      )}
    </div>
  );
}
