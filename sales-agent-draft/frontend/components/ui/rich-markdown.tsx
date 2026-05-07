"use client";

import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { CSSProperties } from "react";

/**
 * Full-fidelity markdown renderer with support for:
 *   - GFM tables, strikethrough, task lists
 *   - Block-level headers with proper visual hierarchy
 *   - Styled lists, blockquotes, code, hr
 *
 * Use this for long-form rendered content (deep research reports, sales briefs).
 * For inline use inside <p> elements, use MarkdownText instead.
 */
/**
 * Wrap parenthetical annotations like "(Industry trend)" or "(Upstream discovery)"
 * in markdown italic markers so they render as `<em>`. Skips:
 *   - markdown link targets: `](url)` — preceded by `]`
 *   - fenced code blocks (```…```) and inline code (`…`)
 *   - content that is already wrapped in `*…*` or `_…_`
 */
function italicizeParens(md: string): string {
  // Split on fenced code blocks — preserve them untouched.
  const parts = md.split(/(```[\s\S]*?```)/g);
  return parts
    .map((part) => {
      if (part.startsWith("```")) return part;
      // Same for inline code spans.
      const inline = part.split(/(`[^`\n]*`)/g);
      return inline
        .map((seg) => {
          if (seg.startsWith("`") && seg.endsWith("`")) return seg;
          return seg.replace(/(?<![\]\*_])\(([^()\n*_]{1,120})\)/g, "*($1)*");
        })
        .join("");
    })
    .join("");
}

export function RichMarkdown({
  text,
  style,
  className,
}: {
  text: string;
  style?: CSSProperties;
  className?: string;
}) {
  if (!text) return null;

  const processed = italicizeParens(text);

  return (
    <div style={style} className={`rich-md ${className ?? ""}`}>
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          // Headers — visual hierarchy
          h1: ({ children }) => (
            <h1 style={{
              fontSize: 18, fontWeight: 800, color: "var(--text-primary)",
              margin: "20px 0 10px", paddingBottom: 6,
              borderBottom: "2px solid var(--accent)",
            }}>{children}</h1>
          ),
          h2: ({ children }) => (
            <h2 style={{
              fontSize: 14, fontWeight: 700, color: "var(--accent)",
              margin: "22px 0 10px", paddingBottom: 4,
              borderBottom: "1px solid var(--border)",
              textTransform: "uppercase", letterSpacing: 0.5,
            }}>{children}</h2>
          ),
          h3: ({ children }) => (
            <h3 style={{
              fontSize: 13, fontWeight: 700, color: "var(--text-primary)",
              margin: "16px 0 6px",
            }}>{children}</h3>
          ),
          h4: ({ children }) => (
            <h4 style={{
              fontSize: 12, fontWeight: 700, color: "var(--text-primary)",
              margin: "12px 0 4px",
            }}>{children}</h4>
          ),

          // Paragraphs
          p: ({ children }) => (
            <p style={{
              fontSize: 13, color: "var(--text-primary)",
              lineHeight: 1.65, margin: "0 0 10px",
            }}>{children}</p>
          ),

          // Strong and emphasis
          strong: ({ children }) => (
            <strong style={{ fontWeight: 700, color: "var(--text-primary)" }}>{children}</strong>
          ),
          em: ({ children }) => (
            <em style={{ fontStyle: "italic", color: "var(--text-secondary)" }}>{children}</em>
          ),

          // Links
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer"
              style={{
                color: "var(--accent)", textDecoration: "none",
                borderBottom: "1px solid var(--accent)55",
                fontSize: "inherit",
              }}>
              {children}
            </a>
          ),

          // Lists
          ul: ({ children }) => (
            <ul style={{
              margin: "0 0 12px", paddingLeft: 20,
              fontSize: 13, color: "var(--text-primary)", lineHeight: 1.7,
            }}>{children}</ul>
          ),
          ol: ({ children }) => (
            <ol style={{
              margin: "0 0 12px", paddingLeft: 22,
              fontSize: 13, color: "var(--text-primary)", lineHeight: 1.7,
            }}>{children}</ol>
          ),
          li: ({ children }) => (
            <li style={{ marginBottom: 4 }}>{children}</li>
          ),

          // GFM Tables — the headline fix
          table: ({ children }) => (
            <div style={{
              overflowX: "auto",
              margin: "12px 0 16px",
              border: "1px solid var(--border)",
              borderRadius: 8,
            }}>
              <table style={{
                width: "100%",
                borderCollapse: "collapse",
                fontSize: 12,
              }}>{children}</table>
            </div>
          ),
          thead: ({ children }) => (
            <thead style={{ background: "var(--bg-secondary)" }}>{children}</thead>
          ),
          th: ({ children }) => (
            <th style={{
              padding: "10px 12px",
              textAlign: "left",
              fontWeight: 700,
              fontSize: 10,
              color: "var(--text-muted)",
              textTransform: "uppercase",
              letterSpacing: 0.4,
              borderBottom: "1px solid var(--border)",
              whiteSpace: "nowrap",
            }}>{children}</th>
          ),
          td: ({ children }) => (
            <td style={{
              padding: "10px 12px",
              fontSize: 12,
              color: "var(--text-primary)",
              borderBottom: "1px solid var(--border)",
              verticalAlign: "top",
              lineHeight: 1.5,
            }}>{children}</td>
          ),
          tr: ({ children }) => (
            <tr>{children}</tr>
          ),

          // Blockquote
          blockquote: ({ children }) => (
            <blockquote style={{
              margin: "10px 0",
              padding: "10px 14px",
              borderLeft: "3px solid var(--accent)",
              background: "var(--bg-secondary)",
              borderRadius: 4,
              fontSize: 12,
              color: "var(--text-secondary)",
              fontStyle: "italic",
            }}>{children}</blockquote>
          ),

          // Inline code
          code: ({ children }) => (
            <code style={{
              fontFamily: "var(--font-mono, monospace)",
              fontSize: 11,
              padding: "1px 5px",
              borderRadius: 3,
              background: "var(--bg-secondary)",
              color: "var(--accent)",
            }}>{children}</code>
          ),

          // Horizontal rule
          hr: () => (
            <hr style={{
              margin: "20px 0",
              border: "none",
              borderTop: "1px solid var(--border)",
            }} />
          ),
        }}
      >
        {processed}
      </Markdown>
    </div>
  );
}
