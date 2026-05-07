"use client";

import { useState, useCallback } from "react";
import { usePathname } from "next/navigation";
import { MessageSquarePlus, ThumbsUp, ThumbsDown, Send, X, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";

export function FeedbackFab() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState("");
  const [rating, setRating] = useState<"good" | "bad" | null>(null);
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState(false);

  const showFab = pathname.startsWith("/companies");

  const getContext = useCallback(() => {
    const parts = pathname.split("/").filter(Boolean);
    if (parts[0] === "companies" && parts[1]) return { type: "company" as const, id: parts[1] };
    return { type: "page" as const, id: pathname };
  }, [pathname]);

  if (!showFab) return null;

  const handleSubmit = async () => {
    if (!rating && !comment.trim()) return;
    setSending(true);
    try {
      const ctx = getContext();
      await api.submitFeedback({
        feedback_type: "trend",
        item_id: ctx.id,
        rating: rating || "neutral",
        metadata: { page: pathname, comment: comment.trim() || undefined },
      });
      setSent(true);
      setTimeout(() => { setOpen(false); setSent(false); setComment(""); setRating(null); }, 1500);
    } catch {
      // silent fail
    } finally {
      setSending(false);
    }
  };

  const canSubmit = rating || comment.trim();
  const title = pathname.startsWith("/companies/") ? "Rate this company" : "Quick Feedback";
  const subtitle = pathname.startsWith("/companies/") ? "Is this company relevant?" : "Help us improve";

  return (
    <>
      {/* FAB button */}
      <Button
        size="icon"
        onClick={() => setOpen(!open)}
        className={cn(
          "fixed bottom-5 right-5 z-[1000] w-11 h-11 rounded-xl shadow-lg",
          open && "bg-foreground hover:bg-foreground/90"
        )}
        title="Give feedback"
      >
        {open ? <X size={18} /> : <MessageSquarePlus size={18} />}
      </Button>

      {/* Feedback panel */}
      {open && (
        <div className="fixed bottom-[74px] right-5 z-[1000] w-80 rounded-xl bg-card border border-border shadow-2xl overflow-hidden">
          {sent ? (
            <div className="py-8 px-5 text-center">
              <div className="text-2xl mb-2">Thanks!</div>
              <div className="text-[13px] text-muted-foreground">Your feedback helps us improve.</div>
            </div>
          ) : (
            <>
              <div className="px-4 py-3.5 border-b border-border">
                <div className="text-sm font-bold text-foreground">{title}</div>
                <div className="text-[11px] text-muted-foreground mt-0.5">{subtitle}</div>
              </div>

              <div className="px-4 py-3.5 flex flex-col gap-3">
                {/* Rating buttons */}
                <div className="flex gap-2">
                  <button
                    onClick={() => setRating(rating === "good" ? null : "good")}
                    className="flex-1 flex items-center justify-center gap-1.5 py-2.5 rounded-lg text-[13px] font-medium cursor-pointer border border-border transition-all duration-150"
                    style={rating === "good"
                      ? { background: "var(--green-light)", color: "var(--green)", borderColor: "var(--green)" }
                      : { background: "var(--muted)", color: "var(--text-muted)" }
                    }
                  >
                    <ThumbsUp size={14} /> Helpful
                  </button>
                  <button
                    onClick={() => setRating(rating === "bad" ? null : "bad")}
                    className="flex-1 flex items-center justify-center gap-1.5 py-2.5 rounded-lg text-[13px] font-medium cursor-pointer border border-border transition-all duration-150"
                    style={rating === "bad"
                      ? { background: "var(--red-light)", color: "var(--red)", borderColor: "var(--red)" }
                      : { background: "var(--muted)", color: "var(--text-muted)" }
                    }
                  >
                    <ThumbsDown size={14} /> Not useful
                  </button>
                </div>

                <Textarea
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="Any additional thoughts? (optional)"
                  rows={3}
                  className="resize-none text-xs"
                />

                <Button
                  onClick={handleSubmit}
                  disabled={sending || !canSubmit}
                  className="w-full"
                >
                  {sending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />}
                  {sending ? "Sending..." : "Submit Feedback"}
                </Button>
              </div>
            </>
          )}
        </div>
      )}
    </>
  );
}
