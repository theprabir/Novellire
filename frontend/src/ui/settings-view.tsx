/**
 * Model settings.
 *
 * One saved connection holds one AI service and one model. Settings belong to
 * this computer, never to a novel folder, and the key is never sent back to the
 * window. Free-only mode and the daily request limit are enforced by the
 * backend, so the screen only reports what is really stored.
 */

import { useEffect, useState, type FormEvent } from "react";

import {
  addProvider,
  changeProvider,
  describeError,
  fetchModels,
  removeProvider,
  saveRouting,
  testProvider,
  type ModelProfile,
  type ModelSettings,
  type ProviderPreset,
} from "../services/client.ts";
import { Panel } from "./panel.tsx";

interface ConnectionForm {
  providerId: string | null;
  kind: string;
  name: string;
  baseUrl: string;
  model: string;
  apiKey: string;
  chargesMoney: boolean;
  temperature: string;
  maxOutput: string;
}

function formFor(preset: ProviderPreset): ConnectionForm {
  return {
    providerId: null,
    kind: preset.kind,
    name: "",
    baseUrl: preset.base_url,
    model: "",
    apiKey: "",
    chargesMoney: preset.charges_money,
    temperature: "0.7",
    maxOutput: "2048",
  };
}

function formForProfile(profile: ModelProfile): ConnectionForm {
  return {
    providerId: profile.provider_id,
    kind: profile.kind,
    name: profile.name,
    baseUrl: profile.base_url,
    model: profile.model,
    apiKey: "",
    chargesMoney: profile.charges_money,
    temperature: String(profile.temperature),
    maxOutput: String(profile.max_output_tokens),
  };
}

function numberOr(value: string, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

export function SettingsView() {
  const [settings, setSettings] = useState<ModelSettings | null>(null);
  const [form, setForm] = useState<ConnectionForm | null>(null);
  const [saving, setSaving] = useState(false);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [offeredModels, setOfferedModels] = useState<Record<string, string[]>>({});
  const [problem, setProblem] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [freeOnly, setFreeOnly] = useState(false);
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [limit, setLimit] = useState("");

  function adopt(next: ModelSettings) {
    setSettings(next);
    setFreeOnly(next.free_only);
    setChoices({ ...next.assignments });
    setLimit(next.daily_request_limit === null ? "" : String(next.daily_request_limit));
  }

  useEffect(() => {
    let cancelled = false;
    fetchModels()
      .then((result) => {
        if (!cancelled) {
          adopt(result);
          setProblem(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setProblem(describeError(error));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function saveConnection(event: FormEvent) {
    event.preventDefault();
    if (!form) return;
    setSaving(true);
    setProblem(null);
    setMessage(null);
    try {
      const shared = {
        model: form.model.trim(),
        charges_money: form.chargesMoney,
        temperature: numberOr(form.temperature, 0.7),
        max_output_tokens: Math.round(numberOr(form.maxOutput, 2048)),
      };
      const result = form.providerId
        ? await changeProvider(form.providerId, {
            ...shared,
            name: form.name.trim(),
            base_url: form.baseUrl.trim(),
            // An empty box keeps the saved key; the Remove key button clears it.
            ...(form.apiKey.trim() === "" ? {} : { api_key: form.apiKey.trim() }),
          })
        : await addProvider({
            ...shared,
            kind: form.kind,
            name: form.name.trim() || null,
            base_url: form.baseUrl.trim(),
            api_key: form.apiKey.trim() || null,
          });
      adopt(result);
      setForm(null);
      setMessage(
        form.providerId
          ? "Connection updated."
          : "Connection saved. The chat uses it when it is the default.",
      );
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  async function removeConnection(profile: ModelProfile) {
    const confirmed = window.confirm(
      `Remove “${profile.name}”? The saved key for it is deleted from this computer.`,
    );
    if (!confirmed) return;
    setSaving(true);
    setProblem(null);
    setMessage(null);
    try {
      adopt(await removeProvider(profile.provider_id));
      setMessage("Connection removed.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  async function clearKey(profile: ModelProfile) {
    setSaving(true);
    setProblem(null);
    setMessage(null);
    try {
      adopt(await changeProvider(profile.provider_id, { api_key: "" }));
      setMessage("The saved API key was removed from this computer.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  async function testConnection(profile: ModelProfile) {
    setTestingId(profile.provider_id);
    setProblem(null);
    setMessage(null);
    try {
      const result = await testProvider(profile.provider_id);
      setOfferedModels((current) => ({ ...current, [profile.provider_id]: result.models }));
      setMessage(
        result.models.length > 0
          ? `${profile.name} works. This address offers ${result.models.length} model${
              result.models.length === 1 ? "" : "s"
            }.`
          : `${profile.name} works, but the address did not list any models. Type the model name yourself.`,
      );
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setTestingId(null);
    }
  }

  async function applyModel(profile: ModelProfile, name: string) {
    setSaving(true);
    setProblem(null);
    setMessage(null);
    try {
      adopt(await changeProvider(profile.provider_id, { model: name }));
      setMessage(`The model for ${profile.name} is now ${name}.`);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  function routingInput(activeId: string | null) {
    const trimmed = limit.trim();
    const availableRoles = (settings?.roles ?? []).filter((role) => role.available);
    return {
      active_provider_id: activeId,
      free_only: freeOnly,
      daily_request_limit: trimmed === "" ? null : Math.round(numberOr(trimmed, 1)),
      assignments: Object.fromEntries(
        availableRoles.map((role) => [role.role_id, choices[role.role_id] || null]),
      ),
    };
  }

  async function saveChoices(event: FormEvent) {
    event.preventDefault();
    if (!settings) return;
    setSaving(true);
    setProblem(null);
    setMessage(null);
    try {
      adopt(await saveRouting(routingInput(settings.active_provider_id)));
      setMessage("Model choices saved.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  async function makeDefault(profile: ModelProfile) {
    setSaving(true);
    setProblem(null);
    setMessage(null);
    try {
      adopt(await saveRouting(routingInput(profile.provider_id)));
      setMessage(`${profile.name} is now the default connection.`);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  const providers = settings?.providers ?? [];
  const presets = settings?.presets ?? [];
  const usage = settings?.usage;
  const roles = settings?.roles ?? [];
  const availableRoles = roles.filter((role) => role.available);
  const plannedRoles = roles.filter((role) => !role.available);
  const firstPlannedPhase =
    plannedRoles.length > 0 ? Math.min(...plannedRoles.map((role) => role.phase)) : 6;

  return (
    <>
      <Panel
        title="Model connections"
        description="The chat needs one model. Settings are saved for this computer, not inside the novel."
        className="panel--wide"
      >
        {providers.length === 0 ? (
          <p className="muted">
            No model is connected yet. Add a local model (no key and no payment), or a cloud service
            with your own key.
          </p>
        ) : (
          <ul className="connection-list">
            {providers.map((profile) => {
              const preset = presets.find((item) => item.kind === profile.kind);
              const isDefault = settings?.active_provider_id === profile.provider_id;
              const offered = offeredModels[profile.provider_id] ?? [];
              return (
                <li key={profile.provider_id} className="connection">
                  <div className="connection__head">
                    <p className="connection__name">{profile.name}</p>
                    {isDefault ? <span className="badge badge--online">Default</span> : null}
                  </div>
                  <p className="muted connection__facts">
                    {preset?.label ?? profile.kind} · {profile.base_url} ·{" "}
                    {profile.model || "no model name yet"}
                  </p>
                  <p className="muted connection__facts">
                    {profile.has_api_key ? "Key saved" : "No key"} ·{" "}
                    {profile.charges_money ? "May charge money" : "No charge"}
                  </p>
                  {offered.length > 0 ? (
                    <ul className="chips" aria-label={`Models offered by ${profile.name}`}>
                      {offered.map((name) => (
                        <li key={name}>
                          <button
                            type="button"
                            className="chip chip--button"
                            onClick={() => void applyModel(profile, name)}
                            disabled={saving}
                          >
                            {name}
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <div className="panel__actions connection__actions">
                    <button
                      type="button"
                      className="button button--small"
                      aria-label={`Use ${profile.name} as the default`}
                      onClick={() => void makeDefault(profile)}
                      disabled={isDefault || saving}
                    >
                      Use as default
                    </button>
                    <button
                      type="button"
                      className="button button--small"
                      aria-label={`Test ${profile.name}`}
                      onClick={() => void testConnection(profile)}
                      disabled={testingId === profile.provider_id || saving}
                    >
                      {testingId === profile.provider_id ? "Testing…" : "Test"}
                    </button>
                    {profile.has_api_key ? (
                      <button
                        type="button"
                        className="button button--small"
                        aria-label={`Remove saved key of ${profile.name}`}
                        onClick={() => void clearKey(profile)}
                        disabled={saving}
                      >
                        Remove saved key
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="button button--small"
                      aria-label={`Edit ${profile.name}`}
                      onClick={() => setForm(formForProfile(profile))}
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      className="button button--small"
                      aria-label={`Remove ${profile.name}`}
                      onClick={() => void removeConnection(profile)}
                      disabled={saving}
                    >
                      Remove
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        {form ? (
          <form className="form connection-form" onSubmit={(event) => void saveConnection(event)}>
            <h3 className="panel__subtitle">
              {form.providerId ? "Edit connection" : "New connection"}
            </h3>

            <div className="field">
              <label className="field__label" htmlFor="connection-kind">
                Service
              </label>
              <select
                id="connection-kind"
                className="input"
                value={form.kind}
                onChange={(event) => {
                  const preset = presets.find((item) => item.kind === event.target.value);
                  setForm((current) =>
                    current && preset
                      ? {
                          ...current,
                          kind: preset.kind,
                          baseUrl: preset.base_url,
                          chargesMoney: preset.charges_money,
                        }
                      : current,
                  );
                }}
                disabled={form.providerId !== null}
              >
                {presets.map((preset) => (
                  <option key={preset.kind} value={preset.kind}>
                    {preset.label}
                  </option>
                ))}
              </select>
              <p className="field__hint">
                {presets.find((item) => item.kind === form.kind)?.note ?? ""}
              </p>
            </div>

            <div className="field">
              <label className="field__label" htmlFor="connection-name">
                Name
              </label>
              <input
                id="connection-name"
                className="input"
                type="text"
                value={form.name}
                onChange={(event) =>
                  setForm((current) => (current ? { ...current, name: event.target.value } : current))
                }
                placeholder={presets.find((item) => item.kind === form.kind)?.label ?? "My model"}
                maxLength={80}
              />
            </div>

            <div className="field">
              <label className="field__label" htmlFor="connection-address">
                Address
              </label>
              <input
                id="connection-address"
                className="input"
                type="url"
                value={form.baseUrl}
                onChange={(event) =>
                  setForm((current) =>
                    current ? { ...current, baseUrl: event.target.value } : current,
                  )
                }
                placeholder="http://127.0.0.1:11434/v1"
                required
              />
            </div>

            <div className="field">
              <label className="field__label" htmlFor="connection-model">
                Model
              </label>
              <input
                id="connection-model"
                className="input"
                type="text"
                value={form.model}
                onChange={(event) =>
                  setForm((current) => (current ? { ...current, model: event.target.value } : current))
                }
                placeholder="qwen2.5:7b"
                maxLength={200}
              />
              <p className="field__hint">Test the connection to see the model names it offers.</p>
            </div>

            <div className="field">
              <label className="field__label" htmlFor="connection-key">
                API key (only for cloud services)
              </label>
              <input
                id="connection-key"
                className="input"
                type="password"
                value={form.apiKey}
                onChange={(event) =>
                  setForm((current) => (current ? { ...current, apiKey: event.target.value } : current))
                }
                placeholder={
                  form.providerId ? "Leave empty to keep the saved key" : "Not needed for a local model"
                }
                autoComplete="off"
                maxLength={400}
              />
            </div>

            <div className="field">
              <label className="field__label" htmlFor="connection-charges">
                <input
                  id="connection-charges"
                  type="checkbox"
                  checked={form.chargesMoney}
                  onChange={(event) =>
                    setForm((current) =>
                      current ? { ...current, chargesMoney: event.target.checked } : current,
                    )
                  }
                />{" "}
                This connection may charge money
              </label>
              <p className="field__hint">
                Free-only mode blocks every connection with this mark. Novellire cannot check what a
                service charges.
              </p>
            </div>

            <div className="grid">
              <div className="field">
                <label className="field__label" htmlFor="connection-temperature">
                  Temperature
                </label>
                <input
                  id="connection-temperature"
                  className="input"
                  type="number"
                  min="0"
                  max="2"
                  step="0.1"
                  value={form.temperature}
                  onChange={(event) =>
                    setForm((current) =>
                      current ? { ...current, temperature: event.target.value } : current,
                    )
                  }
                />
              </div>
              <div className="field">
                <label className="field__label" htmlFor="connection-max">
                  Longest answer (tokens)
                </label>
                <input
                  id="connection-max"
                  className="input"
                  type="number"
                  min="1"
                  max="32000"
                  step="1"
                  value={form.maxOutput}
                  onChange={(event) =>
                    setForm((current) =>
                      current ? { ...current, maxOutput: event.target.value } : current,
                    )
                  }
                />
              </div>
            </div>

            <div className="panel__actions">
              <button type="submit" className="button button--primary" disabled={saving}>
                {saving ? "Saving…" : "Save connection"}
              </button>
              <button type="button" className="button" onClick={() => setForm(null)}>
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <div className="panel__actions">
            <button
              type="button"
              className="button"
              onClick={() => {
                const preset = presets[0];
                if (preset) setForm(formFor(preset));
              }}
              disabled={providers.length >= 20}
            >
              Add a model connection
            </button>
          </div>
        )}
      </Panel>

      <Panel
        title="Model choices and limits"
        description="Which connection each writing task uses, and when Novellire must not call a model."
        className="panel--wide"
      >
        <form className="form" onSubmit={(event) => void saveChoices(event)}>
          {availableRoles.map((role) => (
            <div className="field" key={role.role_id}>
              <label className="field__label" htmlFor={`role-${role.role_id}`}>
                {role.label} model
              </label>
              <select
                id={`role-${role.role_id}`}
                className="input"
                value={choices[role.role_id] ?? ""}
                onChange={(event) =>
                  setChoices((current) => ({ ...current, [role.role_id]: event.target.value }))
                }
              >
                <option value="">Use the default connection</option>
                {providers.map((profile) => (
                  <option key={profile.provider_id} value={profile.provider_id}>
                    {profile.name} ({profile.model || "no model name"})
                  </option>
                ))}
              </select>
            </div>
          ))}
          <p className="field__hint">
            Each writing task can use its own connection. A task without a choice uses the default
            connection.{firstPlannedPhase > 6
              ? ` More tasks arrive in Phase ${firstPlannedPhase}.`
              : ""}
          </p>

          <div className="field">
            <label className="field__label" htmlFor="free-only">
              <input
                id="free-only"
                type="checkbox"
                checked={freeOnly}
                onChange={(event) => setFreeOnly(event.target.checked)}
              />{" "}
              Free-only mode
            </label>
            <p className="field__hint">
              Novellire will not call a connection marked as charging money. Local models keep
              working.
            </p>
          </div>

          <div className="field">
            <label className="field__label" htmlFor="daily-limit">
              Daily request limit
            </label>
            <input
              id="daily-limit"
              className="input"
              type="number"
              min="1"
              max="1000"
              step="1"
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              placeholder="No limit"
            />
            <p className="field__hint">
              Leave empty for no limit. Novellire counts its own requests, not money.
            </p>
          </div>

          <div className="panel__actions">
            <button type="submit" className="button button--primary" disabled={saving}>
              {saving ? "Saving…" : "Save choices"}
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
        {providers.length > 0 && !providers.some((profile) => profile.configured) ? (
          <p className="notice">
            No connection has a model name yet. Messages you send are saved, but you get no answer
            until a model is set here.
          </p>
        ) : null}
      </Panel>

      <Panel
        title="Usage"
        description="What Novellire counted on this computer. It never reports money."
      >
        {usage ? (
          <>
            <ul className="facts">
              <li>
                <span className="facts__label">Requests today</span>
                <span className="facts__value">{usage.today_requests}</span>
              </li>
              <li>
                <span className="facts__label">Tokens today</span>
                <span className="facts__value">{usage.today_tokens}</span>
              </li>
              <li>
                <span className="facts__label">Requests this month</span>
                <span className="facts__value">{usage.month_requests}</span>
              </li>
              <li>
                <span className="facts__label">Tokens this month</span>
                <span className="facts__value">{usage.month_tokens}</span>
              </li>
            </ul>
            {usage.tokens_are_estimated ? (
              <p className="muted">
                Some token counts are estimates: the service did not report them, so Novellire
                counted the text instead.
              </p>
            ) : null}
            <p className="muted">
              Novellire cannot show a money total. AI services do not report spending in a way
              Novellire can trust, so it counts requests and tokens only.
            </p>
          </>
        ) : (
          <p className="muted">Usage is unavailable until the model settings load.</p>
        )}
      </Panel>
    </>
  );
}
