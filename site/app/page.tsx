import { loadPapers } from "../lib/content";
import { REPO_URL, REQUEST_URL } from "../lib/links";

export default function Home() {
  const papers = loadPapers();
  return (
    <>
      <main className="site-home">
        <h1>Famous papers, explained so you can check every claim</h1>
        <p className="site-lead">Read the idea in plain words, step through the diagrams, and open the exact passage behind each claim.</p>
        <ul className="site-papers">
          {papers.map((paper) => (
            <li key={paper.slug}>
              <a href={`/papers/${paper.slug}/`}>
                <h2>{paper.title}</h2>
                <p>{paper.chapters[0].takeaway.text}</p>
                <span>{paper.chapters.length} short chapters</span>
              </a>
            </li>
          ))}
        </ul>
      </main>
      <footer className="site-footer">
        <p>PaperLens is open source. Every claim in the text is checked against the paper and read by a person. Analogies, background definitions, diagrams and interactive panels are reviewed by a person.</p>
        <nav aria-label="Project links">
          <a href={REPO_URL}>Star on GitHub</a>
          <a href={REQUEST_URL}>Request a paper</a>
        </nav>
      </footer>
    </>
  );
}
