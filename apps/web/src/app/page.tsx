"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BookOpen,
  Briefcase,
  FileCheck2,
  FolderArchive,
  GitBranch,
  Globe,
  HelpCircle,
  Image as ImageIcon,
  KeyRound,
  Link2,
  Lock,
  Plus,
  Sparkles,
  Trash2,
  Upload,
  Users,
} from "lucide-react";
import {
  addContextUrl,
  addGithubProject,
  createSession,
  deleteSession,
  joinSessionByCode,
  listInterviewCompanies,
  listPublicSessions,
  listSessions,
  uploadContextDocument,
  uploadProjectScreenshot,
  uploadZipProject,
} from "@/lib/api";
import { useAppIdentity } from "@/components/auth/AppAuthProvider";
import { ClerkHeaderControls } from "@/components/auth/ClerkHeaderControls";
import {
  hasSeenTutorial,
  WelcomeTutorialModal,
} from "@/components/onboarding/WelcomeTutorialModal";
import { AiSettingsModal } from "@/components/settings/AiSettingsModal";
import {
  DEFAULT_AI_SETTINGS,
  isCustomAiActive,
  loadAiSettings,
  type AiSettings,
} from "@/lib/aiSettings";
import {
  PERSONA_PROFILES,
  type DevIdentity,
  type InterviewCompanyDto,
  type InterviewFeedbackStyle,
  type InterviewRoundLength,
  type InterviewSeniority,
  type InterviewType,
  type SessionDto,
  type SessionMode,
  type UserRole,
} from "@/lib/contracts";

const COMPANY_OPTIONS: Array<{ id: string; label: string }> = [
  { id: "google", label: "Google" },
  { id: "meta", label: "Meta (FB)" },
  { id: "amazon", label: "Amazon" },
  { id: "netflix", label: "Netflix" },
  { id: "infosys", label: "Infosys" },
  { id: "deloitte", label: "Deloitte" },
  { id: "microsoft", label: "Microsoft" },
  { id: "apple", label: "Apple" },
  { id: "custom", label: "Custom" },
];

const INTERVIEW_PANEL_LABELS: Record<string, string> = {
  sam: "Hiring Manager",
  jamie: "HR / Behavioral",
  marcus: "System Architect",
  priya: "Tech Lead / DSA",
  ash: "Bar Raiser",
};

const hasClerkKey = Boolean(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY);

export default function LobbyPage() {
  const router = useRouter();
  const {
    identity,
    authReady,
    isAuthenticated,
    clerkEnabled,
    guestMode,
    setDevIdentity,
  } = useAppIdentity();
  const [aiSettings, setAiSettings] = useState<AiSettings>(DEFAULT_AI_SETTINGS);
  const [aiModalOpen, setAiModalOpen] = useState(false);
  const [tutorialOpen, setTutorialOpen] = useState(false);
  const [sessions, setSessions] = useState<SessionDto[]>([]);
  const [publicSessions, setPublicSessions] = useState<SessionDto[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [launchMode, setLaunchMode] = useState<SessionMode>("classroom");
  const [title, setTitle] = useState("");
  const [targetLevel, setTargetLevel] = useState<
    "beginner" | "undergraduate" | "senior_architect"
  >("beginner");
  const [syllabusText, setSyllabusText] = useState(
    "Core Intuition\nKey Mechanism\nEdge Cases & Trade-offs",
  );
  const [isPublic, setIsPublic] = useState(false);

  // Interview mode settings + Lobby Resume / JD inputs
  const [targetCompany, setTargetCompany] = useState("google");
  const [interviewType, setInterviewType] =
    useState<InterviewType>("full_panel");
  const [seniority, setSeniority] = useState<InterviewSeniority>("mid");
  const [roundLength, setRoundLength] =
    useState<InterviewRoundLength>("standard");
  const [feedbackStyle, setFeedbackStyle] =
    useState<InterviewFeedbackStyle>("realistic");
  const [resumeFile, setResumeFile] = useState<File | null>(null);
  const [resumeText, setResumeText] = useState("");
  const [jdText, setJdText] = useState("");
  const [jdUrl, setJdUrl] = useState("");
  const [githubRepoUrl, setGithubRepoUrl] = useState("");
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [screenshotFile, setScreenshotFile] = useState<File | null>(null);
  const [companyCatalog, setCompanyCatalog] = useState<InterviewCompanyDto[]>(
    [],
  );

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
    setAiSettings(loadAiSettings());
    if (!hasSeenTutorial()) {
      setTutorialOpen(true);
    }
  }, []);

  useEffect(() => {
    if (!authReady) return;
    if (!isAuthenticated) {
      setSessions([]);
      setPublicSessions([]);
      setLoadingSessions(false);
      return;
    }
    void refreshSessions(identity);
    void listInterviewCompanies(identity)
      .then(setCompanyCatalog)
      .catch(() => undefined);
  }, [authReady, isAuthenticated, identity, refreshSessions]);

  const updateIdentity = (patch: Partial<DevIdentity>) => {
    const next = { ...identity, ...patch };
    setDevIdentity(next);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || creating) return;
    setCreating(true);
    setError(null);
    try {
      const topics =
        launchMode === "classroom"
          ? syllabusText
              .split("\n")
              .map((line) => line.trim())
              .filter(Boolean)
          : [];
      const created = await createSession(identity, {
        title: title.trim(),
        target_level:
          launchMode === "interview"
            ? seniority === "senior"
              ? "senior_architect"
              : seniority === "mid"
                ? "undergraduate"
                : "beginner"
            : targetLevel,
        syllabus_topics: topics,
        is_public: isPublic,
        mode: launchMode,
        ...(launchMode === "interview"
          ? {
              target_company: targetCompany,
              interview_type: interviewType,
              seniority,
              round_length: roundLength,
              feedback_style: feedbackStyle,
            }
          : {}),
      });

      if (launchMode === "interview") {
        const ingestTasks: Array<Promise<unknown>> = [];
        if (resumeFile) {
          ingestTasks.push(
            uploadContextDocument(identity, created.id, {
              file: resumeFile,
              title: `Candidate Resume (${resumeFile.name})`,
            }),
          );
        } else if (resumeText.trim()) {
          ingestTasks.push(
            uploadContextDocument(identity, created.id, {
              title: "Candidate Resume",
              textContent: resumeText.trim(),
            }),
          );
        }
        if (jdText.trim()) {
          ingestTasks.push(
            uploadContextDocument(identity, created.id, {
              title: `${targetCompany.toUpperCase()} Job Description`,
              textContent: jdText.trim(),
            }),
          );
        }
        if (jdUrl.trim()) {
          ingestTasks.push(
            addContextUrl(
              identity,
              created.id,
              jdUrl.trim(),
              `${targetCompany.toUpperCase()} Role Link`,
            ),
          );
        }
        if (githubRepoUrl.trim()) {
          ingestTasks.push(
            addGithubProject(identity, created.id, githubRepoUrl.trim()),
          );
        }
        if (zipFile) {
          ingestTasks.push(uploadZipProject(identity, created.id, zipFile));
        }
        if (screenshotFile) {
          ingestTasks.push(
            uploadProjectScreenshot(identity, created.id, screenshotFile),
          );
        }
        if (ingestTasks.length > 0) {
          await Promise.allSettled(ingestTasks);
        }
      }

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
          <button
            type="button"
            onClick={() => setTutorialOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:border-blue-500/60 hover:text-[var(--text-primary)]"
          >
            <HelpCircle className="h-3.5 w-3.5 text-blue-400" />
            Guide
          </button>

          <button
            type="button"
            onClick={() => setAiModalOpen(true)}
            className={`inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border px-3 py-1.5 text-xs font-medium transition ${
              isCustomAiActive(aiSettings)
                ? "border-emerald-500/50 bg-emerald-500/10 text-emerald-200 hover:border-emerald-400"
                : "border-[var(--border-subtle)] bg-[var(--surface-elevated)] text-[var(--text-secondary)] hover:border-blue-500/60 hover:text-[var(--text-primary)]"
            }`}
          >
            <KeyRound
              className={`h-3.5 w-3.5 ${
                isCustomAiActive(aiSettings)
                  ? "text-emerald-400"
                  : "text-blue-400"
              }`}
            />
            {isCustomAiActive(aiSettings)
              ? `AI: ${aiSettings.provider}`
              : "AI Settings"}
          </button>

          <Link
            href="/sre"
            className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:border-blue-500/60 hover:text-[var(--text-primary)]"
          >
            <Activity className="h-3.5 w-3.5 text-emerald-400" />
            AI SRE Console
          </Link>

          {hasClerkKey ? (
            <ClerkHeaderControls />
          ) : guestMode ? (
            <span className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-200">
              <span className="h-2 w-2 rounded-full bg-emerald-400" />
              Guest Mode (Private Workspace)
            </span>
          ) : (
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
          )}
        </div>
      </header>

      {error ? (
        <div className="mb-space-4 rounded-[var(--radius-md)] border border-amber-500/40 bg-amber-500/10 px-space-4 py-space-3 text-xs text-amber-200">
          {error}
        </div>
      ) : null}

      {clerkEnabled && authReady && !isAuthenticated ? (
        <div className="mb-space-4 flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-md)] border border-blue-500/40 bg-blue-500/10 px-space-4 py-space-3 text-xs text-blue-100">
          <span>
            Sign in to create classrooms, run mock interviews, and keep your
            session history private.
          </span>
          <Link
            href="/sign-in"
            className="rounded-[var(--radius-sm)] bg-blue-600 px-3 py-1 font-semibold text-white hover:bg-blue-500"
          >
            Sign In
          </Link>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-space-6 lg:grid-cols-12">
        <section className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6 lg:col-span-7">
          <div className="mb-space-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-space-2">
              {launchMode === "interview" ? (
                <Briefcase className="h-4 w-4 text-violet-400" />
              ) : (
                <BookOpen className="h-4 w-4 text-blue-400" />
              )}
              <h2 className="text-base font-semibold">
                {launchMode === "interview"
                  ? "Launch Mock Panel Interview"
                  : "Launch Teaching Session"}
              </h2>
            </div>

            <div className="inline-flex rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-0.5">
              <button
                type="button"
                onClick={() => setLaunchMode("classroom")}
                className={`inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] px-3 py-1 text-xs font-semibold transition ${
                  launchMode === "classroom"
                    ? "bg-blue-600 text-white"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                <BookOpen className="h-3.5 w-3.5" />
                Classroom
              </button>
              <button
                type="button"
                onClick={() => setLaunchMode("interview")}
                className={`inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] px-3 py-1 text-xs font-semibold transition ${
                  launchMode === "interview"
                    ? "bg-violet-600 text-white"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Briefcase className="h-3.5 w-3.5" />
                Interview
              </button>
            </div>
          </div>

          <form onSubmit={handleCreate} className="flex flex-col gap-space-4">
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                {launchMode === "interview"
                  ? "Target Role / Focus"
                  : "Topic to Explain"}
              </label>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={
                  launchMode === "interview"
                    ? "e.g., SDE Intern — Backend & System Design"
                    : "e.g., How the JavaScript Event Loop Works"
                }
                className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
              />
            </div>

            {launchMode === "classroom" ? (
              <>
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
              </>
            ) : (
              <>
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]">
                    Target Company Bar
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {COMPANY_OPTIONS.map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => setTargetCompany(c.id)}
                        className={`rounded-[var(--radius-full)] border px-2.5 py-1 text-xs font-medium transition ${
                          targetCompany === c.id
                            ? "border-violet-400 bg-violet-600 text-white"
                            : "border-[var(--border-subtle)] bg-[var(--surface-elevated)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                        }`}
                      >
                        {c.label}
                      </button>
                    ))}
                  </div>
                  {(() => {
                    const selectedMeta = companyCatalog.find(
                      (c) => c.id === targetCompany,
                    );
                    if (!selectedMeta?.rounds?.length) return null;
                    return (
                      <div className="mt-2 flex flex-wrap items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-2">
                        {selectedMeta.rounds.map((r, idx) => (
                          <span
                            key={r.number}
                            className="inline-flex items-center gap-1 text-[10px] text-[var(--text-secondary)]"
                            title={r.focus}
                          >
                            <span className="rounded bg-violet-500/20 px-1.5 py-0.5 font-mono font-semibold text-violet-200">
                              {r.number}
                            </span>
                            <span className="font-medium text-[var(--text-primary)]">
                              {r.title}
                            </span>
                            {r.requires_project ? (
                              <span className="text-[9px] text-emerald-300">
                                (Repo)
                              </span>
                            ) : null}
                            {idx < selectedMeta.rounds!.length - 1 ? (
                              <span className="mx-0.5 text-[var(--text-muted)]">
                                →
                              </span>
                            ) : null}
                          </span>
                        ))}
                      </div>
                    );
                  })()}
                </div>

                <div className="grid grid-cols-1 gap-space-3 sm:grid-cols-2">
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                      Interview Type
                    </label>
                    <select
                      value={interviewType}
                      onChange={(e) =>
                        setInterviewType(e.target.value as InterviewType)
                      }
                      className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-xs"
                    >
                      <option value="full_panel">Full Panel (All 5)</option>
                      <option value="coding_dsa">Coding / DSA</option>
                      <option value="system_design">System Design</option>
                      <option value="behavioral">Behavioral (STAR)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                      Seniority
                    </label>
                    <select
                      value={seniority}
                      onChange={(e) =>
                        setSeniority(e.target.value as InterviewSeniority)
                      }
                      className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-xs"
                    >
                      <option value="intern">Intern / Fresher</option>
                      <option value="mid">Mid-Level (SDE 1/2)</option>
                      <option value="senior">Senior / Staff</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                      Round Depth
                    </label>
                    <select
                      value={roundLength}
                      onChange={(e) =>
                        setRoundLength(e.target.value as InterviewRoundLength)
                      }
                      className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-xs"
                    >
                      <option value="quick">Quick (No Follow-ups)</option>
                      <option value="standard">Standard (Up to 1 Follow-up)</option>
                      <option value="full">Full Loop (Up to 2 Follow-ups)</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                      Feedback Style
                    </label>
                    <select
                      value={feedbackStyle}
                      onChange={(e) =>
                        setFeedbackStyle(
                          e.target.value as InterviewFeedbackStyle,
                        )
                      }
                      className="w-full rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-space-3 py-space-2 text-xs"
                    >
                      <option value="realistic">
                        Realistic (Poker-Faced)
                      </option>
                      <option value="coach">Coach (Tips Each Turn)</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-space-3 rounded-[var(--radius-md)] border border-violet-500/30 bg-violet-500/5 p-space-3 sm:grid-cols-2">
                  <div className="flex flex-col gap-1.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-violet-200">
                        Resume (PDF / MD / Text)
                      </span>
                      <label className="inline-flex cursor-pointer items-center gap-1 rounded bg-violet-600/30 px-2 py-0.5 text-[10px] font-medium text-violet-100 hover:bg-violet-600/50">
                        <Upload className="h-3 w-3" />
                        {resumeFile ? "Change" : "Upload"}
                        <input
                          type="file"
                          accept=".pdf,.md,.txt"
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0] ?? null;
                            setResumeFile(f);
                            e.target.value = "";
                          }}
                        />
                      </label>
                    </div>
                    {resumeFile ? (
                      <div className="flex items-center justify-between rounded bg-[var(--bg-canvas)] px-2 py-1 text-[11px] text-emerald-300">
                        <span className="truncate">{resumeFile.name}</span>
                        <button
                          type="button"
                          onClick={() => setResumeFile(null)}
                          className="ml-2 text-[var(--text-muted)] hover:text-white"
                        >
                          Remove
                        </button>
                      </div>
                    ) : (
                      <textarea
                        rows={2}
                        value={resumeText}
                        onChange={(e) => setResumeText(e.target.value)}
                        placeholder="Or paste resume summary / key projects..."
                        className="w-full rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
                      />
                    )}
                  </div>

                  <div className="flex flex-col gap-1.5">
                    <span className="text-xs font-semibold text-violet-200">
                      Job Description (Link or Text)
                    </span>
                    <div className="relative">
                      <Link2 className="pointer-events-none absolute left-2 top-1.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
                      <input
                        type="url"
                        value={jdUrl}
                        onChange={(e) => setJdUrl(e.target.value)}
                        placeholder="https://careers... (optional)"
                        className="w-full rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] py-1 pl-7 pr-2 text-xs"
                      />
                    </div>
                    <textarea
                      rows={2}
                      value={jdText}
                      onChange={(e) => setJdText(e.target.value)}
                      placeholder="Paste JD requirements here..."
                      className="w-full rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
                    />
                  </div>
                </div>

                <div className="flex flex-col gap-space-2 rounded-[var(--radius-md)] border border-emerald-500/30 bg-emerald-500/5 p-space-3">
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 text-xs font-semibold text-emerald-200">
                      <GitBranch className="h-3.5 w-3.5" />
                      Project / Codebase for Panel Review (Optional)
                    </span>
                    <span className="text-[10px] text-[var(--text-muted)]">
                      Secrets &amp; node_modules auto-skipped
                    </span>
                  </div>

                  <input
                    type="url"
                    value={githubRepoUrl}
                    onChange={(e) => setGithubRepoUrl(e.target.value)}
                    placeholder="Public GitHub Repo: https://github.com/owner/repo"
                    className="w-full rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
                  />

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <label className="flex cursor-pointer items-center justify-between rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)] hover:border-emerald-500/50">
                      <span className="flex min-w-0 items-center gap-1.5 truncate">
                        <FolderArchive className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                        {zipFile ? zipFile.name : "Upload Project .zip"}
                      </span>
                      <input
                        type="file"
                        accept=".zip"
                        className="hidden"
                        onChange={(e) => {
                          setZipFile(e.target.files?.[0] ?? null);
                          e.target.value = "";
                        }}
                      />
                    </label>

                    <label className="flex cursor-pointer items-center justify-between rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)] hover:border-sky-500/50">
                      <span className="flex min-w-0 items-center gap-1.5 truncate">
                        <ImageIcon className="h-3.5 w-3.5 shrink-0 text-sky-400" />
                        {screenshotFile
                          ? screenshotFile.name
                          : "Upload UI / Diagram Screenshot"}
                      </span>
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={(e) => {
                          setScreenshotFile(e.target.files?.[0] ?? null);
                          e.target.value = "";
                        }}
                      />
                    </label>
                  </div>
                </div>
              </>
            )}

            <button
              type="submit"
              disabled={creating || !title.trim()}
              className={`inline-flex items-center justify-center gap-space-2 rounded-[var(--radius-md)] px-space-4 py-space-2 text-sm font-semibold text-white transition disabled:opacity-50 ${
                launchMode === "interview"
                  ? "bg-violet-600 hover:bg-violet-500"
                  : "bg-blue-600 hover:bg-blue-500"
              }`}
            >
              <Plus className="h-4 w-4" />
              {creating
                ? launchMode === "interview"
                  ? "Preparing Hiring Panel..."
                  : "Creating Classroom..."
                : launchMode === "interview"
                  ? "Start Round-Robin Interview"
                  : "Enter Whiteboard Room"}
            </button>
          </form>

          <div className="mt-space-6 border-t border-[var(--border-subtle)] pt-space-4">
            <p className="mb-space-2 text-xs font-medium text-[var(--text-secondary)]">
              {launchMode === "interview"
                ? "Round-Robin Hiring Panel (5 Interviewers Ready)"
                : "Active AI Student Cohort (5 Personas Ready)"}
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
                  <span className="text-[var(--text-muted)]">
                    {launchMode === "interview"
                      ? (INTERVIEW_PANEL_LABELS[p.id] ?? p.archetype)
                      : p.archetype}
                  </span>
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
                          {s.mode === "interview" ? (
                            <span className="shrink-0 rounded-[var(--radius-full)] bg-violet-500/20 px-2 py-0.5 text-[10px] font-semibold uppercase text-violet-200">
                              {s.interview_config?.company_name ?? "Interview"}
                            </span>
                          ) : null}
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

      <footer className="mt-space-8 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-space-4 text-xs text-[var(--text-muted)]">
        <span>Feynman AI Classroom · Active Learning &amp; Mock Interviews</span>
        <div className="flex items-center gap-4">
          <Link href="/privacy" className="hover:text-[var(--text-primary)]">
            Privacy Policy
          </Link>
          <Link href="/terms" className="hover:text-[var(--text-primary)]">
            Terms of Service
          </Link>
        </div>
      </footer>

      {aiModalOpen ? (
        <AiSettingsModal
          identity={identity}
          initialSettings={aiSettings}
          onClose={() => setAiModalOpen(false)}
          onChange={setAiSettings}
        />
      ) : null}

      {tutorialOpen ? (
        <WelcomeTutorialModal
          onClose={() => setTutorialOpen(false)}
          onOpenAiSettings={() => setAiModalOpen(true)}
        />
      ) : null}
    </main>
  );
}
