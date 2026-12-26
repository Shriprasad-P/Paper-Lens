import assert from "node:assert/strict";
import { test } from "node:test";

import { splitByGlossary } from "../app/glossary.ts";

const plain = (segments) => segments.map((segment) => segment.text).join("");
const marked = (segments) => segments.filter((segment) => segment.term).map((segment) => segment.term);

test("marks a term and keeps the surrounding text", () => {
  const segments = splitByGlossary("The encoder reads the input.", ["encoder"]);
  assert.deepEqual(segments, [
    { text: "The " },
    { text: "encoder", term: "encoder" },
    { text: " reads the input." },
  ]);
});

test("matching ignores case but keeps the original spelling and returns the glossary term", () => {
  const segments = splitByGlossary("Attention is all you need.", ["attention"]);
  assert.deepEqual(segments[0], { text: "Attention", term: "attention" });
});

test("only whole words match", () => {
  assert.deepEqual(marked(splitByGlossary("This is attentional.", ["attention"])), []);
});

test("regex characters in a term are literal", () => {
  assert.deepEqual(marked(splitByGlossary("It costs O(n^2) time.", ["O(n^2)"])), ["O(n^2)"]);
  assert.deepEqual(marked(splitByGlossary("The value aab stays.", ["a+b"])), []);
  assert.deepEqual(marked(splitByGlossary("Ends with a star*", ["star*"])), ["star*"]);
});

test("the longest term wins when terms overlap", () => {
  const segments = splitByGlossary("Self-attention is used.", ["attention", "self-attention"]);
  assert.deepEqual(marked(segments), ["self-attention"]);
});

test("only the first occurrence of each term is marked", () => {
  const segments = splitByGlossary("token and token again", ["token"]);
  assert.deepEqual(marked(segments), ["token"]);
  assert.equal(plain(segments), "token and token again");
});

test("markup in the text stays literal text", () => {
  const segments = splitByGlossary("<b>bold</b> encoder <script>x</script>", ["encoder"]);
  assert.equal(plain(segments), "<b>bold</b> encoder <script>x</script>");
  assert.deepEqual(marked(segments), ["encoder"]);
});

test("no terms or empty text return a single plain segment", () => {
  assert.deepEqual(splitByGlossary("Just text.", []), [{ text: "Just text." }]);
  assert.deepEqual(splitByGlossary("", ["x"]), []);
});

test("blank terms are ignored", () => {
  assert.deepEqual(splitByGlossary("Just text.", ["", "  "]), [{ text: "Just text." }]);
});
