import type { Metadata } from "next";
import { ClerkProvider } from "@clerk/nextjs";
import {
  ClerkAppAuthProvider,
  DevAppAuthProvider,
} from "@/components/auth/AppAuthProvider";
import "./globals.css";

export const metadata: Metadata = {
  title: "Feynman AI Classroom",
  description:
    "Active Feynman learning engine with 5 AI student personas, collaborative tldraw canvas, and human approval gates.",
};

const hasClerkKey = Boolean(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY);

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] antialiased">
        {hasClerkKey ? (
          <ClerkProvider>
            <ClerkAppAuthProvider>{children}</ClerkAppAuthProvider>
          </ClerkProvider>
        ) : (
          <DevAppAuthProvider>{children}</DevAppAuthProvider>
        )}
      </body>
    </html>
  );
}
