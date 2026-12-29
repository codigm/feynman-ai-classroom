import Link from "next/link";

export default function PrivacyPage() {
  return (
    <main className="mx-auto max-w-3xl px-4 py-12 text-sm leading-relaxed text-[var(--text-secondary)]">
      <Link href="/" className="text-xs text-blue-400 hover:underline">
        ← Back to Lobby
      </Link>
      <h1 className="mt-4 text-2xl font-bold text-[var(--text-primary)]">
        Privacy Policy
      </h1>
      <p className="mt-1 text-xs text-[var(--text-muted)]">
        Last updated: December 28, 2026
      </p>

      <section className="mt-6 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            1. What You Upload &amp; Record
          </h2>
          <p className="mt-1">
            When you use Feynman AI Classroom, you may voluntarily provide
            resumes, job descriptions, public GitHub URLs, web links, zipped
            project archives, screenshots, whiteboard drawings, Markdown notes,
            and microphone audio to power AI classroom feedback and mock
            interviews.
          </p>
        </div>

        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            2. Bring Your Own AI Keys (BYOK)
          </h2>
          <p className="mt-1">
            If you add your own API key in <strong>AI Settings</strong>, it is
            stored solely in your browser&apos;s <code>localStorage</code> and
            forwarded per request over HTTPS. We never save user API keys in our
            database, never write them to logs, and scrub them from error
            monitoring reports.
          </p>
        </div>

        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            3. Third-Party Processors
          </h2>
          <p className="mt-1">
            Prompts, transcripts, images, and uploaded snippets are sent to the
            selected AI provider (Google Gemini by default, or the provider you
            configure in AI Settings). Live audio rooms may use LiveKit Cloud,
            authentication uses Clerk (when enabled), and crash diagnostics use
            Sentry.
          </p>
        </div>

        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            4. Do Not Upload Secrets
          </h2>
          <p className="mt-1">
            Please do not upload confidential employer code or credentials. Our
            ZIP importer automatically skips <code>.env*</code>, private keys,
            and <code>credentials.json</code>, and you can delete any classroom
            or interview session directly from the Lobby at any time.
          </p>
        </div>
      </section>
    </main>
  );
}
