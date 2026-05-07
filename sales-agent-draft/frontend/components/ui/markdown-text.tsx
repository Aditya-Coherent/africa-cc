"use client";

import Markdown from "react-markdown";
import { cn } from "@/lib/utils";

/**
 * Renders LLM-generated text that may contain markdown (bold, links, paragraphs).
 * Renders inline-safe — won't produce nested <p> when used inside a <p> element.
 */
export function MarkdownText({
  text,
  className,
}: {
  text: string;
  className?: string;
}) {
  if (!text) return null;

  return (
    <span className={className}>
      <Markdown
        components={{
          p({ children }) {
            return <span className="block mb-[0.5em]">{children}</span>;
          },
          a({ href, children }) {
            const safe = href && /^https?:\/\//.test(href);
            if (!safe) return <span>{children}</span>;
            return (
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="no-underline text-[0.95em]"
                style={{ color: "var(--blue)", borderBottom: "1px solid color-mix(in srgb, var(--blue) 25%, transparent)" }}
              >
                {children}
              </a>
            );
          },
          strong({ children }) {
            return <strong className="font-bold">{children}</strong>;
          },
          h1({ children }) { return <strong className="font-bold">{children}</strong>; },
          h2({ children }) { return <strong className="font-bold">{children}</strong>; },
          h3({ children }) { return <strong className="font-semibold">{children}</strong>; },
        }}
      >
        {text}
      </Markdown>
    </span>
  );
}
