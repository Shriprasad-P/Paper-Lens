import assert from "node:assert/strict";
import { test } from "node:test";

import { algorithmSteps } from "../app/widgets/algorithm-steps.ts";

const node = (id, label, description, extra = {}) => ({ id, label, description, evidence_ids: ["ev_1"], inferred: false, ...extra });

test("steps follow the diagram's edge order and keep their evidence", () => {
  const diagram = {
    nodes: [node("c", "Decode", "Predict the next word."), node("a", "Embed", "Turn words into vectors."), node("b", "Encode", "Mix information with attention.")],
    edges: [
      { id: "e1", source: "a", target: "b" },
      { id: "e2", source: "b", target: "c" },
    ],
  };
  const steps = algorithmSteps(diagram);
  assert.deepEqual(steps.map((step) => step.label), ["Embed", "Encode", "Decode"]);
  assert.deepEqual(steps[0].evidenceIds, ["ev_1"]);
});

test("a diagram without edges keeps its node order", () => {
  const steps = algorithmSteps({ nodes: [node("x", "One", "First."), node("y", "Two", "Second.")], edges: [] });
  assert.deepEqual(steps.map((step) => step.label), ["One", "Two"]);
});

test("nodes with no description are not listed, and fewer than two steps is not an algorithm", () => {
  assert.deepEqual(algorithmSteps({ nodes: [node("x", "One", null), node("y", "Two", "Second.")], edges: [] }), []);
  assert.deepEqual(algorithmSteps(null), []);
});

test("inferred steps are flagged so the page can label them", () => {
  const steps = algorithmSteps({ nodes: [node("x", "One", "First.", { inferred: true }), node("y", "Two", "Second.")], edges: [] });
  assert.equal(steps[0].inferred, true);
  assert.equal(steps[1].inferred, false);
});
