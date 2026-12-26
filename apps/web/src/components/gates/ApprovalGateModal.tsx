"use client";

import { useState } from "react";
import {
  Check,
  Database,
  Eraser,
  Globe,
  ShieldAlert,
  X,
} from "lucide-react";
import {
  approveGateMutation,
  prepareGateMutation,
  rejectGateMutation,
} from "@/lib/api";
import type { ApprovalMutationDto, DevIdentity } from "@/lib/contracts";

interface ApprovalGateModalProps {
  open: boolean;
  sessionId: string;
  identity: DevIdentity;
  onExecuted: () => Promise<void>;
  onClose: () => void;
}

export function ApprovalGateModal({
  open,
  sessionId,
  identity,
  onExecuted,
  onClose,
}: ApprovalGateModalProps) {
  const [mutation, setMutation] = useState<ApprovalMutationDto | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  if (!open) return null;

  const prepare = async (
    actionType:
      | "cleanup_unused_rows"
      | "clear_canvas"
      | "toggle_room_privacy",
    targetTable: string,
  ) => {
    setBusy(true);
    setMessage(null);
    try {
      const m = await prepareGateMutation(identity, {
        action_type: actionType,
        target_table: targetTable,
        session_id: sessionId,
      });
      setMutation(m);
      const ids = (m.diff_preview.items ?? []).map((item) => item.item_id);
      setSelectedIds(new Set(ids));
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Failed to prepare gate");
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    if (!mutation) return;
    setBusy(true);
    setMessage(null);
    try {
      const resolved = await approveGateMutation(
        identity,
        mutation.id,
        mutation.payload_sha256,
        Array.from(selectedIds),
      );
      setMutation(resolved);
      await onExecuted();
      setMessage(
        `Approved & executed ${resolved.diff_preview.executed_item_ids?.length ?? 0} item(s).`,
      );
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async () => {
    if (!mutation) return;
    setBusy(true);
    try {
      const resolved = await rejectGateMutation(identity, mutation.id);
      setMutation(resolved);
      setMessage("Mutation rejected. No data was modified.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Rejection failed");
    } finally {
      setBusy(false);
    }
  };

  const items = mutation?.diff_preview.items ?? [];

  return (
    <div className="fixed inset-0 z-[1000] flex items-center justify-center bg-black/70 p-space-4">
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-space-6 py-space-4">
          <div className="flex items-center gap-space-2">
            <ShieldAlert className="h-5 w-5 text-amber-400" />
            <div>
              <h2 className="text-base font-semibold">
                Human Approval Write Gate
              </h2>
              <p className="text-xs text-[var(--text-muted)]">
                Two-Phase Hash-Locked Confirmation · Per-Cell &amp; Per-Row Diff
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
          <div className="flex flex-wrap gap-space-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void prepare("clear_canvas", "canvas_snapshots")}
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs hover:border-amber-500/60"
            >
              <Eraser className="h-3.5 w-3.5 text-amber-400" />
              Prepare Board Reset
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void prepare("toggle_room_privacy", "sessions")
              }
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs hover:border-blue-500/60"
            >
              <Globe className="h-3.5 w-3.5 text-sky-400" />
              Prepare Privacy Toggle
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void prepare("cleanup_unused_rows", "documents")}
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs hover:border-rose-500/60"
            >
              <Database className="h-3.5 w-3.5 text-rose-400" />
              Cleanup Docs Table
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void prepare("cleanup_unused_rows", "student_persona_memories")
              }
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs hover:border-rose-500/60"
            >
              <Database className="h-3.5 w-3.5 text-purple-400" />
              Cleanup Memory Cells
            </button>
          </div>

          {message ? (
            <div className="rounded-[var(--radius-md)] border border-blue-500/40 bg-blue-500/10 px-space-3 py-space-2 text-xs text-blue-200">
              {message}
            </div>
          ) : null}

          {mutation ? (
            <div className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-4">
              <div className="mb-space-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold">
                  {mutation.action_type} · Table: {mutation.target_table}
                </span>
                <span className="rounded bg-[var(--bg-canvas)] px-2 py-0.5 font-mono text-[10px] text-[var(--text-muted)]">
                  SHA-256: {mutation.payload_sha256.slice(0, 16)}...
                </span>
              </div>

              {items.length === 0 ? (
                <p className="text-xs text-[var(--text-muted)]">
                  No candidate rows or cells found for this action.
                </p>
              ) : (
                <div className="flex flex-col gap-space-2">
                  {items.map((item) => {
                    const checked = selectedIds.has(item.item_id);
                    return (
                      <label
                        key={item.item_id}
                        className="flex cursor-pointer items-start justify-between gap-space-3 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-space-2 text-xs"
                      >
                        <div className="flex items-start gap-space-2">
                          <input
                            type="checkbox"
                            disabled={mutation.status !== "pending"}
                            checked={checked}
                            onChange={() => {
                              const next = new Set(selectedIds);
                              if (checked) next.delete(item.item_id);
                              else next.add(item.item_id);
                              setSelectedIds(next);
                            }}
                            className="mt-0.5"
                          />
                          <div>
                            <p className="font-medium text-[var(--text-primary)]">
                              {item.label}{" "}
                              <span className="font-mono text-[10px] text-[var(--text-muted)]">
                                [{item.column}]
                              </span>
                            </p>
                            <p className="text-[11px] text-[var(--text-secondary)]">
                              {item.current_value} →{" "}
                              <span className="text-amber-300">
                                {item.proposed_value ?? item.proposed_action}
                              </span>
                            </p>
                          </div>
                        </div>
                        <span className="rounded bg-[var(--surface-elevated)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-muted)]">
                          {item.proposed_action}
                        </span>
                      </label>
                    );
                  })}
                </div>
              )}

              {mutation.status === "pending" && items.length > 0 ? (
                <div className="mt-space-4 flex justify-end gap-space-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleReject()}
                    className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] px-3 py-1.5 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    disabled={busy || selectedIds.size === 0}
                    onClick={() => void handleApprove()}
                    className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-500 disabled:opacity-40"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Approve Selected ({selectedIds.size})
                  </button>
                </div>
              ) : null}
            </div>
          ) : (
            <p className="text-xs text-[var(--text-muted)]">
              Select a destructive operation above to inspect its exact diff and
              cryptographic lock hash before execution.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
