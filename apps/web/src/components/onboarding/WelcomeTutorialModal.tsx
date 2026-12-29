"use client";

import { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Briefcase,
  CheckCircle2,
  ExternalLink,
  HelpCircle,
  KeyRound,
  Sparkles,
  Users,
  X,
} from "lucide-react";

const TUTORIAL_STORAGE_KEY = "feynman_tutorial_seen_v1";

export function hasSeenTutorial(): boolean {
  if (typeof window === "undefined") return true;
  try {
    return window.localStorage.getItem(TUTORIAL_STORAGE_KEY) === "1";
  } catch {
    return true;
  }
}

export function markTutorialSeen(): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(TUTORIAL_STORAGE_KEY, "1");
  } catch {
    // Ignore storage errors
  }
}

interface WelcomeTutorialModalProps {
  onClose: () => void;
  onOpenAiSettings: () => void;
}

const STEPS = [
  { id: 0, label: "1. AI Setup", icon: KeyRound },
  { id: 1, label: "2. Classroom", icon: BookOpen },
  { id: 2, label: "3. Interview", icon: Briefcase },
  { id: 3, label: "4. Friends & Tips", icon: Users },
] as const;

export function WelcomeTutorialModal({
  onClose,
  onOpenAiSettings,
}: WelcomeTutorialModalProps) {
  const [step, setStep] = useState<number>(0);

  const handleFinish = () => {
    markTutorialSeen();
    onClose();
  };

  const handleJumpToAi = () => {
    markTutorialSeen();
    onClose();
    onOpenAiSettings();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Feynman AI Classroom Quick Tutorial"
    >
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-4">
          <div className="flex items-center gap-2">
            <Sparkles className="h-5 w-5 text-blue-400" />
            <div>
              <h2 className="text-base font-semibold">
                Quick Start Guide — Feynman AI Classroom
              </h2>
              <p className="text-[11px] text-[var(--text-muted)]">
                Learn faster by teaching, or practice realistic company mock
                interviews.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleFinish}
            aria-label="Close tutorial"
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--surface-elevated)] hover:text-[var(--text-primary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Step tabs */}
        <div className="grid grid-cols-2 gap-1 border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)]/60 p-2 sm:grid-cols-4">
          {STEPS.map((item) => {
            const Icon = item.icon;
            const active = step === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setStep(item.id)}
                className={`inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-sm)] px-2.5 py-2 text-xs font-medium transition ${
                  active
                    ? "bg-blue-600 text-white"
                    : "text-[var(--text-secondary)] hover:bg-[var(--surface-elevated)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Icon className="h-3.5 w-3.5 shrink-0" />
                {item.label}
              </button>
            );
          })}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 text-sm leading-relaxed text-[var(--text-secondary)]">
          {step === 0 ? (
            <div className="space-y-4">
              <div className="rounded-[var(--radius-md)] border border-blue-500/30 bg-blue-500/10 p-3.5 text-xs text-blue-100">
                <strong className="text-white">No login needed!</strong> Each
                browser automatically gets a private{" "}
                <strong>Guest Workspace</strong>. Just add your own free AI key
                once — it stays <strong>only inside your browser</strong> and is
                never saved on our server.
              </div>

              <ol className="space-y-2.5 text-xs sm:text-sm">
                <li className="flex gap-2.5">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[11px] font-bold text-white">
                    1
                  </span>
                  <div>
                    Get a free API key from{" "}
                    <a
                      href="https://aistudio.google.com/apikey"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-blue-400 underline hover:text-blue-300"
                    >
                      Google AI Studio (Gemini — best!)
                      <ExternalLink className="h-3 w-3" />
                    </a>{" "}
                    or{" "}
                    <a
                      href="https://console.groq.com/keys"
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-emerald-400 underline hover:text-emerald-300"
                    >
                      Groq (fast &amp; free)
                      <ExternalLink className="h-3 w-3" />
                    </a>
                    .
                  </div>
                </li>
                <li className="flex gap-2.5">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[11px] font-bold text-white">
                    2
                  </span>
                  <div>
                    Click <strong>AI Settings</strong> in the top bar → switch
                    the dropdown from <em>Server Default</em> to{" "}
                    <strong>Google Gemini (Full Parity)</strong> or{" "}
                    <strong>Groq</strong>.
                  </div>
                </li>
                <li className="flex gap-2.5">
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[11px] font-bold text-white">
                    3
                  </span>
                  <div>
                    Paste your key in the <strong>API Key</strong> box that
                    appears → click <strong>Test Connection</strong> → click{" "}
                    <strong>Save</strong>.
                  </div>
                </li>
              </ol>

              <button
                type="button"
                onClick={handleJumpToAi}
                className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-500"
              >
                <KeyRound className="h-3.5 w-3.5" />
                Open AI Settings Now
              </button>
            </div>
          ) : null}

          {step === 1 ? (
            <div className="space-y-3 text-xs sm:text-sm">
              <p className="font-semibold text-[var(--text-primary)]">
                Classroom Mode — Master Anything by Teaching It
              </p>
              <p>
                Explain a topic aloud (or in Markdown <strong>Notes</strong>)
                while <strong>5 AI students</strong> (Priya, Marcus, Jamie, Ash,
                and Sam) listen, check your diagrams, and ask tough questions
                where your explanation has gaps.
              </p>
              <ul className="space-y-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-xs">
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                  <span>
                    <strong>Launch:</strong> Enter a topic, pick a level
                    (Beginner / Undergrad / Senior), and hit{" "}
                    <strong>Enter Whiteboard Room</strong>.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                  <span>
                    <strong>Add Context (Optional):</strong> Open{" "}
                    <strong>MCP Context &amp; Docs</strong> to upload PDFs,
                    Markdown notes, or paste a public web link.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                  <span>
                    <strong>Teach:</strong> Draw on the{" "}
                    <strong>Whiteboard</strong>, write in{" "}
                    <strong>Notes</strong>, or click <strong>Start Voice</strong>
                    . Use <strong>Quiet / Balanced / Active / Manual</strong> to
                    control how often AI interrupts (first 1 min stays quiet!).
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                  <span>
                    <strong>Quiz &amp; Report:</strong> Click{" "}
                    <strong>Check Class</strong> to trigger hands,{" "}
                    <strong>Speak</strong> to hear questions aloud, and{" "}
                    <strong>End &amp; Evaluate</strong> for a graded Mastery
                    Report + downloadable PDF.
                  </span>
                </li>
              </ul>
            </div>
          ) : null}

          {step === 2 ? (
            <div className="space-y-3 text-xs sm:text-sm">
              <p className="font-semibold text-[var(--text-primary)]">
                Interview Mode — Realistic Numbered Panel Interviews
              </p>
              <p>
                Those same 5 personas flip into a{" "}
                <strong>company-calibrated hiring panel</strong> tailored to
                Google, Meta, Amazon, Netflix, Infosys, Deloitte, Microsoft,
                Apple, or Custom roles.
              </p>
              <ul className="space-y-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-xs">
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-400" />
                  <span>
                    <strong>Switch Mode:</strong> Click{" "}
                    <strong>Interview</strong> at the top of the Lobby card.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-400" />
                  <span>
                    <strong>Upload Real Context:</strong> Add your Resume, a Job
                    Description (text or URL), and optionally a{" "}
                    <strong>public GitHub repo</strong>,{" "}
                    <strong>.zip project</strong>, or{" "}
                    <strong>screenshot</strong> — secrets &amp;{" "}
                    <code>.env</code> files are automatically skipped.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-400" />
                  <span>
                    <strong>Practice:</strong> Hit{" "}
                    <strong>Start Interview</strong> → speak, write pseudocode
                    in <strong>Notes</strong>, or sketch system design on the{" "}
                    <strong>Whiteboard</strong> → click{" "}
                    <strong>Done Answering</strong> when ready (use{" "}
                    <em>Coach</em> mode for instant tips!).
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-400" />
                  <span>
                    <strong>Debrief:</strong> Hit{" "}
                    <strong>End &amp; Evaluate</strong> for a Hiring Committee
                    scorecard, per-panelist votes, Resume ↔ JD gaps, and
                    upgraded answers.
                  </span>
                </li>
              </ul>
            </div>
          ) : null}

          {step === 3 ? (
            <div className="space-y-3 text-xs sm:text-sm">
              <p className="font-semibold text-[var(--text-primary)]">
                Studying With Friends &amp; Helpful Tips
              </p>
              <ul className="space-y-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-xs">
                <li className="flex items-start gap-2">
                  <Users className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                  <span>
                    <strong>Live Multiplayer:</strong> Toggle{" "}
                    <em>Public Hybrid Room</em> when launching, then share the{" "}
                    <strong>8-char Invite Code</strong>. Friends join live and
                    you can pass the <strong>Presenter Baton</strong> to take
                    turns teaching!
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-400" />
                  <span>
                    <strong>First Load Delay:</strong> If nobody used the site
                    for ~15 min, the free server wakes up in{" "}
                    <strong>~30–50 seconds</strong> — just give it a moment and
                    refresh.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                  <span>
                    <strong>Phones &amp; Tablets:</strong> Voice, Notes,
                    Interview Mode, and Reports work smoothly on mobile! On
                    iPhone Safari, tap <strong>Start Voice</strong> /{" "}
                    <strong>Speak</strong> once to unlock audio. For drawing,
                    landscape or laptop feels best.
                  </span>
                </li>
                <li className="flex items-start gap-2">
                  <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-purple-400" />
                  <span>
                    <strong>Clean History:</strong> Delete any finished room
                    from the Lobby using the trash icon anytime. You can reopen
                    this guide anytime with <strong>Guide</strong> in the top
                    bar.
                  </span>
                </li>
              </ul>
            </div>
          ) : null}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-[var(--border-subtle)] bg-[var(--bg-canvas)]/40 px-5 py-3">
          <button
            type="button"
            disabled={step === 0}
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            className="inline-flex items-center gap-1 rounded-[var(--radius-md)] border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] disabled:opacity-40"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back
          </button>

          <span className="text-[11px] text-[var(--text-muted)]">
            Step {step + 1} of {STEPS.length}
          </span>

          {step < STEPS.length - 1 ? (
            <button
              type="button"
              onClick={() => setStep((s) => Math.min(STEPS.length - 1, s + 1))}
              className="inline-flex items-center gap-1 rounded-[var(--radius-md)] bg-blue-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-blue-500"
            >
              Next
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleFinish}
              className="inline-flex items-center gap-1 rounded-[var(--radius-md)] bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              Got it, Let&apos;s Start!
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
