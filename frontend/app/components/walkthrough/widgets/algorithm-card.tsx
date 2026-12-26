"use client";

import { useState } from "react";

import type { AlgorithmCardWidget } from "../../../walkthrough-models";

type Props = {
  widget: AlgorithmCardWidget;
  onEvidence: (ids: string[], title: string) => void;
};

export function AlgorithmCard({ widget, onEvidence }: Props) {
  const [active, setActive] = useState(0);
  const step = widget.steps[Math.min(active, widget.steps.length - 1)];
  const evidence = step.evidence_ids.length ? step.evidence_ids : widget.evidence_ids;

  return (
    <section className="walkthrough-widget" aria-label={`${widget.label} step by step`}>
      <div className="card-label">{widget.label}{widget.title ? `: ${widget.title}` : ""}</div>
      <span className="plate-kind">From the paper, line by line</span>
      <ol className="algorithm-steps">
        {widget.steps.map((item, index) => (
          <li key={index} className={index === active ? "algorithm-step active" : "algorithm-step"} aria-current={index === active ? "step" : undefined}>
            <button type="button" onClick={() => setActive(index)}>
              <span className="algorithm-step-number">{item.number ?? "•"}</span>
              <span>{item.text}</span>
            </button>
          </li>
        ))}
      </ol>
      <div className="walkthrough-step-controls">
        <button type="button" className="secondary-button" onClick={() => setActive((v) => Math.max(0, v - 1))} disabled={active <= 0}>Previous line</button>
        <button type="button" className="secondary-button" onClick={() => setActive((v) => Math.min(widget.steps.length - 1, v + 1))} disabled={active >= widget.steps.length - 1}>Next line</button>
        <span>Line {active + 1} of {widget.steps.length}</span>
        {evidence.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(evidence, `${widget.label}, line ${active + 1}`)}>View source evidence</button> : null}
      </div>
    </section>
  );
}
