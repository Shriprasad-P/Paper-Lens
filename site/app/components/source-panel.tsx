"use client";

import { useEffect, useRef } from "react";

import type { Source } from "../../lib/types";

type Props = { claim: string; sources: Source[]; arxivUrl: string; onClose: () => void };

export function SourcePanel({ claim, sources, arxivUrl, onClose }: Props) {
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
      {sources.map((source, index) => (
        <figure key={index}>
          <blockquote>{source.excerpt}</blockquote>
          <figcaption>{source.page === null ? "Page unknown" : `Page ${source.page}`}</figcaption>
        </figure>
      ))}
      <p><a href={arxivUrl}>Open the paper on arXiv</a></p>
    </aside>
  );
}
