import type { VisualDiagramIR } from "./interactive-models";
import type { ChapterKind, ChapterWidget, GlossaryTerm, WalkthroughStep } from "./walkthrough-models";

/** The JSON a page is drawn from: `python -m backend.launch export` writes it for the site, the app's API sends it. Ids in `sourceIds` and `evidence_ids` are keys of `sources`. */
export type CheckStatus = "SUPPORTED" | "PARTIALLY_SUPPORTED" | "UNSUPPORTED" | "CONTRADICTORY" | "UNVERIFIED";

/** Present only on a sentence that did not pass the check, with the checker's reason. */
export type Doubt = { status?: CheckStatus; rationale?: string };

export type Claim = { text: string; sourceIds: string[]; startsParagraph?: boolean } & Doubt;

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
  steps: (WalkthroughStep & Doubt)[];
  glossary: (GlossaryTerm & Doubt)[];
  widgets: ChapterWidget[];
};

export type Source = { page: number | null; excerpt: string };

export type PaperPage = { arxivUrl: string | null; chapters: LaunchChapter[]; sources: Record<string, Source> };

export type LaunchPaper = PaperPage & {
  slug: string;
  arxivId: string;
  title: string;
  authors: string[];
  writerModel: string;
  checkerModel: string;
  reviewedBy: string;
  reviewedAt: string;
};

export const STATUS_LABELS: Record<CheckStatus, string> = {
  SUPPORTED: "Supported",
  PARTIALLY_SUPPORTED: "Partly supported",
  UNSUPPORTED: "Not in the paper",
  CONTRADICTORY: "The paper says otherwise",
  UNVERIFIED: "Could not check",
};
