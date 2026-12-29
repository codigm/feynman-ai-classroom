import { getAiHeaders, type AiSettings } from "@/lib/aiSettings";
import type {
  ApprovalMutationDto,
  ContextStateDto,
  DevIdentity,
  EvaluationReportDto,
  InterviewCompanyDto,
  InterviewFeedbackStyle,
  InterviewRoundLength,
  InterviewSeniority,
  InterviewStateDto,
  InterviewType,
  LiveKitTokenDto,
  ParticipantPresence,
  SessionDto,
  SessionMode,
  SessionReportBundleDto,
  SreIncidentDto,
  TtsCue,
  UserRole,
} from "@/lib/contracts";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (configured) {
    return configured.replace(/\/$/, "");
  }
  if (typeof window !== "undefined") {
    const protocol = window.location.protocol === "https:" ? "https:" : "http:";
    return `${protocol}//${window.location.hostname}:8000`;
  }
  return "http://localhost:8000";
}

export function getWsBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_WS_URL?.trim();
  if (configured) {
    return configured.replace(/\/$/, "");
  }
  if (typeof window !== "undefined") {
    const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${wsProtocol}//${window.location.hostname}:8000`;
  }
  return "ws://localhost:8000";
}

async function fetchBackend(path: string, init?: RequestInit): Promise<Response> {
  const baseUrl = getApiBaseUrl();
  try {
    return await fetch(`${baseUrl}${path}`, init);
  } catch (err) {
    const reason = err instanceof Error ? err.message : String(err);
    const isLocal =
      baseUrl.includes("localhost") || baseUrl.includes("127.0.0.1");
    throw new Error(
      isLocal
        ? `Cannot reach backend API at ${baseUrl} (${reason}). Start FastAPI on port 8000 (pass --host 0.0.0.0 for LAN access).`
        : `Cannot reach backend API at ${baseUrl} (${reason}). If the free server just woke up, wait ~30–50 seconds and refresh.`,
    );
  }
}

const IDENTITY_STORAGE_KEY = "feynman_dev_identity_v1";

let authTokenGetter: (() => Promise<string | null>) | null = null;

export function setAuthTokenGetter(
  getter: (() => Promise<string | null>) | null,
): void {
  authTokenGetter = getter;
}

export async function getAuthToken(): Promise<string | null> {
  if (!authTokenGetter) return null;
  try {
    return await authTokenGetter();
  } catch {
    return null;
  }
}

const GUEST_ID_STORAGE_KEY = "feynman_guest_id_v1";

export function getOrCreateGuestId(): string {
  if (typeof window === "undefined") return "";
  try {
    const existing = window.localStorage.getItem(GUEST_ID_STORAGE_KEY)?.trim();
    if (existing && /^[a-zA-Z0-9_-]{8,64}$/.test(existing)) {
      return existing;
    }
    const generated =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID().replace(/-/g, "")
        : `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
    window.localStorage.setItem(GUEST_ID_STORAGE_KEY, generated);
    return generated;
  } catch {
    return "";
  }
}

async function buildAuthHeaders(
  identity: DevIdentity,
  extra?: HeadersInit,
  aiOverride?: AiSettings,
): Promise<Record<string, string>> {
  const token = await getAuthToken();
  const base: Record<string, string> = {
    "x-dev-user-id": identity.userId,
    "x-dev-workspace-id": identity.workspaceId,
    "x-dev-role": identity.role,
    ...getAiHeaders(aiOverride),
  };
  if (token) {
    base.Authorization = `Bearer ${token}`;
  } else if (identity.userId.startsWith("guest_")) {
    const rawGuestId = identity.userId.slice("guest_".length);
    if (rawGuestId) {
      base["X-Guest-Id"] = rawGuestId;
    }
  }
  if (extra && !(extra instanceof Headers) && !Array.isArray(extra)) {
    Object.assign(base, extra);
  }
  return base;
}

export async function testAiConnection(
  identity: DevIdentity,
  aiOverride?: AiSettings,
): Promise<{
  ok: boolean;
  provider: string;
  model: string;
  latency_ms: number;
  reply?: string;
  error?: string;
}> {
  const headers = await buildAuthHeaders(
    identity,
    { "Content-Type": "application/json" },
    aiOverride,
  );
  const res = await fetchBackend("/api/v1/ai/test", {
    method: "POST",
    headers,
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`AI test ${res.status}: ${errText || res.statusText}`);
  }
  return (await res.json()) as {
    ok: boolean;
    provider: string;
    model: string;
    latency_ms: number;
    reply?: string;
    error?: string;
  };
}

export const DEFAULT_IDENTITY: DevIdentity = {
  userId: "dev-user-1",
  workspaceId: "dev-workspace-1",
  role: "teacher",
};

export function loadDevIdentity(): DevIdentity {
  if (typeof window === "undefined") {
    return DEFAULT_IDENTITY;
  }
  try {
    const raw = window.localStorage.getItem(IDENTITY_STORAGE_KEY);
    if (!raw) return DEFAULT_IDENTITY;
    const parsed = JSON.parse(raw) as Partial<DevIdentity>;
    const role: UserRole =
      parsed.role === "student" || parsed.role === "peer_student"
        ? parsed.role
        : "teacher";
    return {
      userId: parsed.userId?.trim() || DEFAULT_IDENTITY.userId,
      workspaceId: parsed.workspaceId?.trim() || DEFAULT_IDENTITY.workspaceId,
      role,
    };
  } catch {
    return DEFAULT_IDENTITY;
  }
}

export function saveDevIdentity(identity: DevIdentity): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(IDENTITY_STORAGE_KEY, JSON.stringify(identity));
}

async function apiFetch<T>(
  path: string,
  identity: DevIdentity,
  init?: RequestInit,
): Promise<T> {
  const headers = await buildAuthHeaders(identity, init?.headers);
  if (!headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const res = await fetchBackend(path, {
    ...init,
    headers,
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`API ${res.status}: ${errText || res.statusText}`);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export function listSessions(identity: DevIdentity): Promise<SessionDto[]> {
  return apiFetch<SessionDto[]>("/api/v1/sessions", identity);
}

export function createSession(
  identity: DevIdentity,
  body: {
    title: string;
    target_level: "beginner" | "undergraduate" | "senior_architect";
    syllabus_topics: string[];
    is_public: boolean;
    mode?: SessionMode;
    target_company?: string;
    interview_type?: InterviewType;
    seniority?: InterviewSeniority;
    round_length?: InterviewRoundLength;
    feedback_style?: InterviewFeedbackStyle;
  },
): Promise<SessionDto> {
  return apiFetch<SessionDto>("/api/v1/sessions", identity, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function listInterviewCompanies(
  identity: DevIdentity,
): Promise<InterviewCompanyDto[]> {
  return apiFetch<InterviewCompanyDto[]>("/api/v1/interview/companies", identity);
}

export function runInterviewTurn(
  identity: DevIdentity,
  sessionId: string,
  body: {
    action: "start" | "done_answering" | "hint" | "skip";
    answer_text?: string;
    notes_text?: string;
    image_data_url?: string;
  },
): Promise<{
  session_id: string;
  action?: string;
  interview_state: InterviewStateDto;
  hint_text?: string;
  tts_cue: TtsCue | null;
}> {
  return apiFetch(`/api/v1/sessions/${sessionId}/interview/turn`, identity, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function getSession(
  identity: DevIdentity,
  sessionId: string,
): Promise<SessionDto> {
  return apiFetch<SessionDto>(`/api/v1/sessions/${sessionId}`, identity);
}

export function joinSessionByCode(
  identity: DevIdentity,
  inviteCode: string,
): Promise<SessionDto> {
  return apiFetch<SessionDto>(
    `/api/v1/sessions/join/${encodeURIComponent(inviteCode)}`,
    identity,
    { method: "POST" },
  );
}

export function transferBaton(
  identity: DevIdentity,
  sessionId: string,
  newPresenterId: string,
): Promise<SessionDto> {
  return apiFetch<SessionDto>(`/api/v1/sessions/${sessionId}/baton`, identity, {
    method: "POST",
    body: JSON.stringify({ new_presenter_id: newPresenterId }),
  });
}

export function deleteSession(
  identity: DevIdentity,
  sessionId: string,
): Promise<void> {
  return apiFetch<void>(`/api/v1/sessions/${sessionId}`, identity, {
    method: "DELETE",
  });
}

export function getLiveKitToken(
  identity: DevIdentity,
  sessionId: string,
): Promise<LiveKitTokenDto> {
  return apiFetch<LiveKitTokenDto>(
    `/api/v1/sessions/${sessionId}/livekit-token`,
    identity,
    { method: "POST" },
  );
}

export function getSessionParticipants(
  identity: DevIdentity,
  sessionId: string,
): Promise<{
  session_id: string;
  active_presenter_id: string;
  connected: ParticipantPresence[];
  registered: ParticipantPresence[];
}> {
  return apiFetch(`/api/v1/sessions/${sessionId}/participants`, identity);
}

export function updateGlossaryTerms(
  identity: DevIdentity,
  sessionId: string,
  terms: string[],
  explainedTerms: string[] = [],
): Promise<{ session_id: string; added_terms: number; explained_count: number }> {
  return apiFetch(`/api/v1/sessions/${sessionId}/glossary`, identity, {
    method: "POST",
    body: JSON.stringify({ terms, explained_terms: explainedTerms }),
  });
}

export function togglePersonaMute(
  identity: DevIdentity,
  sessionId: string,
  personaId: string,
  muted: boolean,
): Promise<{ persona_id: string; state: string }> {
  return apiFetch(`/api/v1/sessions/${sessionId}/personas/${personaId}/mute`, identity, {
    method: "POST",
    body: JSON.stringify({ muted }),
  });
}

export function triggerAgentEvaluation(
  identity: DevIdentity,
  sessionId: string,
  latestText = "",
): Promise<{ session_id: string; raised: unknown[] }> {
  return apiFetch(`/api/v1/sessions/${sessionId}/agents/evaluate`, identity, {
    method: "POST",
    body: JSON.stringify({ latest_text: latestText }),
  });
}

export function getSessionContext(
  identity: DevIdentity,
  sessionId: string,
): Promise<ContextStateDto> {
  return apiFetch<ContextStateDto>(
    `/api/v1/sessions/${sessionId}/context`,
    identity,
  );
}

export async function uploadContextDocument(
  identity: DevIdentity,
  sessionId: string,
  payload: { file?: File; title?: string; textContent?: string },
): Promise<ContextStateDto> {
  const form = new FormData();
  if (payload.file) form.append("file", payload.file);
  if (payload.title) form.append("title", payload.title);
  if (payload.textContent) form.append("text_content", payload.textContent);

  const res = await fetchBackend(
    `/api/v1/sessions/${sessionId}/context/upload`,
    {
      method: "POST",
      headers: await buildAuthHeaders(identity),
      body: form,
    },
  );
  if (!res.ok) {
    throw new Error(`Upload ${res.status}: ${await res.text()}`);
  }
  return (await res.json()) as ContextStateDto;
}

export function submitPreflightChecklist(
  identity: DevIdentity,
  sessionId: string,
  body: {
    approved_concepts: string[];
    rejected_concepts: string[];
    clarifications: Array<{ concept: string; question: string; answer: string }>;
  },
): Promise<ContextStateDto> {
  return apiFetch<ContextStateDto>(
    `/api/v1/sessions/${sessionId}/context/preflight`,
    identity,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export function dropMidSessionNote(
  identity: DevIdentity,
  sessionId: string,
  title: string,
  textContent: string,
): Promise<{
  document_id: string;
  title: string;
  chunks_added: number;
  chunks_reused: number;
}> {
  return apiFetch(`/api/v1/sessions/${sessionId}/context/note`, identity, {
    method: "POST",
    body: JSON.stringify({ title, text_content: textContent }),
  });
}

export function addContextUrl(
  identity: DevIdentity,
  sessionId: string,
  url: string,
  title?: string,
): Promise<
  ContextStateDto & {
    ingestion?: {
      document_id: string;
      title: string;
      total_chunks: number;
      chunks_added: number;
      chunks_reused: number;
    };
  }
> {
  return apiFetch(`/api/v1/sessions/${sessionId}/context/url`, identity, {
    method: "POST",
    body: JSON.stringify({ url, ...(title?.trim() ? { title: title.trim() } : {}) }),
  });
}

export function addGithubProject(
  identity: DevIdentity,
  sessionId: string,
  repoUrl: string,
): Promise<ContextStateDto> {
  return apiFetch(`/api/v1/sessions/${sessionId}/context/github`, identity, {
    method: "POST",
    body: JSON.stringify({ repo_url: repoUrl }),
  });
}

export async function uploadZipProject(
  identity: DevIdentity,
  sessionId: string,
  file: File,
): Promise<ContextStateDto> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetchBackend(`/api/v1/sessions/${sessionId}/context/zip`, {
    method: "POST",
    headers: await buildAuthHeaders(identity),
    body: form,
  });
  if (!res.ok) {
    throw new Error(`ZIP upload ${res.status}: ${await res.text()}`);
  }
  return (await res.json()) as ContextStateDto;
}

export async function uploadProjectScreenshot(
  identity: DevIdentity,
  sessionId: string,
  file: File,
): Promise<ContextStateDto> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetchBackend(
    `/api/v1/sessions/${sessionId}/context/screenshot`,
    {
      method: "POST",
      headers: await buildAuthHeaders(identity),
      body: form,
    },
  );
  if (!res.ok) {
    throw new Error(`Screenshot upload ${res.status}: ${await res.text()}`);
  }
  return (await res.json()) as ContextStateDto;
}

export function prepareGateMutation(
  identity: DevIdentity,
  body: {
    action_type:
      | "cleanup_unused_rows"
      | "clear_canvas"
      | "toggle_room_privacy"
      | "revise_persona_memory";
    target_table: string;
    session_id?: string;
    proposed_changes?: Record<string, unknown>;
  },
): Promise<ApprovalMutationDto> {
  return apiFetch<ApprovalMutationDto>("/api/v1/gates/prepare", identity, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function approveGateMutation(
  identity: DevIdentity,
  mutationId: string,
  expectedPayloadSha256: string,
  approvedItemIds: string[],
): Promise<ApprovalMutationDto> {
  return apiFetch<ApprovalMutationDto>(
    `/api/v1/gates/${mutationId}/approve`,
    identity,
    {
      method: "POST",
      body: JSON.stringify({
        expected_payload_sha256: expectedPayloadSha256,
        approved_item_ids: approvedItemIds,
      }),
    },
  );
}

export function rejectGateMutation(
  identity: DevIdentity,
  mutationId: string,
): Promise<ApprovalMutationDto> {
  return apiFetch<ApprovalMutationDto>(
    `/api/v1/gates/${mutationId}/reject`,
    identity,
    { method: "POST" },
  );
}

export function generateSessionReport(
  identity: DevIdentity,
  sessionId: string,
): Promise<EvaluationReportDto> {
  return apiFetch<EvaluationReportDto>(
    `/api/v1/sessions/${sessionId}/evaluate`,
    identity,
    { method: "POST" },
  );
}

export function getSessionReport(
  identity: DevIdentity,
  sessionId: string,
): Promise<SessionReportBundleDto> {
  return apiFetch<SessionReportBundleDto>(
    `/api/v1/sessions/${sessionId}/report`,
    identity,
  );
}

export async function downloadReportPdfBlob(
  identity: DevIdentity,
  sessionId: string,
): Promise<Blob> {
  const res = await fetchBackend(
    `/api/v1/sessions/${sessionId}/report/pdf`,
    {
      headers: await buildAuthHeaders(identity),
    },
  );
  if (!res.ok) {
    throw new Error(`PDF ${res.status}: ${await res.text()}`);
  }
  return res.blob();
}

export async function transcribeVoiceChunk(
  identity: DevIdentity,
  sessionId: string,
  audioBlob: Blob,
): Promise<{ session_id: string; text: string; available: boolean }> {
  const form = new FormData();
  const ext = audioBlob.type.includes("ogg") ? "ogg" : "webm";
  form.append("file", audioBlob, `chunk-${Date.now()}.${ext}`);

  const res = await fetchBackend(
    `/api/v1/sessions/${sessionId}/voice/transcribe`,
    {
      method: "POST",
      headers: await buildAuthHeaders(identity),
      body: form,
    },
  );
  if (!res.ok) {
    throw new Error(`Voice transcribe ${res.status}: ${await res.text()}`);
  }
  return (await res.json()) as {
    session_id: string;
    text: string;
    available: boolean;
  };
}

export async function uploadReplayAudio(
  identity: DevIdentity,
  sessionId: string,
  audioBlob: Blob,
): Promise<{ session_id: string; replay_audio_url: string }> {
  const form = new FormData();
  const ext = audioBlob.type.includes("ogg") ? "ogg" : "webm";
  form.append("file", audioBlob, `replay-${sessionId}.${ext}`);

  const res = await fetchBackend(
    `/api/v1/sessions/${sessionId}/replay-audio`,
    {
      method: "POST",
      headers: await buildAuthHeaders(identity),
      body: form,
    },
  );
  if (!res.ok) {
    throw new Error(`Audio upload ${res.status}: ${await res.text()}`);
  }
  return (await res.json()) as { session_id: string; replay_audio_url: string };
}

export async function fetchReplayAudioBlob(
  identity: DevIdentity,
  sessionId: string,
): Promise<Blob> {
  const res = await fetchBackend(
    `/api/v1/sessions/${sessionId}/replay-audio`,
    {
      headers: await buildAuthHeaders(identity),
    },
  );
  if (!res.ok) {
    throw new Error(`Audio ${res.status}: ${await res.text()}`);
  }
  return res.blob();
}

export async function synthesizeSpeechAudio(
  identity: DevIdentity,
  sessionId: string,
  personaId: string,
  text: string,
): Promise<Blob> {
  const res = await fetchBackend(`/api/v1/sessions/${sessionId}/voice/speak`, {
    method: "POST",
    headers: await buildAuthHeaders(identity, {
      "Content-Type": "application/json",
    }),
    body: JSON.stringify({ persona_id: personaId, text }),
  });
  if (!res.ok) {
    throw new Error(`TTS ${res.status}`);
  }
  return res.blob();
}

export function listPublicSessions(
  identity: DevIdentity,
): Promise<SessionDto[]> {
  return apiFetch<SessionDto[]>("/api/v1/sessions/public", identity);
}

export function listSreIncidents(
  identity: DevIdentity,
): Promise<{ circuit_state: string; incidents: SreIncidentDto[] }> {
  return apiFetch("/api/v1/sre/incidents", identity);
}

export function triggerSentryWebhook(
  identity: DevIdentity,
  body: { sentry_issue_id: string; error_message: string; stack_trace: string },
): Promise<Record<string, unknown>> {
  return apiFetch("/api/v1/sre/sentry-webhook", identity, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function approveSreFixPr(
  identity: DevIdentity,
  incidentId: string,
  expectedPayloadSha256: string,
): Promise<{ incident_id: string; status: string; approved_by: string }> {
  return apiFetch(`/api/v1/sre/incidents/${incidentId}/approve-pr`, identity, {
    method: "POST",
    body: JSON.stringify({ expected_payload_sha256: expectedPayloadSha256 }),
  });
}
