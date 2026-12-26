"use client";

import { Check, Hand, Mic, Sparkles, Volume2, VolumeX } from "lucide-react";
import type { PersonaProfile, PersonaState } from "@/lib/contracts";

interface StudentAvatarProps {
  profile: PersonaProfile;
  status: PersonaState;
  questionPreview?: string;
  speakingQuestion?: string;
  onGrantFloor?: (personaId: string) => void;
  onMarkAnswered?: (personaId: string) => void;
  onToggleMute?: (personaId: string, muted: boolean) => void;
}

const STATE_LABELS: Record<PersonaState, string> = {
  idle: "Attentive",
  listening: "Listening",
  drafting: "Thinking...",
  hand_raised: "Hand Raised",
  speaking: "Speaking",
  cooldown: "Digesting",
  disabled: "Muted",
};

export function StudentAvatar({
  profile,
  status,
  questionPreview,
  speakingQuestion,
  onGrantFloor,
  onMarkAnswered,
  onToggleMute,
}: StudentAvatarProps) {
  const isHandRaised = status === "hand_raised";
  const isSpeaking = status === "speaking";
  const isDisabled = status === "disabled";

  return (
    <div
      className={`rounded-[var(--radius-lg)] border p-space-3 transition-all ${
        isDisabled ? "opacity-45" : "opacity-100"
      }`}
      style={{
        backgroundColor: "var(--surface-panel)",
        borderColor: isHandRaised
          ? "var(--signal-hand-active)"
          : isSpeaking
            ? profile.colorVar
            : "var(--border-subtle)",
        boxShadow: isHandRaised
          ? "0 0 0 1px var(--signal-hand-active)"
          : undefined,
      }}
    >
      <div className="flex items-start justify-between gap-space-2">
        <div className="flex items-center gap-space-2">
          <div
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold text-white"
            style={{ backgroundColor: profile.hex }}
          >
            {profile.name[0]}
          </div>
          <div>
            <div className="flex items-center gap-space-2">
              <span className="text-sm font-semibold text-[var(--text-primary)]">
                {profile.name}
              </span>
              <span className="rounded-[var(--radius-sm)] bg-[var(--surface-elevated)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-secondary)]">
                {profile.archetype}
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)]">{profile.focus}</p>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          {isHandRaised ? (
            <button
              type="button"
              onClick={() => onGrantFloor?.(profile.id)}
              className="inline-flex items-center gap-1 rounded-[var(--radius-full)] bg-[var(--signal-hand-active)] px-2.5 py-1 text-xs font-semibold text-white transition hover:brightness-110"
              title="Click to let student speak"
            >
              <Hand className="h-3.5 w-3.5" />
              Call on
            </button>
          ) : isSpeaking ? (
            <button
              type="button"
              onClick={() => onMarkAnswered?.(profile.id)}
              className="inline-flex items-center gap-1 rounded-[var(--radius-full)] bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white transition hover:bg-emerald-500"
              title="Mark question resolved"
            >
              <Check className="h-3.5 w-3.5" />
              Answered
            </button>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-[var(--radius-full)] bg-[var(--surface-elevated)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)]">
              {status === "drafting" ? (
                <Sparkles className="h-3 w-3 text-amber-400" />
              ) : status === "listening" ? (
                <Mic className="h-3 w-3 text-sky-400" />
              ) : null}
              {STATE_LABELS[status]}
            </span>
          )}

          {onToggleMute ? (
            <button
              type="button"
              onClick={() => onToggleMute(profile.id, !isDisabled)}
              className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--surface-elevated)] hover:text-[var(--text-primary)]"
              title={isDisabled ? `Unmute ${profile.name}` : `Mute ${profile.name}`}
            >
              {isDisabled ? (
                <VolumeX className="h-3.5 w-3.5" />
              ) : (
                <Volume2 className="h-3.5 w-3.5" />
              )}
            </button>
          ) : null}
        </div>
      </div>

      {isSpeaking && speakingQuestion ? (
        <div className="mt-space-2 rounded-[var(--radius-md)] border border-blue-500/40 bg-blue-500/10 p-space-2 text-xs text-[var(--text-primary)]">
          &ldquo;{speakingQuestion}&rdquo;
        </div>
      ) : isHandRaised && questionPreview ? (
        <div className="mt-space-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-2 text-xs text-[var(--text-secondary)]">
          {questionPreview}
        </div>
      ) : null}
    </div>
  );
}
