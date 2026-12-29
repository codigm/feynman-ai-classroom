"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { isCustomAiActive, loadAiSettings } from "@/lib/aiSettings";
import { getAuthToken, getWsBaseUrl } from "@/lib/api";
import type {
  ClassroomEvent,
  DevIdentity,
  PacingMode,
  ParticipantPresence,
  PersonaId,
  PersonaState,
  RaisedHandItem,
  TtsCue,
  VerifiedTranscript,
  WordToken,
} from "@/lib/contracts";

export type ConnectionStatus =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "closed";

const INITIAL_PERSONAS: Record<PersonaId, PersonaState> = {
  priya: "idle",
  marcus: "idle",
  jamie: "idle",
  ash: "idle",
  sam: "idle",
};

export interface ActiveQuestion {
  actorId: string;
  questionText: string;
  triggerReason: string;
  citationIds: string[];
}

interface UseSessionSocketResult {
  connectionStatus: ConnectionStatus;
  sessionCompleted: boolean;
  checkingClass: boolean;
  classCheckNote: string | null;
  socketError: string | null;
  clearSocketError: () => void;
  raisedHands: RaisedHandItem[];
  personaStates: Record<PersonaId, PersonaState>;
  latestSnapshot: Record<string, unknown> | null;
  semanticSummary: string;
  activePresenterOverride: string | null;
  connectedParticipants: ParticipantPresence[];
  pendingBatonRequests: string[];
  transcriptSegments: VerifiedTranscript[];
  latestTtsCue: TtsCue | null;
  activeQuestion: ActiveQuestion | null;
  contextVersion: number;
  pacingMode: PacingMode;
  events: ClassroomEvent[];
  sendEvent: (eventType: string, payload: Record<string, unknown>) => boolean;
}

export function useSessionSocket(
  sessionId: string,
  identity: DevIdentity,
  enabled = true,
): UseSessionSocketResult {
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>(
    enabled ? "connecting" : "closed",
  );
  const [sessionCompleted, setSessionCompleted] = useState(false);
  const [checkingClass, setCheckingClass] = useState(false);
  const [classCheckNote, setClassCheckNote] = useState<string | null>(null);
  const [socketError, setSocketError] = useState<string | null>(null);
  const [raisedHands, setRaisedHands] = useState<RaisedHandItem[]>([]);
  const [personaStates, setPersonaStates] =
    useState<Record<PersonaId, PersonaState>>(INITIAL_PERSONAS);
  const [latestSnapshot, setLatestSnapshot] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [semanticSummary, setSemanticSummary] = useState<string>("");
  const [activePresenterOverride, setActivePresenterOverride] = useState<
    string | null
  >(null);
  const [connectedParticipants, setConnectedParticipants] = useState<
    ParticipantPresence[]
  >([]);
  const [pendingBatonRequests, setPendingBatonRequests] = useState<string[]>(
    [],
  );
  const [transcriptSegments, setTranscriptSegments] = useState<
    VerifiedTranscript[]
  >([]);
  const [latestTtsCue, setLatestTtsCue] = useState<TtsCue | null>(null);
  const [activeQuestion, setActiveQuestion] = useState<ActiveQuestion | null>(
    null,
  );
  const [contextVersion, setContextVersion] = useState<number>(0);
  const [pacingMode, setPacingMode] = useState<PacingMode>("quiet");
  const [events, setEvents] = useState<ClassroomEvent[]>([]);

  const wsRef = useRef<WebSocket | null>(null);
  const lastSeqRef = useRef<number>(0);

  useEffect(() => {
    if (!enabled) {
      setConnectionStatus("closed");
      return;
    }
    let cancelled = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;

    const applyEvent = (ev: ClassroomEvent) => {
      if (ev.seq_id > lastSeqRef.current) {
        lastSeqRef.current = ev.seq_id;
      }

      if (ev.event_type === "state_sync") {
        const snap = ev.payload.latest_snapshot as Record<string, unknown> | null;
        if (snap && Object.keys(snap).length > 0) setLatestSnapshot(snap);

        const graph = ev.payload.semantic_graph as
          | { prompt_summary?: string }
          | undefined;
        if (graph?.prompt_summary) setSemanticSummary(graph.prompt_summary);

        const hands = ev.payload.raised_hands as RaisedHandItem[] | undefined;
        if (Array.isArray(hands)) setRaisedHands(hands);

        const pStates = ev.payload.persona_states as
          | Record<PersonaId, PersonaState>
          | undefined;
        if (pStates) setPersonaStates((prev) => ({ ...prev, ...pStates }));

        const activeQs = ev.payload.active_questions as
          | Record<
              string,
              {
                question_text?: string;
                trigger_reason?: string;
                citation_ids?: string[];
              }
            >
          | undefined;
        if (pStates && activeQs) {
          const speakingPid = (Object.keys(pStates) as PersonaId[]).find(
            (pid) => pStates[pid] === "speaking" && activeQs[pid]?.question_text,
          );
          if (speakingPid && activeQs[speakingPid]?.question_text) {
            setActiveQuestion({
              actorId: speakingPid,
              questionText: String(activeQs[speakingPid].question_text),
              triggerReason: String(activeQs[speakingPid].trigger_reason ?? ""),
              citationIds: Array.isArray(activeQs[speakingPid].citation_ids)
                ? (activeQs[speakingPid].citation_ids as string[])
                : [],
            });
          }
        }

        const connected = ev.payload.connected_participants as
          | ParticipantPresence[]
          | undefined;
        if (Array.isArray(connected)) setConnectedParticipants(connected);

        const batonReqs = ev.payload.pending_baton_requests as
          | string[]
          | undefined;
        if (Array.isArray(batonReqs)) setPendingBatonRequests(batonReqs);

        const mode = ev.payload.pacing_mode;
        if (
          mode === "quiet" ||
          mode === "balanced" ||
          mode === "active" ||
          mode === "manual"
        ) {
          setPacingMode(mode);
        }

        const missed = ev.payload.missed_events as ClassroomEvent[] | undefined;
        if (Array.isArray(missed)) missed.forEach(applyEvent);
        return;
      }

      if (
        ev.event_type === "participant_joined" ||
        ev.event_type === "participant_left"
      ) {
        const connected = ev.payload.connected_participants as
          | ParticipantPresence[]
          | undefined;
        if (Array.isArray(connected)) setConnectedParticipants(connected);

        const batonReqs = ev.payload.pending_baton_requests as
          | string[]
          | undefined;
        if (Array.isArray(batonReqs)) setPendingBatonRequests(batonReqs);
        return;
      }

      if (ev.event_type === "pacing_updated") {
        const mode = ev.payload.pacing_mode;
        if (
          mode === "quiet" ||
          mode === "balanced" ||
          mode === "active" ||
          mode === "manual"
        ) {
          setPacingMode(mode);
        }
        return;
      }

      if (ev.event_type === "class_checking") {
        setCheckingClass(true);
        setClassCheckNote(null);
        const pStates = ev.payload.persona_states as
          | Record<PersonaId, PersonaState>
          | undefined;
        if (pStates) setPersonaStates((prev) => ({ ...prev, ...pStates }));
        return;
      }

      if (ev.event_type === "class_checked") {
        setCheckingClass(false);
        const pStates = ev.payload.persona_states as
          | Record<PersonaId, PersonaState>
          | undefined;
        if (pStates) setPersonaStates((prev) => ({ ...prev, ...pStates }));
        const note = ev.payload.note;
        if (typeof note === "string") setClassCheckNote(note);
        return;
      }

      setEvents((prev) => [...prev.slice(-79), ev]);

      const pStates = ev.payload.persona_states as
        | Record<PersonaId, PersonaState>
        | undefined;
      if (pStates) {
        setPersonaStates((prev) => ({ ...prev, ...pStates }));
        setRaisedHands((prev) =>
          prev.filter((h) => pStates[h.actor_id as PersonaId] !== "disabled"),
        );
        setActiveQuestion((curr) =>
          curr && pStates[curr.actorId as PersonaId] === "disabled"
            ? null
            : curr,
        );
      }

      const batonReqs = ev.payload.pending_baton_requests as
        | string[]
        | undefined;
      if (Array.isArray(batonReqs)) setPendingBatonRequests(batonReqs);

      if (ev.event_type === "canvas_snapshot") {
        if (ev.payload.cleared === true) {
          setLatestSnapshot({ __cleared_seq: ev.seq_id });
          setSemanticSummary("(Blank canvas)");
        } else {
          const doc = ev.payload.tldraw_document as
            | Record<string, unknown>
            | undefined;
          if (doc && ev.actor_id !== identity.userId) setLatestSnapshot(doc);
          const graph = ev.payload.semantic_graph as
            | { prompt_summary?: string }
            | undefined;
          if (graph?.prompt_summary) setSemanticSummary(graph.prompt_summary);
        }
      } else if (ev.event_type === "canvas_delta") {
        const graph = ev.payload.semantic_graph as
          | { prompt_summary?: string }
          | undefined;
        if (graph?.prompt_summary) setSemanticSummary(graph.prompt_summary);
      } else if (ev.event_type === "transcript_chunk") {
        const ver = ev.payload.verification as VerifiedTranscript | undefined;
        if (ver) {
          setTranscriptSegments((prev) => [...prev.slice(-11), ver]);
        }
      } else if (ev.event_type === "transcript_correction") {
        const targetSeqId = Number(ev.payload.target_seq_id ?? 0);
        const updatedTokens = ev.payload.tokens as WordToken[] | undefined;
        const rebuiltText = String(ev.payload.full_text ?? "");
        if (targetSeqId && Array.isArray(updatedTokens)) {
          setTranscriptSegments((prev) =>
            prev.map((seg) =>
              seg.seq_id === targetSeqId
                ? {
                    ...seg,
                    tokens: updatedTokens,
                    full_text: rebuiltText,
                    uncertain_count: updatedTokens.filter(
                      (t) => t.status === "uncertain",
                    ).length,
                  }
                : seg,
            ),
          );
        }
      } else if (ev.event_type === "hand_raise") {
        const targetId = String(ev.payload.target_actor_id || ev.actor_id);
        const item: RaisedHandItem = {
          actor_id: targetId,
          actor_type: ev.actor_type,
          urgency: Number(ev.payload.urgency ?? 0.7),
          question_preview: String(ev.payload.question_preview ?? ""),
          seq_id: ev.seq_id,
        };
        setRaisedHands((prev) => [
          ...prev.filter((h) => h.actor_id !== targetId),
          item,
        ]);
        setClassCheckNote(null);
      } else if (
        ev.event_type === "grant_floor" ||
        ev.event_type === "hand_lower"
      ) {
        const targetId = String(ev.payload.target_actor_id || ev.actor_id);
        setRaisedHands((prev) => prev.filter((h) => h.actor_id !== targetId));
        if (ev.event_type === "grant_floor") {
          if (ev.payload.tts_cue) {
            setLatestTtsCue(ev.payload.tts_cue as TtsCue);
          }
          const qText = String(ev.payload.question_text ?? "");
          if (qText) {
            setActiveQuestion({
              actorId: targetId,
              questionText: qText,
              triggerReason: String(ev.payload.trigger_reason ?? ""),
              citationIds: Array.isArray(ev.payload.citation_ids)
                ? (ev.payload.citation_ids as string[])
                : [],
            });
          }
        } else {
          setActiveQuestion((curr) =>
            curr?.actorId === targetId ? null : curr,
          );
        }
      } else if (ev.event_type === "baton_transfer") {
        const presenter = ev.payload.active_presenter_id;
        if (typeof presenter === "string") {
          setActivePresenterOverride(presenter);
        }
      } else if (ev.event_type === "interview_turn") {
        const cue = ev.payload.tts_cue as TtsCue | undefined;
        if (cue?.text) {
          setLatestTtsCue({ ...cue });
        }
      } else if (ev.event_type === "context_updated") {
        setContextVersion((v) => v + 1);
      } else if (ev.event_type === "action_rejected") {
        setCheckingClass(false);
        setSocketError(String(ev.payload.detail ?? "Action not permitted"));
      } else if (ev.event_type === "session_completed") {
        cancelled = true;
        setSessionCompleted(true);
        setConnectionStatus("closed");
      }
    };

    const connect = async () => {
      if (cancelled) return;
      setConnectionStatus(attempt === 0 ? "connecting" : "reconnecting");
      const token = await getAuthToken();
      if (cancelled) return;
      const params = new URLSearchParams({
        after_seq: String(lastSeqRef.current),
        dev_user_id: identity.userId,
        dev_workspace_id: identity.workspaceId,
        dev_role: identity.role,
      });
      if (token) {
        params.set("token", token);
      } else if (identity.userId.startsWith("guest_")) {
        params.set("guest_id", identity.userId.slice("guest_".length));
      }
      const ws = new WebSocket(
        `${getWsBaseUrl()}/ws/sessions/${sessionId}?${params.toString()}`,
      );
      wsRef.current = ws;

      ws.onopen = () => {
        if (cancelled) return;
        attempt = 0;
        setConnectionStatus("connected");
        const aiCfg = loadAiSettings();
        if (isCustomAiActive(aiCfg)) {
          ws.send(
            JSON.stringify({
              event_type: "configure_ai",
              payload: {
                provider: aiCfg.provider,
                api_key: aiCfg.apiKey,
                model: aiCfg.model,
                base_url: aiCfg.baseUrl,
              },
            }),
          );
        }
      };

      ws.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(String(msg.data)) as ClassroomEvent;
          applyEvent(parsed);
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onclose = (ev) => {
        if (cancelled) return;
        setCheckingClass(false);
        if (ev.code === 4409 || ev.code === 1000) {
          cancelled = true;
          setSessionCompleted(true);
          setConnectionStatus("closed");
          return;
        }
        if (ev.code === 1008) {
          cancelled = true;
          setSocketError(
            "Authentication required or session access denied. Please sign in and reload.",
          );
          setConnectionStatus("closed");
          return;
        }
        setConnectionStatus("reconnecting");
        attempt += 1;
        const delayMs = Math.min(8000, 1000 * 2 ** (attempt - 1));
        reconnectTimer = setTimeout(() => {
          void connect();
        }, delayMs);
      };
    };

    void connect();
    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, [sessionId, identity.userId, identity.workspaceId, identity.role, enabled]);

  const sendEvent = useCallback(
    (eventType: string, payload: Record<string, unknown>) => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        if (eventType === "evaluate_classroom") {
          setCheckingClass(true);
          setClassCheckNote(null);
        } else if (eventType === "set_pacing_mode") {
          const mode = payload.pacing_mode;
          if (
            mode === "quiet" ||
            mode === "balanced" ||
            mode === "active" ||
            mode === "manual"
          ) {
            setPacingMode(mode);
          }
        }
        ws.send(JSON.stringify({ event_type: eventType, payload }));
        return true;
      }
      return false;
    },
    [],
  );

  const clearSocketError = useCallback(() => setSocketError(null), []);

  return {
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
  };
}
