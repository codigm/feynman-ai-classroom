"use client";

import { useState } from "react";
import {
  FlaskConical,
  MessageSquare,
  Mic,
  MicOff,
  Radio,
  Send,
  Volume2,
  VolumeX,
} from "lucide-react";

interface VoiceControlsBarProps {
  micActive: boolean;
  ttsEnabled: boolean;
  voiceMode: "livekit" | "browser_fallback";
  sttSource?: "browser" | "gemini_fallback";
  audioLevel: number;
  voiceError: string | null;
  onToggleMic: () => void;
  onToggleTts: () => void;
  onSendTextExplanation: (text: string) => void;
  onSimulateSttDrift: () => void;
}

export function VoiceControlsBar({
  micActive,
  ttsEnabled,
  voiceMode,
  sttSource = "browser",
  audioLevel,
  voiceError,
  onToggleMic,
  onToggleTts,
  onSendTextExplanation,
  onSimulateSttDrift,
}: VoiceControlsBarProps) {
  const [textInput, setTextInput] = useState("");

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = textInput.trim();
    if (!clean) return;
    onSendTextExplanation(clean);
    setTextInput("");
  };

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-space-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-2">
        <button
          type="button"
          onClick={onToggleMic}
          className={`inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] px-3 py-1.5 text-xs font-semibold text-white transition ${
            micActive
              ? "bg-rose-600 hover:bg-rose-500"
              : "bg-[var(--surface-elevated)] hover:brightness-110"
          }`}
        >
          {micActive ? (
            <Mic className="h-3.5 w-3.5" />
          ) : (
            <MicOff className="h-3.5 w-3.5" />
          )}
          {micActive ? "Mic Live" : "Start Voice"}
        </button>

        {micActive ? (
          <div
            className="h-2 w-16 overflow-hidden rounded-full bg-[var(--bg-canvas)]"
            title={`Mic level ${audioLevel}%`}
          >
            <div
              className="h-full bg-emerald-400 transition-all duration-75"
              style={{ width: `${audioLevel}%` }}
            />
          </div>
        ) : null}

        <button
          type="button"
          onClick={onToggleTts}
          className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          title="Toggle AI student voice playback"
        >
          {ttsEnabled ? (
            <Volume2 className="h-3.5 w-3.5 text-emerald-400" />
          ) : (
            <VolumeX className="h-3.5 w-3.5 text-[var(--text-muted)]" />
          )}
          AI Audio
        </button>

        <span className="inline-flex items-center gap-1 rounded-[var(--radius-full)] bg-[var(--surface-elevated)] px-2 py-1 text-[10px] text-[var(--text-muted)]">
          <Radio className="h-3 w-3 text-sky-400" />
          {voiceMode === "livekit"
            ? sttSource === "gemini_fallback"
              ? "LiveKit + Gemini STT"
              : "LiveKit WebRTC"
            : sttSource === "gemini_fallback"
              ? "Gemini Voice STT"
              : "Browser STT"}
        </span>

        <form onSubmit={handleSubmit} className="flex min-w-[200px] flex-1 items-center gap-space-2">
          <MessageSquare className="ml-1 h-4 w-4 shrink-0 text-[var(--text-muted)]" />
          <input
            type="text"
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            placeholder="Or type an explanation directly..."
            className="min-w-0 flex-1 bg-transparent px-1 py-1 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
          />
          <button
            type="submit"
            disabled={!textInput.trim()}
            className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-40"
          >
            <Send className="h-3.5 w-3.5" />
            Explain
          </button>
        </form>

        <button
          type="button"
          onClick={onSimulateSttDrift}
          className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-2 py-1.5 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          title="Send a sample STT segment with low-confidence word to test inline verification"
        >
          <FlaskConical className="h-3 w-3 text-amber-400" />
          Test STT Drift
        </button>
      </div>

      {voiceError ? (
        <p className="px-1 text-xs text-rose-300">{voiceError}</p>
      ) : null}
    </div>
  );
}
