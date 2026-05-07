"use client";

import type { EmailStatus } from "@/lib/types"

interface Props {
  status: EmailStatus
  connectUrl: string | null
  disconnectAction: () => Promise<void>
}

export function EmailProviderConnect({ status, connectUrl, disconnectAction }: Props) {
  if (status.connected) {
    return (
      <div style={{
        display: "flex", alignItems: "center", gap: 12,
        padding: "12px 16px", borderRadius: 8, border: "1px solid var(--border)",
        background: "var(--surface)",
      }}>
        <div style={{
          width: 8, height: 8, borderRadius: "50%",
          background: "var(--green)", flexShrink: 0,
        }} />
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text)" }}>
            Connected {status.provider && `· ${status.provider}`}
          </div>
          {status.email && (
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>
              {status.email}
            </div>
          )}
        </div>
        <form action={disconnectAction}>
          <button
            type="submit"
            style={{
              padding: "5px 12px", borderRadius: 6, border: "1px solid var(--border)",
              background: "transparent", fontSize: 12, color: "var(--text-muted)",
              cursor: "pointer",
            }}
          >
            Disconnect
          </button>
        </form>
      </div>
    )
  }

  return (
    <div>
      <p style={{ margin: "0 0 14px", fontSize: 13, color: "var(--text-muted)", lineHeight: 1.6 }}>
        Connect your email to send personalised outreach directly from your own address.
      </p>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
        {/* Gmail */}
        <a
          href={connectUrl ?? undefined}
          style={{
            display: "flex", flexDirection: "column", alignItems: "center", gap: 10,
            padding: "20px 16px", borderRadius: 10,
            border: "1px solid var(--border)", background: "var(--surface-raised)",
            cursor: connectUrl ? "pointer" : "not-allowed",
            opacity: connectUrl ? 1 : 0.5,
            textDecoration: "none",
            transition: "border-color 150ms, box-shadow 150ms",
          }}
          onMouseEnter={e => { if (connectUrl) { (e.currentTarget as HTMLAnchorElement).style.borderColor = "var(--accent)"; (e.currentTarget as HTMLAnchorElement).style.boxShadow = "0 0 0 2px var(--accent)22"; } }}
          onMouseLeave={e => { (e.currentTarget as HTMLAnchorElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLAnchorElement).style.boxShadow = "none"; }}
        >
          <svg width="28" height="28" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M44 24.5c0-1.3-.1-2.6-.3-3.8H24v7.2h11.3c-.5 2.7-2 4.9-4.2 6.4v5.3h6.8C41.4 36 44 30.7 44 24.5z" fill="#4285F4"/>
            <path d="M24 45c5.7 0 10.5-1.9 14-5.1l-6.8-5.3c-1.9 1.3-4.3 2-7.2 2-5.5 0-10.2-3.7-11.9-8.8H5.1v5.5C8.6 40.9 15.8 45 24 45z" fill="#34A853"/>
            <path d="M12.1 27.8c-.4-1.3-.7-2.6-.7-4s.3-2.7.7-4v-5.5H5.1C3.8 17 3 20.4 3 24s.8 7 2.1 9.7l7-5.9z" fill="#FBBC05"/>
            <path d="M24 11.2c3.1 0 5.9 1.1 8.1 3.2l6-6C34.5 4.9 29.7 3 24 3 15.8 3 8.6 7.1 5.1 13.8l7 5.5C13.8 14.9 18.5 11.2 24 11.2z" fill="#EA4335"/>
          </svg>
          <div style={{ textAlign: "center" }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text)" }}>Gmail</div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>Google Workspace</div>
          </div>
        </a>

        {/* Outlook */}
        <a
          href={connectUrl ?? undefined}
          style={{
            display: "flex", flexDirection: "column", alignItems: "center", gap: 10,
            padding: "20px 16px", borderRadius: 10,
            border: "1px solid var(--border)", background: "var(--surface-raised)",
            cursor: connectUrl ? "pointer" : "not-allowed",
            opacity: connectUrl ? 1 : 0.5,
            textDecoration: "none",
            transition: "border-color 150ms, box-shadow 150ms",
          }}
          onMouseEnter={e => { if (connectUrl) { (e.currentTarget as HTMLAnchorElement).style.borderColor = "var(--accent)"; (e.currentTarget as HTMLAnchorElement).style.boxShadow = "0 0 0 2px var(--accent)22"; } }}
          onMouseLeave={e => { (e.currentTarget as HTMLAnchorElement).style.borderColor = "var(--border)"; (e.currentTarget as HTMLAnchorElement).style.boxShadow = "none"; }}
        >
          <svg width="28" height="28" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
            <rect x="3" y="3" width="42" height="42" rx="4" fill="#0078D4"/>
            <rect x="6" y="18" width="24" height="18" rx="2" fill="#28A8E8"/>
            <rect x="18" y="6" width="24" height="18" rx="2" fill="#50D9FF" fillOpacity="0.9"/>
            <rect x="18" y="18" width="24" height="6" fill="#0078D4" fillOpacity="0.5"/>
            <ellipse cx="18" cy="30" rx="8" ry="9" fill="white"/>
            <ellipse cx="18" cy="30" rx="5" ry="6" fill="#0078D4"/>
          </svg>
          <div style={{ textAlign: "center" }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: "var(--text)" }}>Outlook</div>
            <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 2 }}>Microsoft 365</div>
          </div>
        </a>
      </div>

      {!connectUrl && (
        <div style={{ marginTop: 10, fontSize: 12, color: "var(--red)", padding: "8px 12px", borderRadius: 7, background: "var(--red-light)", border: "1px solid var(--red)22" }}>
          Email connection is unavailable right now. Please try again later.
        </div>
      )}
    </div>
  )
}
