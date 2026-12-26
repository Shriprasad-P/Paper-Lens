import { Position, type Edge, type Node } from "@xyflow/react";

import { columnOf } from "./diagram-columns";
import type { VisualDiagramIR } from "./interactive-models";

export function diagramToFlow(diagram: VisualDiagramIR): { nodes: Node[]; edges: Edge[] } {
  const nodes = diagram.nodes.map((node, index) => ({
    id: node.id,
    type: "default",
    position: { x: 36 + columnOf(index, diagram.nodes, diagram.edges) * 240, y: index * 118 },
    sourcePosition: Position.Bottom,
    targetPosition: Position.Top,
    className: node.inferred ? "visual-node-inferred" : undefined,
    data: { label: node.label },
  }));
  const edges = diagram.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    label: edge.label || undefined,
    className: edge.inferred ? "visual-edge-inferred" : undefined,
    animated: false,
  }));
  return { nodes, edges };
}
