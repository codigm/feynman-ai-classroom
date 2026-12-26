"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Sparkles,
} from "lucide-react";
import type { VerifiedTranscript, WordToken } from "@/lib/contracts";

interface SpeechVerificationTickerProps {
  segments: VerifiedTranscript[];
  interimText: string;
  onCorrectWord: (
    targetSeqId: number,
    tokenIndex: number,
    correctedWord: string,
  ) => void;
}

export function SpeechVerificationTicker({
  segments,
  interimText,
  onCorrectWord,
}: SpeechVerificationTickerProps) {
  const [editing, setEditing] = useState<{
    seqId: number;
    token: WordToken;
    draft: string;
  } | null>(null);
  const [showHistory, setShowHistory] = useState(false);

  const latest = segments[segments.length - 1];
  const allUncertainCount = segments.reduce(
    (acc, seg) => acc + seg.uncertain_count,
    0,
  );
  const jargonSet = Array.from(
    new Set(segments.flatMap((seg) => seg.unexplained_jargon)),
  );

  const submitFix = (seqId: number, tokenIndex: number, word: string) => {
    const clean = word.trim();
    if (!clean) return;
    onCorrectWord(seqId, tokenIndex, clean);
    setEditing(null);
  };

  return (
    <div className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-space-3 py-space-2">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-space-2">
        <div className="flex items-center gap-space-2 text-[11px] font-medium">
          {allUncertainCount > 0 ? (
            <span className="inline-flex items-center gap-1 text-[var(--signal-warning)]">
              <AlertTriangle className="h-3.5 w-3.5" />
              Speech Verifier: {allUncertainCount} low-confidence word(s) — click
              to verify
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 text-[var(--signal-verified)]">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Speech Verifier: AI heard you cleanly
            </span>
          )}
        </div>

        {jargonSet.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1">
            <span className="inline-flex items-center gap-1 text-[11px] text-amber-300">
              <Sparkles className="h-3 w-3" />
              Jargon spotted:
            </span>
            {jargonSet.slice(0, 4).map((term) => (
              <span
                key={term}
                className="rounded-[var(--radius-sm)] border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-200"
              >
                {term}
              </span>
            ))}
          </div>
        ) : null}

        {segments.length > 1 ? (
          <button
            type="button"
            onClick={() => setShowHistory((v) => !v)}
            className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-2 py-0.5 text-[10px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            {showHistory ? (
              <ChevronUp className="h-3 w-3" />
            ) : (
              <ChevronDown className="h-3 w-3" />
            )}
            History ({segments.length})
          </button>
        ) : null}
      </div>

      <div className="flex min-h-[28px] flex-wrap items-center gap-x-1.5 gap-y-1 text-sm">
        {!latest && !interimText ? (
          <span className="text-xs text-[var(--text-muted)]">
            Speak or type below — words with confidence &lt; 0.85 highlight in
            amber for 1-click verification.
          </span>
        ) : null}

        {latest?.tokens.map((tok) => {
          const isUncertain = tok.status === "uncertain";
          const isCorrected = tok.status === "corrected";
          return (
            <button
              key={`${latest.seq_id}-${tok.index}`}
              type="button"
              onClick={() =>
                setEditing({
                  seqId: latest.seq_id,
                  token: tok,
                  draft: tok.suggestion ?? tok.text,
                })
              }
              title={`Confidence: ${Math.round(tok.confidence * 100)}%`}
              className={`rounded px-1 py-0.5 text-left transition ${
                isUncertain
                  ? "border-b-2 border-[var(--signal-warning)] bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
                  : isCorrected
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "text-[var(--text-secondary)] hover:bg-[var(--surface-elevated)]"
              }`}
            >
              {tok.text}
            </button>
          );
        })}

        {interimText ? (
          <span className="italic text-[var(--text-muted)]">{interimText}</span>
        ) : null}
      </div>

      {editing ? (
        <div className="mt-space-2 flex flex-wrap items-center gap-space-2 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-space-2 py-1.5 text-xs">
          <span className="text-[var(--text-muted)]">
            Verify &ldquo;{editing.token.text}&rdquo; (
            {Math.round(editing.token.confidence * 100)}%):
          </span>
          {editing.token.suggestion ? (
            <button
              type="button"
              onClick={() =>
                submitFix(
                  editing.seqId,
                  editing.token.index,
                  editing.token.suggestion ?? "",
                )
              }
              className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2 py-0.5 font-medium text-white hover:bg-emerald-500"
            >
              <Check className="h-3 w-3" />
              Use &ldquo;{editing.token.suggestion}&rdquo;
            </button>
          ) : null}
          <input
            type="text"
            value={editing.draft}
            onChange={(e) =>
              setEditing({ ...editing, draft: e.target.value })
            }
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                submitFix(editing.seqId, editing.token.index, editing.draft);
              } else if (e.key === "Escape") {
                setEditing(null);
              }
            }}
            className="w-36 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-xs text-[var(--text-primary)]"
          />
          <button
            type="button"
            onClick={() =>
              submitFix(editing.seqId, editing.token.index, editing.draft)
            }
            className="rounded bg-blue-600 px-2 py-0.5 font-medium text-white hover:bg-blue-500"
          >
            Save
          </button>
          <button
            type="button"
            onClick={() => setEditing(null)}
            className="text-[var(--text-muted)] hover:text-[var(--text-primary)]"
          >
            Cancel
          </button>
        </div>
      ) : null}

      {showHistory && segments.length > 1 ? (
        <ul className="mt-space-2 flex max-h-28 flex-col gap-1 overflow-y-auto border-t border-[var(--border-subtle)] pt-1.5 text-xs text-[var(--text-secondary)]">
          {segments
            .slice(0, -1)
            .reverse()
            .map((seg) => (
              <li key={seg.seq_id} className="truncate">
                <span className="mr-1.5 font-mono text-[10px] text-[var(--text-muted)]">
                  #{seg.seq_id}
                </span>
                {seg.full_text}
              </li>
            ))}
        </ul>
      ) : null}
    </div>
  );
}
