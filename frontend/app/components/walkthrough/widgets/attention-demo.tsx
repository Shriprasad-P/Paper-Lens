"use client";

import { useId, useMemo, useState } from "react";

import { attentionWeights, tokenizeDemoText } from "../../../widgets/attention-math";
import type { AttentionDemoWidget } from "../../../walkthrough-models";

type Props = {
  widget: AttentionDemoWidget;
  onEvidence: (ids: string[], title: string) => void;
};

export function AttentionDemo({ widget, onEvidence }: Props) {
  const inputId = useId();
  const [text, setText] = useState("the cat sat on the mat");
  const words = useMemo(() => tokenizeDemoText(text), [text]);
  const weights = useMemo(() => attentionWeights(words), [words]);

  return (
    <section className="walkthrough-widget" aria-label="Attention demo">
      <div className="card-label">Attention demo</div>
      <p className="walkthrough-widget-banner" role="note">Illustrative demo — made-up vectors, not the paper&apos;s data</p>
      <p>Each row shows how much one word &quot;looks at&quot; every word, using the same softmax(QKᵀ/√d) rule as the paper&apos;s formula.</p>
      <div className="walkthrough-step-controls">
        <label htmlFor={inputId}>Your sentence</label>
        <input id={inputId} type="text" value={text} onChange={(event) => setText(event.target.value)} maxLength={120} />
      </div>
      {words.length ? (
        <div className="artifact-table-wrap">
          <table className="attention-heatmap" aria-label="Attention weights">
            <thead>
              <tr>
                <th scope="col"><span className="sr-only">Word</span></th>
                {words.map((word, index) => <th scope="col" key={index}>{word}</th>)}
              </tr>
            </thead>
            <tbody>
              {weights.map((row, rowIndex) => (
                <tr key={rowIndex}>
                  <th scope="row">{words[rowIndex]}</th>
                  {row.map((value, cellIndex) => (
                    <td key={cellIndex} title={`${words[rowIndex]} → ${words[cellIndex]}: ${value.toFixed(2)}`} style={{ background: `rgba(214, 91, 63, ${(0.08 + 0.85 * value).toFixed(3)})` }}>
                      {value.toFixed(2)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>Type a few words to see the weights.</p>
      )}
      {widget.evidence_ids.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(widget.evidence_ids, "Attention formula")}>View the paper&apos;s formula</button> : null}
    </section>
  );
}
