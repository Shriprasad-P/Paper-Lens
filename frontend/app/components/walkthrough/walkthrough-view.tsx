"use client";

import { useEffect, useRef, useState } from "react";

import { useWalkthrough } from "../../use-walkthrough";
import type { CheckStatus, WalkthroughChapter } from "../../walkthrough-models";
import { GlossaryText, originLabel } from "./glossary-text";
import { StepDiagram } from "./step-diagram";
import { WidgetSlot } from "./widgets/widget-slot";

type Props = {
  paperId: string;
  autoStart?: boolean;
  onEvidence: (ids: string[], title: string) => void;
};

const BADGE: Record<CheckStatus, string> = {
  SUPPORTED: "Checked against the paper",
  PARTIALLY_SUPPORTED: "Partly supported by the paper",
  UNSUPPORTED: "Not supported by the paper",
  CONTRADICTORY: "Contradicts the paper",
  UNVERIFIED: "Could not be checked",
};

const STEP_MS = 3000;

function chapterStateLabel(chapter: WalkthroughChapter): string {
  if (chapter.status === "READY") return "";
  if (chapter.status === "FAILED") return " · failed";
  if (chapter.status === "DROPPED") return " · left out";
  return " · writing…";
}

export function WalkthroughView({ paperId, autoStart = false, onEvidence }: Props) {
  const { walkthrough, loaded, start, error, busy } = useWalkthrough(paperId);
  const [selected, setSelected] = useState(0);
  const autoStarted = useRef(false);

  useEffect(() => {
    if (autoStart && loaded && walkthrough === null && !autoStarted.current) {
      autoStarted.current = true;
      void start();
    }
  }, [autoStart, loaded, start, walkthrough]);

  const running = walkthrough?.status === "RUNNING";
  const chapters = walkthrough?.chapters ?? [];
  const current = chapters[Math.min(selected, Math.max(chapters.length - 1, 0))];
  const hasFailed = chapters.some((chapter) => chapter.status === "FAILED");
  const hasMissing = chapters.some((chapter) => chapter.status === "FAILED" || chapter.status === "DROPPED");
  const finished = chapters.filter((chapter) => chapter.status === "READY" || chapter.status === "FAILED" || chapter.status === "DROPPED").length;

  return (
    <section className="walkthrough" aria-label="Guided walkthrough">
      <div className="walkthrough-head">
        <h2>Guided walkthrough</h2>
        <p>The paper, explained step by step in plain words. Every chapter links back to the paper&apos;s own text.</p>
      </div>
      {error ? (
        <div className="status-card error-card" role="alert">
          {error}
          <button type="button" className="secondary-button" onClick={() => void start()} disabled={busy}>Try again</button>
        </div>
      ) : null}
      {!loaded ? <p role="status">Loading…</p> : null}
      {loaded && walkthrough === null && !error ? (
        <p role="status">{busy ? "Starting the walkthrough…" : "No walkthrough yet."}</p>
      ) : null}
      {running ? <p role="status" className="walkthrough-progress">{finished} of {chapters.length} chapters ready… The rest are being written and appear here as they finish.</p> : null}
      {!running && walkthrough && hasMissing ? (
        <p role="status" className="walkthrough-notice">
          Some chapters could not be written. The rest are ready to read.
          {hasFailed ? <> <button type="button" className="secondary-button" onClick={() => void start()} disabled={busy}>Try again</button></> : null}
        </p>
      ) : null}
      {chapters.length ? (
        <div className="walkthrough-layout">
          <nav aria-label="Chapters" className="walkthrough-nav">
            {chapters.map((chapter, index) => (
              <button
                type="button"
                key={chapter.id}
                className={`walkthrough-nav-item${index === selected ? " active" : ""}`}
                aria-current={index === selected ? "step" : undefined}
                onClick={() => setSelected(index)}
              >
                <span>{index + 1}</span>
                {chapter.title}{chapterStateLabel(chapter)}
              </button>
            ))}
          </nav>
          <div className="walkthrough-main">
          {current ? <ChapterPanel key={current.id} chapter={current} paperId={paperId} documentId={walkthrough?.document_id ?? ""} onEvidence={onEvidence} onRetry={() => void start()} retryDisabled={busy || running} /> : null}
          <div className="walkthrough-pager">
            <button type="button" className="secondary-button" onClick={() => setSelected((value) => Math.max(0, value - 1))} disabled={selected === 0}>Previous chapter</button>
            <button type="button" className="secondary-button" onClick={() => setSelected((value) => Math.min(chapters.length - 1, value + 1))} disabled={selected >= chapters.length - 1}>Next chapter</button>
          </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}

function ChapterPanel({ chapter, paperId, documentId, onEvidence, onRetry, retryDisabled }: {
  chapter: WalkthroughChapter;
  paperId: string;
  documentId: string;
  onEvidence: (ids: string[], title: string) => void;
  onRetry: () => void;
  retryDisabled: boolean;
}) {
  const [level, setLevel] = useState<"simple" | "technical">("simple");
  const [stepIndex, setStepIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const lastStep = chapter.steps.length - 1;

  useEffect(() => {
    if (!playing) return undefined;
    const timer = window.setInterval(() => {
      setStepIndex((value) => {
        if (value >= lastStep) {
          setPlaying(false);
          return value;
        }
        return value + 1;
      });
    }, STEP_MS);
    return () => window.clearInterval(timer);
  }, [playing, lastStep]);

  if (chapter.status === "PLANNED" || chapter.status === "GENERATING") {
    return <article className="walkthrough-chapter"><h3>{chapter.title}</h3><p role="status">Writing this chapter…</p></article>;
  }
  if (chapter.status === "FAILED") {
    return (
      <article className="walkthrough-chapter">
        <h3>{chapter.title}</h3>
        <p>This chapter could not be generated.</p>
        <button type="button" className="secondary-button" onClick={onRetry} disabled={retryDisabled}>Try again</button>
      </article>
    );
  }
  if (chapter.status === "DROPPED") {
    return <article className="walkthrough-chapter"><h3>{chapter.title}</h3><p>This chapter was left out because it could not be tied to the paper&apos;s own text.</p></article>;
  }

  const step = chapter.steps[Math.min(stepIndex, Math.max(lastStep, 0))] ?? null;
  const showSteps = chapter.diagram !== null && chapter.steps.length > 0;
  const text = level === "simple" ? chapter.simple_text : chapter.technical_text;

  return (
    <article className="walkthrough-chapter">
      <header className="walkthrough-chapter-head">
        <h3>{chapter.title}</h3>
        <div role="group" aria-label="Reading level" className="walkthrough-level">
          <button type="button" aria-pressed={level === "simple"} onClick={() => setLevel("simple")}>Simple</button>
          <button type="button" aria-pressed={level === "technical"} onClick={() => setLevel("technical")}>Technical</button>
        </div>
      </header>
      <div className="walkthrough-kind">
        <span className="walkthrough-kind-label">{level === "simple" ? "In plain words" : "Technical version"}</span>
        <span className="walkthrough-kind-source">written by AI from the paper</span>
        {level === "simple" ? (
          <span className="walkthrough-badge" data-status={chapter.check?.status ?? "NONE"} title={chapter.check?.rationale ?? "The check covers the plain-language explanation only."}>
            {chapter.check ? BADGE[chapter.check.status] : "Not checked"}
          </span>
        ) : (
          <span className="walkthrough-badge-note">The check covers the Simple explanation only.</span>
        )}
      </div>
      <p className="walkthrough-text"><GlossaryText text={text} terms={chapter.glossary} /></p>
      {chapter.analogy ? (
        <aside className="walkthrough-analogy">
          <strong>Analogy</strong>
          <p>{chapter.analogy}</p>
          <small>An illustration to help, not a claim from the paper.</small>
        </aside>
      ) : null}
      {showSteps && chapter.diagram ? (
        <div className="walkthrough-steps">
          <p className="walkthrough-diagram-note">
            {chapter.diagram_source === "concept" ? "A sketch of the idea, drawn by PaperLens (inferred)." : "Diagram built from the paper's own structure."}
          </p>
          <StepDiagram diagram={chapter.diagram} step={step} />
          <div className="walkthrough-step-controls">
            <button type="button" className="secondary-button" onClick={() => { setPlaying(false); setStepIndex((value) => Math.max(0, value - 1)); }} disabled={stepIndex <= 0}>Previous step</button>
            <button type="button" className="secondary-button" onClick={() => { setPlaying(false); setStepIndex((value) => Math.min(lastStep, value + 1)); }} disabled={stepIndex >= lastStep}>Next step</button>
            <button type="button" className="secondary-button" onClick={() => { if (!playing && stepIndex >= lastStep) setStepIndex(0); setPlaying((value) => !value); }}>{playing ? "Pause" : "Play steps"}</button>
            <span>Step {Math.min(stepIndex, lastStep) + 1} of {chapter.steps.length}</span>
          </div>
          {step ? (
            <p className="walkthrough-caption" aria-live="polite">
              {step.caption}
              {step.evidence_ids.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(step.evidence_ids, step.caption)}>View source evidence for this step</button> : null}
            </p>
          ) : null}
        </div>
      ) : null}
      {chapter.why_this_design ? (
        <aside className="walkthrough-why" data-checked={chapter.why_checked ? "true" : "false"}>
          <strong>Why they built it this way</strong>
          <p>{chapter.why_this_design}</p>
          <small>{chapter.why_checked ? "Checked against the paper." : "Summarised by PaperLens from the paper; not checked."}</small>
          {chapter.why_evidence_ids?.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(chapter.why_evidence_ids ?? [], "Why they built it this way")}>View source evidence</button> : null}
        </aside>
      ) : null}
      <WidgetSlot widgets={chapter.widgets ?? []} paperId={paperId} documentId={documentId} onEvidence={onEvidence} />
      {chapter.takeaway ? <p className="walkthrough-takeaway"><strong>Key takeaway</strong> {chapter.takeaway}</p> : null}
      {chapter.key_points.length ? <ul className="walkthrough-points">{chapter.key_points.map((point, index) => <li key={index}>{point}</li>)}</ul> : null}
      {chapter.glossary.length ? (
        <dl className="walkthrough-glossary" aria-label="Glossary">
          {chapter.glossary.map((entry) => (
            <div key={entry.term}>
              <dt>{entry.term}</dt>
              <dd>{entry.definition} <em>{originLabel(entry.origin)}</em></dd>
            </div>
          ))}
        </dl>
      ) : null}
      <footer className="walkthrough-chapter-foot">
        {chapter.evidence_ids.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(chapter.evidence_ids, chapter.title)}>View source evidence</button> : null}
      </footer>
    </article>
  );
}
