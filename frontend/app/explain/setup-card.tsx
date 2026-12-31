"use client";

import { useId, useState } from "react";
import type { FormEvent, ReactNode } from "react";

import { errorText, forgetSetup, saveSetup, testSetup, type Service, type Setup } from "./api";

const SERVICES: { id: Service; name: string; note: string }[] = [
  { id: "ollama", name: "Ollama, on this computer", note: "Free and private: the paper never leaves this computer. Slower, and small models make more mistakes." },
  { id: "gemini", name: "Google Gemini", note: "Uses your own key. The paper's text is sent to Google." },
  { id: "openai", name: "OpenAI", note: "Uses your own key. The paper's text is sent to OpenAI." },
  { id: "compatible", name: "Another service", note: "Any service with an OpenAI-compatible address, or a local server such as LM Studio." },
];

/** Where a paper's text goes with this choice, for the reader to see before anything is sent. */
export function destination(setup: Setup): string {
  if (setup.local) return "Nothing leaves this computer.";
  return `The paper's text is sent to ${new URL(setup.base_url).hostname}, using your key.`;
}

export function SetupCard({ setup, onChange }: { setup: Setup | null; onChange: (setup: Setup | null) => void }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);

  async function run(action: () => Promise<{ ok: boolean; message: string } | null>) {
    setBusy(true);
    setResult(null);
    try {
      setResult(await action());
    } catch (error) {
      setResult({ ok: false, message: errorText(error) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="explain-card" aria-labelledby="setup-title">
      <h2 id="setup-title">Your AI model</h2>
      {setup && !editing ? (
        <>
          <p>
            <strong>{setup.writer_model}</strong> writes and <strong>{setup.checker_model}</strong> checks.
            {setup.key_hint ? ` Key ${setup.key_hint}.` : ""} {destination(setup)}
          </p>
          {setup.writer_model === setup.checker_model ? <p className="explain-note">The same model writes and checks, so it can miss its own mistakes. A different checker is safer.</p> : null}
          <div className="explain-actions">
            <button type="button" disabled={busy} onClick={() => void run(testSetup)}>{busy ? "Asking…" : "Test it"}</button>
            <button type="button" className="secondary-button" disabled={busy} onClick={() => { setResult(null); setEditing(true); }}>Change</button>
            <button type="button" className="secondary-button" disabled={busy} onClick={() => void run(async () => { await forgetSetup(); onChange(null); return null; })}>{setup.key_hint ? "Remove key" : "Remove"}</button>
          </div>
        </>
      ) : (
        <SetupForm
          setup={setup}
          busy={busy}
          onCancel={setup ? () => setEditing(false) : undefined}
          onSave={(input) => run(async () => { onChange(await saveSetup(input)); setEditing(false); return testSetup(); })}
        />
      )}
      {result ? <p role="status" className="explain-result" data-ok={result.ok}>{result.message}</p> : null}
    </section>
  );
}

/** The hint describes the field without becoming part of its name for a screen reader. */
function Field({ label, hint, children }: { label: string; hint: ReactNode; children: (field: { id: string; "aria-describedby": string }) => ReactNode }) {
  const id = useId();
  return (
    <div className="explain-field">
      <label htmlFor={id}>{label}</label>
      {children({ id, "aria-describedby": `${id}-hint` })}
      <small id={`${id}-hint`}>{hint}</small>
    </div>
  );
}

function SetupForm({ setup, busy, onSave, onCancel }: { setup: Setup | null; busy: boolean; onSave: (input: Parameters<typeof saveSetup>[0]) => Promise<void>; onCancel?: () => void }) {
  const [service, setService] = useState<Service>(setup?.service ?? "ollama");
  const [writer, setWriter] = useState(setup?.writer_model ?? "");
  const [checker, setChecker] = useState(setup?.checker_model ?? "");
  const [url, setUrl] = useState(setup?.service === "compatible" || setup?.service === "ollama" ? setup.base_url : "");
  const [key, setKey] = useState("");
  const local = service === "ollama";
  const choice = SERVICES.find((item) => item.id === service)!;
  const kept = Boolean(setup?.key_hint) && setup?.service === service;

  function choose(next: Service) {
    setService(next);
    const back = setup?.service === next;
    setWriter(back ? setup.writer_model : "");
    setChecker(back ? setup.checker_model : "");
    setUrl(back && (next === "compatible" || next === "ollama") ? setup.base_url : "");
    setKey("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    await onSave({ service, writer_model: writer.trim(), checker_model: checker.trim(), base_url: url.trim(), ...(key.trim() ? { api_key: key.trim() } : {}) });
    setKey("");
  }

  return (
    <form className="explain-form" onSubmit={(event) => void submit(event)}>
      <Field label="Service" hint={choice.note}>
        {(field) => (
          <select {...field} value={service} onChange={(event) => choose(event.target.value as Service)}>
            {SERVICES.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        )}
      </Field>
      {service === "compatible" ? (
        <Field label="Address" hint="Must start with https://, unless the server runs on this computer.">
          {(field) => <input {...field} type="url" required value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://api.example.com/v1" />}
        </Field>
      ) : null}
      <Field label="Model that writes" hint={local ? <>The name shown by <code>ollama list</code>. It must fit the whole paper, so choose one with a long context.</> : "The model name exactly as the service writes it."}>
        {(field) => <input {...field} type="text" required value={writer} onChange={(event) => setWriter(event.target.value)} spellCheck={false} autoCapitalize="off" />}
      </Field>
      <Field label="Model that checks" hint="A different model catches more mistakes.">
        {(field) => <input {...field} type="text" value={checker} onChange={(event) => setChecker(event.target.value)} spellCheck={false} autoCapitalize="off" placeholder="Same as the writer" />}
      </Field>
      {local ? null : (
        <Field label="API key" hint="Stored encrypted on this computer. It is never shown again and is sent only to this service.">
          {(field) => <input {...field} type="password" autoComplete="off" value={key} onChange={(event) => setKey(event.target.value)} placeholder={kept ? "Leave empty to keep your saved key" : ""} />}
        </Field>
      )}
      <div className="explain-actions">
        <button type="submit" disabled={busy}>{busy ? "Asking…" : "Save and test"}</button>
        {onCancel ? <button type="button" className="secondary-button" onClick={onCancel} disabled={busy}>Cancel</button> : null}
      </div>
    </form>
  );
}
