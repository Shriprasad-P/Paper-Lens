"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { loadWalkthrough, startWalkthrough } from "./reader-api";
import type { Walkthrough } from "./walkthrough-models";

const POLL_MS = 3000;
const MAX_POLL_FAILURES = 5;

export function useWalkthrough(paperId: string) {
  const [walkthrough, setWalkthrough] = useState<Walkthrough | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [stalled, setStalled] = useState(false);
  const alive = useRef(true);
  const failures = useRef(0);

  useEffect(() => {
    alive.current = true;
    setWalkthrough(null);
    setLoaded(false);
    setError(null);
    setStalled(false);
    failures.current = 0;
    void loadWalkthrough(paperId)
      .then((value) => { if (alive.current) { setWalkthrough(value); setLoaded(true); } })
      .catch((reason: unknown) => { if (alive.current) { setError(reason instanceof Error ? reason.message : "The walkthrough could not be loaded."); setLoaded(true); } });
    return () => { alive.current = false; };
  }, [paperId]);

  const running = walkthrough?.status === "RUNNING" && !stalled;
  useEffect(() => {
    if (!running) return undefined;
    const timer = window.setInterval(() => {
      void loadWalkthrough(paperId)
        .then((value) => {
          if (!alive.current) return;
          failures.current = 0;
          // null means the stored walkthrough no longer matches the paper (for example it was re-parsed).
          setWalkthrough(value);
        })
        .catch(() => {
          if (!alive.current) return;
          failures.current += 1;
          if (failures.current >= MAX_POLL_FAILURES) {
            setStalled(true);
            setError("Lost contact with the server while the walkthrough was being written. Reload the page to check again.");
          }
        });
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [paperId, running]);

  const start = useCallback(async () => {
    setBusy(true);
    setError(null);
    setStalled(false);
    failures.current = 0;
    try {
      const value = await startWalkthrough(paperId);
      if (alive.current) setWalkthrough(value);
    } catch (reason) {
      if (alive.current) setError(reason instanceof Error ? reason.message : "The walkthrough could not be started.");
    } finally {
      if (alive.current) setBusy(false);
    }
  }, [paperId]);

  return { walkthrough, loaded, start, error, busy };
}
