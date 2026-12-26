/** Boxes are drawn top to bottom. An arrow that skips a box would run through it, so then they alternate between two columns. */
export function columnOf(index: number, nodes: { id: string }[], edges: { source: string; target: string }[]): 0 | 1 {
  const position = new Map(nodes.map((node, place) => [node.id, place]));
  const skips = edges.some((edge) => Math.abs((position.get(edge.source) ?? 0) - (position.get(edge.target) ?? 0)) > 1);
  return skips && index % 2 === 1 ? 1 : 0;
}
