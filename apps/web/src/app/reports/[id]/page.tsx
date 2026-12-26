"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  Award,
  CheckCircle2,
  Clock,
  Download,
  History,
} from "lucide-react";
import {
  DEFAULT_IDENTITY,
  downloadReportPdfBlob,
  fetchReplayAudioBlob,
  getSessionReport,
  loadDevIdentity,
} from "@/lib/api";
import type { DevIdentity, SessionReportBundleDto } from "@/lib/contracts";

export default function SessionReportPage() {
  const params = useParams<{ id: string }>();
  const sessionId = params.id;

  const [identity, setIdentity] = useState<DevIdentity>(DEFAULT_IDENTITY);
  const [bundle, setBundle] = useState<SessionReportBundleDto | null>(null);
  const [replayIndex, setReplayIndex] = useState<number>(0);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    const id = loadDevIdentity();
    setIdentity(id);
    let createdObjectUrl: string | null = null;
    getSessionReport(id, sessionId)
      .then((data) => {
        setBundle(data);
        setReplayIndex(Math.max(0, data.replay_events.length - 1));
        if (data.session.replay_audio_url) {
          void fetchReplayAudioBlob(id, sessionId)
            .then((blob) => {
              createdObjectUrl = URL.createObjectURL(blob);
              setAudioUrl(createdObjectUrl);
            })
            .catch(() => undefined);
        }
      })
      .catch((err) => {
        setError(
          err instanceof Error ? err.message : "Failed to load report",
        );
      });
    return () => {
      if (createdObjectUrl) URL.revokeObjectURL(createdObjectUrl);
    };
  }, [sessionId]);

  const handleDownloadPdf = async () => {
    setDownloading(true);
    try {
      const blob = await downloadReportPdfBlob(identity, sessionId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `feynman-report-${sessionId.slice(0, 8)}.pdf`;
      link.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloading(false);
    }
  };

  if (error) {
    return (
      <main className="mx-auto max-w-2xl p-space-8">
        <div className="rounded-[var(--radius-lg)] border border-red-500/40 bg-red-500/10 p-space-6 text-sm text-red-200">
          {error}
        </div>
      </main>
    );
  }

  if (!bundle) {
    return (
      <main className="flex min-h-screen items-center justify-center text-sm text-[var(--text-secondary)]">
        Loading Feynman evaluation report...
      </main>
    );
  }

  const {
    session,
    report,
    replay_events: replayEvents,
    canvas_snapshots: canvasSnapshots = [],
  } = bundle;
  const topics = report.syllabus_coverage.topics ?? [];
  const personaSummary = report.syllabus_coverage.persona_summary ?? {};
  const activeReplay = replayEvents[replayIndex];
  const matchedSnapshot = activeReplay
    ? [...canvasSnapshots]
        .reverse()
        .find((snap) => snap.seq_id <= activeReplay.seq_id)
    : canvasSnapshots[canvasSnapshots.length - 1];

  return (
    <main className="mx-auto max-w-6xl px-space-4 py-space-8">
      <header className="mb-space-6 flex flex-wrap items-center justify-between gap-space-4 rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6">
        <div>
          <div className="mb-space-2 flex items-center gap-space-2">
            <Link
              href={session.status === "completed" ? "/" : `/room/${session.id}`}
              className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-2.5 py-1 text-xs text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              {session.status === "completed" ? "Back to Lobby" : "Back to Room"}
            </Link>
            <span className="rounded-[var(--radius-full)] bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium capitalize text-emerald-300">
              {session.status}
            </span>
          </div>
          <h1 className="text-xl font-bold text-[var(--text-primary)]">
            {session.title} — Feynman Mastery Report
          </h1>
          <p className="text-xs text-[var(--text-muted)]">
            Target Audience: {session.target_level}
          </p>
        </div>

        <div className="flex items-center gap-space-4">
          <div className="flex items-center gap-space-2 rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] px-space-4 py-space-2">
            <Award className="h-5 w-5 text-amber-400" />
            <div>
              <p className="text-[10px] uppercase text-[var(--text-muted)]">
                Mastery Score
              </p>
              <p className="text-lg font-bold text-[var(--text-primary)]">
                {report.overall_score.toFixed(1)}%
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={downloading}
            onClick={() => void handleDownloadPdf()}
            className="inline-flex items-center gap-space-2 rounded-[var(--radius-md)] bg-blue-600 px-space-4 py-space-2 text-xs font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
          >
            <Download className="h-4 w-4" />
            {downloading ? "Exporting..." : "Export PDF"}
          </button>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-space-6 lg:grid-cols-12">
        <section className="flex flex-col gap-space-4 lg:col-span-7">
          <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6">
            <h2 className="mb-space-3 text-base font-semibold">
              Syllabus Coverage Cross-Check
            </h2>
            {topics.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No syllabus outline provided for this session.
              </p>
            ) : (
              <div className="flex flex-col gap-space-2">
                {topics.map((entry) => (
                  <div
                    key={entry.topic}
                    className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-3"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium capitalize">
                        {entry.topic}
                      </span>
                      <span
                        className={`rounded-[var(--radius-full)] px-2 py-0.5 text-[11px] font-semibold uppercase ${
                          entry.status === "covered"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : entry.status === "partial"
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-rose-500/15 text-rose-300"
                        }`}
                      >
                        {entry.status}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-[var(--text-secondary)]">
                      {entry.evidence}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 gap-space-4 sm:grid-cols-2">
            <div className="rounded-[var(--radius-lg)] border border-emerald-500/30 bg-[var(--surface-panel)] p-space-4">
              <div className="mb-space-2 flex items-center gap-space-2 text-sm font-semibold text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
                What Went Well
              </div>
              <ul className="flex flex-col gap-space-2 text-xs text-[var(--text-secondary)]">
                {report.strengths.map((s) => (
                  <li key={s}>• {s}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-[var(--radius-lg)] border border-amber-500/30 bg-[var(--surface-panel)] p-space-4">
              <div className="mb-space-2 flex items-center gap-space-2 text-sm font-semibold text-amber-300">
                <AlertCircle className="h-4 w-4" />
                Gaps &amp; Points to Add
              </div>
              <ul className="flex flex-col gap-space-2 text-xs text-[var(--text-secondary)]">
                {report.gaps_identified.length === 0 ? (
                  <li>• All syllabus points covered cleanly.</li>
                ) : (
                  report.gaps_identified.map((g) => <li key={g}>• {g}</li>)
                )}
              </ul>
            </div>
          </div>
        </section>

        <aside className="flex flex-col gap-space-4 lg:col-span-5">
          <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6">
            <div className="mb-space-3 flex items-center gap-space-2">
              <History className="h-4 w-4 text-sky-400" />
              <h2 className="text-base font-semibold">
                Session Replay ({replayEvents.length} events)
              </h2>
            </div>

            {audioUrl ? (
              <div className="mb-space-3 rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-2">
                <p className="mb-1 text-[11px] font-medium text-[var(--text-secondary)]">
                  Recorded Voice Explanation
                </p>
                <audio controls className="w-full" src={audioUrl} />
              </div>
            ) : null}

            {replayEvents.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No events recorded in this session.
              </p>
            ) : (
              <div className="flex flex-col gap-space-3">
                <input
                  type="range"
                  min={0}
                  max={replayEvents.length - 1}
                  value={replayIndex}
                  onChange={(e) => setReplayIndex(Number(e.target.value))}
                  className="w-full"
                />
                {matchedSnapshot ? (
                  <div className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[#11131a] p-space-2">
                    <div className="mb-1 flex items-center justify-between text-[10px] text-[var(--text-muted)]">
                      <span>Whiteboard State (#{matchedSnapshot.seq_id})</span>
                      {matchedSnapshot.prompt_summary ? (
                        <span className="truncate max-w-[220px]">
                          {matchedSnapshot.prompt_summary}
                        </span>
                      ) : null}
                    </div>
                    {matchedSnapshot.image_data_url ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={matchedSnapshot.image_data_url}
                        alt={`Whiteboard snapshot #${matchedSnapshot.seq_id}`}
                        className="max-h-48 w-full rounded object-contain"
                      />
                    ) : (
                      <p className="py-3 text-center font-mono text-[11px] text-[var(--text-muted)]">
                        {matchedSnapshot.prompt_summary || "(Blank whiteboard)"}
                      </p>
                    )}
                  </div>
                ) : null}

                {activeReplay ? (
                  <div className="rounded-[var(--radius-md)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-3 text-xs">
                    <div className="mb-1 flex items-center justify-between text-[var(--text-muted)]">
                      <span className="font-mono">
                        #{activeReplay.seq_id} · {activeReplay.event_type}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-3 w-3" />
                        {activeReplay.actor_id}
                      </span>
                    </div>
                    {typeof activeReplay.payload.text === "string" &&
                    activeReplay.payload.text ? (
                      <p className="text-[var(--text-primary)]">
                        {activeReplay.payload.text}
                      </p>
                    ) : typeof activeReplay.payload.question_text === "string" &&
                      activeReplay.payload.question_text ? (
                      <p className="text-blue-200">
                        &ldquo;{activeReplay.payload.question_text}&rdquo;
                      </p>
                    ) : null}
                    <details className="mt-2">
                      <summary className="cursor-pointer text-[10px] text-[var(--text-muted)] hover:text-[var(--text-secondary)]">
                        Raw event payload
                      </summary>
                      <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-[var(--text-secondary)]">
                        {JSON.stringify(activeReplay.payload, null, 2)}
                      </pre>
                    </details>
                  </div>
                ) : null}
              </div>
            )}
          </div>

          <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-space-6">
            <h2 className="mb-space-3 text-base font-semibold">
              AI Student Cohort Notes
            </h2>
            <ul className="flex flex-col gap-space-2 text-xs text-[var(--text-secondary)]">
              {Object.entries(personaSummary).map(([pid, note]) => (
                <li
                  key={pid}
                  className="rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-elevated)] p-space-2"
                >
                  {note}
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
    </main>
  );
}
