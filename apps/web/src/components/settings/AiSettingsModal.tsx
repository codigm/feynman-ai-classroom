"use client";

import { useState } from "react";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  ShieldCheck,
  Trash2,
  X,
  XCircle,
} from "lucide-react";
import { testAiConnection } from "@/lib/api";
import {
  AI_PROVIDER_OPTIONS,
  clearAiSettings,
  DEFAULT_AI_SETTINGS,
  saveAiSettings,
  type AiProviderId,
  type AiSettings,
} from "@/lib/aiSettings";
import type { DevIdentity } from "@/lib/contracts";

interface AiSettingsModalProps {
  identity: DevIdentity;
  initialSettings: AiSettings;
  onClose: () => void;
  onChange: (next: AiSettings) => void;
}

export function AiSettingsModal({
  identity,
  initialSettings,
  onClose,
  onChange,
}: AiSettingsModalProps) {
  const [draft, setDraft] = useState<AiSettings>(initialSettings);
  const [showKey, setShowKey] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  const activeOption =
    AI_PROVIDER_OPTIONS.find((opt) => opt.id === draft.provider) ??
    AI_PROVIDER_OPTIONS[0];

  const handleProviderChange = (provider: AiProviderId) => {
    const opt = AI_PROVIDER_OPTIONS.find((item) => item.id === provider);
    setTestResult(null);
    setDraft({
      provider,
      apiKey: provider === "default" ? "" : draft.apiKey,
      model: opt?.defaultModel ?? "",
      baseUrl: provider === "custom" ? draft.baseUrl : "",
    });
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await testAiConnection(identity, draft);
      if (res.ok) {
        setTestResult({
          ok: true,
          message: `Connected to ${res.provider} (${res.model}) in ${res.latency_ms} ms.`,
        });
      } else {
        setTestResult({
          ok: false,
          message: res.error || "Connection test failed.",
        });
      }
    } catch (err) {
      setTestResult({
        ok: false,
        message: err instanceof Error ? err.message : "Connection test failed.",
      });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = () => {
    saveAiSettings(draft);
    onChange(draft);
    onClose();
  };

  const handleReset = () => {
    clearAiSettings();
    setDraft(DEFAULT_AI_SETTINGS);
    onChange(DEFAULT_AI_SETTINGS);
    setTestResult(null);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="AI Provider Settings"
    >
      <div className="w-full max-w-lg rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-6 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-blue-400" />
            <h2 className="text-base font-semibold">Bring Your Own AI</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close AI settings"
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--surface-elevated)] hover:text-[var(--text-primary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mb-4 flex items-start gap-2 rounded-[var(--radius-md)] border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
          <span>
            Your API key is stored <strong>only in your browser</strong>, sent
            per request over HTTPS, scrubbed from error logs, and never saved in
            our database.
          </span>
        </div>

        <div className="flex flex-col gap-3">
          <div>
            <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
              AI Provider
            </label>
            <select
              value={draft.provider}
              onChange={(e) =>
                handleProviderChange(e.target.value as AiProviderId)
              }
              className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
            >
              {AI_PROVIDER_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
            <p className="mt-1 text-[11px] text-[var(--text-muted)]">
              {activeOption.note}
            </p>
          </div>

          {draft.provider === "default" ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-md)] border border-blue-500/30 bg-blue-500/10 p-3 text-xs text-blue-100">
              <span>
                Want to paste your own free key? Pick{" "}
                <strong>Google Gemini</strong> or <strong>Groq</strong> in the
                dropdown above to reveal the API Key box.
              </span>
              <button
                type="button"
                onClick={() => handleProviderChange("gemini")}
                className="rounded-[var(--radius-sm)] bg-blue-600 px-3 py-1 text-xs font-semibold text-white hover:bg-blue-500"
              >
                Use My Gemini Key
              </button>
            </div>
          ) : (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  API Key{" "}
                  {draft.provider === "custom" ? "(optional for local Ollama)" : ""}
                </label>
                <div className="relative">
                  <input
                    type={showKey ? "text" : "password"}
                    value={draft.apiKey}
                    onChange={(e) => {
                      setTestResult(null);
                      setDraft((prev) => ({ ...prev, apiKey: e.target.value }));
                    }}
                    placeholder={activeOption.placeholderKey}
                    autoComplete="off"
                    className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 pr-10 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                  />
                  <button
                    type="button"
                    onClick={() => setShowKey((prev) => !prev)}
                    aria-label={showKey ? "Hide API key" : "Show API key"}
                    className="absolute right-2.5 top-2.5 text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  >
                    {showKey ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Model Name
                </label>
                <input
                  type="text"
                  value={draft.model}
                  onChange={(e) => {
                    setTestResult(null);
                    setDraft((prev) => ({ ...prev, model: e.target.value }));
                  }}
                  placeholder={activeOption.defaultModel}
                  className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                />
              </div>

              {activeOption.needsBaseUrl ? (
                <div>
                  <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                    OpenAI-Compatible Base URL
                  </label>
                  <input
                    type="url"
                    value={draft.baseUrl}
                    onChange={(e) => {
                      setTestResult(null);
                      setDraft((prev) => ({
                        ...prev,
                        baseUrl: e.target.value,
                      }));
                    }}
                    placeholder="https://api.example.com/v1 or http://localhost:11434/v1"
                    className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                  />
                </div>
              ) : null}
            </>
          )}

          {testResult ? (
            <div
              className={`flex items-start gap-2 rounded-[var(--radius-md)] border p-2.5 text-xs ${
                testResult.ok
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                  : "border-rose-500/40 bg-rose-500/10 text-rose-200"
              }`}
            >
              {testResult.ok ? (
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              ) : (
                <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
              )}
              <span>{testResult.message}</span>
            </div>
          ) : null}
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-4">
          <button
            type="button"
            onClick={handleReset}
            className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] px-3 py-1.5 text-xs text-[var(--text-muted)] hover:border-rose-500/50 hover:text-rose-300"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Use Server Default
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={testing}
              onClick={handleTest}
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs font-medium hover:border-blue-500/60 disabled:opacity-60"
            >
              {testing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : null}
              Test Connection
            </button>
            <button
              type="button"
              onClick={handleSave}
              className="rounded-[var(--radius-md)] bg-blue-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-blue-500"
            >
              Save
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
