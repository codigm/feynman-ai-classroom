import Link from "next/link";
import { SignIn } from "@clerk/nextjs";

const hasClerkKey = Boolean(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY);

export default function SignInPage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center gap-4 px-4 py-12">
      {hasClerkKey ? (
        <SignIn />
      ) : (
        <div className="rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] p-6 text-center text-sm">
          <h1 className="text-lg font-semibold">Authentication (Dev Mode)</h1>
          <p className="mt-2 text-xs text-[var(--text-secondary)]">
            Clerk keys are not configured. Set{" "}
            <code>NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY</code> and{" "}
            <code>CLERK_SECRET_KEY</code> to enable sign-in for production.
          </p>
          <Link
            href="/"
            className="mt-4 inline-block rounded-[var(--radius-md)] bg-blue-600 px-4 py-2 text-xs font-semibold text-white"
          >
            Back to Lobby
          </Link>
        </div>
      )}
    </main>
  );
}
