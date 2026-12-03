import Link from "next/link";
import { BrandMark } from "@/components/mark";
import { SubNav } from "@/components/subnav";

export default function ProductLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="app">
      <div className="main-shell">
        <header className="topbar">
          <Link className="brand" href="/dashboard">
            <BrandMark />
            <span>TRACE</span>
          </Link>
          <div className="topbar-right">
            <Link className="text-button" href="/">
              {"←"} Back to home
            </Link>
            <span className="badge demo">Sample episodes</span>
            <span className="vertical-line" />
            <a className="text-button" href="https://github.com/Apramey006/Trace" target="_blank" rel="noreferrer">
              GitHub
            </a>
          </div>
        </header>
        <SubNav />
        <main>
          {children}
          <footer className="product-footer">
            <span>Trace / Warehouse root cause analysis</span>
            <span>
              Read-only investigation <span>{"·"}</span> No live monitoring or equipment controls
            </span>
          </footer>
        </main>
      </div>
    </div>
  );
}
