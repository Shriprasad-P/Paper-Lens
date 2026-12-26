import type { VisualDiagramIR } from "./interactive-models";

export type ChapterKind =
  | "BIG_PICTURE"
  | "PROBLEM"
  | "INTUITION"
  | "HOW_IT_WORKS"
  | "WHY_IT_WORKS"
  | "EVIDENCE"
  | "LIMITS_TAKEAWAYS";

export type ChapterStatus = "PLANNED" | "GENERATING" | "READY" | "FAILED" | "DROPPED";
export type WalkthroughStatus = "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED";
export type GlossaryOrigin = "PAPER" | "GENERAL_KNOWLEDGE";
export type CheckStatus = "SUPPORTED" | "PARTIALLY_SUPPORTED" | "UNSUPPORTED" | "CONTRADICTORY" | "UNVERIFIED";

export type GlossaryTerm = {
  term: string;
  definition: string;
  origin: GlossaryOrigin;
  evidence_ids: string[];
};

export type WalkthroughStep = {
  index: number;
  caption: string;
  highlight_node_ids: string[];
  highlight_edge_ids: string[];
  evidence_ids: string[];
};

export type ChapterCheck = {
  status: CheckStatus;
  rationale: string | null;
};

export type EquationWalkerWidget = {
  kind: "equation_walker";
  equation_id: string | null;
  latex: string;
  terms: { symbol: string; meaning: string; evidence_ids: string[] }[];
  explanation?: string | null;
  purpose?: string | null;
  evidence_ids: string[];
};

export type ResultsExplorerWidget = {
  kind: "results_explorer";
  table_id: string;
  caption: string | null;
  headers: string[];
  rows: string[][];
  numeric_columns: number[];
  evidence_ids: string[];
};

export type AttentionDemoWidget = {
  kind: "attention_demo";
  equation_id: string | null;
  evidence_ids: string[];
};

export type FigureViewerWidget = {
  kind: "figure_viewer";
  figure_id: string;
  label: string | null;
  caption: string | null;
  explanation: string | null;
  evidence_ids: string[];
};

export type AlgorithmCardWidget = {
  kind: "algorithm_card";
  label: string;
  title: string | null;
  steps: { number: string | null; text: string; evidence_ids: string[] }[];
  evidence_ids: string[];
};

export type WorkedExampleWidget = {
  kind: "worked_example";
  equation_id: string | null;
  family: string;
  generic_latex: string;
  inputs: { name: string; value: string }[];
  steps: { label: string; expression: string; result: string }[];
  evidence_ids: string[];
};

export type ChapterWidget =
  | EquationWalkerWidget
  | ResultsExplorerWidget
  | AttentionDemoWidget
  | FigureViewerWidget
  | AlgorithmCardWidget
  | WorkedExampleWidget;

export type WalkthroughChapter = {
  id: string;
  kind: ChapterKind;
  title: string;
  simple_text: string;
  technical_text: string;
  analogy: string | null;
  diagram: VisualDiagramIR | null;
  diagram_source: "block" | "concept" | "none";
  steps: WalkthroughStep[];
  takeaway: string;
  key_points: string[];
  glossary: GlossaryTerm[];
  evidence_ids: string[];
  source_block_ids: string[];
  status: ChapterStatus;
  validator_status: "PASSED" | "PARTIAL" | "REJECTED" | null;
  check: ChapterCheck | null;
  widgets: ChapterWidget[];
  why_this_design?: string | null;
  why_evidence_ids?: string[];
  why_checked?: boolean;
  error: string | null;
};

export type Walkthrough = {
  schema_version: string;
  prompt_version: string;
  paper_id: string;
  document_id: string;
  document_hash: string | null;
  cache_key: string;
  provider: string | null;
  model: string | null;
  status: WalkthroughStatus;
  widgets_enabled: boolean;
  chapters: WalkthroughChapter[];
  generated_at: string;
  updated_at: string;
};
