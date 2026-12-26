"use client";

import { Background, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { useMemo } from "react";

import { diagramToFlow } from "../../diagram-flow";
import type { VisualDiagramIR } from "../../interactive-models";
import type { WalkthroughStep } from "../../walkthrough-models";

type Props = { diagram: VisualDiagramIR; step: WalkthroughStep | null };

export function StepDiagram({ diagram, step }: Props) {
  const flow = useMemo(() => diagramToFlow(diagram), [diagram]);
  const { nodes, edges } = useMemo(() => {
    const activeNodes = new Set(step?.highlight_node_ids ?? []);
    const activeEdges = new Set(step?.highlight_edge_ids ?? []);
    const hasFocus = activeNodes.size + activeEdges.size > 0;
    const styledNodes: Node[] = flow.nodes.map((node) => {
      const active = activeNodes.has(node.id);
      const state = active ? "walkthrough-node-active" : hasFocus ? "walkthrough-node-dim" : "";
      return {
        ...node,
        className: [node.className, state].filter(Boolean).join(" "),
        domAttributes: { "data-highlighted": active ? "true" : "false" } as Node["domAttributes"],
      };
    });
    const styledEdges: Edge[] = flow.edges.map((edge) => {
      const active = activeEdges.has(edge.id);
      const state = active ? "walkthrough-edge-active" : hasFocus ? "walkthrough-edge-dim" : "";
      return { ...edge, className: [edge.className, state].filter(Boolean).join(" "), animated: active };
    });
    return { nodes: styledNodes, edges: styledEdges };
  }, [flow, step]);

  return (
    <div className="walkthrough-diagram" style={{ height: Math.max(300, diagram.nodes.length * 118 + 48) }} aria-label={diagram.title}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        fitView
        fitViewOptions={{ padding: 0.2 }}
        nodesConnectable={false}
        nodesDraggable={false}
        elementsSelectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        disableKeyboardA11y
      >
        <Background color="#d8d8d0" gap={24} />
      </ReactFlow>
    </div>
  );
}
