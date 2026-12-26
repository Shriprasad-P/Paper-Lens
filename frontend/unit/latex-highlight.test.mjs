import assert from "node:assert/strict";
import { test } from "node:test";

import { TERM_HIT_CLASS, highlightSymbol, katexTrust } from "../app/widgets/latex-highlight.ts";

const wrap = (inner) => `\\htmlClass{${TERM_HIT_CLASS}}{${inner}}`;

test("wraps a single letter even when letters are adjacent", () => {
  assert.equal(highlightSymbol("softmax(QK^T)", "Q"), `softmax(${wrap("Q")}K^T)`);
});

test("does not match inside a longer command", () => {
  assert.equal(highlightSymbol("\\Quad + Q", "Q"), `\\Quad + ${wrap("Q")}`);
  assert.equal(highlightSymbol("\\alphabet + \\alpha", "\\alpha"), `\\alphabet + ${wrap("\\alpha")}`);
});

test("wraps a subscripted symbol", () => {
  assert.equal(highlightSymbol("\\sqrt{d_k}", "d_k"), `\\sqrt{${wrap("d_k")}}`);
});

test("ignores whitespace differences", () => {
  assert.equal(highlightSymbol("a + d _k", "d_k"), `a + ${wrap("d _k")}`);
});

test("returns null for an absent or empty symbol", () => {
  assert.equal(highlightSymbol("a+b", "z"), null);
  assert.equal(highlightSymbol("a+b", ""), null);
  assert.equal(highlightSymbol("a+b", "   "), null);
});

test("does not highlight a letter inside a function name or text", () => {
  assert.equal(highlightSymbol("\\mathrm{softmax}(z)", "x"), null);
  assert.equal(highlightSymbol("softmax(z)", "x"), null);
  assert.equal(highlightSymbol("\\text{max} + z", "x"), null);
  assert.equal(highlightSymbol("\\exp(z)", "x"), null);
  assert.equal(highlightSymbol("\\sqrt{z}", "t"), null);
});

test("still highlights the real variable next to a function name", () => {
  assert.equal(highlightSymbol("\\mathrm{softmax}(Wx+b)", "x"), `\\mathrm{softmax}(W${wrap("x")}+b)`);
  assert.equal(highlightSymbol("softmax(Wx)", "x"), `softmax(W${wrap("x")})`);
});

test("katexTrust allows only our htmlClass", () => {
  assert.equal(katexTrust({ command: "\\htmlClass", class: TERM_HIT_CLASS }), true);
  assert.equal(katexTrust({ command: "\\htmlClass", class: "evil" }), false);
  for (const command of ["\\href", "\\url", "\\htmlStyle", "\\htmlId", "\\htmlData", "\\includegraphics"]) {
    assert.equal(katexTrust({ command, class: TERM_HIT_CLASS }), false, command);
  }
});
