"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BookOpen,
  FileCheck2,
  Globe,
  Lock,
  Plus,
  Sparkles,
  Trash2,
  Users,
} from "lucide-react";
import {
  createSession,
  DEFAULT_IDENTITY,
  deleteSession,
  joinSessionByCode,
  listPublicSessions,
  listSessions,
  loadDevIdentity,
  saveDevIdentity,
} from "@/lib/api";
import {
  PERSONA_PROFILES,
  type DevIdentity,
  type SessionDto,
  type UserRole,
} from "@/lib/contracts";

export default function LobbyPage() {
  const router = useRouter();
  const [identity, setIdentity] = useState<DevIdentity>(DEFAULT_IDENTITY);
  const [sessions, setSessions] = useState<SessionDto[]>([]);
  const [publicSessions, setPublicSessions] = useState<SessionDto[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [targetLevel, setTargetLevel] = useState<
    "beginner" | "undergraduate" | "senior_architect"
  >("beginner");
  const [syllabusText, setSyllabusText] = useState(
    "Core Intuition\nKey Mechanism\nEdge Cases & Trade-offs",
  );
  const [isPublic, setIsPublic] = useState(false);
  const [creating, setCreating] = useState(false);

  const [inviteCode, setInviteCode] = useState("");
  const [joining, setJoining] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const refreshSessions = useCallback(async (id: DevIdentity) => {
    setLoadingSessions(true);
    setError(null);
    try {
      const [mine, pub] = await Promise.all([
        listSessions(id),
        listPublicSessions(id),
      ]);
      setSessions(mine);
      setPublicSessions(pub);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Backend API unreachable. Start FastAPI on port 8000.",
      );
    } finally {
      setLoadingSessions(false);
    }
  }, []);

  useEffect(() => {
    const loaded = loadDevIdentity();
    setIdentity(loaded);
    void refreshSessions(loaded);
  }, [refreshSessions]);

  const updateIdentity = (patch: Partial<DevIdentity>) => {
    const next = { ...identity, ...patch };
    setIdentity(next);
    saveDevIdentity(next);
    void refreshSessions(next);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || creating) return;
    setCreating(true);
    setError(null);
    try {
      const topics = syllabusText
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
      const created = await createSession(identity, {
        title: title.trim(),
        target_level: targetLevel,
        syllabus_topics: topics,
        is_public: isPublic,
      });
      router.push(`/room/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create room");
      setCreating(false);
    }
  };

  const handleJoin = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteCode.trim() || joining) return;
    setJoining(true);
    setError(null);
    try {
      const session = await joinSessionByCode(identity, inviteCode.trim());
      router.push(`/room/${session.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to join room");
      setJoining(false);
    }
  };

  const handleDelete = async (sessionId: string) => {
    if (deletingId) return;
    setDeletingId(sessionId);
    setError(null);
    try {
      await deleteSession(identity, sessionId);
      setSessions((prev) => prev.filter((item) => item.id !== sessionId));
      setPublicSessions((prev) => prev.filter((item) => item.id !== sessionId));
      setConfirmDeleteId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete classroom");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <main className="mx-auto max-w-6xl px-space-4 py-space-8">
      <header className="mb-space-6 flex flex-wrap items-center justify-between gap-space-4 rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-4">
        <div>
          <div className="flex items-center gap-space-2">
            <Sparkles className="h-5 w-5 text-blue-400" />
            <h1 className="text-xl font-bold tracking-tight">
              Feynman AI Classroom
            </h1>
          </div>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">
            Master any concept by teaching it live to 5 distinct AI student
            personas and peers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-space-2">
          <Link
            href="/sre"
            className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:border-blue-500/60 hover:text-[var(--text-primary)]"
          >
            <Activity className="h-3.5 w-3.5 text-emerald-400" />
            AI SRE Console
          </Link>

          <div className="flex flex-wrap items-center gap-space-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-2">
            <input
              type="text"
              aria-label="User ID"
              value={identity.userId}
              onChange={(e) => updateIdentity({ userId: e.target.value })}
              className="w-28 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
              placeholder="User ID"
            />
            <input
              type="text"
              aria-label="Workspace ID"
              value={identity.workspaceId}
              onChange={(e) => updateIdentity({ workspaceId: e.target.value })}
              className="w-32 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
              placeholder="Workspace ID"
            />
            <select
              aria-label="Role"
              value={identity.role}
              onChange={(e) =>
                updateIdentity({ role: e.target.value as UserRole })
              }
              className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
            >
              <option value="teacher">Teacher</option>
              <option value="student">Student</option>
              <option value="peer_student">Peer Student</option>
            </select>
          </div>
        </div>
      </header>

      {error ? (
        <div className="mb-space-4 rounded-[var(--radius-md)] border border-amber-500/40 bg-amber-500/10 px-space-4 py-space-3 text-xs text-amber-200">
          {error}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-space-6 lg:grid-cols-12">
        <section className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6 lg:col-span-7">
          <div className="mb-space-4 flex items-center gap-space-2">
            <BookOpen className="h-4 w-4 text-blue-400" />
            <h2 className="text-base font-semibold">Launch Teaching Session</h2>
          </div>

          <form onSubmit={handleCreate} className="flex flex-col gap-space-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                Topic to Explain
              </label>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., How the JavaScript Event Loop Works"
                className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
              />
            </div>

            <div className="grid grid-cols-1 gap-space-4 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                  Target Audience Level
                </label>
                <select
                  value={targetLevel}
                  onChange={(e) =>
                    setTargetLevel(
                      e.target.value as
                        | "beginner"
                        | "undergraduate"
                        | "senior_architect",
                    )
                  }
                  className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-sm"
                >
                  <option value="beginner">Beginner (No Jargon)</option>
                  <option value="undergraduate">Undergraduate</option>
                  <option value="senior_architect">Senior Architect</option>
                </select>
              </div>

              <div className="flex items-end">
                <button
                  type="button"
                  onClick={() => setIsPublic((v) => !v)}
                  className="flex w-full items-center justify-between rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-space-3 py-space-2 text-xs"
                >
                  <span className="flex items-center gap-space-2">
                    {isPublic ? (
                      <Globe className="h-4 w-4 text-emerald-400" />
                    ) : (
                      <Lock className="h-4 w-4 text-amber-400" />
                    )}
                    {isPublic ? "Public Hybrid Room" : "Private Solo Room"}
                  </span>
                  <span className="text-[var(--text-muted)]">Toggle</span>
                </button>
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                Syllabus / Planned Outline (1 prerequisite per line)
              </label>
              <textarea
                rows={4}
                value={syllabusText}
                onChange={(e) => setSyllabusText(e.target.value)}
                className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-xs text-[var(--text-primary)]"
              />
            </div>

            <button
              type="submit"
              disabled={creating || !title.trim()}
              className="inline-flex items-center justify-center gap-space-2 rounded-[var(--radius-md)] bg-blue-600 px-space-4 py-space-2 text-sm font-semibold text-white transition hover:bg-blue-500 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              {creating ? "Creating Classroom..." : "Enter Whiteboard Room"}
            </button>
          </form>

          <div className="mt-space-6 border-t border-[var(--border-subtle)] pt-space-4">
            <p className="mb-space-2 text-xs font-medium text-[var(--text-secondary)]">
              Active AI Student Cohort (5 Personas Ready)
            </p>
            <div className="flex flex-wrap gap-space-2">
              {PERSONA_PROFILES.map((p) => (
                <span
                  key={p.id}
                  className="inline-flex items-center gap-1.5 rounded-[var(--radius-full)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-2.5 py-1 text-xs"
                >
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: p.hex }}
                  />
                  {p.name} ·{" "}
                  <span className="text-[var(--text-muted)]">{p.archetype}</span>
                </span>
              ))}
            </div>
          </div>
        </section>

        <section className="flex flex-col gap-space-4 lg:col-span-5">
          <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6">
            <div className="mb-space-3 flex items-center gap-space-2">
              <Users className="h-4 w-4 text-emerald-400" />
              <h2 className="text-base font-semibold">Join via Invite Code</h2>
            </div>
            <form onSubmit={handleJoin} className="flex gap-space-2">
              <input
                type="text"
                value={inviteCode}
                onChange={(e) => setInviteCode(e.target.value)}
                placeholder="Enter 8-char code..."
                className="flex-1 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 font-mono text-sm uppercase"
              />
              <button
                type="submit"
                disabled={joining || !inviteCode.trim()}
                className="rounded-[var(--radius-md)] bg-emerald-600 px-space-4 py-space-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                {joining ? "Joining..." : "Join"}
              </button>
            </form>
          </div>

          <div className="flex-1 rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6">
            <h2 className="mb-space-3 text-base font-semibold">
              Workspace Classrooms
            </h2>
            {loadingSessions ? (
              <p className="text-xs text-[var(--text-muted)]">
                Loading classrooms...
              </p>
            ) : sessions.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No sessions yet in workspace{" "}
                <span className="font-mono">{identity.workspaceId}</span>.
              </p>
            ) : (
              <ul className="flex flex-col gap-space-2">
                {sessions.map((s) => {
                  const isCompleted = s.status === "completed";
                  const targetHref = isCompleted
                    ? `/reports/${s.id}`
                    : `/room/${s.id}`;
                  return (
                    <li
                      key={s.id}
                      className="flex items-center justify-between gap-space-2 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-space-3 py-space-2"
                    >
                      <Link
                        href={targetHref}
                        className="min-w-0 flex-1 transition hover:text-blue-300"
                      >
                        <div className="flex items-center gap-2">
                          <p className="truncate text-sm font-medium text-[var(--text-primary)]">
                            {s.title}
                          </p>
                          <span
                            className={`shrink-0 rounded-[var(--radius-full)] px-2 py-0.5 text-[10px] font-semibold uppercase ${
                              isCompleted
                                ? "bg-emerald-500/15 text-emerald-300"
                                : "bg-blue-500/15 text-blue-300"
                            }`}
                          >
                            {isCompleted ? "Completed" : "Active"}
                          </span>
                        </div>
                        <p className="text-[11px] text-[var(--text-muted)]">
                          Code: {s.invite_code} · Presenter:{" "}
                          {s.active_presenter_id}
                        </p>
                      </Link>
                      <div className="flex shrink-0 items-center gap-space-2">
                        {confirmDeleteId === s.id ? (
                          <>
                            <button
                              type="button"
                              disabled={deletingId === s.id}
                              onClick={() => void handleDelete(s.id)}
                              className="rounded bg-red-600/80 px-2 py-1 text-[11px] font-medium text-white hover:bg-red-500 disabled:opacity-50"
                            >
                              {deletingId === s.id ? "Deleting..." : "Confirm"}
                            </button>
                            <button
                              type="button"
                              disabled={deletingId === s.id}
                              onClick={() => setConfirmDeleteId(null)}
                              className="rounded border border-[var(--border-subtle)] px-2 py-1 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                            >
                              Cancel
                            </button>
                          </>
                        ) : (
                          <>
                            {isCompleted ? (
                              <Link
                                href={`/reports/${s.id}`}
                                className="inline-flex items-center gap-1 rounded bg-emerald-600/20 px-2 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-600/30"
                              >
                                <FileCheck2 className="h-3 w-3" />
                                View Report
                              </Link>
                            ) : (
                              <Link href={`/room/${s.id}`} aria-label={`Enter ${s.title}`}>
                                <ArrowRight className="h-4 w-4 text-[var(--text-secondary)]" />
                              </Link>
                            )}
                            <button
                              type="button"
                              aria-label={`Delete ${s.title}`}
                              title="Remove classroom from history"
                              onClick={() => setConfirmDeleteId(s.id)}
                              className="rounded p-1 text-[var(--text-muted)] transition hover:bg-red-500/15 hover:text-red-300"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}

            {publicSessions.length > 0 ? (
              <div className="mt-space-4 border-t border-[var(--border-subtle)] pt-space-4">
                <p className="mb-space-2 flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
                  <Globe className="h-3.5 w-3.5" />
                  Public Hybrid Classrooms ({publicSessions.length})
                </p>
                <ul className="flex flex-col gap-space-2">
                  {publicSessions.map((pub) => (
                    <li key={`pub-${pub.id}`}>
                      <Link
                        href={`/room/${pub.id}`}
                        className="flex items-center justify-between rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-1.5 text-xs hover:border-emerald-500/60"
                      >
                        <span className="truncate font-medium">
                          {pub.title}
                        </span>
                        <span className="font-mono text-[11px] text-emerald-300">
                          Join ({pub.invite_code})
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        </section>
      </div>
    </main>
  );
}
