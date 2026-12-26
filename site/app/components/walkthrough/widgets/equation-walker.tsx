"use client";

import katex from "katex";
import { useMemo, useState } from "react";

import { highlightSymbol, katexTrust } from "../../../widgets/latex-highlight";
import type { EquationWalkerWidget } from "../../../walkthrough-models";

type Props = {
  widget: EquationWalkerWidget;
  onEvidence: (ids: string[], title: string) => void;
};

function render(latex: string): string | null {
  try {
    return katex.renderToString(latex, { displayMode: true, throwOnError: true, trust: katexTrust, strict: "ignore" });
  } catch {
    return null;
  }
}

export function EquationWalker({ widget, onEvidence }: Props) {
  const [index, setIndex] = useState(0);
  const last = widget.terms.length - 1;
  const term = widget.terms[Math.min(index, last)];
  const rendered = useMemo(() => {
    const highlighted = highlightSymbol(widget.latex, term.symbol);
    return (highlighted ? render(highlighted) : null) ?? render(widget.latex);
  }, [widget.latex, term.symbol]);
  const evidence = term.evidence_ids.length ? term.evidence_ids : widget.evidence_ids;

  return (
    <section className="walkthrough-widget" aria-label="Equation walker">
      <div className="card-label">Equation walker</div>
      <div className="plate-original">
        <span className="plate-kind">From the paper</span>
        {rendered ? (
          <div className="equation-rendered" role="img" aria-label={widget.latex} dangerouslySetInnerHTML={{ __html: rendered }} />
        ) : (
          <pre className="equation-fallback">{widget.latex}</pre>
        )}
      </div>
      <div className="plate-plain">
        <span className="plate-kind plate-kind-plain">In plain words</span>
        {widget.explanation ? <p className="walkthrough-widget-line"><strong>What this does</strong> {widget.explanation}</p> : null}
        {widget.purpose ? <p className="walkthrough-widget-line"><strong>Why it&apos;s here</strong> {widget.purpose}</p> : null}
        <p className="walkthrough-widget-term" aria-live="polite">
          <strong>{term.symbol}</strong> — {term.meaning}
        </p>
      </div>
      <div className="walkthrough-step-controls">
        <button type="button" className="secondary-button" onClick={() => setIndex((value) => Math.max(0, value - 1))} disabled={index <= 0}>Previous term</button>
        <button type="button" className="secondary-button" onClick={() => setIndex((value) => Math.min(last, value + 1))} disabled={index >= last}>Next term</button>
        <span>Term {Math.min(index, last) + 1} of {widget.terms.length}</span>
        {evidence.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(evidence, term.symbol)}>View source evidence</button> : null}
      </div>
    </section>
  );
}
