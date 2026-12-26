"use client";

import { useEffect, useState } from "react";

import { loadFigureImage } from "../../../reader-api";
import type { FigureViewerWidget } from "../../../walkthrough-models";

type Props = {
  widget: FigureViewerWidget;
  paperId: string;
  documentId: string;
  onEvidence: (ids: string[], title: string) => void;
};

type ImageState = { status: "loading" } | { status: "ready"; url: string } | { status: "failed" };

export function FigureViewer({ widget, paperId, documentId, onEvidence }: Props) {
  const [image, setImage] = useState<ImageState>({ status: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | null = null;
    loadFigureImage(paperId, documentId, widget.figure_id, controller.signal)
      .then((blob) => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setImage({ status: "ready", url: objectUrl });
      })
      .catch(() => {
        if (!controller.signal.aborted) setImage({ status: "failed" });
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [paperId, documentId, widget.figure_id]);

  const title = widget.label || "Figure from the paper";
  return (
    <section className="walkthrough-widget" aria-label="Figure from the paper">
      <div className="card-label">{title}</div>
      {image.status === "ready" ? (
        // eslint-disable-next-line @next/next/no-img-element -- a blob URL from the paper's own figure endpoint
        <img className="walkthrough-figure-image" src={image.url} alt={widget.caption || title} />
      ) : image.status === "loading" ? (
        <p className="walkthrough-widget-note">Loading the figure…</p>
      ) : (
        <p className="walkthrough-widget-note">The figure image could not be loaded. Its caption and explanation are below.</p>
      )}
      {widget.caption ? <p className="walkthrough-widget-note walkthrough-figure-caption"><span className="plate-kind">Caption from the paper</span> {widget.caption}</p> : null}
      {widget.explanation ? <div className="plate-plain"><span className="plate-kind plate-kind-plain">In plain words</span><p className="walkthrough-widget-line"><strong>In simple words</strong> {widget.explanation}</p></div> : null}
      {widget.evidence_ids.length ? <button type="button" className="evidence-button" onClick={() => onEvidence(widget.evidence_ids, title)}>View source evidence</button> : null}
    </section>
  );
}
