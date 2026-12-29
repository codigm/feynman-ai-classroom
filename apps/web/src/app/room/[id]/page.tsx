"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  FileCheck2,
  FileText,
  Network,
  PenTool,
  ShieldAlert,
  X,
} from "lucide-react";
import {
  ClassroomCanvas,
  type NormalizedCanvasShape,
} from "@/components/canvas/ClassroomCanvas";
import { ClassroomGrid } from "@/components/classroom/ClassroomGrid";
import { HandRaiseHUD } from "@/components/classroom/HandRaiseHUD";
import { PresenterBatonBar } from "@/components/classroom/PresenterBatonBar";
import { PreFlightChecklistModal } from "@/components/context/PreFlightChecklistModal";
import { ApprovalGateModal } from "@/components/gates/ApprovalGateModal";
import { InterviewPanelHUD } from "@/components/interview/InterviewPanelHUD";
import { ObsidianNotesPad } from "@/components/notes/ObsidianNotesPad";
import { SpeechVerificationTicker } from "@/components/voice/SpeechVerificationTicker";
import { VoiceControlsBar } from "@/components/voice/VoiceControlsBar";
import { useSessionSocket } from "@/hooks/useSessionSocket";
import { useVoiceClassroom } from "@/hooks/useVoiceClassroom";
import { useAppIdentity } from "@/components/auth/AppAuthProvider";
import {
  generateSessionReport,
  getSession,
  getSessionContext,
  runInterviewTurn,
  togglePersonaMute,
  transferBaton,
  updateGlossaryTerms,
  uploadContextDocument,
} from "@/lib/api";
import {
  PERSONA_PROFILES,
  type ContextStateDto,
  type DevIdentity,
  type SessionDto,
  type TtsCue,
} from "@/lib/contracts";

export default function ClassroomRoomPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const sessionId = params.id;

  const { identity, authReady, isAuthenticated, clerkEnabled } =
    useAppIdentity();
  const [session, setSession] = useState<SessionDto | null>(null);
  const [contextState, setContextState] = useState<ContextStateDto | null>(null);
  const [contextOpen, setContextOpen] = useState(false);
  const [gateOpen, setGateOpen] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [autoCheckBoard, setAutoCheckBoard] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [listeningRemainingSec, setListeningRemainingSec] = useState(0);
  const [stageView, setStageView] = useState<"whiteboard" | "notes">(
    "whiteboard",
  );
  const [interviewBusy, setInterviewBusy] = useState(false);
  const [interviewTtsOverride, setInterviewTtsOverride] =
    useState<TtsCue | null>(null);
  const notesTextRef = useRef<string>("");
  const autoBoardTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refreshContext = useCallback(
    async (id: DevIdentity) => {
      try {
        const ctx = await getSessionContext(id, sessionId);
        setContextState(ctx);
      } catch {
        // Ignore transient context fetch errors
      }
    },
    [sessionId],
  );

  useEffect(() => {
    if (!authReady) return;
    if (!isAuthenticated) {
      setLoadError(
        clerkEnabled
          ? "Please sign in to access this classroom."
          : "Authentication required.",
      );
      return;
    }
    setLoadError(null);
    getSession(identity, sessionId)
      .then((loaded) => {
        setSession(loaded);
        if (loaded.status !== "completed") {
          void updateGlossaryTerms(identity, sessionId, [
            "Heuristic",
            "Recursion",
            "Invariant",
            "Closure",
          ]);
          void refreshContext(identity);
        }
      })
      .catch((err) => {
        setLoadError(
          err instanceof Error ? err.message : "Failed to load room",
        );
      });
  }, [authReady, isAuthenticated, clerkEnabled, identity, sessionId, refreshContext]);

  const {
    connectionStatus,
    sessionCompleted,
    checkingClass,
    classCheckNote,
    socketError,
    clearSocketError,
    raisedHands,
    personaStates,
    latestSnapshot,
    semanticSummary,
    activePresenterOverride,
    connectedParticipants,
    pendingBatonRequests,
    transcriptSegments,
    latestTtsCue,
    activeQuestion,
    contextVersion,
    pacingMode,
    events,
    sendEvent,
  } = useSessionSocket(
    sessionId,
    identity,
    Boolean(authReady && isAuthenticated && session?.status === "active"),
  );

  const isCompleted = session?.status === "completed" || sessionCompleted;

  useEffect(() => {
    if (socketError) {
      setActionError(socketError);
      clearSocketError();
    }
  }, [socketError, clearSocketError]);

  useEffect(() => {
    if (contextVersion > 0 && !isCompleted) {
      void refreshContext(identity);
    }
  }, [contextVersion, identity, isCompleted, refreshContext]);

  const activePresenterId =
    activePresenterOverride ?? session?.active_presenter_id ?? identity.userId;
  const isPresenter = activePresenterId === identity.userId;

  const handleTranscriptChunk = useCallback(
    (
      text: string,
      confidence: number,
      words?: Array<{ text: string; confidence: number }>,
    ) => {
      sendEvent(
        "transcript_chunk",
        words
          ? { words, evaluate_agents: true }
          : { text, confidence, evaluate_agents: true },
      );
    },
    [sendEvent],
  );

  const {
    micActive,
    ttsEnabled,
    setTtsEnabled,
    voiceMode,
    sttSource,
    audioLevel,
    interimText,
    voiceError,
    toggleMic,
    stopVoice,
    primeTts,
  } = useVoiceClassroom({
    sessionId,
    identity,
    ttsCue: interviewTtsOverride ?? latestTtsCue,
    onTranscriptChunk: handleTranscriptChunk,
  });

  useEffect(() => {
    if (!session?.started_at || session.status === "completed") {
      setListeningRemainingSec(0);
      return;
    }
    const windowSec = session.initial_listening_seconds ?? 60;
    if (windowSec <= 0) {
      setListeningRemainingSec(0);
      return;
    }
    const startedMs = new Date(session.started_at).getTime();
    if (!Number.isFinite(startedMs)) {
      setListeningRemainingSec(0);
      return;
    }
    const updateRemaining = () => {
      const elapsedSec = (Date.now() - startedMs) / 1000;
      const remaining = Math.max(0, Math.ceil(windowSec - elapsedSec));
      setListeningRemainingSec(remaining);
    };
    updateRemaining();
    const timer = setInterval(updateRemaining, 1000);
    return () => clearInterval(timer);
  }, [session?.started_at, session?.initial_listening_seconds, session?.status]);

  useEffect(() => {
    if (isCompleted) {
      void stopVoice();
    }
  }, [isCompleted, stopVoice]);

  useEffect(() => {
    return () => {
      if (autoBoardTimerRef.current) clearTimeout(autoBoardTimerRef.current);
    };
  }, []);

  const handleSyncSnapshot = useCallback(
    (
      shapes: NormalizedCanvasShape[],
      tldrawDocument: Record<string, unknown>,
      imageDataUrl?: string,
    ) => {
      sendEvent("canvas_snapshot", {
        shapes,
        tldraw_document: tldrawDocument,
        ...(imageDataUrl ? { image_data_url: imageDataUrl } : {}),
      });
      if (autoBoardTimerRef.current) {
        clearTimeout(autoBoardTimerRef.current);
        autoBoardTimerRef.current = null;
      }
      if (autoCheckBoard && shapes.length > 0 && listeningRemainingSec === 0) {
        autoBoardTimerRef.current = setTimeout(() => {
          sendEvent("evaluate_classroom", {});
        }, 1800);
      }
    },
    [autoCheckBoard, listeningRemainingSec, sendEvent],
  );

  const handleGrantFloor = useCallback(
    (actorId: string) => {
      primeTts();
      sendEvent("grant_floor", { target_actor_id: actorId });
    },
    [primeTts, sendEvent],
  );

  const handleMarkAnswered = useCallback(
    (actorId: string) => {
      sendEvent("hand_lower", { target_actor_id: actorId });
    },
    [sendEvent],
  );

  const handleToggleMute = useCallback(
    async (personaId: string, muted: boolean) => {
      try {
        setActionError(null);
        await togglePersonaMute(identity, sessionId, personaId, muted);
      } catch (err) {
        setActionError(
          err instanceof Error ? err.message : "Failed to toggle student mute",
        );
      }
    },
    [identity, sessionId],
  );

  const handleTransferBaton = useCallback(
    async (newPresenterId: string) => {
      try {
        setActionError(null);
        const updated = await transferBaton(identity, sessionId, newPresenterId);
        setSession(updated);
      } catch (err) {
        setActionError(
          err instanceof Error ? err.message : "Failed to transfer baton",
        );
      }
    },
    [identity, sessionId],
  );

  const handleCorrectWord = useCallback(
    (targetSeqId: number, tokenIndex: number, correctedWord: string) => {
      sendEvent("transcript_correction", {
        target_seq_id: targetSeqId,
        token_index: tokenIndex,
        corrected_word: correctedWord,
      });
    },
    [sendEvent],
  );

  const handleSimulateSttDrift = useCallback(() => {
    sendEvent("transcript_chunk", {
      evaluate_agents: true,
      words: [
        { text: "This", confidence: 0.99 },
        { text: "always", confidence: 0.98 },
        { text: "uses", confidence: 0.98 },
        { text: "a", confidence: 0.97 },
        { text: "hueristic", confidence: 0.56 },
        { text: "with", confidence: 0.96 },
        { text: "recursion", confidence: 0.93 },
      ],
    });
  }, [sendEvent]);

  const handByActor = useMemo(() => {
    const map = new Map<string, string>();
    for (const h of raisedHands) {
      map.set(h.actor_id, h.question_preview);
    }
    return map;
  }, [raisedHands]);

  if (loadError) {
    return (
      <main className="mx-auto max-w-xl p-space-8">
        <div className="rounded-[var(--radius-lg)] border border-red-500/40 bg-red-500/10 p-space-6 text-sm text-red-200">
          {loadError}
        </div>
      </main>
    );
  }

  if (!session) {
    return (
      <main className="flex min-h-screen items-center justify-center text-sm text-[var(--text-secondary)]">
        Connecting to classroom...
      </main>
    );
  }

  if (isCompleted) {
    return (
      <main className="mx-auto flex min-h-screen max-w-xl items-center justify-center p-space-6">
        <div className="w-full rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6 text-center shadow-xl">
          <div className="mx-auto mb-space-3 flex h-10 w-10 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-400">
            <CheckCircle2 className="h-5 w-5" />
          </div>
          <span className="inline-block rounded-[var(--radius-full)] bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold uppercase text-emerald-300">
            Completed
          </span>
          <h1 className="mt-space-2 text-lg font-bold text-[var(--text-primary)]">
            {session.title} — Session Completed
          </h1>
          <p className="mt-space-2 text-xs text-[var(--text-secondary)]">
            Live whiteboard, voice capture, and WebSocket room processes are
            closed to free resources.
          </p>
          <div className="mt-space-6 flex flex-wrap items-center justify-center gap-space-3">
            <Link
              href={`/reports/${sessionId}`}
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] bg-emerald-600 px-space-4 py-space-2 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              <FileCheck2 className="h-4 w-4" />
              View Evaluation Report
            </Link>
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-space-4 py-space-2 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <ArrowLeft className="h-4 w-4" />
              Back to Lobby
            </Link>
          </div>
        </div>
      </main>
    );
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-[var(--bg-canvas)]">
      <PresenterBatonBar
        session={session}
        activePresenterId={activePresenterId}
        currentUserId={identity.userId}
        connectionStatus={connectionStatus}
        connectedParticipants={connectedParticipants}
        pendingBatonRequests={pendingBatonRequests}
        onTransferBaton={handleTransferBaton}
        onRequestBaton={() => {
          if (!sendEvent("baton_request", {})) {
            setActionError("Room socket is still connecting — try again in a second.");
          }
        }}
      />

      {actionError ? (
        <div className="mx-space-4 mt-space-2 flex items-center justify-between gap-space-2 rounded-[var(--radius-md)] border border-rose-500/40 bg-rose-500/15 px-space-3 py-1.5 text-xs text-rose-200">
          <span>{actionError}</span>
          <button
            type="button"
            aria-label="Dismiss error"
            onClick={() => setActionError(null)}
            className="rounded p-0.5 hover:bg-rose-500/20"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 p-3 lg:grid-cols-12">
        <div className="flex min-h-0 flex-col gap-2 lg:col-span-9">
          <div className="flex items-center justify-between gap-2">
            <div className="inline-flex items-center gap-1 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-0.5">
              <button
                type="button"
                onClick={() => setStageView("whiteboard")}
                className={`inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] px-3 py-1 text-xs font-medium transition ${
                  stageView === "whiteboard"
                    ? "bg-blue-600/25 text-blue-200"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                <PenTool className="h-3.5 w-3.5" />
                Whiteboard
              </button>
              <button
                type="button"
                onClick={() => setStageView("notes")}
                className={`inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] px-3 py-1 text-xs font-medium transition ${
                  stageView === "notes"
                    ? "bg-violet-600/25 text-violet-200"
                    : "text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                }`}
              >
                <FileText className="h-3.5 w-3.5" />
                Notes
              </button>
            </div>
            <span className="hidden text-[11px] text-[var(--text-muted)] sm:inline">
              {stageView === "notes"
                ? "Teach with Markdown · [[Links]] · Auto-saved"
                : "Sketch live · Drag PDF/MD to ground AI"}
            </span>
          </div>

          <div
            className="relative min-h-[260px] flex-1 overflow-hidden lg:min-h-0"
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const file = e.dataTransfer.files?.[0];
              if (file) {
                void uploadContextDocument(identity, sessionId, { file })
                  .then(setContextState)
                  .catch((err) => {
                    setActionError(
                      err instanceof Error
                        ? err.message
                        : "Failed to upload dropped file",
                    );
                  });
              }
            }}
          >
            <div className={stageView === "whiteboard" ? "h-full" : "hidden"}>
              <ClassroomCanvas
                isPresenter={isPresenter}
                remoteSnapshot={latestSnapshot}
                onSyncSnapshot={handleSyncSnapshot}
              />
            </div>
            <div className={stageView === "notes" ? "h-full" : "hidden"}>
              <ObsidianNotesPad
                sessionId={sessionId}
                sessionTitle={session?.title}
                onSendToClass={(text) => handleTranscriptChunk(text, 1.0)}
                onContentChange={(text) => {
                  notesTextRef.current = text;
                }}
              />
            </div>
            {dragActive ? (
              <div className="pointer-events-none absolute inset-0 z-30 flex items-center justify-center rounded-[var(--radius-lg)] border-2 border-dashed border-blue-400 bg-blue-950/70 text-sm font-semibold text-blue-100">
                Drop PDF or Markdown note to ground AI students live
              </div>
            ) : null}
          </div>

          <SpeechVerificationTicker
            segments={transcriptSegments}
            interimText={interimText}
            onCorrectWord={handleCorrectWord}
          />

          <VoiceControlsBar
            micActive={micActive}
            ttsEnabled={ttsEnabled}
            voiceMode={voiceMode}
            sttSource={sttSource}
            audioLevel={audioLevel}
            voiceError={voiceError}
            onToggleMic={() => void toggleMic()}
            onToggleTts={() => setTtsEnabled((v) => !v)}
            onSendTextExplanation={(text) =>
              handleTranscriptChunk(text, 1.0)
            }
            onSimulateSttDrift={handleSimulateSttDrift}
          />
        </div>

        <aside className="flex min-h-0 flex-col gap-2.5 overflow-y-auto pr-1 lg:col-span-3">
          <div className="grid grid-cols-2 gap-space-2">
            <button
              type="button"
              onClick={() => setGateOpen(true)}
              className="inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-md)] border border-amber-500/40 bg-[var(--surface-panel)] px-2.5 py-2 text-xs font-semibold text-amber-200 hover:border-amber-400"
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              Safety Gates
            </button>
            <button
              type="button"
              disabled={evaluating}
              onClick={async () => {
                setEvaluating(true);
                setActionError(null);
                try {
                  await stopVoice();
                  await generateSessionReport(identity, sessionId);
                  router.replace(`/reports/${sessionId}`);
                } catch (err) {
                  setActionError(
                    err instanceof Error
                      ? err.message
                      : "Failed to complete and evaluate session",
                  );
                } finally {
                  setEvaluating(false);
                }
              }}
              className="inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-md)] bg-emerald-600 px-2.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              <FileCheck2 className="h-3.5 w-3.5" />
              {evaluating ? "Evaluating..." : "End & Evaluate"}
            </button>
          </div>

          <button
            type="button"
            onClick={() => setContextOpen(true)}
            className="flex items-center justify-between rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-space-3 py-space-2 text-xs transition hover:border-blue-500/60"
          >
            <span className="flex items-center gap-space-2 font-semibold text-[var(--text-primary)]">
              <BookOpen className="h-4 w-4 text-blue-400" />
              MCP Context &amp; Docs ({contextState?.documents.length ?? 0})
            </span>
            <span
              className={`rounded-[var(--radius-full)] px-2 py-0.5 text-[11px] font-medium ${
                contextState?.assessment.ready
                  ? "bg-emerald-500/15 text-emerald-300"
                  : "bg-amber-500/15 text-amber-300"
              }`}
            >
              {Math.round(
                (contextState?.assessment.sufficiency_score ?? 0) * 100,
              )}
              % {contextState?.assessment.ready ? "Ready" : "Clarify"}
            </span>
          </button>

          {session?.mode === "interview" &&
          session.interview_config &&
          session.interview_state ? (
            <InterviewPanelHUD
              config={session.interview_config}
              state={session.interview_state}
              busy={interviewBusy}
              onStart={() => {
                void (async () => {
                  setInterviewBusy(true);
                  setActionError(null);
                  primeTts();
                  try {
                    const res = await runInterviewTurn(identity, sessionId, {
                      action: "start",
                      notes_text: notesTextRef.current,
                    });
                    setSession((prev) =>
                      prev
                        ? { ...prev, interview_state: res.interview_state }
                        : prev,
                    );
                    if (res.tts_cue) setInterviewTtsOverride({ ...res.tts_cue });
                  } catch (err) {
                    setActionError(
                      err instanceof Error
                        ? err.message
                        : "Failed to start interview",
                    );
                  } finally {
                    setInterviewBusy(false);
                  }
                })();
              }}
              onDoneAnswering={() => {
                void (async () => {
                  setInterviewBusy(true);
                  setActionError(null);
                  primeTts();
                  try {
                    const recentText = transcriptSegments
                      .slice(-6)
                      .map((s) => s.full_text)
                      .join(" ")
                      .trim();
                    const res = await runInterviewTurn(identity, sessionId, {
                      action: "done_answering",
                      answer_text: recentText,
                      notes_text: notesTextRef.current,
                    });
                    setSession((prev) =>
                      prev
                        ? { ...prev, interview_state: res.interview_state }
                        : prev,
                    );
                    if (res.tts_cue) setInterviewTtsOverride({ ...res.tts_cue });
                  } catch (err) {
                    setActionError(
                      err instanceof Error
                        ? err.message
                        : "Failed to evaluate answer",
                    );
                  } finally {
                    setInterviewBusy(false);
                  }
                })();
              }}
              onHint={() => {
                void (async () => {
                  setInterviewBusy(true);
                  setActionError(null);
                  try {
                    const recentText = transcriptSegments
                      .slice(-4)
                      .map((s) => s.full_text)
                      .join(" ")
                      .trim();
                    const res = await runInterviewTurn(identity, sessionId, {
                      action: "hint",
                      answer_text: recentText,
                      notes_text: notesTextRef.current,
                    });
                    setSession((prev) =>
                      prev
                        ? { ...prev, interview_state: res.interview_state }
                        : prev,
                    );
                  } catch (err) {
                    setActionError(
                      err instanceof Error
                        ? err.message
                        : "Failed to get hint",
                    );
                  } finally {
                    setInterviewBusy(false);
                  }
                })();
              }}
              onSkip={() => {
                void (async () => {
                  setInterviewBusy(true);
                  setActionError(null);
                  primeTts();
                  try {
                    const res = await runInterviewTurn(identity, sessionId, {
                      action: "skip",
                      notes_text: notesTextRef.current,
                    });
                    setSession((prev) =>
                      prev
                        ? { ...prev, interview_state: res.interview_state }
                        : prev,
                    );
                    if (res.tts_cue) setInterviewTtsOverride({ ...res.tts_cue });
                  } catch (err) {
                    setActionError(
                      err instanceof Error
                        ? err.message
                        : "Failed to switch interviewer",
                    );
                  } finally {
                    setInterviewBusy(false);
                  }
                })();
              }}
              onReplayVoice={() => {
                const st = session.interview_state;
                if (!st?.active_question) return;
                primeTts();
                setInterviewTtsOverride({
                  persona_id: st.active_interviewer_id,
                  text: st.active_question,
                  pitch: 1.0,
                  rate: 1.0,
                  voice_hint: "en-US",
                  cache_key: String(Date.now()),
                });
              }}
            />
          ) : (
            <>
              <HandRaiseHUD
                raisedHands={raisedHands}
                activeQuestion={activeQuestion}
                checkingClass={checkingClass}
                classCheckNote={classCheckNote}
                autoCheckBoard={autoCheckBoard}
                listeningRemainingSec={listeningRemainingSec}
                pacingMode={pacingMode}
                onChangePacingMode={(mode) => {
                  setActionError(null);
                  if (!sendEvent("set_pacing_mode", { pacing_mode: mode })) {
                    setActionError(
                      "Room socket disconnected — try again in a second.",
                    );
                  }
                }}
                onToggleAutoCheck={() => setAutoCheckBoard((v) => !v)}
                onGrantFloor={handleGrantFloor}
                onMarkAnswered={handleMarkAnswered}
                onAskClass={() => {
                  setActionError(null);
                  if (!sendEvent("evaluate_classroom", {})) {
                    setActionError(
                      "Room socket disconnected — reconnecting, try again.",
                    );
                  }
                }}
              />

              <ClassroomGrid>
                {PERSONA_PROFILES.map((profile) => (
                  <ClassroomGrid.Avatar
                    key={profile.id}
                    profile={profile}
                    status={personaStates[profile.id] ?? "idle"}
                    questionPreview={handByActor.get(profile.id)}
                    speakingQuestion={
                      activeQuestion?.actorId === profile.id
                        ? activeQuestion.questionText
                        : undefined
                    }
                    onGrantFloor={handleGrantFloor}
                    onMarkAnswered={handleMarkAnswered}
                    onToggleMute={(pid, muted) =>
                      void handleToggleMute(pid, muted)
                    }
                  />
                ))}
              </ClassroomGrid>
            </>
          )}

          <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-3">
            <div className="mb-space-2 flex items-center gap-space-2 text-xs font-semibold text-[var(--text-secondary)]">
              <Network className="h-3.5 w-3.5 text-blue-400" />
              Live Semantic Canvas Graph
            </div>
            <pre className="whitespace-pre-wrap font-mono text-[11px] text-[var(--text-muted)]">
              {semanticSummary ||
                "(Draw shapes & arrows on board to extract semantic graph)"}
            </pre>
          </div>

          <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-3">
            <p className="mb-space-2 text-xs font-semibold text-[var(--text-secondary)]">
              Event Stream ({events.length})
            </p>
            <div className="flex max-h-32 flex-col gap-1 overflow-y-auto font-mono text-[11px] text-[var(--text-muted)]">
              {events.length === 0 ? (
                <span>Waiting for session events...</span>
              ) : (
                events
                  .slice(-8)
                  .reverse()
                  .map((ev) => (
                    <div key={ev.seq_id} className="truncate">
                      #{ev.seq_id} [{ev.event_type}] {ev.actor_id}
                    </div>
                  ))
              )}
            </div>
          </div>
        </aside>
      </div>

      <PreFlightChecklistModal
        open={contextOpen}
        sessionId={sessionId}
        identity={identity}
        contextState={contextState}
        onUpdated={setContextState}
        onRefresh={() => refreshContext(identity)}
        onClose={() => setContextOpen(false)}
      />

      <ApprovalGateModal
        open={gateOpen}
        sessionId={sessionId}
        identity={identity}
        onExecuted={async () => {
          const refreshed = await getSession(identity, sessionId);
          setSession(refreshed);
          await refreshContext(identity);
        }}
        onClose={() => setGateOpen(false)}
      />
    </div>
  );
}
