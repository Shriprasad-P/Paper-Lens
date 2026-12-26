import assert from "node:assert/strict";
import { test } from "node:test";

import { MAX_DEMO_WORDS, attentionWeights, tokenizeDemoText } from "../app/widgets/attention-math.ts";

const rowSums = (matrix) => matrix.map((row) => row.reduce((a, b) => a + b, 0));

test("tokenizeDemoText handles empty and whitespace input", () => {
  assert.deepEqual(tokenizeDemoText(""), []);
  assert.deepEqual(tokenizeDemoText("   \n\t "), []);
  assert.deepEqual(tokenizeDemoText("... !!!"), []);
});

test("tokenizeDemoText lowercases, strips punctuation and caps the length", () => {
  assert.deepEqual(tokenizeDemoText("The cat, sat!"), ["the", "cat", "sat"]);
  assert.equal(tokenizeDemoText("a b c d e f g h i j k").length, MAX_DEMO_WORDS);
  assert.deepEqual(tokenizeDemoText("Café naïve 猫"), ["café", "naïve", "猫"]);
});

test("attentionWeights is empty for no words and [[1]] for one word", () => {
  assert.deepEqual(attentionWeights([]), []);
  assert.deepEqual(attentionWeights(["solo"]), [[1]]);
});

test("every row sums to one and every value is finite", () => {
  const matrix = attentionWeights(["the", "cat", "sat", "on", "the", "mat", "café", "猫"]);
  assert.equal(matrix.length, 8);
  for (const row of matrix) {
    assert.equal(row.length, 8);
    assert.ok(row.every((value) => Number.isFinite(value) && value >= 0));
  }
  for (const sum of rowSums(matrix)) assert.ok(Math.abs(sum - 1) < 1e-9);
});

test("attentionWeights is deterministic and repeated words give identical rows", () => {
  const words = ["the", "cat", "the"];
  assert.deepEqual(attentionWeights(words), attentionWeights(words));
  const matrix = attentionWeights(words);
  assert.deepEqual(matrix[0], matrix[2]);
});

test("attentionWeights is not trivially uniform", () => {
  const matrix = attentionWeights(["alpha", "beta", "gamma", "delta"]);
  assert.ok(matrix.some((row) => Math.max(...row) - Math.min(...row) > 1e-6));
});
