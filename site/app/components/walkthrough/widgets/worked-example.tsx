"use client";

import katex from "katex";
import { useMemo, useState } from "react";

import { katexTrust } from "../../../widgets/latex-highlight";
import type { WorkedExampleWidget } from "../../../walkthrough-models";

type Props = {
  widget: WorkedExampleWidget;
};

export function WorkedExample({ widget }: Props) {
  const [shown, setShown] = useState(1);
  const html = useMemo(() => {
    try {
      return katex.renderToString(widget.generic_latex, { displayMode: true, throwOnError: true, trust: katexTrust, strict: "ignore" });
    } catch {
      return null;
    }
  }, [widget.generic_latex]);
  const last = widget.steps.length;

  return (
    <section className="walkthrough-widget" aria-label={`Worked example: ${widget.family}`}>
      <div className="card-label">How it is calculated: {widget.family}</div>
      <p className="walkthrough-widget-banner">Illustrative numbers computed by PaperLens. They are not from the paper.</p>
      {html ? <div className="equation-rendered" role="img" aria-label={widget.generic_latex} dangerouslySetInnerHTML={{ __html: html }} /> : <pre className="equation-fallback">{widget.generic_latex}</pre>}
      <p className="walkthrough-widget-line"><strong>Start with</strong> {widget.inputs.map((input) => `${input.name} = ${input.value}`).join("; ")}</p>
      <ol className="worked-steps" aria-live="polite">
        {widget.steps.slice(0, shown).map((step, index) => (
          <li key={index}>
            <strong>{step.label}.</strong> <code>{step.expression}</code> = <strong>{step.result}</strong>
          </li>
        ))}
      </ol>
      <div className="walkthrough-step-controls">
        <button type="button" className="secondary-button" onClick={() => setShown((v) => Math.max(1, v - 1))} disabled={shown <= 1}>Back a step</button>
        <button type="button" className="secondary-button" onClick={() => setShown((v) => Math.min(last, v + 1))} disabled={shown >= last}>Next step</button>
        <span>Step {shown} of {last}</span>
      </div>
    </section>
  );
}
