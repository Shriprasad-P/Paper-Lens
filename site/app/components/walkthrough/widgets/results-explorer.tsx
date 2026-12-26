"use client";

import { useId, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { chartRows, labelColumnOf, type SortOrder } from "../../../widgets/table-numbers";
import type { ResultsExplorerWidget } from "../../../walkthrough-models";

type Props = {
  widget: ResultsExplorerWidget;
  onEvidence: (ids: string[], title: string) => void;
};

export function ResultsExplorer({ widget, onEvidence }: Props) {
  const metricId = useId();
  const sortId = useId();
  const [column, setColumn] = useState(widget.numeric_columns[0]);
  const [order, setOrder] = useState<SortOrder>("paper");
  const width = Math.max(widget.headers.length, ...widget.rows.map((row) => row.length));
  const labelColumn = labelColumnOf(widget.numeric_columns, width);
  const data = useMemo(() => chartRows(widget.rows, labelColumn, column, order), [widget.rows, labelColumn, column, order]);
  const headerFor = (index: number) => widget.headers[index]?.trim() || `Column ${index + 1}`;

  return (
    <section className="walkthrough-widget" aria-label="Results explorer">
      <div className="card-label">Results explorer</div>
      {widget.caption ? <p>{widget.caption}</p> : null}
      <div className="walkthrough-step-controls">
        <label htmlFor={metricId}>Metric</label>
        <select id={metricId} value={column} onChange={(event) => setColumn(Number(event.target.value))}>
          {widget.numeric_columns.map((index) => (
            <option key={index} value={index}>{headerFor(index)}</option>
          ))}
        </select>
        <label htmlFor={sortId}>Sort</label>
        <select id={sortId} value={order} onChange={(event) => setOrder(event.target.value as SortOrder)}>
          <option value="paper">As in paper</option>
          <option value="high">Highest first</option>
          <option value="low">Lowest first</option>
        </select>
      </div>
      {data.length ? (
        <div className="chart-wrap" role="img" aria-label={`Chart of ${headerFor(column)} from the paper's table`}>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart data={data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="label" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="value" fill="#477c78" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p>No numbers in this column could be charted.</p>
      )}
      <p className="walkthrough-widget-note">Higher or lower may be better; check the paper&apos;s caption.</p>
      <div className="artifact-table-wrap">
        <table>
          <thead>
            <tr>{Array.from({ length: width }, (_, index) => <th key={index}>{headerFor(index)}</th>)}</tr>
          </thead>
          <tbody>
            {widget.rows.map((row, rowIndex) => (
              <tr key={rowIndex}>{Array.from({ length: width }, (_, cellIndex) => <td key={cellIndex}>{row[cellIndex] ?? ""}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {widget.evidence_ids.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(widget.evidence_ids, "Results table")}>View source evidence</button> : null}
    </section>
  );
}
