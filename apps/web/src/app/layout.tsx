import type { Metadata } from "next";
import { ClerkProvider } from "@clerk/nextjs";
import { ClerkAuthBridge } from "@/components/auth/ClerkAuthBridge";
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
            <ClerkAuthBridge />
            {children}
          </ClerkProvider>
        ) : (
          children
        )}
      </body>
    </html>
  );
}
