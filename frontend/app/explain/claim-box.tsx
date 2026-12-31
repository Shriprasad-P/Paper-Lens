"use client";

import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { STATUS_LABELS } from "../explain-models";
import { checkOwn, errorText, loadOwnChecks, type OwnCheck } from "./api";

/** The reader's own sentences, each held against the paper. */
export function ClaimBox({ paperId, ready }: { paperId: string; ready: boolean }) {
  const [text, setText] = useState("");
  const [items, setItems] = useState<OwnCheck[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { void loadOwnChecks(paperId).then(setItems).catch((reason) => setError(errorText(reason))); }, [paperId]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setItems(await checkOwn(paperId, text));
      setText("");
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="explain-card" aria-labelledby="claims-title">
      <h2 id="claims-title">Check your own claim</h2>
      <p>Type what you think, or heard, this paper says. Each sentence is checked against the paper&apos;s text. This tells you whether the paper says it, not whether it is true.</p>
      <form className="explain-form" onSubmit={(event) => void submit(event)}>
        <label>Claims, one or more sentences
          <textarea rows={3} required maxLength={4000} value={text} onChange={(event) => setText(event.target.value)} />
        </label>
        <div className="explain-actions">
          <button type="submit" disabled={busy || !ready || !text.trim()}>{busy ? "Checking…" : "Check against the paper"}</button>
          {ready ? null : <span>Choose your AI model first.</span>}
        </div>
      </form>
      {error ? <p role="alert" className="explain-result" data-ok="false">{error}</p> : null}
      <ul className="explain-claims" aria-live="polite">
        {items.map((item) => (
          <li key={item.text}>
            <span className="walkthrough-badge" data-status={item.status}>{STATUS_LABELS[item.status]}</span>
            <p>{item.text}</p>
            {item.rationale ? <p className="explain-note">{item.rationale}</p> : null}
            {item.sources.length ? (
              <details>
                <summary>What the paper says</summary>
                {item.sources.map((source, index) => (
                  <figure key={index}>
                    <blockquote>{source.excerpt}</blockquote>
                    <figcaption>{source.page === null ? "Page unknown" : `Page ${source.page}`}</figcaption>
                  </figure>
                ))}
              </details>
            ) : null}
            <small>Checked by {item.checked_by}</small>
          </li>
        ))}
      </ul>
    </section>
  );
}
