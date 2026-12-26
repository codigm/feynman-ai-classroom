export type UserRole = "teacher" | "student" | "peer_student";

export type PersonaId = "priya" | "marcus" | "jamie" | "ash" | "sam";

export type PersonaState =
  | "idle"
  | "listening"
  | "drafting"
  | "hand_raised"
  | "speaking"
  | "cooldown"
  | "disabled";

export type PacingMode = "quiet" | "balanced" | "active" | "manual";

export interface PersonaProfile {
  id: PersonaId;
  name: string;
  archetype: string;
  focus: string;
  colorVar: string;
  hex: string;
}

export const PERSONA_PROFILES: readonly PersonaProfile[] = [
  {
    id: "priya",
    name: "Priya",
    archetype: "The Intellectual",
    focus: "Formal definitions, edge cases & bounds",
    colorVar: "var(--persona-priya)",
    hex: "#3B82F6",
  },
  {
    id: "marcus",
    name: "Marcus",
    archetype: "The Creative",
    focus: "Real-world analogies & system design",
    colorVar: "var(--persona-marcus)",
    hex: "#8B5CF6",
  },
  {
    id: "jamie",
    name: "Jamie",
    archetype: "The Learner",
    focus: "Plain English & undefined jargon",
    colorVar: "var(--persona-jamie)",
    hex: "#10B981",
  },
  {
    id: "ash",
    name: "Ash",
    archetype: "The Challenger",
    focus: "Trade-offs & skeptical counterexamples",
    colorVar: "var(--persona-ash)",
    hex: "#EF4444",
  },
  {
    id: "sam",
    name: "Sam",
    archetype: "The Observer",
    focus: "Syllabus gaps & overlooked links",
    colorVar: "var(--persona-sam)",
    hex: "#F59E0B",
  },
] as const;

export interface DevIdentity {
  userId: string;
  workspaceId: string;
  role: UserRole;
}

export interface SessionDto {
  id: string;
  workspace_id: string;
  host_user_id: string;
  active_presenter_id: string;
  title: string;
  target_level: "beginner" | "undergraduate" | "senior_architect";
  syllabus_dag: { topics?: string[] };
  status: string;
  is_public: boolean;
  invite_code: string;
  replay_audio_url?: string | null;
  started_at?: string | null;
  initial_listening_seconds?: number;
}

export interface RaisedHandItem {
  actor_id: string;
  actor_type: string;
  urgency: number;
  question_preview: string;
  seq_id: number;
}

export interface ClassroomEvent {
  seq_id: number;
  session_id: string;
  actor_type: string;
  actor_id: string;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface WordToken {
  index: number;
  text: string;
  confidence: number;
  status: "verified" | "uncertain" | "corrected";
  suggestion: string | null;
}

export interface VerifiedTranscript {
  seq_id: number;
  tokens: WordToken[];
  full_text: string;
  uncertain_count: number;
  unexplained_jargon: string[];
  overall_confidence: number;
}

export interface ParticipantPresence {
  user_id: string;
  role: string;
}

export interface LiveKitTokenDto {
  mode: "livekit" | "browser_fallback";
  livekit_url: string | null;
  token: string | null;
  room_name: string;
  can_publish: boolean;
}

export interface TtsCue {
  persona_id: string;
  text: string;
  pitch: number;
  rate: number;
  voice_hint: string;
  cache_key: string;
}

export interface ContextDocumentDto {
  id: string;
  title: string;
  file_sha256: string;
  chunk_count: number;
}

export interface ClarificationQuestionDto {
  id: string;
  concept: string;
  question: string;
}

export interface ContextAssessmentDto {
  sufficiency_score: number;
  ready: boolean;
  missing_concepts: string[];
  questions: ClarificationQuestionDto[];
}

export interface ContextStateDto {
  session_id: string;
  documents: ContextDocumentDto[];
  expected_concepts: string[];
  detected_concepts: string[];
  approved_concepts: string[];
  rejected_concepts: string[];
  assessment: ContextAssessmentDto;
  ingestion?: {
    document_id: string;
    title: string;
    total_chunks: number;
    chunks_added: number;
    chunks_reused: number;
  };
}

export interface GateDiffItemDto {
  item_id: string;
  row_id: string;
  column: string;
  label: string;
  current_value: string;
  proposed_value?: string;
  proposed_action: string;
}

export interface ApprovalMutationDto {
  id: string;
  workspace_id: string;
  requested_by_id: string;
  action_type: string;
  target_table: string;
  diff_preview: {
    session_id?: string | null;
    items?: GateDiffItemDto[];
    executed_item_ids?: string[];
  };
  payload_sha256: string;
  status: "pending" | "approved" | "rejected";
  approved_by_id: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface TopicCoverageDto {
  topic: string;
  status: "covered" | "partial" | "missed";
  evidence: string;
}

export interface EvaluationReportDto {
  id: string;
  session_id: string;
  workspace_id: string;
  syllabus_coverage: {
    topics?: TopicCoverageDto[];
    persona_summary?: Record<string, string>;
  };
  strengths: string[];
  gaps_identified: string[];
  overall_score: number;
  pdf_report_url: string | null;
  generated_at: string;
}

export interface CanvasSnapshotSummaryDto {
  seq_id: number;
  prompt_summary: string;
  image_data_url?: string | null;
  captured_at: string;
}

export interface SessionReportBundleDto {
  session: {
    id: string;
    title: string;
    target_level: string;
    status: string;
    replay_audio_url?: string | null;
  };
  report: EvaluationReportDto;
  replay_events: Array<{
    seq_id: number;
    actor_type: string;
    actor_id: string;
    event_type: string;
    payload: Record<string, unknown>;
    created_at: string;
  }>;
  canvas_snapshots?: CanvasSnapshotSummaryDto[];
}

export interface SreIncidentDto {
  id: string;
  sentry_issue_id: string;
  fingerprint_sha256: string;
  status: string;
  pr_url: string | null;
  created_at: string;
  gate: {
    mutation_id: string;
    status: string;
    payload_sha256: string;
    diff_preview: {
      triage?: {
        suspected_file: string;
        root_cause: string;
        reproduction_test: string;
      };
      fix?: {
        target_file: string;
        branch_name: string;
        patch_diff: string;
        explanation: string;
      };
      critic?: {
        approved_for_pr: boolean;
        security_warnings: string[];
        review_notes: string;
      };
    };
  } | null;
}
