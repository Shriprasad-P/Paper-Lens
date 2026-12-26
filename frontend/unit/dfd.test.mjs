import assert from "node:assert/strict";
import { test } from "node:test";

import { accessibleFlowName, accessibleNodeName, deriveLevel0, followSteps, isDfd, levelView, processList, toFlow } from "../app/dfd.ts";

const node = (id, kind, label, number = null, extra = {}) => ({ id, label, kind, number, description: null, role: null, evidence_ids: ["ev_1"], inferred: false, related_equation_ids: [], related_figure_ids: [], children: null, children_note: null, ...extra });
const edge = (id, source, target, label, inferred = false) => ({ id, source, target, label, evidence_ids: inferred ? [] : ["ev_2"], inferred });

const child = {
  type: "data_flow", title: "Data flow, level 2", reconstructed: true, level: 2, note: null,
  nodes: [node("c_in", "external_entity", "Token vectors source"), node("c_out", "external_entity", "Next layer"), node("score", "process", "Score query-key pairs", "2.1"), node("mix", "process", "Mix value vectors", "2.2")],
  edges: [edge("c1", "c_in", "score", "token vectors"), edge("c2", "score", "mix", "attention scores"), edge("c3", "mix", "c_out", "attended vectors")],
};
const level1 = {
  type: "data_flow", title: "Data flow", reconstructed: true, level: 1, note: null,
  nodes: [
    node("out", "external_entity", "Translated sequence"),
    node("src", "external_entity", "Source sequence"),
    node("embed", "process", "Embed tokens", "1"),
    node("attend", "process", "Apply self-attention", "2", { children: child, description: "Each word looks at every other word." }),
    node("decode", "process", "Decode output tokens", "3", { inferred: true, evidence_ids: [], children_note: "The paper does not give enough detail to break this process down further." }),
    node("weights", "data_store", "Learned weights", "D1"),
  ],
  edges: [
    edge("f1", "src", "embed", "source token ids"),
    edge("f2", "embed", "attend", "token vectors"),
    edge("f3", "weights", "attend", "attention weight matrices"),
    edge("f4", "attend", "decode", "attended vectors"),
    edge("f5", "decode", "out", "output token probabilities", true),
  ],
};
const oldPipeline = { type: "pipeline", title: "How the proposed method works", reconstructed: true, nodes: [{ id: "a", label: "Encode", description: null, role: null, evidence_ids: [], inferred: false, related_equation_ids: [], related_figure_ids: [] }], edges: [] };

test("only data-flow diagrams with node kinds are treated as DFDs; old diagrams are not", () => {
  assert.equal(isDfd(level1), true);
  assert.equal(isDfd(oldPipeline), false);
});

test("Level 0 is one numbered process with the external entities and their labelled flows, nothing else", () => {
  const level0 = deriveLevel0(level1);
  const processes = level0.nodes.filter((item) => item.kind === "process");
  assert.equal(processes.length, 1);
  assert.equal(processes[0].number, "0");
  assert.deepEqual(level0.nodes.filter((item) => item.kind === "external_entity").map((item) => item.label).sort(), ["Source sequence", "Translated sequence"]);
  assert.equal(level0.nodes.some((item) => item.kind === "data_store"), false);
  assert.deepEqual(level0.edges.map((item) => item.label).sort(), ["output token probabilities", "source token ids"]);
  assert.equal(level0.edges.find((item) => item.label === "output token probabilities").inferred, true);
  assert.equal(level0.edges.every((item) => item.label), true);
});

test("the layout runs left to right: inputs, then processes in order, then outputs", () => {
  const { nodes } = toFlow(level1);
  const x = Object.fromEntries(nodes.map((item) => [item.id, item.position.x]));
  assert.ok(x.src < x.embed && x.embed < x.attend && x.attend < x.decode && x.decode < x.out);
  const type = Object.fromEntries(nodes.map((item) => [item.id, item.type]));
  assert.deepEqual([type.src, type.embed, type.weights], ["dfdEntity", "dfdProcess", "dfdStore"]);
  assert.equal(new Set(nodes.map((item) => `${item.position.x},${item.position.y}`)).size, nodes.length, "no two nodes share a position");
});

test("every flow becomes a labelled, arrowed, focusable edge; inferred ones are marked", () => {
  const { edges } = toFlow(level1);
  assert.equal(edges.length, 5);
  assert.equal(edges.every((item) => item.data.label && item.markerEnd && item.focusable === true), true);
  assert.equal(edges.find((item) => item.id === "f5").data.inferred, true);
  assert.equal(edges.find((item) => item.id === "f1").data.inferred, false);
});

test("accessible names list a process's inputs and outputs", () => {
  const attend = level1.nodes.find((item) => item.id === "attend");
  assert.equal(accessibleNodeName(attend, level1), "Process 2: Apply self-attention. Inputs: token vectors, attention weight matrices. Outputs: attended vectors.");
  const store = level1.nodes.find((item) => item.id === "weights");
  assert.match(accessibleNodeName(store, level1), /^Data store D1: Learned weights\./);
  const entity = level1.nodes.find((item) => item.id === "src");
  assert.match(accessibleNodeName(entity, level1), /^External entity: Source sequence\. Sends: source token ids\./);
  assert.equal(accessibleFlowName(level1.edges[1], level1), "Data flow: token vectors, from Embed tokens to Apply self-attention.");
  const decode = level1.nodes.find((item) => item.id === "decode");
  assert.match(accessibleNodeName(decode, level1), /Inferred/);
});

test("the text alternative lists every process with its inputs and outputs", () => {
  const list = processList(level1);
  assert.deepEqual(list.map((item) => item.number), ["1", "2", "3"]);
  assert.deepEqual(list[1], { id: "attend", number: "2", label: "Apply self-attention", inputs: ["token vectors", "attention weight matrices"], outputs: ["attended vectors"], inferred: false });
});

test("level switching: 0 is derived, 1 is the diagram, 2 needs a process with a child", () => {
  assert.equal(levelView(level1, 0).diagram.level, 0);
  assert.deepEqual(levelView(level1, 0).crumbs, ["Level 0: the whole method"]);
  assert.equal(levelView(level1, 1).diagram, level1);
  assert.deepEqual(levelView(level1, 1).crumbs, ["Level 0: the whole method", "Level 1: main processes"]);
  const two = levelView(level1, 2, "attend");
  assert.equal(two.diagram, child);
  assert.deepEqual(two.crumbs, ["Level 0: the whole method", "Level 1: main processes", "Process 2: Apply self-attention"]);
  assert.equal(levelView(level1, 2, "decode"), null);
  assert.equal(levelView(level1, 2, "embed"), null);
});

test("'Follow the data' orders the flows from input to output with a one-line caption each", () => {
  const steps = followSteps(level1);
  assert.deepEqual(steps.map((item) => item.edgeId), ["f1", "f2", "f3", "f4", "f5"]);
  assert.equal(steps[0].caption, "Source sequence sends source token ids to 1 Embed tokens.");
  assert.match(steps[4].caption, /inferred/i);
  assert.equal(steps.every((item) => !item.caption.includes("\n")), true);
});
