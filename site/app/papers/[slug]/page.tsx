import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { PaperView } from "../../components/paper-view";
import { loadPaper, loadPapers, previewImage } from "../../../lib/content";
import { issueUrl, REPO_URL, REQUEST_URL } from "../../../lib/links";

type Props = { params: Promise<{ slug: string }> };

export const dynamicParams = false;

export function generateStaticParams() {
  return loadPapers().map((paper) => ({ slug: paper.slug }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const paper = loadPaper((await params).slug);
  if (!paper) return {};
  const title = `${paper.title}, explained`;
  const description = paper.chapters[0].takeaway.text;
  const image = previewImage(paper.slug);
  return {
    title,
    description,
    openGraph: { title, description, type: "article", url: `/papers/${paper.slug}/`, images: image ? [{ url: image, width: 1200, height: 630 }] : undefined },
    twitter: { card: image ? "summary_large_image" : "summary", title, description },
  };
}

export default async function PaperPage({ params }: Props) {
  const paper = loadPaper((await params).slug);
  if (!paper) notFound();
  const report = issueUrl(`Mistake in "${paper.title}"`, "Chapter:\n\nWhat is wrong:\n\nWhat the paper says (page number helps):\n");
  return (
    <>
      <main className="site-paper">
        <div className="site-paper-head">
          <h1>{paper.title}</h1>
          <p>{paper.authors.join(", ")}</p>
          <p><a href={paper.arxivUrl ?? undefined}>Read the original paper on arXiv</a></p>
        </div>
        <PaperView paper={paper} reviewed />
      </main>
      <footer className="site-footer">
        <p>
          Written by {paper.writerModel}, checked by {paper.checkerModel}, reviewed by {paper.reviewedBy}. Last reviewed {paper.reviewedAt}. Found a mistake? Tell us.
        </p>
        <nav aria-label="Project links">
          <a href={report}>Report a mistake</a>
          <a href={REQUEST_URL}>Request a paper</a>
          <a href={REPO_URL}>Star on GitHub</a>
        </nav>
      </footer>
    </>
  );
}
