// "How the algorithm works": an ordered step list taken from the grounded method diagram.
// Nothing here is generated; every step is a diagram node that already carries evidence ids.

export type AlgorithmStep = { id: string; label: string; description: string; evidenceIds: string[]; inferred: boolean };

type DiagramLike = {
  nodes: { id: string; label: string; description?: string | null; evidence_ids?: string[]; inferred?: boolean }[];
  edges: { source: string; target: string }[];
};

export function algorithmSteps(diagram: DiagramLike | null | undefined): AlgorithmStep[] {
  if (!diagram) return [];
  const nodes = diagram.nodes;
  if (nodes.some((node) => !node.description)) return [];
  const ids = new Set(nodes.map((node) => node.id));
  const next = new Map<string, string>();
  const hasIncoming = new Set<string>();
  for (const edge of diagram.edges) {
    if (ids.has(edge.source) && ids.has(edge.target) && !next.has(edge.source)) {
      next.set(edge.source, edge.target);
      hasIncoming.add(edge.target);
    }
  }
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const ordered: typeof nodes = [];
  const seen = new Set<string>();
  const walk = (startId: string) => {
    let current: string | undefined = startId;
    while (current && !seen.has(current)) {
      seen.add(current);
      const node = byId.get(current);
      if (node) ordered.push(node);
      current = next.get(current);
    }
  };
  for (const node of nodes) if (!hasIncoming.has(node.id)) walk(node.id);
  for (const node of nodes) walk(node.id);
  if (ordered.length < 2) return [];
  return ordered.map((node) => ({
    id: node.id,
    label: node.label,
    description: node.description ?? "",
    evidenceIds: node.evidence_ids ?? [],
    inferred: Boolean(node.inferred),
  }));
}
