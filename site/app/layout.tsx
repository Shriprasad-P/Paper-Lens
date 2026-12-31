import type { Metadata } from "next";

import "katex/dist/katex.min.css";
import "@xyflow/react/dist/style.css";
import "./globals.css";
import "./paper-view.css";
import "./site.css";
import { REPO_URL } from "../lib/links";

export const metadata: Metadata = {
  metadataBase: process.env.NEXT_PUBLIC_SITE_URL ? new URL(process.env.NEXT_PUBLIC_SITE_URL) : undefined,
  title: { default: "PaperLens", template: "%s | PaperLens" },
  description: "Famous research papers explained in plain words, with a source for every claim.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <header className="site-header">
          {/* A plain link keeps the exported pages working on any static host. */}
          {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
          <a href="/" className="site-name">PaperLens</a>
          <a href={REPO_URL} className="site-star">Star on GitHub</a>
        </header>
        {children}
      </body>
    </html>
  );
}
