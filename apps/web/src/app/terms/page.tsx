import Link from "next/link";

export default function TermsPage() {
  return (
    <main className="mx-auto max-w-3xl px-4 py-12 text-sm leading-relaxed text-[var(--text-secondary)]">
      <Link href="/" className="text-xs text-blue-400 hover:underline">
        ← Back to Lobby
      </Link>
      <h1 className="mt-4 text-2xl font-bold text-[var(--text-primary)]">
        Terms of Service
      </h1>
      <p className="mt-1 text-xs text-[var(--text-muted)]">
        Last updated: December 28, 2026
      </p>

      <section className="mt-6 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            1. Educational &amp; Practice Tool
          </h2>
          <p className="mt-1">
            Feynman AI Classroom provides AI-generated teaching questions,
            mock interviews, and evaluation reports for learning and interview
            preparation. AI outputs may be inaccurate and should not be treated
            as guaranteed hiring decisions or professional advice.
          </p>
        </div>

        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            2. Acceptable Use &amp; Rate Limits
          </h2>
          <p className="mt-1">
            You agree not to abuse, scrape, overload, or bypass rate limits on
            this service, or submit malicious archives, private internal URLs,
            or content you lack permission to share.
          </p>
        </div>

        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            3. Your API Keys &amp; Costs
          </h2>
          <p className="mt-1">
            When using Bring Your Own AI (BYOK), you remain responsible for
            complying with your chosen provider&apos;s terms and any API usage
            fees billed to your account.
          </p>
        </div>

        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            4. Availability
          </h2>
          <p className="mt-1">
            The service is provided &quot;as is&quot; without warranties of
            uninterrupted uptime or data permanence.
          </p>
        </div>
      </section>
    </main>
  );
}
