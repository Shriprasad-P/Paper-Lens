"use client";

import { Background, BaseEdge, Controls, EdgeLabelRenderer, Handle, Position, ReactFlow, getBezierPath, type EdgeProps, type NodeProps, type ReactFlowInstance } from "@xyflow/react";
import { useCallback, useMemo, useRef, useState } from "react";

import { accessibleFlowName, accessibleNodeName, followSteps, levelView, nodeLabelFor, processList, toFlow, Y_STEP } from "../dfd";
import type { ChatFocus, VisualDiagramIR, VisualEdge, VisualNode } from "../interactive-models";

type Props = {
  diagram: VisualDiagramIR;
  onEvidence: (ids: string[], title: string) => void;
  onAsk?: (focus: ChatFocus) => void;
};

type NodeData = { label: string; number: string | null; inferred: boolean; selected: boolean; dim: boolean };
type EdgeData = { label: string; inferred: boolean; selected: boolean; active: boolean; dim: boolean };

const hidden = { opacity: 0, pointerEvents: "none" as const };

function Handles() {
  return (
    <>
      <Handle type="target" position={Position.Left} style={hidden} isConnectable={false} />
      <Handle type="source" position={Position.Right} style={hidden} isConnectable={false} />
    </>
  );
}

function nodeClass(kind: string, data: NodeData) {
  return `dfd-node dfd-${kind}${data.inferred ? " dfd-inferred" : ""}${data.selected ? " dfd-selected" : ""}${data.dim ? " dfd-dim" : ""}`;
}

function EntityNode({ data }: NodeProps) {
  const item = data as NodeData;
  return (
    <div className={nodeClass("entity", item)}>
      <Handles />
      <span className="dfd-node-label">{item.label}</span>
    </div>
  );
}

function ProcessNode({ data }: NodeProps) {
  const item = data as NodeData;
  return (
    <div className={nodeClass("process", item)}>
      <Handles />
      <div className="dfd-process-number">{item.number}</div>
      <div className="dfd-node-label">{item.label}</div>
    </div>
  );
}

function StoreNode({ data }: NodeProps) {
  const item = data as NodeData;
  return (
    <div className={nodeClass("store", item)}>
      <Handles />
      <span className="dfd-store-number">{item.number}</span>
      <span className="dfd-node-label">{item.label}</span>
    </div>
  );
}

function FlowEdge({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, markerEnd, data }: EdgeProps) {
  const item = data as EdgeData;
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition });
  const state = `${item.inferred ? " dfd-inferred" : ""}${item.selected || item.active ? " dfd-active" : ""}${item.dim ? " dfd-dim" : ""}`;
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} interactionWidth={28} className={`dfd-edge-path${state}`} />
      <EdgeLabelRenderer>
        <div className={`dfd-edge-label nodrag nopan${state}`} style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}>
          {item.label}
        </div>
      </EdgeLabelRenderer>
    </>
  );
}

// Labels must stay readable: never zoom out below this, even if the diagram is wider than its frame.
const MIN_READABLE_ZOOM = 0.85;

const nodeTypes = { dfdEntity: EntityNode, dfdProcess: ProcessNode, dfdStore: StoreNode };
const edgeTypes = { dfdEdge: FlowEdge };

type Selected = { kind: "node"; id: string } | { kind: "edge"; id: string } | null;

export function DfdDiagram({ diagram, onEvidence, onAsk }: Props) {
  const withChildren = useMemo(() => diagram.nodes.filter((node) => node.kind === "process" && node.children), [diagram]);
  const [level, setLevel] = useState<0 | 1 | 2>(1);
  const [processId, setProcessId] = useState<string | undefined>(withChildren[0]?.id);
  const [selected, setSelected] = useState<Selected>(null);
  const [follow, setFollow] = useState<number | null>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const fitReadable = useCallback(async (instance: ReactFlowInstance) => {
    await instance.fitView({ padding: 0.08, minZoom: MIN_READABLE_ZOOM, maxZoom: 1.1 });
    const frame = canvasRef.current?.clientWidth ?? 0;
    const wide = instance.getNodes().reduce((max, node) => Math.max(max, node.position.x + 200), 0);
    const { zoom, y } = instance.getViewport();
    // A diagram wider than its frame starts at its left edge (the inputs) and is panned from there.
    if (frame && wide * zoom > frame) await instance.setViewport({ x: 20, y, zoom });
  }, []);

  const view = useMemo(() => levelView(diagram, level, processId) ?? levelView(diagram, 1)!, [diagram, level, processId]);
  const shown = view.diagram;
  const steps = useMemo(() => followSteps(shown), [shown]);
  const activeIds = useMemo(() => (follow !== null && steps[follow] ? new Set([steps[follow].edgeId]) : undefined), [follow, steps]);
  const flow = useMemo(() => toFlow(shown, { activeEdgeIds: activeIds, selectedId: selected?.id ?? null }), [shown, activeIds, selected]);
  const rows = useMemo(() => Math.max(...Object.values(flow.nodes.reduce<Record<number, number>>((acc, node) => ({ ...acc, [node.position.x]: (acc[node.position.x] ?? 0) + 1 }), {})), 1), [flow.nodes]);
  const height = Math.min(660, Math.max(380, rows * Y_STEP + 110));

  const go = useCallback((next: 0 | 1 | 2, id?: string) => {
    setLevel(next);
    if (id) setProcessId(id);
    setSelected(null);
    setFollow(null);
  }, []);

  const selectedNode = selected?.kind === "node" ? shown.nodes.find((node) => node.id === selected.id) ?? null : null;
  const selectedEdge = selected?.kind === "edge" ? shown.edges.find((edge) => edge.id === selected.id) ?? null : null;
  const rowsText = useMemo(() => processList(shown), [shown]);
  const levelTwoReason = withChildren.length ? null : "The paper does not give enough detail to break any process down further.";

  return (
    <section className="dfd" aria-label="Data flow diagram">
      <header className="dfd-head">
        <nav aria-label="Diagram level" className="dfd-crumbs">
          <ol>
            {view.crumbs.map((crumb, index) => (
              <li key={crumb} aria-current={index === view.crumbs.length - 1 ? "page" : undefined}>{crumb}</li>
            ))}
          </ol>
        </nav>
        <div className="dfd-controls">
          <div role="group" aria-label="Level" className="dfd-levels">
            <button type="button" aria-pressed={level === 0} onClick={() => go(0)}>Level 0</button>
            <button type="button" aria-pressed={level === 1} onClick={() => go(1)}>Level 1</button>
            <button type="button" aria-pressed={level === 2} disabled={!withChildren.length} aria-describedby={levelTwoReason ? "dfd-l2-reason" : undefined} onClick={() => go(2, selectedNode?.children ? selectedNode.id : withChildren[0]?.id)}>Level 2</button>
          </div>
          <button type="button" className="secondary-button" aria-pressed={follow !== null} onClick={() => setFollow(follow === null ? 0 : null)}>Follow the data</button>
        </div>
      </header>
      {levelTwoReason ? <p id="dfd-l2-reason" className="dfd-note">Level 2: {levelTwoReason}</p> : null}
      {diagram.note ? <p className="dfd-note">{diagram.note}</p> : null}

      <div className="dfd-canvas" ref={canvasRef} style={{ height }} onKeyDown={(event) => {
        if (event.key !== "Enter" && event.key !== " ") return;
        const target = (event.target as HTMLElement).closest<HTMLElement>(".react-flow__node, .react-flow__edge");
        const id = target?.getAttribute("data-id");
        if (!target || !id) return;
        event.preventDefault();
        setSelected({ kind: target.classList.contains("react-flow__edge") ? "edge" : "node", id });
      }} role="group" aria-label={`${shown.title}. Use Tab to move between elements and Enter to open one.`}>
        <ReactFlow
          key={`${level}-${processId ?? ""}`}
          nodes={flow.nodes as never}
          edges={flow.edges as never}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onInit={fitReadable}
          minZoom={MIN_READABLE_ZOOM / 2}
          maxZoom={1.6}
          nodesConnectable={false}
          nodesDraggable={false}
          elementsSelectable
          nodesFocusable
          edgesFocusable
          onNodeClick={(_event, node) => setSelected({ kind: "node", id: node.id })}
          onEdgeClick={(_event, edge) => setSelected({ kind: "edge", id: edge.id })}
          onPaneClick={() => setSelected(null)}
          onSelectionChange={({ nodes, edges }) => {
            // keyboard: Enter or Space on a focused element selects it
            if (nodes[0]) setSelected({ kind: "node", id: nodes[0].id });
            else if (edges[0]) setSelected({ kind: "edge", id: edges[0].id });
          }}
          proOptions={{ hideAttribution: true }}
        >
          <Background color="#d9dbd3" gap={24} />
          <Controls showInteractive={false} position="bottom-right" aria-label="Zoom and fit controls" />
        </ReactFlow>
      </div>

      <p className="dfd-note">Drag the diagram to move it. Use the + and − buttons to zoom, and the fit button to start again from the inputs.</p>

      {follow !== null && steps.length ? (
        <div className="dfd-follow" role="group" aria-label="Follow the data">
          <p aria-live="polite"><strong>Step {Math.min(follow, steps.length - 1) + 1} of {steps.length}.</strong> {steps[Math.min(follow, steps.length - 1)].caption}</p>
          <div className="dfd-follow-controls">
            <button type="button" className="secondary-button" onClick={() => setFollow(Math.max(0, follow - 1))} disabled={follow <= 0}>Previous flow</button>
            <button type="button" className="secondary-button" onClick={() => setFollow(Math.min(steps.length - 1, follow + 1))} disabled={follow >= steps.length - 1}>Next flow</button>
            <button type="button" className="secondary-button" onClick={() => setFollow(null)}>Stop</button>
          </div>
        </div>
      ) : null}

      <div className="dfd-legend" aria-label="Legend">
        <span className="dfd-legend-item"><svg width="44" height="26" aria-hidden="true"><rect x="2" y="3" width="40" height="20" fill="#fff" stroke="#161e2e" strokeWidth="1.5" /></svg>External entity</span>
        <span className="dfd-legend-item"><svg width="44" height="26" aria-hidden="true"><rect x="2" y="3" width="40" height="20" rx="5" fill="#fff" stroke="#161e2e" strokeWidth="1.5" /><path d="M2 10h40" stroke="#161e2e" strokeWidth="1.5" /></svg>Process (number in the strip)</span>
        <span className="dfd-legend-item"><svg width="44" height="26" aria-hidden="true"><path d="M42 4H2v18h40" fill="#fff" stroke="#161e2e" strokeWidth="1.5" /><path d="M14 4v18" stroke="#161e2e" strokeWidth="1.5" /></svg>Data store (D-number)</span>
        <span className="dfd-legend-item"><svg width="44" height="26" aria-hidden="true"><path d="M2 13h34" stroke="#161e2e" strokeWidth="1.5" /><path d="M34 8l8 5-8 5z" fill="#161e2e" /></svg>Data flow, labelled with the data</span>
        <span className="dfd-legend-item"><svg width="44" height="26" aria-hidden="true"><rect x="2" y="3" width="40" height="20" rx="5" fill="#fff" stroke="#7a4a00" strokeWidth="1.5" strokeDasharray="5 3" /></svg>Dashed: inferred, the paper does not state it outright</span>
      </div>

      <div className="dfd-detail" aria-live="polite">
        {selectedNode ? <NodeDetail node={selectedNode} diagram={shown} onEvidence={onEvidence} onAsk={onAsk} onOpenLevelTwo={() => go(2, selectedNode.id)} /> : null}
        {selectedEdge ? <EdgeDetail edge={selectedEdge} diagram={shown} onEvidence={onEvidence} onAsk={onAsk} /> : null}
        {!selectedNode && !selectedEdge ? <p className="dfd-hint">Select a process, store, entity or flow to see what it means and where the paper says it.</p> : null}
      </div>

      <details className="dfd-text">
        <summary>Text version: processes with their inputs and outputs</summary>
        <ol>
          {rowsText.map((row) => (
            <li key={row.id}>
              <strong>Process {row.number}: {row.label}</strong>{row.inferred ? " (inferred)" : ""}. Inputs: {row.inputs.join(", ") || "none"}. Outputs: {row.outputs.join(", ") || "none"}.
            </li>
          ))}
        </ol>
        <ul>
          {shown.nodes.filter((node) => node.kind !== "process").map((node) => (
            <li key={node.id}>{accessibleNodeName(node, shown)}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function Provenance({ inferred, evidenceIds, onEvidence, title }: { inferred: boolean; evidenceIds: string[]; onEvidence: (ids: string[], title: string) => void; title: string }) {
  return inferred ? (
    <p className="dfd-inferred-note"><span className="provenance-chip">Inferred</span> The paper does not state this outright. PaperLens inferred it from the surrounding method description, so check it against the paper.</p>
  ) : (
    <p className="dfd-source-note">
      <span className="plate-kind">From the paper</span>
      {evidenceIds.length ? <button type="button" className="evidence-button" aria-label={`View source evidence for ${title}`} onClick={() => onEvidence(evidenceIds, title)}>View source evidence{evidenceIds.length > 1 ? ` (${evidenceIds.length})` : ""}</button> : null}
    </p>
  );
}

function NodeDetail({ node, diagram, onEvidence, onAsk, onOpenLevelTwo }: { node: VisualNode; diagram: VisualDiagramIR; onEvidence: Props["onEvidence"]; onAsk?: Props["onAsk"]; onOpenLevelTwo: () => void }) {
  const flows = diagram.edges;
  const ins = flows.filter((edge) => edge.target === node.id).map((edge) => edge.label).filter(Boolean);
  const outs = flows.filter((edge) => edge.source === node.id).map((edge) => edge.label).filter(Boolean);
  const kind = node.kind === "process" ? `Process ${node.number}` : node.kind === "data_store" ? `Data store ${node.number}` : "External entity";
  const plain = node.description ?? (node.kind === "process" ? `Takes in ${ins.join(", ") || "nothing stated"} and produces ${outs.join(", ") || "nothing stated"}.` : null);
  return (
    <article className="dfd-detail-card" aria-label={accessibleNodeName(node, diagram)}>
      <h4>{kind}: {node.label}</h4>
      {plain ? <div className="plate-plain"><span className="plate-kind plate-kind-plain">In plain words</span><p>{plain}</p></div> : null}
      <dl className="dfd-io">
        {ins.length ? <><dt>Takes in</dt><dd>{ins.join(", ")}</dd></> : null}
        {outs.length ? <><dt>Produces</dt><dd>{outs.join(", ")}</dd></> : null}
      </dl>
      <Provenance inferred={node.inferred} evidenceIds={node.evidence_ids} onEvidence={onEvidence} title={`${kind}: ${node.label}`} />
      <div className="dfd-detail-actions">
        {node.kind === "process" && node.children ? <button type="button" className="secondary-button" onClick={onOpenLevelTwo}>Open Level 2 for {node.number}</button> : null}
        {node.kind === "process" && !node.children && node.children_note ? <span className="dfd-note">{node.children_note}</span> : null}
        {onAsk ? <button type="button" className="secondary-button" onClick={() => onAsk({ title: node.label, evidenceIds: node.evidence_ids })}>Ask about this</button> : null}
      </div>
    </article>
  );
}

function EdgeDetail({ edge, diagram, onEvidence, onAsk }: { edge: VisualEdge; diagram: VisualDiagramIR; onEvidence: Props["onEvidence"]; onAsk?: Props["onAsk"] }) {
  const from = diagram.nodes.find((node) => node.id === edge.source);
  const to = diagram.nodes.find((node) => node.id === edge.target);
  return (
    <article className="dfd-detail-card" aria-label={accessibleFlowName(edge, diagram)}>
      <h4>Data flow: {edge.label}</h4>
      <p className="dfd-flow-route">{from ? nodeLabelFor(from) : edge.source} → {to ? nodeLabelFor(to) : edge.target}</p>
      <Provenance inferred={edge.inferred} evidenceIds={edge.evidence_ids} onEvidence={onEvidence} title={`Data flow: ${edge.label}`} />
      {onAsk ? <div className="dfd-detail-actions"><button type="button" className="secondary-button" onClick={() => onAsk({ title: edge.label ?? "this flow", evidenceIds: edge.evidence_ids })}>Ask about this</button></div> : null}
    </article>
  );
}
