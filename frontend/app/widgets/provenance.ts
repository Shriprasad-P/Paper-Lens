// What kind of text a card is showing, and whether anyone checked it against the paper.
// A "Simplified" badge only ever appears on text the model actually rewrote.

export type CheckStatus = "SUPPORTED" | "PARTIALLY_SUPPORTED" | "UNSUPPORTED" | "CONTRADICTORY" | "UNVERIFIED";

export type ProvenanceBadge = { label: "Inferred" | "Reconstructed" | "Simplified"; note: string | null };

export function checkNote(status: CheckStatus | null | undefined): string {
  if (status === "SUPPORTED") return "Checked against the paper";
  if (status === "PARTIALLY_SUPPORTED") return "Only partly supported by the paper";
  return "Not checked against the paper";
}

export function provenanceBadge(input: {
  simplified: boolean;
  inferred: boolean;
  reconstructed: boolean;
  checkStatus: CheckStatus | null | undefined;
}): ProvenanceBadge | null {
  if (input.inferred) return { label: "Inferred", note: null };
  if (input.reconstructed) return { label: "Reconstructed", note: null };
  if (input.simplified) return { label: "Simplified", note: checkNote(input.checkStatus) };
  return null;
}
