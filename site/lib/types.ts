import type { VisualDiagramIR } from "../app/interactive-models";
import type { ChapterKind, ChapterWidget, GlossaryTerm, WalkthroughStep } from "../app/walkthrough-models";

/** The JSON written by `python -m backend.launch export`. Ids in `sourceIds` and `evidence_ids` are keys of `sources`. */
export type Claim = { text: string; sourceIds: string[]; startsParagraph?: boolean };

export type LaunchChapter = {
  id: string;
  kind: ChapterKind;
  title: string;
  simple: Claim[];
  technical: Claim[];
  takeaway: Claim;
  keyPoints: Claim[];
  analogy: string | null;
  diagram: VisualDiagramIR | null;
  steps: WalkthroughStep[];
  glossary: GlossaryTerm[];
  widgets: ChapterWidget[];
};

export type Source = { page: number | null; excerpt: string };

export type LaunchPaper = {
  slug: string;
  arxivId: string;
  arxivUrl: string;
  title: string;
  authors: string[];
  writerModel: string;
  checkerModel: string;
  reviewedBy: string;
  reviewedAt: string;
  chapters: LaunchChapter[];
  sources: Record<string, Source>;
};
