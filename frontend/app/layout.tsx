import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "TRACE · Root cause analysis for warehouse robotics",
  description:
    "Evidence-citing root cause analysis for warehouse robotics incidents: every claim is backed by event IDs and checked by a deterministic verifier.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">
        <header style={{ borderBottom: "1px solid var(--border)", background: "var(--surface)" }}>
          <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
            <Link href="/" className="flex items-baseline gap-3">
              <span className="text-lg font-bold tracking-tight" style={{ color: "var(--accent)" }}>
                TRACE
              </span>
              <span className="hidden text-sm sm:inline" style={{ color: "var(--ink-2)" }}>
                Root cause analysis for warehouse robotics
              </span>
            </Link>
            <nav className="flex items-center gap-4 text-sm">
              <Link href="/" style={{ color: "var(--ink-2)" }}>
                Incidents
              </Link>
              <Link href="/upload" style={{ color: "var(--ink-2)" }}>
                Upload logs
              </Link>
              <Link href="/library" style={{ color: "var(--ink-2)" }}>
                Failure-mode library
              </Link>
              <a
                href="https://github.com/Apramey006/Trace"
                target="_blank"
                rel="noreferrer"
                style={{ color: "var(--ink-2)" }}
              >
                GitHub
              </a>
            </nav>
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-6 pb-24 pt-10">{children}</main>
      </body>
    </html>
  );
}
