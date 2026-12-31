import type { CheckStatus, LaunchPaper, PaperPage, Source } from "../explain-models";
import { requestJson } from "../reader-api";

export type Service = "gemini" | "openai" | "compatible" | "ollama";
export type Setup = { service: Service; writer_model: string; checker_model: string; base_url: string; key_hint: string | null; local: boolean };
export type SetupInput = { service: Service; writer_model: string; checker_model: string; base_url: string; api_key?: string };

export type Explanation = PaperPage & {
  paperId: string;
  title: string;
  authors: string[];
  characters: number;
  totalChapters: number;
  requests: { usual: number; most: number };
  state: "NOT_STARTED" | "RUNNING" | "PAUSED" | "READY";
  message: string;
  writerModel?: string;
  checkerModel?: string;
  counts: Partial<Record<CheckStatus, number>>;
};

export type OwnCheck = { text: string; status: CheckStatus; rationale: string; sources: Source[]; checked_by: string; checked_at: string };

const send = (method: string, body?: unknown) => ({ method, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
const paperPath = (paperId: string, rest: string) => `/api/papers/${encodeURIComponent(paperId)}/${rest}`;

export const loadExample = () => requestJson<LaunchPaper>("/api/explain/example");

export const loadSetup = async () => (await requestJson<{ setup: Setup | null }>("/api/explain/setup")).setup;
export const saveSetup = async (input: SetupInput) => (await requestJson<{ setup: Setup }>("/api/explain/setup", send("PUT", input))).setup;
export const forgetSetup = () => requestJson("/api/explain/setup", send("DELETE"));
export const testSetup = () => requestJson<{ ok: boolean; message: string }>("/api/explain/setup/test", send("POST"));

export const loadExplanation = (paperId: string) => requestJson<Explanation>(paperPath(paperId, "explanation"));
export const startExplanation = (paperId: string, fresh = false) => requestJson<Explanation>(paperPath(paperId, "explanation"), send("POST", { confirm: true, fresh }));
export const stopExplanation = (paperId: string) => requestJson<Explanation>(paperPath(paperId, "explanation/stop"), send("POST"));

export const loadOwnChecks = (paperId: string) => requestJson<OwnCheck[]>(paperPath(paperId, "claims"));
export const checkOwn = (paperId: string, text: string) => requestJson<OwnCheck[]>(paperPath(paperId, "claims"), send("POST", { confirm: true, text }));

export const ingestLink = (source: string) => requestJson<{ id: string }>("/api/papers/ingest", send("POST", { source }));

/** These messages already say what to do, so the request number the API adds would only be noise. */
export const errorText = (error: unknown) => (error instanceof Error ? error.message.replace(/ Request ID: \S+$/, "") : "Something went wrong.");
