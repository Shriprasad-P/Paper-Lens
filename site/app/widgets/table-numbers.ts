export type ChartRow = { label: string; value: number };
export type SortOrder = "paper" | "high" | "low";

/** A plain number, optionally with thousands commas or a trailing percent sign; anything else is not a number. */
export function parseTableNumber(cell: string | null | undefined): number | null {
  if (cell === null || cell === undefined) return null;
  let text = cell.trim();
  if (text.endsWith("%")) text = text.slice(0, -1).trim();
  // A comma counts only as a thousands separator: "1,234" is 1234, but "0,85" and "1,2,3" are not numbers.
  if (!/^-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$/.test(text)) return null;
  const value = Number(text.replace(/,/g, ""));
  return Number.isFinite(value) ? value : null;
}

/** The first column that is not numeric is the row label; fall back to column 0. */
export function labelColumnOf(numericColumns: number[], width: number): number {
  const numeric = new Set(numericColumns);
  for (let index = 0; index < width; index += 1) {
    if (!numeric.has(index)) return index;
  }
  return 0;
}

/** Chart rows for one numeric column. Cells that are not numbers are skipped, never turned into NaN. */
export function chartRows(rows: string[][], labelColumn: number, valueColumn: number, order: SortOrder): ChartRow[] {
  const parsed = rows.flatMap((row, index) => {
    const value = parseTableNumber(row[valueColumn]);
    if (value === null) return [];
    return [{ label: row[labelColumn]?.trim() || `Row ${index + 1}`, value, index }];
  });
  if (order === "high") parsed.sort((a, b) => b.value - a.value || a.index - b.index);
  if (order === "low") parsed.sort((a, b) => a.value - b.value || a.index - b.index);
  return parsed.map(({ label, value }) => ({ label, value }));
}
