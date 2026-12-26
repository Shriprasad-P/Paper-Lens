"use client";

import { useMemo, useState } from "react";

import { splitByGlossary } from "../../glossary";
import type { GlossaryTerm } from "../../walkthrough-models";

export function originLabel(origin: GlossaryTerm["origin"]): string {
  return origin === "PAPER" ? "From the paper" : "General knowledge";
}

export function GlossaryText({ text, terms }: { text: string; terms: GlossaryTerm[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const segments = useMemo(() => splitByGlossary(text, terms.map((item) => item.term)), [text, terms]);
  const byKey = useMemo(() => new Map(terms.map((item) => [item.term.trim().toLowerCase(), item])), [terms]);
  return (
    <>
      {segments.map((segment, index) => {
        const entry = segment.term ? byKey.get(segment.term.toLowerCase()) : undefined;
        if (!segment.term || !entry) return <span key={index}>{segment.text}</span>;
        const expanded = open === segment.term;
        return (
          <span key={index} className="walkthrough-term-wrap">
            <button
              type="button"
              className="walkthrough-term"
              aria-expanded={expanded}
              onClick={() => setOpen(expanded ? null : segment.term ?? null)}
            >
              {segment.text}
            </button>
            {expanded ? (
              <span role="note" className="walkthrough-term-definition">
                {entry.definition}
                <em>{originLabel(entry.origin)}</em>
              </span>
            ) : null}
          </span>
        );
      })}
    </>
  );
}
