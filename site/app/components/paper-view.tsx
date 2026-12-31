"use client";

import { useCallback, useRef, useState } from "react";

import { STATUS_LABELS, type Claim, type LaunchChapter, type PaperPage, type Source } from "../explain-models";
import type { ChapterWidget } from "../walkthrough-models";
import { SourcePanel } from "./source-panel";
import { GlossaryText, originLabel } from "./walkthrough/glossary-text";
import { StepDiagram } from "./walkthrough/step-diagram";
import { AlgorithmCard } from "./walkthrough/widgets/algorithm-card";
import { AttentionDemo } from "./walkthrough/widgets/attention-demo";
import { EquationWalker } from "./walkthrough/widgets/equation-walker";
import { ResultsExplorer } from "./walkthrough/widgets/results-explorer";
import { WorkedExample } from "./walkthrough/widgets/worked-example";

type OnSource = (ids: string[], claim: string, doubt?: string) => void;

/** `reviewed` is for pages a person has approved. A page straight from the models must not claim that. */
export function PaperView({ paper, reviewed = false }: { paper: PaperPage; reviewed?: boolean }) {
  const [open, setOpen] = useState<{ claim: string; doubt?: string; sources: Source[] } | null>(null);
  const opener = useRef<HTMLElement | null>(null);

  const show = useCallback<OnSource>((ids, claim, doubt) => {
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setOpen({ claim, doubt, sources: ids.map((id) => paper.sources[id]).filter(Boolean) });
  }, [paper.sources]);

  const close = useCallback(() => {
    setOpen(null);
    opener.current?.focus();
  }, []);

  return (
    <div className="walkthrough-layout">
      <nav aria-label="Chapters" className="walkthrough-nav">
        {paper.chapters.map((chapter, index) => (
          <a key={chapter.id} href={`#${chapter.id}`} className="walkthrough-nav-item"><span>{index + 1}</span>{chapter.title}</a>
        ))}
      </nav>
      <div className="walkthrough-main">
        {paper.chapters.map((chapter) => <Chapter key={chapter.id} chapter={chapter} reviewed={reviewed} onSource={show} pageOf={(id) => paper.sources[id]?.page ?? null} />)}
      </div>
      {open ? <SourcePanel claim={open.claim} doubt={open.doubt} sources={open.sources} arxivUrl={paper.arxivUrl} onClose={close} /> : null}
    </div>
  );
}

function paragraphs(claims: Claim[]): Claim[][] {
  const parts: Claim[][] = [[]];
  for (const claim of claims) {
    if (claim.startsParagraph) parts.push([]);
    parts[parts.length - 1].push(claim);
  }
  return parts;
}

type PageOf = (id: string) => number | null;

function SourceButton({ claim, onSource, pageOf }: { claim: Claim; onSource: OnSource; pageOf: PageOf }) {
  if (claim.status) {
    const label = STATUS_LABELS[claim.status];
    return (
      <button type="button" className="site-cite" data-status={claim.status} aria-label={`${label}. Show why: ${claim.text}`} onClick={() => onSource(claim.sourceIds, claim.text, `${label}. ${claim.rationale ?? ""}`)}>
        {label}
      </button>
    );
  }
  if (!claim.sourceIds.length) return null;
  const page = pageOf(claim.sourceIds[0]);
  const label = page === null ? "source" : `p. ${page}`;
  return (
    <button type="button" className="site-cite" aria-label={`Show source, ${label}: ${claim.text}`} onClick={() => onSource(claim.sourceIds, claim.text)}>
      {label}
    </button>
  );
}

function Sentence({ claim, terms, onSource, pageOf }: { claim: Claim; terms: LaunchChapter["glossary"]; onSource: OnSource; pageOf: PageOf }) {
  return (
    <>
      <span className={claim.status ? "site-doubt" : undefined}><GlossaryText text={claim.text} terms={terms} /></span>{" "}
      <SourceButton claim={claim} onSource={onSource} pageOf={pageOf} />{" "}
    </>
  );
}

/** Sentences, captions and definitions in a chapter that did not pass, whichever reading level is open. */
function doubts(chapter: LaunchChapter): number {
  return [...chapter.simple, ...chapter.technical, chapter.takeaway, ...chapter.keyPoints, ...chapter.steps, ...chapter.glossary].filter((item) => item.status).length;
}

function Chapter({ chapter, reviewed, onSource, pageOf }: { chapter: LaunchChapter; reviewed: boolean; onSource: OnSource; pageOf: PageOf }) {
  const [level, setLevel] = useState<"simple" | "technical">("simple");
  const heading = `${chapter.id}-title`;
  const doubtful = doubts(chapter);
  return (
    <section id={chapter.id} aria-labelledby={heading} className="walkthrough-chapter">
      <header className="walkthrough-chapter-head">
        <h2 id={heading}>{chapter.title}</h2>
        <div role="group" aria-label="Reading level" className="walkthrough-level">
          <button type="button" aria-pressed={level === "simple"} onClick={() => setLevel("simple")}>Simple</button>
          <button type="button" aria-pressed={level === "technical"} onClick={() => setLevel("technical")}>Technical</button>
        </div>
      </header>
      <div className="walkthrough-kind">
        <span className="walkthrough-kind-label">{level === "simple" ? "In plain words" : "Technical version"}</span>
        <span className="walkthrough-kind-source">written by AI from the paper</span>
        {doubtful ? <span className="walkthrough-badge" data-status="PARTIALLY_SUPPORTED">{doubtful === 1 ? "1 sentence" : `${doubtful} sentences`} did not pass the check</span>
          : <span className="walkthrough-badge" data-status="SUPPORTED">Checked against the paper</span>}
      </div>
      {paragraphs(chapter[level]).map((claims, part) => (
        <p key={`${level}-${part}`} className="walkthrough-text">
          {claims.map((claim, index) => <Sentence key={index} claim={claim} terms={chapter.glossary} onSource={onSource} pageOf={pageOf} />)}
        </p>
      ))}
      {chapter.analogy ? (
        <aside className="walkthrough-analogy" aria-label="Analogy">
          <strong>Analogy</strong>
          <p>{chapter.analogy}</p>
          <small>An illustration to help, not a claim from the paper.</small>
        </aside>
      ) : null}
      {chapter.diagram && chapter.steps.length ? <Steps chapter={chapter} reviewed={reviewed} onSource={onSource} pageOf={pageOf} /> : null}
      {chapter.widgets.length ? (
        <div className="walkthrough-widgets">
          <p className="walkthrough-diagram-note">{reviewed ? "These panels were entered by hand and reviewed by a person, not by the automatic check." : "These panels were entered by hand. The automatic check does not cover them."}</p>
          {chapter.widgets.map((widget, index) => <Widget key={index} widget={widget} onSource={onSource} />)}
        </div>
      ) : null}
      <p className="walkthrough-takeaway">
        <strong>Key takeaway</strong> {chapter.takeaway.text} <SourceButton claim={chapter.takeaway} onSource={onSource} pageOf={pageOf} />
      </p>
      {chapter.keyPoints.length ? (
        <ul className="walkthrough-points">
          {chapter.keyPoints.map((claim, index) => <li key={index}>{claim.text} <SourceButton claim={claim} onSource={onSource} pageOf={pageOf} /></li>)}
        </ul>
      ) : null}
      {chapter.glossary.length ? (
        <dl className="walkthrough-glossary" aria-label="Glossary">
          {chapter.glossary.map((entry) => (
            <div key={entry.term}>
              <dt>{entry.term}</dt>
              <dd>
                {entry.definition}{" "}
                <SourceButton claim={{ text: `${entry.term}: ${entry.definition}`, sourceIds: entry.evidence_ids, status: entry.status, rationale: entry.rationale }} onSource={onSource} pageOf={pageOf} />
                <em>{originLabel(entry.origin)}</em>
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </section>
  );
}

function Steps({ chapter, reviewed, onSource, pageOf }: { chapter: LaunchChapter; reviewed: boolean; onSource: OnSource; pageOf: PageOf }) {
  const [index, setIndex] = useState(0);
  const last = chapter.steps.length - 1;
  const step = chapter.steps[index];
  return (
    <div className="walkthrough-steps">
      <p className="walkthrough-diagram-note">A sketch of the idea, drawn by PaperLens. It is not a figure from the paper. {reviewed ? "Reviewed by a person, not by the automatic check." : "The captions are checked. The drawing is not."}</p>
      <StepDiagram diagram={chapter.diagram!} step={step} />
      <div className="walkthrough-step-controls">
        <button type="button" className="secondary-button" onClick={() => setIndex(index - 1)} disabled={index === 0}>Previous step</button>
        <button type="button" className="secondary-button" onClick={() => setIndex(index + 1)} disabled={index === last}>Next step</button>
        <span>Step {index + 1} of {chapter.steps.length}</span>
      </div>
      <p className="walkthrough-caption" aria-live="polite">
        {step.caption} <SourceButton claim={{ text: step.caption, sourceIds: step.evidence_ids, status: step.status, rationale: step.rationale }} onSource={onSource} pageOf={pageOf} />
      </p>
    </div>
  );
}

function Widget({ widget, onSource }: { widget: ChapterWidget; onSource: OnSource }) {
  switch (widget.kind) {
    case "equation_walker":
      return <EquationWalker widget={widget} onEvidence={onSource} />;
    case "results_explorer":
      return <ResultsExplorer widget={widget} onEvidence={onSource} />;
    case "attention_demo":
      return <AttentionDemo widget={widget} onEvidence={onSource} />;
    case "algorithm_card":
      return <AlgorithmCard widget={widget} onEvidence={onSource} />;
    case "worked_example":
      return <WorkedExample widget={widget} />;
    default:
      return null; // figure_viewer is refused at export
  }
}
