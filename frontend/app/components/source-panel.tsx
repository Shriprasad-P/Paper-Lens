"use client";

import { useEffect, useRef } from "react";

import type { Source } from "../explain-models";

type Props = { claim: string; doubt?: string; sources: Source[]; arxivUrl: string | null; onClose: () => void };

export function SourcePanel({ claim, doubt, sources, arxivUrl, onClose }: Props) {
  const close = useRef<HTMLButtonElement>(null);

  // Opening another claim while the panel is open moves the reader back to its top.
  useEffect(() => close.current?.focus(), [claim]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <aside className="site-source" aria-label="Source">
      <div className="site-source-head">
        <h2>From the paper</h2>
        <button type="button" ref={close} className="secondary-button" aria-label="Close source" onClick={onClose}>Close</button>
      </div>
      <p className="site-source-claim">{claim}</p>
      {doubt ? <p className="site-source-doubt"><strong>The check said:</strong> {doubt}</p> : null}
      {doubt && !sources.length ? <p>No passage in the paper backs this sentence.</p> : null}
      {sources.map((source, index) => (
        <figure key={index}>
          <blockquote>{source.excerpt}</blockquote>
          <figcaption>{source.page === null ? "Page unknown" : `Page ${source.page}`}</figcaption>
        </figure>
      ))}
      {arxivUrl ? <p><a href={arxivUrl}>Open the paper on arXiv</a></p> : null}
    </aside>
  );
}
