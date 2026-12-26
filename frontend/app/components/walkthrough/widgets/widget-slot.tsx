"use client";

import type { ChapterWidget } from "../../../walkthrough-models";
import { AlgorithmCard } from "./algorithm-card";
import { AttentionDemo } from "./attention-demo";
import { EquationWalker } from "./equation-walker";
import { FigureViewer } from "./figure-viewer";
import { ResultsExplorer } from "./results-explorer";
import { WorkedExample } from "./worked-example";

type Props = {
  widgets: ChapterWidget[];
  paperId: string;
  documentId: string;
  onEvidence: (ids: string[], title: string) => void;
};

export function WidgetSlot({ widgets, paperId, documentId, onEvidence }: Props) {
  if (!widgets.length) return null;
  return (
    <div className="walkthrough-widgets">
      {widgets.map((widget, index) => {
        switch (widget.kind) {
          case "equation_walker":
            return <EquationWalker key={`${widget.kind}-${index}`} widget={widget} onEvidence={onEvidence} />;
          case "results_explorer":
            return <ResultsExplorer key={`${widget.kind}-${index}`} widget={widget} onEvidence={onEvidence} />;
          case "attention_demo":
            return <AttentionDemo key={`${widget.kind}-${index}`} widget={widget} onEvidence={onEvidence} />;
          case "figure_viewer":
            return <FigureViewer key={`${widget.kind}-${widget.figure_id}`} widget={widget} paperId={paperId} documentId={documentId} onEvidence={onEvidence} />;
          case "algorithm_card":
            return <AlgorithmCard key={`${widget.kind}-${widget.label}`} widget={widget} onEvidence={onEvidence} />;
          case "worked_example":
            return <WorkedExample key={`${widget.kind}-${index}`} widget={widget} />;
          default:
            return null;
        }
      })}
    </div>
  );
}
