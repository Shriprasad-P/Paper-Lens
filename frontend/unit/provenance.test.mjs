import assert from "node:assert/strict";
import { test } from "node:test";

import { provenanceBadge } from "../app/widgets/provenance.ts";

test("no badge when nothing was simplified, inferred or reconstructed", () => {
  assert.equal(provenanceBadge({ simplified: false, inferred: false, reconstructed: false, checkStatus: null }), null);
});

test("simplified text that was checked says it was checked", () => {
  const badge = provenanceBadge({ simplified: true, inferred: false, reconstructed: false, checkStatus: "SUPPORTED" });
  assert.equal(badge?.label, "Simplified");
  assert.equal(badge?.note, "Checked against the paper");
});

test("partly supported text says so", () => {
  const badge = provenanceBadge({ simplified: true, inferred: false, reconstructed: false, checkStatus: "PARTIALLY_SUPPORTED" });
  assert.equal(badge?.note, "Only partly supported by the paper");
});

test("simplified text with no verdict, or an unverified one, is labelled not checked", () => {
  for (const checkStatus of [null, "UNVERIFIED"]) {
    const badge = provenanceBadge({ simplified: true, inferred: false, reconstructed: false, checkStatus });
    assert.equal(badge?.label, "Simplified");
    assert.equal(badge?.note, "Not checked against the paper");
  }
});

test("inferred and reconstructed outrank simplified", () => {
  assert.equal(provenanceBadge({ simplified: true, inferred: true, reconstructed: false, checkStatus: null })?.label, "Inferred");
  assert.equal(provenanceBadge({ simplified: true, inferred: false, reconstructed: true, checkStatus: null })?.label, "Reconstructed");
});
