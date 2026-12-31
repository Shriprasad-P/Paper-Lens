"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { PaperView } from "../../components/paper-view";
import { STATUS_LABELS, type CheckStatus } from "../../explain-models";
import { errorText, loadExplanation, loadSetup, startExplanation, stopExplanation, type Explanation, type Setup } from "../api";
import { ClaimBox } from "../claim-box";
import { destination, SetupCard } from "../setup-card";

const POLL_MS = 3000;
const ORDER: CheckStatus[] = ["SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED", "CONTRADICTORY", "UNVERIFIED"];

export default function ExplainPaperPage() {
  const { paperId } = useParams<{ paperId: string }>();
  const id = decodeURIComponent(paperId);
  const [page, setPage] = useState<Explanation | null>(null);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void Promise.all([loadExplanation(id).then(setPage), loadSetup().then(setSetup)]).catch((reason) => setError(errorText(reason)));
  }, [id]);

  const running = page?.state === "RUNNING";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => { void loadExplanation(id).then((next) => { setPage(next); setError(null); }).catch((reason) => setError(errorText(reason))); }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [id, running]);

  const act = useCallback(async (action: () => Promise<Explanation>) => {
    setBusy(true);
    setError(null);
    try {
      setPage(await action());
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }, []);

  if (!page) return <main className="site-home">{error ? <p role="alert">{error}</p> : <p role="status">Opening your paper…</p>}</main>;

  const done = page.chapters.length;
  return (
    <main className="site-paper">
      <div className="site-paper-head">
        <p><Link href="/explain">All papers</Link></p>
        <h1>{page.title}</h1>
        <p>{page.authors.join(", ")}</p>
        {page.arxivUrl ? <p><a href={page.arxivUrl}>Read the original paper on arXiv</a></p> : null}
        <p><Link href={`/papers/${encodeURIComponent(id)}`}>Open it in the paper reader</Link></p>
      </div>

      <SetupCard setup={setup} onChange={setSetup} />

      <section className="explain-card" aria-labelledby="run-title">
        <h2 id="run-title">Explain this paper</h2>
        {page.state === "NOT_STARTED" ? (
          <p>
            Seven chapters, about {page.requests.usual} requests to your model and {page.requests.most} at most. {setup ? destination(setup) : "Choose your AI model above to start."}
          </p>
        ) : null}
        {running ? (
          <>
            <progress value={done} max={page.totalChapters} aria-label="Chapters finished" />
            <p role="status">{done} of {page.totalChapters} chapters finished. You can leave this page; keep PaperLens running.</p>
          </>
        ) : null}
        {page.state === "PAUSED" ? <p role="status" className="explain-result" data-ok="false">Paused at {done} of {page.totalChapters} chapters. {page.message} Finished chapters are saved. Press Continue to pick up where it stopped.</p> : null}
        {page.state === "READY" ? <Summary page={page} /> : null}
        <div className="explain-actions">
          {page.state === "NOT_STARTED" ? <button type="button" disabled={busy || !setup} onClick={() => void act(() => startExplanation(id))}>{busy ? "Starting…" : "Start"}</button> : null}
          {page.state === "PAUSED" ? <button type="button" disabled={busy || !setup} onClick={() => void act(() => startExplanation(id))}>{busy ? "Starting…" : "Continue"}</button> : null}
          {running ? <button type="button" className="secondary-button" disabled={busy} onClick={() => void act(() => stopExplanation(id))}>{busy ? "Stopping…" : "Stop"}</button> : null}
          {page.state === "READY" || page.state === "PAUSED" ? <StartAgain busy={busy || !setup} most={page.requests.most} onConfirm={() => void act(() => startExplanation(id, true))} /> : null}
        </div>
        {error ? <p role="alert" className="explain-result" data-ok="false">{error}</p> : null}
      </section>

      <ClaimBox paperId={id} ready={setup !== null} />

      {done ? <PaperView paper={page} /> : null}
    </main>
  );
}

function Summary({ page }: { page: Explanation }) {
  const same = page.writerModel === page.checkerModel;
  return (
    <>
      <p><strong>Checked by AI, not reviewed by a person.</strong> {same ? `Written and checked by the same model, ${page.writerModel}.` : `Written by ${page.writerModel}, checked by ${page.checkerModel}.`}</p>
      <ul className="explain-counts" aria-label="Results of the check">
        {ORDER.filter((status) => page.counts[status]).map((status) => (
          <li key={status} className="walkthrough-badge" data-status={status}>{page.counts[status]} {STATUS_LABELS[status].toLowerCase()}</li>
        ))}
      </ul>
    </>
  );
}

function StartAgain({ busy, most, onConfirm }: { busy: boolean; most: number; onConfirm: () => void }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <button type="button" className="secondary-button" disabled={busy} onClick={() => setAsking(true)}>Start again</button>;
  return (
    <>
      <span>This replaces the finished chapters and uses up to {most} requests.</span>
      <button type="button" disabled={busy} onClick={() => { setAsking(false); onConfirm(); }}>Replace them</button>
      <button type="button" className="secondary-button" onClick={() => setAsking(false)}>Keep them</button>
    </>
  );
}
