"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Crown,
  Globe,
  Hand,
  Lock,
  RotateCcw,
  Send,
  Users,
} from "lucide-react";
import type { ConnectionStatus } from "@/hooks/useSessionSocket";
import type { ParticipantPresence, SessionDto } from "@/lib/contracts";

interface PresenterBatonBarProps {
  session: SessionDto;
  activePresenterId: string;
  currentUserId: string;
  connectionStatus: ConnectionStatus;
  connectedParticipants: ParticipantPresence[];
  pendingBatonRequests: string[];
  onTransferBaton: (newPresenterId: string) => Promise<void>;
  onRequestBaton: () => void;
}

export function PresenterBatonBar({
  session,
  activePresenterId,
  currentUserId,
  connectionStatus,
  connectedParticipants,
  pendingBatonRequests,
  onTransferBaton,
  onRequestBaton,
}: PresenterBatonBarProps) {
  const [nextPresenter, setNextPresenter] = useState("");
  const [transferring, setTransferring] = useState(false);

  const isHost = currentUserId === session.host_user_id;
  const isPresenter = currentUserId === activePresenterId;
  const canTransfer = isHost || isPresenter;
  const hasRequested = pendingBatonRequests.includes(currentUserId);

  const otherConnected = connectedParticipants.filter(
    (p) => p.user_id !== activePresenterId,
  );

  const passTo = async (targetUserId: string) => {
    const target = targetUserId.trim();
    if (!target || transferring) return;
    setTransferring(true);
    try {
      await onTransferBaton(target);
      setNextPresenter("");
    } finally {
      setTransferring(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await passTo(nextPresenter);
  };

  return (
    <header className="flex flex-col gap-space-2 border-b border-[var(--border-subtle)] bg-[var(--surface-panel)] px-space-4 py-space-3">
      <div className="flex flex-wrap items-center justify-between gap-space-4">
        <div className="flex items-center gap-space-3">
          <Link
            href="/"
            className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Lobby
          </Link>
          <div>
            <div className="flex flex-wrap items-center gap-space-2">
              <h1 className="text-base font-semibold text-[var(--text-primary)]">
                {session.title}
              </h1>
              <span className="inline-flex items-center gap-1 rounded-[var(--radius-full)] bg-[var(--surface-elevated)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)]">
                {session.is_public ? (
                  <>
                    <Globe className="h-3 w-3 text-emerald-400" /> Public
                  </>
                ) : (
                  <>
                    <Lock className="h-3 w-3 text-amber-400" /> Private
                  </>
                )}
              </span>
              <span className="rounded-[var(--radius-sm)] bg-[var(--surface-elevated)] px-2 py-0.5 font-mono text-[11px] text-[var(--text-secondary)]">
                Code: {session.invite_code}
              </span>
              <span className="inline-flex items-center gap-1 rounded-[var(--radius-full)] bg-[var(--surface-elevated)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)]">
                <Users className="h-3 w-3 text-sky-400" />
                {connectedParticipants.length || 1} online
              </span>
            </div>
            <p className="text-xs text-[var(--text-muted)]">
              Audience: {session.target_level} · Sync: {connectionStatus} ·{" "}
              {isPresenter ? "You hold the stage" : "Viewing as peer student"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-space-2">
          <div className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs">
            <Crown className="h-3.5 w-3.5 text-amber-400" />
            <span className="text-[var(--text-secondary)]">Presenter:</span>
            <span className="font-semibold text-[var(--text-primary)]">
              {activePresenterId}
            </span>
          </div>

          {!isPresenter && !isHost ? (
            <button
              type="button"
              disabled={hasRequested}
              onClick={onRequestBaton}
              className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-blue-500/40 bg-blue-600/20 px-2.5 py-1.5 text-xs font-medium text-blue-200 hover:bg-blue-600/30 disabled:opacity-50"
            >
              <Hand className="h-3.5 w-3.5" />
              {hasRequested ? "Baton Requested" : "Request Baton"}
            </button>
          ) : null}

          {isHost && !isPresenter ? (
            <button
              type="button"
              disabled={transferring}
              onClick={() => void passTo(currentUserId)}
              className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] bg-amber-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reclaim Baton
            </button>
          ) : null}

          {canTransfer ? (
            <form
              onSubmit={handleSubmit}
              className="flex items-center gap-space-2"
            >
              <input
                type="text"
                value={nextPresenter}
                onChange={(e) => setNextPresenter(e.target.value)}
                placeholder="Pass to userId..."
                className="w-32 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
              />
              <button
                type="submit"
                disabled={!nextPresenter.trim() || transferring}
                className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] bg-blue-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-blue-500 disabled:opacity-50"
              >
                <Send className="h-3 w-3" />
                Pass
              </button>
            </form>
          ) : null}
        </div>
      </div>

      {canTransfer &&
      (otherConnected.length > 0 || pendingBatonRequests.length > 0) ? (
        <div className="flex flex-wrap items-center gap-space-2 text-xs">
          {pendingBatonRequests.map((reqUser) => (
            <button
              key={`req-${reqUser}`}
              type="button"
              disabled={transferring}
              onClick={() => void passTo(reqUser)}
              className="inline-flex items-center gap-1 rounded-[var(--radius-full)] border border-amber-400/50 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-medium text-amber-200 hover:bg-amber-500/25"
            >
              <Hand className="h-3 w-3" />
              {reqUser} requested stage · Approve
            </button>
          ))}
          {otherConnected
            .filter((p) => !pendingBatonRequests.includes(p.user_id))
            .map((peer) => (
              <button
                key={`peer-${peer.user_id}`}
                type="button"
                disabled={transferring}
                onClick={() => void passTo(peer.user_id)}
                className="inline-flex items-center gap-1 rounded-[var(--radius-full)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-2.5 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-blue-500/60 hover:text-[var(--text-primary)]"
              >
                Pass to {peer.user_id} ({peer.role})
              </button>
            ))}
        </div>
      ) : null}
    </header>
  );
}
