"use client";

import { Check, CheckCircle2, Clock, Hand, Loader2, Sparkles } from "lucide-react";
import type { ActiveQuestion } from "@/hooks/useSessionSocket";
import type { PacingMode, RaisedHandItem } from "@/lib/contracts";

interface HandRaiseHUDProps {
  raisedHands: RaisedHandItem[];
  activeQuestion: ActiveQuestion | null;
  totalStudents?: number;
  checkingClass?: boolean;
  classCheckNote?: string | null;
  autoCheckBoard?: boolean;
  listeningRemainingSec?: number;
  pacingMode?: PacingMode;
  onChangePacingMode?: (mode: PacingMode) => void;
  onToggleAutoCheck?: () => void;
  onGrantFloor: (actorId: string) => void;
  onMarkAnswered: (actorId: string) => void;
  onAskClass: () => void;
}

const PACING_OPTIONS: Array<{ value: PacingMode; label: string; title: string }> = [
  { value: "quiet", label: "Quiet", title: "90s gap · 2m cooldown · max 2 hands" },
  { value: "balanced", label: "Balanced", title: "45s gap · 90s cooldown · max 2 hands" },
  { value: "active", label: "Active", title: "15s gap · 45s cooldown · max 3 hands" },
  { value: "manual", label: "Manual", title: "Only ask when you click Check Class" },
];

function formatCountdown(seconds: number): string {
  const clamped = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export function HandRaiseHUD({
  raisedHands,
  activeQuestion,
  totalStudents = 5,
  checkingClass = false,
  classCheckNote = null,
  autoCheckBoard = false,
  listeningRemainingSec = 0,
  pacingMode = "quiet",
  onChangePacingMode,
  onToggleAutoCheck,
  onGrantFloor,
  onMarkAnswered,
  onAskClass,
}: HandRaiseHUDProps) {
  return (
    <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-3">
      <div className="flex flex-wrap items-center justify-between gap-space-2">
        <div className="flex items-center gap-space-2">
          <Hand
            className="h-4 w-4"
            style={{
              color:
                raisedHands.length > 0
                  ? "var(--signal-hand-active)"
                  : "var(--text-muted)",
            }}
          />
          <span className="text-sm font-semibold">
            {raisedHands.length}/{totalStudents} Hands Raised
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          {onToggleAutoCheck ? (
            <button
              type="button"
              onClick={onToggleAutoCheck}
              className={`rounded-[var(--radius-sm)] border px-2 py-1 text-[10px] font-medium transition ${
                autoCheckBoard
                  ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                  : "border-[var(--border-subtle)] bg-[var(--surface-elevated)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              }`}
              title="Automatically ask AI students to react after whiteboard updates"
            >
              Auto Board: {autoCheckBoard ? "ON" : "OFF"}
            </button>
          ) : null}

          <button
            type="button"
            disabled={checkingClass}
            onClick={onAskClass}
            className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-blue-500/40 bg-blue-600/20 px-2 py-1 text-[11px] font-medium text-blue-200 hover:bg-blue-600/30 disabled:cursor-wait disabled:opacity-60"
            title="Ask the 5 AI students if anything on the board or transcript is unclear"
          >
            {checkingClass ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : (
              <Sparkles className="h-3 w-3" />
            )}
            {checkingClass ? "Checking..." : "Check Class"}
          </button>
        </div>
      </div>

      {onChangePacingMode ? (
        <div className="mt-space-2 flex flex-wrap items-center justify-between gap-1.5 border-t border-[var(--border-subtle)] pt-space-2">
          <span className="text-[10px] font-medium text-[var(--text-muted)]">
            AI Pacing:
          </span>
          <div className="flex flex-wrap items-center gap-1">
            {PACING_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                title={opt.title}
                onClick={() => onChangePacingMode(opt.value)}
                className={`rounded-[var(--radius-sm)] border px-2 py-0.5 text-[10px] font-semibold transition ${
                  pacingMode === opt.value
                    ? "border-blue-400 bg-blue-600 text-white shadow-sm"
                    : "border-[var(--border-subtle)] bg-[var(--surface-elevated)] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {listeningRemainingSec > 0 ? (
        <div className="mt-space-2 flex items-center gap-1.5 rounded-[var(--radius-sm)] border border-indigo-500/35 bg-indigo-500/10 px-2 py-1 text-[11px] text-indigo-200">
          <Clock className="h-3.5 w-3.5 shrink-0 text-indigo-300" />
          <span>
            Listening mode ·{" "}
            <strong className="font-mono">
              {formatCountdown(listeningRemainingSec)}
            </strong>{" "}
            before AI asks automatically (or click Check Class anytime).
          </span>
        </div>
      ) : null}

      {activeQuestion ? (
        <div className="mt-space-2 rounded-[var(--radius-md)] border border-blue-500/40 bg-blue-500/10 p-space-2">
          <div className="flex items-center justify-between gap-space-2">
            <span className="text-xs font-semibold capitalize text-blue-300">
              {activeQuestion.actorId} is speaking
            </span>
            <button
              type="button"
              onClick={() => onMarkAnswered(activeQuestion.actorId)}
              className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] bg-emerald-600 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-emerald-500"
            >
              <Check className="h-3 w-3" />
              Mark Answered
            </button>
          </div>
          <p className="mt-1 text-xs text-[var(--text-primary)]">
            &ldquo;{activeQuestion.questionText}&rdquo;
          </p>
          {activeQuestion.citationIds.length > 0 ? (
            <div className="mt-1 flex flex-wrap gap-1">
              {activeQuestion.citationIds.map((cid) => (
                <span
                  key={cid}
                  className="rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[10px] text-emerald-200"
                >
                  ref:{cid.slice(0, 12)}
                </span>
              ))}
            </div>
          ) : null}
          {activeQuestion.triggerReason ? (
            <p className="mt-1 text-[10px] text-[var(--text-muted)]">
              Signal: {activeQuestion.triggerReason}
            </p>
          ) : null}
        </div>
      ) : null}

      {raisedHands.length === 0 ? (
        <div className="mt-space-2 flex items-center gap-space-2 text-xs text-[var(--text-secondary)]">
          <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--signal-verified)]" />
          <span>
            {checkingClass
              ? "Asking AI students to review your latest explanation..."
              : classCheckNote ?? "All students are following along."}
          </span>
        </div>
      ) : (
        <ul className="mt-space-2 flex flex-col gap-space-2">
          {raisedHands.map((hand) => (
            <li
              key={hand.actor_id}
              className="flex items-center justify-between gap-space-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-space-3 py-space-2"
            >
              <div className="min-w-0">
                <span className="text-xs font-semibold capitalize text-[var(--text-primary)]">
                  {hand.actor_id}
                </span>
                {hand.question_preview ? (
                  <p className="truncate text-xs text-[var(--text-secondary)]">
                    {hand.question_preview}
                  </p>
                ) : null}
              </div>
              <button
                type="button"
                onClick={() => onGrantFloor(hand.actor_id)}
                className="shrink-0 rounded-[var(--radius-sm)] bg-[var(--signal-hand-active)] px-2 py-1 text-xs font-medium text-white hover:brightness-110"
              >
                Speak
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
