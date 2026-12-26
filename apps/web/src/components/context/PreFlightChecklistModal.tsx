"use client";

import { useEffect, useState } from "react";
import {
  BookCheck,
  CheckCircle2,
  FileText,
  HelpCircle,
  Link2,
  Plus,
  Upload,
  X,
} from "lucide-react";
import {
  addContextUrl,
  dropMidSessionNote,
  submitPreflightChecklist,
  uploadContextDocument,
} from "@/lib/api";
import type { ContextStateDto, DevIdentity } from "@/lib/contracts";

interface PreFlightChecklistModalProps {
  open: boolean;
  sessionId: string;
  identity: DevIdentity;
  contextState: ContextStateDto | null;
  onUpdated: (next: ContextStateDto) => void;
  onRefresh: () => Promise<void>;
  onClose: () => void;
}

export function PreFlightChecklistModal({
  open,
  sessionId,
  identity,
  contextState,
  onUpdated,
  onRefresh,
  onClose,
}: PreFlightChecklistModalProps) {
  const [selectedConcepts, setSelectedConcepts] = useState<Set<string>>(
    new Set(),
  );
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [noteTitle, setNoteTitle] = useState("");
  const [noteText, setNoteText] = useState("");
  const [contextUrl, setContextUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const allConcepts = Array.from(
    new Set([
      ...(contextState?.expected_concepts ?? []),
      ...(contextState?.detected_concepts ?? []),
    ]),
  );

  useEffect(() => {
    if (!contextState) return;
    const rejected = new Set(
      contextState.rejected_concepts.map((c) => c.toLowerCase()),
    );
    const initial = new Set<string>();
    for (const c of allConcepts) {
      if (
        contextState.approved_concepts.includes(c) ||
        !rejected.has(c.toLowerCase())
      ) {
        initial.add(c);
      }
    }
    setSelectedConcepts(initial);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    contextState?.expected_concepts.length,
    contextState?.detected_concepts.length,
    contextState?.approved_concepts.length,
  ]);

  if (!open) return null;

  const scorePct = Math.round(
    (contextState?.assessment.sufficiency_score ?? 0) * 100,
  );
  const isReady = contextState?.assessment.ready ?? false;

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    setStatusMessage(null);
    try {
      const next = await uploadContextDocument(identity, sessionId, { file });
      onUpdated(next);
      if (next.ingestion) {
        setStatusMessage(
          `Ingested "${next.ingestion.title}": ${next.ingestion.chunks_added} new chunk(s), ${next.ingestion.chunks_reused} unchanged reused.`,
        );
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSavePreflight = async () => {
    setBusy(true);
    setStatusMessage(null);
    try {
      const approved = allConcepts.filter((c) => selectedConcepts.has(c));
      const rejected = allConcepts.filter((c) => !selectedConcepts.has(c));
      const clarifications = (contextState?.assessment.questions ?? [])
        .map((q) => ({
          concept: q.concept,
          question: q.question,
          answer: (answers[q.id] ?? "").trim(),
        }))
        .filter((item) => item.answer.length > 0);

      const next = await submitPreflightChecklist(identity, sessionId, {
        approved_concepts: approved,
        rejected_concepts: rejected,
        clarifications,
      });
      onUpdated(next);
      setAnswers({});
      setStatusMessage(
        next.assessment.ready
          ? "Context threshold met (>= 90%). AI students are grounded!"
          : "Saved checklist. Answer remaining clarifying questions below.",
      );
    } catch (err) {
      setStatusMessage(
        err instanceof Error ? err.message : "Failed to save checklist.",
      );
    } finally {
      setBusy(false);
    }
  };

  const handleAddUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = contextUrl.trim();
    if (!clean || busy) return;
    setBusy(true);
    setStatusMessage(null);
    try {
      const next = await addContextUrl(identity, sessionId, clean);
      onUpdated(next);
      setContextUrl("");
      if (next.ingestion) {
        setStatusMessage(
          `Fetched "${next.ingestion.title}": ${next.ingestion.chunks_added} new chunk(s), ${next.ingestion.chunks_reused} reused.`,
        );
      }
    } catch (err) {
      setStatusMessage(
        err instanceof Error ? err.message : "Failed to fetch web link.",
      );
    } finally {
      setBusy(false);
    }
  };

  const handleDropNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noteTitle.trim() || !noteText.trim()) return;
    setBusy(true);
    setStatusMessage(null);
    try {
      const res = await dropMidSessionNote(
        identity,
        sessionId,
        noteTitle.trim(),
        noteText.trim(),
      );
      setNoteTitle("");
      setNoteText("");
      await onRefresh();
      setStatusMessage(
        `Injected note "${res.title}" (${res.chunks_added} new, ${res.chunks_reused} reused).`,
      );
    } catch (err) {
      setStatusMessage(
        err instanceof Error ? err.message : "Failed to inject live note.",
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-[1000] flex items-center justify-center bg-black/70 p-space-4">
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-space-6 py-space-4">
          <div className="flex items-center gap-space-2">
            <BookCheck className="h-5 w-5 text-blue-400" />
            <div>
              <h2 className="text-base font-semibold text-[var(--text-primary)]">
                MCP Context & Pre-Flight Grounding
              </h2>
              <p className="text-xs text-[var(--text-muted)]">
                Context Sufficiency: {scorePct}%{" "}
                {isReady ? "· Ready (>= 90%)" : "· Needs clarification (< 90%)"}
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close modal"
            onClick={onClose}
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--surface-elevated)] hover:text-[var(--text-primary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-1 flex-col gap-space-4 overflow-y-auto p-space-6">
          <div className="h-2 w-full overflow-hidden rounded-full bg-[var(--bg-canvas)]">
            <div
              className={`h-full transition-all ${
                isReady ? "bg-emerald-500" : "bg-amber-500"
              }`}
              style={{ width: `${Math.max(4, scorePct)}%` }}
            />
          </div>

          {statusMessage ? (
            <div className="rounded-[var(--radius-md)] border border-blue-500/40 bg-blue-500/10 px-space-3 py-space-2 text-xs text-blue-200">
              {statusMessage}
            </div>
          ) : null}

          <section className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-4">
            <div className="mb-space-2 flex items-center justify-between">
              <span className="flex items-center gap-space-2 text-xs font-semibold">
                <FileText className="h-4 w-4 text-sky-400" />
                Source Documents ({contextState?.documents.length ?? 0})
              </span>
              <label className="inline-flex cursor-pointer items-center gap-1 rounded-[var(--radius-sm)] bg-blue-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-blue-500">
                <Upload className="h-3.5 w-3.5" />
                Upload PDF / MD
                <input
                  type="file"
                  accept=".pdf,.md,.txt"
                  onChange={(e) => void handleFileChange(e)}
                  className="hidden"
                />
              </label>
            </div>
            {contextState?.documents.length ? (
              <ul className="flex flex-col gap-1 text-xs text-[var(--text-secondary)]">
                {contextState.documents.map((doc) => (
                  <li key={doc.id} className="flex justify-between">
                    <span>{doc.title}</span>
                    <span className="font-mono text-[var(--text-muted)]">
                      {doc.chunk_count} chunk(s)
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-[var(--text-muted)]">
                Upload lecture PDFs/Markdown notes, paste a web link below, or
                drag a file straight onto the whiteboard.
              </p>
            )}

            <form
              onSubmit={(e) => void handleAddUrl(e)}
              className="mt-space-3 flex gap-2 border-t border-[var(--border-subtle)] pt-space-3"
            >
              <div className="relative flex-1">
                <Link2 className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
                <input
                  type="url"
                  value={contextUrl}
                  onChange={(e) => setContextUrl(e.target.value)}
                  placeholder="Paste a web link (https://docs..., article, wiki)..."
                  className="w-full rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1.5 pl-8 pr-2.5 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                />
              </div>
              <button
                type="submit"
                disabled={busy || !contextUrl.trim()}
                className="shrink-0 rounded-[var(--radius-sm)] bg-sky-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-sky-500 disabled:opacity-40"
              >
                {busy ? "Fetching..." : "Add Link"}
              </button>
            </form>
          </section>

          <section className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-4">
            <p className="mb-space-2 text-xs font-semibold text-[var(--text-primary)]">
              Pre-Flight Concept Checklist (Approve what AI students should expect)
            </p>
            {allConcepts.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No concepts detected yet. Upload notes or answer below.
              </p>
            ) : (
              <div className="flex flex-wrap gap-space-2">
                {allConcepts.map((concept) => {
                  const checked = selectedConcepts.has(concept);
                  return (
                    <button
                      key={concept}
                      type="button"
                      onClick={() => {
                        const next = new Set(selectedConcepts);
                        if (checked) next.delete(concept);
                        else next.add(concept);
                        setSelectedConcepts(next);
                      }}
                      className={`rounded-[var(--radius-full)] border px-2.5 py-1 text-xs transition ${
                        checked
                          ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-200"
                          : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)] line-through"
                      }`}
                    >
                      {checked ? "✓ " : "✕ "}
                      {concept}
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          {contextState?.assessment.questions.length ? (
            <section className="rounded-[var(--radius-md)] border border-amber-500/40 bg-amber-500/10 p-space-4">
              <div className="mb-space-2 flex items-center gap-space-2 text-xs font-semibold text-amber-200">
                <HelpCircle className="h-4 w-4" />
                Clarifying Questions Until Enough Context (&ge; 90%)
              </div>
              <div className="flex flex-col gap-space-3">
                {contextState.assessment.questions.map((q) => (
                  <div key={q.id} className="flex flex-col gap-1">
                    <label className="text-xs text-[var(--text-primary)]">
                      {q.question}
                    </label>
                    <input
                      type="text"
                      value={answers[q.id] ?? ""}
                      onChange={(e) =>
                        setAnswers((prev) => ({
                          ...prev,
                          [q.id]: e.target.value,
                        }))
                      }
                      placeholder={`Clarify "${q.concept}"...`}
                      className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                    />
                  </div>
                ))}
              </div>
            </section>
          ) : (
            <div className="flex items-center gap-space-2 rounded-[var(--radius-md)] border border-emerald-500/40 bg-emerald-500/10 px-space-3 py-space-2 text-xs text-emerald-200">
              <CheckCircle2 className="h-4 w-4" />
              Context threshold satisfied! All AI students are grounded.
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleSavePreflight()}
              className="rounded-[var(--radius-md)] bg-emerald-600 px-space-4 py-space-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              {busy ? "Updating..." : "Approve Checklist & Re-evaluate"}
            </button>
          </div>

          <form
            onSubmit={handleDropNote}
            className="flex flex-col gap-space-2 border-t border-[var(--border-subtle)] pt-space-4"
          >
            <p className="text-xs font-semibold text-[var(--text-secondary)]">
              Mid-Session Quick Note Drop
            </p>
            <input
              type="text"
              value={noteTitle}
              onChange={(e) => setNoteTitle(e.target.value)}
              placeholder="Note title (e.g., Edge Case: Empty Queue)"
              className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            />
            <textarea
              rows={2}
              value={noteText}
              onChange={(e) => setNoteText(e.target.value)}
              placeholder="Paste markdown/text snippet to inject straight into classroom memory..."
              className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            />
            <button
              type="submit"
              disabled={busy || !noteTitle.trim() || !noteText.trim()}
              className="inline-flex w-fit items-center gap-1 rounded-[var(--radius-sm)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:brightness-110 disabled:opacity-40"
            >
              <Plus className="h-3.5 w-3.5" />
              Inject Note Live
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
