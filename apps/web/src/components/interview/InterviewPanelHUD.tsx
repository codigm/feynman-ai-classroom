"use client";

import {
  Briefcase,
  CheckCircle2,
  Lightbulb,
  Loader2,
  Play,
  SkipForward,
  Volume2,
} from "lucide-react";
import {
  PERSONA_PROFILES,
  type InterviewConfigDto,
  type InterviewStateDto,
} from "@/lib/contracts";

interface InterviewPanelHUDProps {
  config: InterviewConfigDto;
  state: InterviewStateDto;
  busy: boolean;
  onStart: () => void;
  onDoneAnswering: () => void;
  onHint: () => void;
  onSkip: () => void;
  onReplayVoice: () => void;
}

export function InterviewPanelHUD({
  config,
  state,
  busy,
  onStart,
  onDoneAnswering,
  onHint,
  onSkip,
  onReplayVoice,
}: InterviewPanelHUDProps) {
  const activeProfile = PERSONA_PROFILES.find(
    (p) => p.id === state.active_interviewer_id,
  );
  const pipeline = state.rounds_pipeline ?? [];
  const totalPanelists = pipeline.length || state.panel_order?.length || 5;
  const activeRoundNumber = state.round_number ?? state.round_index + 1;

  return (
    <div className="flex flex-col gap-space-3 rounded-[var(--radius-lg)] border border-violet-500/40 bg-[var(--surface-panel)] p-space-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Briefcase className="h-4 w-4 text-violet-400" />
          <span className="text-sm font-semibold text-[var(--text-primary)]">
            {config.company_name} Loop
          </span>
          <span className="rounded-[var(--radius-full)] bg-violet-500/20 px-2 py-0.5 text-[10px] font-semibold uppercase text-violet-200">
            {config.interview_type.replace("_", " ")} · {config.seniority}
          </span>
        </div>
        <span className="text-[11px] font-mono text-[var(--text-muted)]">
          Round {activeRoundNumber}/{totalPanelists} · Hints: {state.hints_used}
        </span>
      </div>

      {/* Strict numbered sequential round pipeline */}
      {pipeline.length > 0 ? (
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-1">
            {pipeline.map((round, idx) => {
              const isCurrent = idx === state.round_index;
              const isDone = idx < state.round_index;
              return (
                <span
                  key={`${round.number}-${round.persona_id}`}
                  title={`Round ${round.number}: ${round.title} — ${round.focus}`}
                  className={`inline-flex items-center gap-1 rounded-[var(--radius-full)] border px-2 py-0.5 text-[10px] transition ${
                    isCurrent
                      ? "border-violet-400 bg-violet-600 font-semibold text-white"
                      : isDone
                        ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-200"
                        : "border-[var(--border-subtle)] bg-[var(--surface-elevated)] text-[var(--text-muted)]"
                  }`}
                >
                  <span className="font-mono">
                    {isDone ? "✓" : round.number}
                  </span>
                  <span className="hidden sm:inline">{round.persona_name}</span>
                </span>
              );
            })}
          </div>
          {state.round_title ? (
            <div className="rounded-[var(--radius-sm)] border border-violet-500/25 bg-violet-500/10 px-2 py-1 text-[11px] text-violet-100">
              <strong>
                Round {activeRoundNumber}: {state.round_title}
              </strong>
              {state.requires_project ? (
                <span className="ml-1.5 rounded bg-emerald-500/25 px-1.5 py-0.5 text-[9px] font-semibold uppercase text-emerald-200">
                  Repo / Code Review
                </span>
              ) : null}
              {state.round_focus ? (
                <span className="block text-[10px] text-violet-200/80">
                  {state.round_focus}
                </span>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {(state.panel_order ?? []).map((pid, idx) => {
            const prof = PERSONA_PROFILES.find((p) => p.id === pid);
            const isActive = idx === state.round_index;
            return (
              <span
                key={`${pid}-${idx}`}
                className={`inline-flex items-center gap-1.5 rounded-[var(--radius-full)] border px-2 py-0.5 text-[11px] transition ${
                  isActive
                    ? "border-violet-400 bg-violet-600/30 font-semibold text-white"
                    : "border-[var(--border-subtle)] bg-[var(--surface-elevated)] text-[var(--text-muted)]"
                }`}
              >
                <span
                  className="h-1.5 w-1.5 rounded-full"
                  style={{ backgroundColor: prof?.hex ?? "#8b5cf6" }}
                />
                {idx + 1}. {prof?.name ?? pid}
              </span>
            );
          })}
        </div>
      )}

      {/* Active interviewer spotlight */}
      <div className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span
              className="flex h-7 w-7 items-center justify-center rounded-full text-xs font-bold text-white"
              style={{ backgroundColor: activeProfile?.hex ?? "#7c3aed" }}
            >
              {(state.active_interviewer_name || "S").slice(0, 1)}
            </span>
            <div>
              <p className="text-xs font-semibold text-[var(--text-primary)]">
                {state.active_interviewer_name} ·{" "}
                <span className="text-violet-300">
                  {state.active_interviewer_role}
                </span>
              </p>
              {state.last_signal ? (
                <p className="text-[10px] text-[var(--text-muted)]">
                  Testing: {state.last_signal}
                </p>
              ) : null}
            </div>
          </div>

          {state.active_question ? (
            <button
              type="button"
              onClick={onReplayVoice}
              title="Replay interviewer question audio"
              className="rounded p-1.5 text-[var(--text-secondary)] hover:bg-violet-500/20 hover:text-violet-200"
            >
              <Volume2 className="h-4 w-4" />
            </button>
          ) : null}
        </div>

        {state.last_bridge ? (
          <p className="mt-2 text-[11px] italic text-violet-300/90">
            {state.last_bridge}
          </p>
        ) : null}

        {state.active_question ? (
          <p className="mt-2 text-sm leading-relaxed text-[var(--text-primary)]">
            &ldquo;{state.active_question}&rdquo;
          </p>
        ) : (
          <p className="mt-2 text-xs text-[var(--text-muted)]">
            Click <strong>Start Interview</strong> when ready. Speak aloud,
            sketch on the Whiteboard, or write pseudocode/STAR bullets in
            Notes—then click <strong>Done Answering</strong>.
          </p>
        )}

        {state.followups_used > 0 || state.max_followups > 0 ? (
          <p className="mt-2 text-[10px] text-[var(--text-muted)]">
            Follow-up probes on this panelist: {state.followups_used}/
            {state.max_followups} · Turns completed: {state.turns_completed}
          </p>
        ) : null}

        {state.citation_ids?.length ? (
          <div className="mt-2 flex flex-wrap gap-1">
            {state.citation_ids.map((cid) => (
              <span
                key={cid}
                className="rounded bg-emerald-500/20 px-1.5 py-0.5 font-mono text-[10px] text-emerald-200"
              >
                ref:{cid.slice(0, 12)}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      {config.feedback_style === "coach" && state.last_feedback ? (
        <div className="rounded-[var(--radius-md)] border border-emerald-500/40 bg-emerald-500/10 px-space-3 py-space-2 text-xs text-emerald-200">
          <strong>Coach tip:</strong> {state.last_feedback}
        </div>
      ) : null}

      {state.last_hint ? (
        <div className="rounded-[var(--radius-md)] border border-amber-500/40 bg-amber-500/10 px-space-3 py-space-2 text-xs text-amber-200">
          <strong>Hint:</strong> {state.last_hint}
        </div>
      ) : null}

      {/* Turn controls */}
      {!state.started ? (
        <button
          type="button"
          disabled={busy}
          onClick={onStart}
          className="inline-flex w-full items-center justify-center gap-2 rounded-[var(--radius-md)] bg-violet-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-violet-500 disabled:opacity-60"
        >
          {busy ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Play className="h-4 w-4" />
          )}
          {busy ? "Preparing Question..." : "Start Interview"}
        </button>
      ) : (
        <div className="flex flex-col gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={onDoneAnswering}
            className="inline-flex w-full items-center justify-center gap-2 rounded-[var(--radius-md)] bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-60"
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )}
            {busy ? "Panel Evaluating..." : "Done Answering"}
          </button>

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={onHint}
              className="inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-md)] border border-amber-500/40 bg-amber-500/10 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-500/20 disabled:opacity-50"
            >
              <Lightbulb className="h-3.5 w-3.5" />
              Ask for Hint
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={onSkip}
              className="inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] disabled:opacity-50"
            >
              <SkipForward className="h-3.5 w-3.5" />
              Next Interviewer
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
