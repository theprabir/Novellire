/**
 * Settings for the AI model connection.
 *
 * One OpenAI-compatible connection covers local servers (Ollama, LM Studio)
 * and cloud providers (OpenAI, OpenRouter). Native provider screens, key
 * storage and per-agent models arrive in Phase 5.
 */

import { useEffect, useState, type FormEvent } from "react";

import {
  describeError,
  fetchProviderSettings,
  saveProviderSettings,
  testProvider,
  type ProviderSettings,
} from "../services/client.ts";
import { Panel } from "./panel.tsx";

export function SettingsView() {
  const [saved, setSaved] = useState<ProviderSettings | null>(null);
  const [baseUrl, setBaseUrl] = useState("http://127.0.0.1:11434/v1");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [models, setModels] = useState<string[]>([]);

  useEffect(() => {
    let cancelled = false;
    fetchProviderSettings()
      .then((result) => {
        if (cancelled) return;
        setSaved(result);
        setBaseUrl(result.base_url);
        setModel(result.model);
      })
      .catch((error: unknown) => {
        if (!cancelled) setProblem(describeError(error));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setProblem(null);
    setMessage(null);
    setModels([]);
    try {
      const result = await saveProviderSettings({
        base_url: baseUrl,
        model,
        api_key: apiKey.trim() === "" ? undefined : apiKey.trim(),
      });
      setSaved(result);
      setApiKey("");
      setMessage("Saved. The chat now uses this connection.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  async function handleClearKey() {
    if (!baseUrl.trim()) {
      setProblem("Set the connection address first.");
      return;
    }
    setSaving(true);
    setProblem(null);
    setMessage(null);
    try {
      const result = await saveProviderSettings({ base_url: baseUrl, model, api_key: "" });
      setSaved(result);
      setApiKey("");
      setMessage("The saved API key was removed from this computer.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  async function handleTest() {
    setTesting(true);
    setProblem(null);
    setMessage(null);
    setModels([]);
    try {
      const result = await testProvider();
      setModels(result.models);
      setMessage(
        result.models.length > 0
          ? `Connection works. This address offers ${result.models.length} model${result.models.length === 1 ? "" : "s"}.`
          : "Connection works, but the address did not list any models. Type the model name yourself.",
      );
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setTesting(false);
    }
  }

  return (
    <Panel
      title="AI model connection"
      description="The chat needs one model. Novellire saves these settings for this computer, not inside the novel."
      className="panel--wide"
    >
      <form className="form" onSubmit={(event) => void handleSave(event)}>
        <div className="field">
          <label className="field__label" htmlFor="provider-url">
            Connection address
          </label>
          <input
            id="provider-url"
            className="input"
            type="url"
            value={baseUrl}
            onChange={(event) => setBaseUrl(event.target.value)}
            placeholder="http://127.0.0.1:11434/v1"
            required
          />
          <p className="field__hint">
            Local examples: Ollama <code>http://127.0.0.1:11434/v1</code>, LM Studio{" "}
            <code>http://127.0.0.1:1234/v1</code>. Cloud examples:{" "}
            <code>https://api.openai.com/v1</code>, <code>https://openrouter.ai/api/v1</code>.
          </p>
        </div>

        <div className="field">
          <label className="field__label" htmlFor="provider-model">
            Model name
          </label>
          <input
            id="provider-model"
            className="input"
            type="text"
            value={model}
            onChange={(event) => setModel(event.target.value)}
            placeholder="qwen2.5:7b"
            required
          />
          {models.length > 0 ? (
            <ul className="chips" aria-label="Models offered by this address">
              {models.map((name) => (
                <li key={name}>
                  <button type="button" className="chip chip--button" onClick={() => setModel(name)}>
                    {name}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>

        <div className="field">
          <label className="field__label" htmlFor="provider-key">
            API key (only for cloud providers)
          </label>
          <input
            id="provider-key"
            className="input"
            type="password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder={saved?.has_api_key ? "A key is saved. Leave empty to keep it." : "Not needed for a local model"}
            autoComplete="off"
          />
          <p className="field__hint">
            A local model needs no key and no payment. The key is never shown again, never written to
            a novel folder and never put in an export.
          </p>
          {saved?.has_api_key ? (
            <button
              type="button"
              className="button button--small"
              onClick={() => void handleClearKey()}
              disabled={saving}
            >
              Remove saved key
            </button>
          ) : (
            <p className="field__hint">No key is saved on this computer.</p>
          )}
        </div>

        <div className="panel__actions">
          <button type="submit" className="button button--primary" disabled={saving}>
            {saving ? "Saving…" : "Save connection"}
          </button>
          <button
            type="button"
            className="button"
            onClick={() => void handleTest()}
            disabled={testing || saving}
          >
            {testing ? "Testing…" : "Test connection"}
          </button>
        </div>
      </form>

      {problem ? (
        <p className="notice notice--error" role="alert">
          {problem}
        </p>
      ) : null}
      {message ? (
        <p className="notice notice--success" role="status">
          {message}
        </p>
      ) : null}
      {saved && !saved.configured ? (
        <p className="notice">
          No model is connected yet. Messages you send are saved, but you get no answer until a
          model is set here.
        </p>
      ) : null}
      <p className="muted">
        Provider management with native provider screens, separate models for each writing task and
        usage limits arrives in Phase 5.
      </p>
    </Panel>
  );
}
