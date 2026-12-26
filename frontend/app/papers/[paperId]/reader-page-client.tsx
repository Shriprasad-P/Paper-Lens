"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";

import { loadReader, requestJson } from "../../reader-api";
import { PaperReader } from "../../components/paper-reader";
import type { ReaderResponse } from "../../reader-models";

export default function ReaderPageClient({ paperId }: { paperId: string }) {
  const [reader, setReader] = useState<ReaderResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [verificationError, setVerificationError] = useState<string | null>(null);
  const requestedAnalysis = useRef<string | null>(null);
  const requestedVisuals = useRef<string | null>(null);
  const requestedReparse = useRef<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [reparsing, setReparsing] = useState(false);
  const needsReparse = reader?.document.parser_name === "pymupdf" && !reader.document.parser_version?.includes("+paperlens.2");

  const refresh = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setReader(await loadReader(paperId));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "The reader could not be loaded.");
    } finally {
      setIsLoading(false);
    }
  }, [paperId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const analyze = useCallback(async () => {
    setAnalyzing(true);
    setAnalysisError(null);
    let extracted = false;
    try {
      await requestJson(`/api/papers/${paperId}/extract`, { method: "POST" });
      extracted = true;
      requestedVisuals.current = paperId;
      await requestJson(`/api/papers/${paperId}/interactive`, { method: "POST" });
    } catch (requestError) {
      setAnalysisError(requestError instanceof Error ? requestError.message : "Analysis could not be completed.");
    } finally {
      if (extracted) await refresh();
      setAnalyzing(false);
    }
  }, [paperId, refresh]);

  useEffect(() => {
    if (!needsReparse || requestedReparse.current === paperId) return;
    requestedReparse.current = paperId;
    setReparsing(true);
    void requestJson(`/api/papers/${paperId}/reparse`, { method: "POST" })
      .then(refresh)
      .catch((requestError: unknown) => setAnalysisError(requestError instanceof Error ? requestError.message : "The saved PDF could not be refreshed."))
      .finally(() => setReparsing(false));
  }, [needsReparse, paperId, refresh]);

  useEffect(() => {
    // An analysis that failed only because the AI model was unreachable is worth running again.
    const analysisNeedsRetry = Object.values(reader?.analysis?.extraction ?? {}).some((state) => state.status === "FAILED" && state.retryable);
    if (!reader || needsReparse || (reader.analysis && !analysisNeedsRetry) || !reader.capabilities?.ai_analysis_enabled || requestedAnalysis.current === paperId) return;
    requestedAnalysis.current = paperId;
    void analyze();
  }, [analyze, needsReparse, paperId, reader]);

  useEffect(() => {
    if (needsReparse || !reader?.analysis || reader.interactive_paper?.generation_config?.vision_pass !== "pending" || requestedVisuals.current === paperId) return;
    requestedVisuals.current = paperId;
    setAnalyzing(true);
    void requestJson(`/api/papers/${paperId}/interactive`, { method: "POST" })
      .then(refresh)
      .catch((requestError: unknown) => setAnalysisError(requestError instanceof Error ? requestError.message : "Visual analysis could not be completed."))
      .finally(() => setAnalyzing(false));
  }, [needsReparse, paperId, reader, refresh]);

  const verify = useCallback(async () => {
    setVerificationError(null);
    try {
      await requestJson(`/api/papers/${paperId}/verify`, { method: "POST" });
      await refresh();
    } catch (requestError) {
      setVerificationError(requestError instanceof Error ? requestError.message : "Verification could not be completed.");
    }
  }, [paperId, refresh]);

  if (isLoading) return <main className="reader-loading"><div className="eyebrow">PAPERLENS / VISUAL READER</div><h1>Loading the research story…</h1><p>Fetching persisted analysis and source metadata.</p></main>;
  if (error || !reader) return <main className="reader-loading"><div className="eyebrow">PAPERLENS / VISUAL READER</div><h1>Reader unavailable</h1><p>{error || "The reader response was empty."}</p><Link className="back-link" href="/">← Return home</Link></main>;
  const aiEnabled = reader.capabilities?.ai_analysis_enabled ?? true;
  return <PaperReader reader={reader} onAnalyze={reader.analysis || !aiEnabled || needsReparse ? undefined : analyze} analyzing={analyzing || reparsing} analysisError={analysisError} onVerify={reader.analysis && aiEnabled ? verify : undefined} verificationError={verificationError} />;
}
