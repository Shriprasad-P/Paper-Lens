import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

// diagram-flow.ts imports the Position enum from a browser package; the layout rule is a pure function beside it.
const { columnOf } = await import("../app/diagram-columns.ts");

const node = (id) => ({ id });
const edge = (source, target) => ({ source, target });

test("a simple chain stays in one column", () => {
  const nodes = ["a", "b", "c"].map(node);
  assert.deepEqual(nodes.map((_, i) => columnOf(i, nodes, [edge("a", "b"), edge("b", "c")])), [0, 0, 0]);
});

test("an arrow that skips a box moves boxes into two columns so it has a clear path", () => {
  const nodes = ["a", "b", "c", "d"].map(node);
  assert.deepEqual(nodes.map((_, i) => columnOf(i, nodes, [edge("a", "b"), edge("a", "c")])), [0, 1, 0, 1]);
});

test("the diagram uses that rule", () => {
  assert.match(readFileSync(new URL("../app/diagram-flow.ts", import.meta.url), "utf8"), /columnOf\(index, diagram\.nodes, diagram\.edges\)/);
});
