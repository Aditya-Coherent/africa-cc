"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

type Answer = { question_id: string; question: string; answer: string };

type Question = {
  done: boolean;
  question_id?: string;
  question?: string;
  choices?: string[];
  allow_text?: boolean;
  index: number;
  total: number;
};

type Props = {
  companyName: string;
  companySummary?: string;
  offerings?: Array<{ name: string; description?: string; value_prop?: string }>;
  onComplete: (answers: Answer[]) => void;
  onSkipAll?: () => void;
};

const TOTAL = 3;

const STRIP_OTHER_RE = /^(other|or type your own)/i;

export function DiscoveryQA({ companyName, companySummary, offerings, onComplete, onSkipAll }: Props) {
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [current, setCurrent] = useState<Question | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pickedChoice, setPickedChoice] = useState<string | null>(null);
  const [textAnswer, setTextAnswer] = useState("");
  const [showText, setShowText] = useState(false);
  const ctrlRef = useRef<AbortController | null>(null);

  useEffect(() => {
    fetchNext([]);
    return () => { ctrlRef.current?.abort(); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function fetchNext(prior: Answer[]) {
    ctrlRef.current?.abort();
    const ctrl = new AbortController();
    ctrlRef.current = ctrl;
    setLoading(true);
    setError(null);
    setPickedChoice(null);
    setTextAnswer("");
    setShowText(false);
    try {
      const res = await api.discoveryNextQuestion(
        companyName,
        companySummary,
        offerings,
        prior,
        ctrl.signal,
      );
      if (ctrl.signal.aborted) return;
      if (res.done) {
        onComplete(prior);
        return;
      }
      setCurrent(res);
    } catch (e: unknown) {
      if ((e as { name?: string })?.name === "AbortError") return;
      setError("Could not load the next question. You can continue without answering.");
    } finally {
      if (ctrlRef.current === ctrl) setLoading(false);
    }
  }

  function submitAnswer(answerText: string) {
    if (!current || !current.question_id || !current.question) return;
    const trimmed = answerText.trim();
    if (!trimmed) return;
    const next: Answer[] = [...answers, { question_id: current.question_id, question: current.question, answer: trimmed }];
    setAnswers(next);
    setCurrent(null);
    fetchNext(next);
  }

  function skipQuestion() {
    if (!current || !current.question_id || !current.question) return;
    // Push an empty answer that the backend filters out — keeps a record but doesn't block progression
    const next: Answer[] = [...answers, { question_id: current.question_id, question: current.question, answer: "(skipped)" }];
    setAnswers(next);
    setCurrent(null);
    fetchNext(next);
  }

  const indexLabel = current ? `Question ${current.index} of ${current.total}` : `Question ${Math.min(answers.length + 1, TOTAL)} of ${TOTAL}`;

  return (
    <div
      data-testid="discovery-qa"
      style={{
        marginTop: 16,
        padding: 16,
        borderRadius: 12,
        border: "1px solid var(--border)",
        background: "var(--surface, #FFFFFF)",
      }}
    >
      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span
            style={{
              display: "inline-block",
              fontSize: 9,
              fontWeight: 700,
              letterSpacing: 0.6,
              color: "var(--accent)",
              background: "var(--accent-light)",
              padding: "3px 8px",
              borderRadius: 6,
              textTransform: "uppercase",
            }}
          >
            Quick discovery
          </span>
          <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{indexLabel}</span>
        </div>
        {onSkipAll && (
          <button
            type="button"
            onClick={onSkipAll}
            style={{
              fontSize: 11,
              color: "var(--text-muted)",
              background: "transparent",
              border: "none",
              cursor: "pointer",
              textDecoration: "underline",
            }}
          >
            Skip all
          </button>
        )}
      </div>

      {/* Progress segments */}
      <div style={{ display: "flex", gap: 4, marginBottom: 14 }}>
        {Array.from({ length: TOTAL }).map((_, i) => {
          const filled = i < answers.length;
          const active = i === answers.length && !!current;
          return (
            <div
              key={i}
              style={{
                flex: 1,
                height: 3,
                borderRadius: 2,
                background: filled ? "var(--accent)" : active ? "var(--accent-light)" : "var(--border)",
              }}
            />
          );
        })}
      </div>

      {/* Already-answered rows (collapsed) */}
      {answers.length > 0 && (
        <div style={{ marginBottom: 12, display: "flex", flexDirection: "column", gap: 6 }}>
          {answers.map((a, i) => (
            <div
              key={a.question_id + i}
              style={{
                display: "flex",
                gap: 8,
                fontSize: 12,
                padding: "6px 10px",
                background: "var(--bg, #F8F7F2)",
                borderRadius: 6,
              }}
            >
              <span style={{ color: "var(--text-muted)" }}>{i + 1}.</span>
              <span style={{ color: "var(--text-muted)", flex: "0 0 auto" }}>{a.question.slice(0, 40)}{a.question.length > 40 ? "…" : ""}</span>
              <span style={{ color: "var(--text)", marginLeft: "auto", fontWeight: 600 }}>{a.answer}</span>
            </div>
          ))}
        </div>
      )}

      {/* Loading state */}
      {loading && !current && (
        <div style={{ padding: "16px 0", color: "var(--text-muted)", fontSize: 13 }}>
          {answers.length === 0 ? "Generating your first question…" : "Tuning the next question…"}
        </div>
      )}

      {/* Error state */}
      {error && !loading && (
        <div style={{ padding: 12, fontSize: 13, color: "var(--text-muted)" }}>
          {error}
          <button
            type="button"
            onClick={() => onComplete(answers)}
            style={{
              marginLeft: 12,
              fontSize: 12,
              fontWeight: 600,
              color: "var(--accent)",
              background: "var(--accent-light)",
              padding: "3px 10px",
              borderRadius: 10,
              border: "none",
              cursor: "pointer",
            }}
          >
            Continue
          </button>
        </div>
      )}

      {/* Active question */}
      {current && !loading && (
        <div data-testid="discovery-question">
          <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text)", marginBottom: 10 }}>
            {current.question}
          </div>

          {/* Choices */}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 10 }}>
            {(current.choices || [])
              .filter((c) => !STRIP_OTHER_RE.test(c.trim()))
              .map((c) => {
                const picked = pickedChoice === c;
                return (
                  <button
                    key={c}
                    type="button"
                    onClick={() => { setPickedChoice(c); submitAnswer(c); }}
                    style={{
                      fontSize: 12,
                      fontWeight: 500,
                      padding: "6px 12px",
                      borderRadius: 16,
                      cursor: "pointer",
                      border: picked ? "1px solid var(--accent)" : "1px dashed var(--accent)",
                      background: picked ? "var(--accent-light)" : "transparent",
                      color: "var(--accent)",
                    }}
                  >
                    {c}
                  </button>
                );
              })}
            {/* The "Other" pill — opens text input */}
            <button
              type="button"
              onClick={() => setShowText((v) => !v)}
              style={{
                fontSize: 12,
                fontWeight: 500,
                padding: "6px 12px",
                borderRadius: 16,
                cursor: "pointer",
                border: "1px dashed var(--text-muted)",
                background: showText ? "var(--bg, #F8F7F2)" : "transparent",
                color: "var(--text-muted)",
              }}
            >
              Other — I&apos;ll type it
            </button>
          </div>

          {/* Text input (always available, expanded by Other or always-visible toggle) */}
          {(showText || current.allow_text) && (
            <div style={{ display: "flex", gap: 6, marginTop: 6 }}>
              <input
                type="text"
                value={textAnswer}
                onChange={(e) => setTextAnswer(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") { e.preventDefault(); submitAnswer(textAnswer); }
                }}
                placeholder="Type your own answer…"
                style={{
                  flex: 1,
                  padding: "7px 10px",
                  fontSize: 13,
                  borderRadius: 6,
                  border: "1px solid var(--border)",
                  background: "var(--surface, #FFFFFF)",
                  color: "var(--text)",
                  outline: "none",
                }}
              />
              <button
                type="button"
                onClick={() => submitAnswer(textAnswer)}
                disabled={!textAnswer.trim()}
                style={{
                  fontSize: 12,
                  fontWeight: 600,
                  padding: "7px 14px",
                  borderRadius: 6,
                  border: "none",
                  background: textAnswer.trim() ? "var(--accent)" : "var(--border)",
                  color: textAnswer.trim() ? "var(--text-on-accent, #fff)" : "var(--text-muted)",
                  cursor: textAnswer.trim() ? "pointer" : "not-allowed",
                }}
              >
                Submit
              </button>
            </div>
          )}

          {/* Skip this question */}
          <div style={{ marginTop: 10 }}>
            <button
              type="button"
              onClick={skipQuestion}
              style={{
                fontSize: 11,
                color: "var(--text-muted)",
                background: "transparent",
                border: "none",
                cursor: "pointer",
                textDecoration: "underline",
              }}
            >
              Skip this question
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
