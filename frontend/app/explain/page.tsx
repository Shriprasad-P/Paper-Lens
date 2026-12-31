"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ChangeEvent, FormEvent } from "react";

import { listPapers, uploadPaper } from "../reader-api";
import type { ReaderPaper } from "../reader-models";
import { errorText, ingestLink, loadSetup, type Setup } from "./api";
import { SetupCard } from "./setup-card";

export default function ExplainPage() {
  const router = useRouter();
  const [papers, setPapers] = useState<ReaderPaper[]>([]);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void Promise.all([listPapers().then(setPapers), loadSetup().then(setSetup)])
      .then(() => setLoaded(true))
      .catch((reason) => setError(errorText(reason)));
  }, []);

  async function add(action: () => Promise<{ id: string }>) {
    setBusy(true);
    setError(null);
    try {
      router.push(`/explain/${encodeURIComponent((await action()).id)}`);
    } catch (reason) {
      setError(errorText(reason));
      setBusy(false);
    }
  }

  function addLink(event: FormEvent) {
    event.preventDefault();
    void add(() => ingestLink(link.trim()));
  }

  function addFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) void add(() => uploadPaper(file));
  }

  return (
    <main className="site-home">
      <h1>Papers in plain words, checked line by line</h1>
      <p className="site-lead">Read the finished example, or add your own paper. Every sentence is checked against the paper, and you can check your own claims about it too.</p>

      <section className="explain-card" aria-labelledby="add-title">
        <h2 id="add-title">Add your paper</h2>
        <form className="explain-form" onSubmit={addLink}>
          <label>Link, arXiv number or DOI
            <input type="text" required value={link} onChange={(event) => setLink(event.target.value)} placeholder="https://arxiv.org/abs/2106.09685" />
          </label>
          <div className="explain-actions">
            <button type="submit" disabled={busy || !link.trim()}>{busy ? "Reading the paper…" : "Add from link"}</button>
            <label className="upload-button">Upload a PDF<input type="file" accept="application/pdf,.pdf" disabled={busy} onChange={addFile} className="explain-file" /></label>
          </div>
        </form>
        <p className="explain-note">Adding a paper uses no AI and no quota. You see the cost before anything starts.</p>
        {error ? <p role="alert" className="explain-result" data-ok="false">{error}</p> : null}
      </section>

      <ul className="site-papers">
        <li>
          <Link href="/explain/example">
            <h2>Attention Is All You Need</h2>
            <p>The finished example. No key and no model needed.</p>
            <span>Example</span>
          </Link>
        </li>
        {papers.map((paper) => (
          <li key={paper.id}>
            <Link href={`/explain/${encodeURIComponent(paper.id)}`}>
              <h2>{paper.metadata.title}</h2>
              <p>{paper.metadata.authors.slice(0, 3).join(", ")}{paper.metadata.authors.length > 3 ? " and others" : ""}</p>
              <span>Your paper</span>
            </Link>
          </li>
        ))}
      </ul>

      {loaded ? <SetupCard setup={setup} onChange={setSetup} /> : null}
      <p><Link href="/library">Open the library and paper reader</Link></p>
    </main>
  );
}
