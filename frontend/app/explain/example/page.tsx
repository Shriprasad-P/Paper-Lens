"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { PaperView } from "../../components/paper-view";
import type { LaunchPaper } from "../../explain-models";
import { errorText, loadExample } from "../api";

export default function ExamplePage() {
  const [paper, setPaper] = useState<LaunchPaper | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { void loadExample().then(setPaper).catch((reason) => setError(errorText(reason))); }, []);

  if (!paper) return <main className="site-home">{error ? <p role="alert">{error}</p> : <p role="status">Opening the example…</p>}</main>;
  const reviewed = Boolean(paper.reviewedBy);
  return (
    <main className="site-paper">
      <div className="site-paper-head">
        <p><Link href="/explain">All papers</Link></p>
        <h1>{paper.title}</h1>
        <p>{paper.authors.join(", ")}</p>
        <p>
          Written by {paper.writerModel}, checked by {paper.checkerModel}.{" "}
          {reviewed ? `Reviewed by ${paper.reviewedBy} on ${paper.reviewedAt}.` : "Checked by AI. A person's final review is still in progress."}
        </p>
      </div>
      <PaperView paper={paper} reviewed={reviewed} />
    </main>
  );
}
