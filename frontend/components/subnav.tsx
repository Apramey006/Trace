"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS: [string, string, (p: string) => boolean][] = [
  ["/dashboard", "Dashboard", (p) => p.startsWith("/dashboard") || p.startsWith("/incident")],
  ["/upload", "Upload Logs", (p) => p.startsWith("/upload")],
  ["/library", "Failure Library", (p) => p.startsWith("/library")],
];

export function SubNav() {
  const pathname = usePathname();
  return (
    <div className="subnav-bar">
      <nav className="sub-nav" aria-label="Primary">
        {TABS.map(([href, label, isActive]) => (
          <Link key={href} href={href} className={isActive(pathname) ? "active" : ""}>
            {label}
          </Link>
        ))}
      </nav>
    </div>
  );
}
