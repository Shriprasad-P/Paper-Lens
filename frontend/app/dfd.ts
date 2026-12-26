// Data-flow diagram logic (Gane-Sarson), kept free of React so it can be unit-tested.
// Everything here is derived from the typed diagram the backend validated; nothing is invented:
// Level 0 is computed from Level 1 and only reuses its entities and labelled flows.

import type { VisualDiagramIR, VisualEdge, VisualNode } from "./interactive-models";

export const X_STEP = 330;
export const Y_STEP = 150;

export function isDfd(diagram: VisualDiagramIR | null | undefined): diagram is VisualDiagramIR {
  return Boolean(diagram && diagram.type === "data_flow" && diagram.nodes.some((node) => node.kind));
}

const byId = (diagram: VisualDiagramIR) => new Map(diagram.nodes.map((node) => [node.id, node]));

export function deriveLevel0(level1: VisualDiagramIR): VisualDiagramIR {
  const nodes = byId(level1);
  const processes = level1.nodes.filter((node) => node.kind === "process");
  const evidence = [...new Set(processes.flatMap((node) => node.evidence_ids))];
  const system: VisualNode = {
    id: "system", label: "Run the method", kind: "process", number: "0", role: null,
    description: "The whole method as a single process. Level 1 shows its main steps.",
    evidence_ids: evidence, inferred: evidence.length === 0, related_equation_ids: [], related_figure_ids: [], children: null, children_note: null,
  };
  const entityIds = new Set<string>();
  const edges: VisualEdge[] = [];
  const seen = new Set<string>();
  for (const edge of level1.edges) {
    const source = nodes.get(edge.source);
    const target = nodes.get(edge.target);
    if (!source || !target) continue;
    const inbound = source.kind === "external_entity" && target.kind === "process";
    const outbound = source.kind === "process" && target.kind === "external_entity";
    if (!inbound && !outbound) continue;
    const entity = inbound ? source : target;
    const key = `${entity.id}|${inbound ? "in" : "out"}|${(edge.label ?? "").toLowerCase()}`;
    if (seen.has(key)) continue;
    seen.add(key);
    entityIds.add(entity.id);
    edges.push({
      id: `l0_${edge.id}`, source: inbound ? entity.id : "system", target: inbound ? "system" : entity.id,
      label: edge.label, evidence_ids: edge.evidence_ids, inferred: edge.inferred,
    });
  }
  const entities = level1.nodes.filter((node) => entityIds.has(node.id)).map((node) => ({ ...node, children: null }));
  return { type: "data_flow", title: "Data flow, level 0", reconstructed: true, level: 0, note: null, nodes: [...entities, system], edges };
}

export type LevelView = { diagram: VisualDiagramIR; crumbs: string[] };

const L0 = "Level 0: the whole method";
const L1 = "Level 1: main processes";

export function levelView(level1: VisualDiagramIR, level: 0 | 1 | 2, processId?: string): LevelView | null {
  if (level === 0) return { diagram: deriveLevel0(level1), crumbs: [L0] };
  if (level === 1) return { diagram: level1, crumbs: [L0, L1] };
  const process = level1.nodes.find((node) => node.id === processId && node.kind === "process");
  if (!process || !process.children) return null;
  return { diagram: process.children, crumbs: [L0, L1, `Process ${process.number}: ${process.label}`] };
}

// ───────── layout: left to right ─────────

function layers(diagram: VisualDiagramIR): Map<string, number> {
  const layer = new Map(diagram.nodes.map((node) => [node.id, 0]));
  for (let pass = 0; pass < diagram.nodes.length; pass += 1) {
    let changed = false;
    for (const edge of diagram.edges) {
      if (!layer.has(edge.source) || !layer.has(edge.target)) continue;
      const wanted = (layer.get(edge.source) ?? 0) + 1;
      if (wanted > (layer.get(edge.target) ?? 0) && wanted <= diagram.nodes.length) {
        layer.set(edge.target, wanted);
        changed = true;
      }
    }
    if (!changed) break;
  }
  // A store or entity that only feeds the diagram sits one column before its first reader.
  const hasIncoming = new Set(diagram.edges.map((edge) => edge.target));
  for (const node of diagram.nodes) {
    if (node.kind !== "data_store" || hasIncoming.has(node.id)) continue;
    const readers = diagram.edges.filter((edge) => edge.source === node.id).map((edge) => layer.get(edge.target) ?? 0);
    if (readers.length) layer.set(node.id, Math.max(0, Math.min(...readers) - 1));
  }
  return layer;
}

export function nodeLabelFor(node: VisualNode): string {
  return node.kind === "external_entity" || !node.number ? node.label : `${node.number} ${node.label}`;
}

function flowsOf(diagram: VisualDiagramIR, nodeId: string) {
  return {
    inputs: diagram.edges.filter((edge) => edge.target === nodeId),
    outputs: diagram.edges.filter((edge) => edge.source === nodeId),
  };
}

const labels = (edges: VisualEdge[]) => edges.map((edge) => edge.label ?? "").filter(Boolean);

export function accessibleNodeName(node: VisualNode, diagram: VisualDiagramIR): string {
  const { inputs, outputs } = flowsOf(diagram, node.id);
  const inferred = node.inferred ? " Inferred: the paper does not state this outright." : "";
  if (node.kind === "process") {
    return `Process ${node.number}: ${node.label}. Inputs: ${labels(inputs).join(", ") || "none"}. Outputs: ${labels(outputs).join(", ") || "none"}.${inferred}`;
  }
  if (node.kind === "data_store") {
    const nodes = byId(diagram);
    const readers = outputs.map((edge) => nodes.get(edge.target)?.label).filter(Boolean);
    const writers = inputs.map((edge) => nodes.get(edge.source)?.label).filter(Boolean);
    return `Data store ${node.number}: ${node.label}.${readers.length ? ` Read by: ${readers.join(", ")}.` : ""}${writers.length ? ` Written by: ${writers.join(", ")}.` : ""}${inferred}`;
  }
  return `External entity: ${node.label}.${outputs.length ? ` Sends: ${labels(outputs).join(", ")}.` : ""}${inputs.length ? ` Receives: ${labels(inputs).join(", ")}.` : ""}${inferred}`;
}

export function accessibleFlowName(edge: VisualEdge, diagram: VisualDiagramIR): string {
  const nodes = byId(diagram);
  return `Data flow: ${edge.label ?? "unlabelled"}, from ${nodes.get(edge.source)?.label ?? edge.source} to ${nodes.get(edge.target)?.label ?? edge.target}.${edge.inferred ? " Inferred." : ""}`;
}

export type ProcessRow = { id: string; number: string; label: string; inputs: string[]; outputs: string[]; inferred: boolean };

export function processList(diagram: VisualDiagramIR): ProcessRow[] {
  return diagram.nodes
    .filter((node) => node.kind === "process")
    .map((node) => {
      const { inputs, outputs } = flowsOf(diagram, node.id);
      return { id: node.id, number: node.number ?? "", label: node.label, inputs: labels(inputs), outputs: labels(outputs), inferred: node.inferred };
    });
}

export type FollowStep = { edgeId: string; caption: string };

export function followSteps(diagram: VisualDiagramIR): FollowStep[] {
  const layer = layers(diagram);
  const nodes = byId(diagram);
  const ordered = diagram.edges
    .map((edge, index) => ({ edge, index }))
    .sort((a, b) => (layer.get(a.edge.source) ?? 0) - (layer.get(b.edge.source) ?? 0) || (layer.get(a.edge.target) ?? 0) - (layer.get(b.edge.target) ?? 0) || a.index - b.index);
  return ordered.map(({ edge }) => {
    const source = nodes.get(edge.source);
    const target = nodes.get(edge.target);
    const verb = source?.kind === "external_entity" ? "sends" : source?.kind === "data_store" ? "supplies" : "passes";
    const caption = `${source ? nodeLabelFor(source) : edge.source} ${verb} ${edge.label ?? "data"} to ${target ? nodeLabelFor(target) : edge.target}.${edge.inferred ? " (inferred)" : ""}`;
    return { edgeId: edge.id, caption };
  });
}

// ───────── React Flow conversion ─────────

export type DfdFlowOptions = { activeEdgeIds?: ReadonlySet<string>; selectedId?: string | null };

export function toFlow(diagram: VisualDiagramIR, options: DfdFlowOptions = {}) {
  const layer = layers(diagram);
  const rowInLayer = new Map<number, number>();
  const types = { external_entity: "dfdEntity", process: "dfdProcess", data_store: "dfdStore" } as const;
  const focus = options.activeEdgeIds && options.activeEdgeIds.size > 0 ? options.activeEdgeIds : null;
  const activeNodes = new Set<string>();
  if (focus) for (const edge of diagram.edges) if (focus.has(edge.id)) { activeNodes.add(edge.source); activeNodes.add(edge.target); }
  const nodes = diagram.nodes.map((node) => {
    const column = layer.get(node.id) ?? 0;
    const row = rowInLayer.get(column) ?? 0;
    rowInLayer.set(column, row + 1);
    return {
      id: node.id,
      type: types[node.kind ?? "process"],
      position: { x: column * X_STEP, y: row * Y_STEP },
      sourcePosition: "right" as const,
      targetPosition: "left" as const,
      ariaLabel: accessibleNodeName(node, diagram),
      data: { label: node.label, number: node.number ?? null, inferred: node.inferred, selected: options.selectedId === node.id, dim: focus ? !activeNodes.has(node.id) : false, ariaLabel: accessibleNodeName(node, diagram) },
    };
  });
  const edges = diagram.edges.map((edge) => ({
    id: edge.id,
    source: edge.source,
    target: edge.target,
    type: "dfdEdge",
    focusable: true,
    ariaLabel: accessibleFlowName(edge, diagram),
    markerEnd: { type: "arrowclosed", width: 20, height: 20 },
    animated: Boolean(focus && focus.has(edge.id)),
    data: { label: edge.label ?? "", inferred: edge.inferred, selected: options.selectedId === edge.id, active: Boolean(focus && focus.has(edge.id)), dim: focus ? !focus.has(edge.id) : false },
  }));
  return { nodes, edges };
}
