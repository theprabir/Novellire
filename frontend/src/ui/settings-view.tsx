/**
 * Models & Providers settings.
 *
 * A connection belongs to one AI service. Novellire checks the connection,
 * fetches the models the service offers and shows them for selection. Only
 * models the author imports and enables appear in the chat model selector and
 * in writing-task choices. Settings live on this computer, never in a novel
 * folder, and the API key is never sent back to the window.
 */

import { useEffect, useMemo, useState, type FormEvent } from "react";

import {
  addProvider,
  changeProvider,
  describeError,
  discoverModels,
  discoverProviderModels,
  fetchModels,
  importProviderModels,
  removeProvider,
  removeProviderModel,
  saveRouting,
  toggleProviderModel,
  type AvailableModel,
  type DiscoveredModel,
  type ImportedModelSummary,
  type ModelProfile,
  type ModelSettings,
  type ProviderPreset,
} from "../services/client.ts";
import { formatDateTime } from "./format.ts";
import { Panel } from "./panel.tsx";

const CATEGORY_ORDER = ["chat", "reasoning", "code", "embedding", "image", "audio", "other"];

const CATEGORY_LABEL: Record<string, string> = {
  chat: "Chat",
  reasoning: "Reasoning",
  code: "Coding",
  embedding: "Embeddings",
  image: "Image",
  audio: "Audio",
  other: "Other",
};

interface ConnectForm {
  kind: string;
  name: string;
  baseUrl: string;
  apiKey: string;
  chargesMoney: boolean;
}

interface EditForm {
  providerId: string;
  name: string;
  baseUrl: string;
  apiKey: string;
  chargesMoney: boolean;
  temperature: string;
  maxOutput: string;
}

interface DiscoveryState {
  providerId: string | null;
  kind: string;
  name: string;
  baseUrl: string;
  apiKey: string;
  chargesMoney: boolean;
  models: DiscoveredModel[];
  selected: string[];
  search: string;
  category: string;
}

function emptyConnectForm(preset: ProviderPreset | undefined): ConnectForm {
  return {
    kind: preset?.kind ?? "custom",
    name: "",
    baseUrl: preset?.base_url ?? "",
    apiKey: "",
    chargesMoney: preset?.charges_money ?? false,
  };
}

function editFormFor(profile: ModelProfile): EditForm {
  return {
    providerId: profile.provider_id,
    name: profile.name,
    baseUrl: profile.base_url,
    apiKey: "",
    chargesMoney: profile.charges_money,
    temperature: String(profile.temperature),
    maxOutput: profile.max_output_tokens === null ? "" : String(profile.max_output_tokens),
  };
}

function numberOr(value: string, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function formatContext(value: number | null | undefined): string | null {
  if (!value || value <= 0) return null;
  if (value >= 1_000_000) {
    const short = value / 1_000_000;
    return `${Number.isInteger(short) ? short : short.toFixed(1)}M context`;
  }
  if (value >= 1000) {
    const short = value / 1000;
    return `${Number.isInteger(short) ? short : short.toFixed(1)}k context`;
  }
  return `${value} context`;
}

function legacyModels(profile: ModelProfile): ImportedModelSummary[] {
  if (profile.models) return profile.models;
  if (!profile.model) return [];
  return [
    {
      model_id: profile.model,
      display_name: profile.model,
      description: "",
      capabilities: [],
      context_window: null,
      max_output_tokens: null,
      category: "chat",
      enabled: true,
      available: true,
      imported_at: null,
    },
  ];
}

function availableFromSettings(settings: ModelSettings): AvailableModel[] {
  if (settings.available_models) return settings.available_models;
  const models: AvailableModel[] = [];
  for (const profile of settings.providers) {
    const preset = settings.presets.find((item) => item.kind === profile.kind);
    for (const entry of legacyModels(profile)) {
      if (!entry.enabled || !entry.available) continue;
      models.push({
        key: `${profile.provider_id}::${entry.model_id}`,
        provider_id: profile.provider_id,
        provider_name: profile.name,
        provider_kind: profile.kind,
        model_id: entry.model_id,
        display_name: entry.display_name || entry.model_id,
        description: entry.description,
        capabilities: entry.capabilities,
        context_window: entry.context_window,
        max_output_tokens: entry.max_output_tokens,
        category: entry.category,
        charges_money: profile.charges_money,
        local: preset?.local ?? false,
      });
    }
  }
  return models;
}

function groupAvailable(models: AvailableModel[]): { id: string; name: string; models: AvailableModel[] }[] {
  const groups: { id: string; name: string; models: AvailableModel[] }[] = [];
  for (const model of models) {
    const existing = groups.find((group) => group.id === model.provider_id);
    if (existing) {
      existing.models.push(model);
    } else {
      groups.push({ id: model.provider_id, name: model.provider_name, models: [model] });
    }
  }
  return groups;
}

function modelLabel(model: { display_name: string; model_id: string }): string {
  return model.display_name && model.display_name !== model.model_id
    ? `${model.display_name} (${model.model_id})`
    : model.model_id;
}

function CategoryBadges({
  capabilities,
  contextWindow,
}: {
  capabilities: string[];
  contextWindow: number | null;
}) {
  const context = formatContext(contextWindow);
  if (capabilities.length === 0 && !context) return null;
  return (
    <span className="model-tags">
      {capabilities.map((tag) => (
        <span key={tag} className="tag">
          {tag}
        </span>
      ))}
      {context ? <span className="tag tag--quiet">{context}</span> : null}
    </span>
  );
}

export function SettingsView() {
  const [settings, setSettings] = useState<ModelSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [discoveringId, setDiscoveringId] = useState<string | null>(null);
  const [connectOpen, setConnectOpen] = useState(false);
  const [connectForm, setConnectForm] = useState<ConnectForm>({ ...emptyConnectForm(undefined) });
  const [editForm, setEditForm] = useState<EditForm | null>(null);
  const [discovery, setDiscovery] = useState<DiscoveryState | null>(null);
  const [importing, setImporting] = useState(false);
  const [freeOnly, setFreeOnly] = useState(false);
  const [activeModelKey, setActiveModelKey] = useState("");
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [limit, setLimit] = useState("");

  function adopt(next: ModelSettings) {
    setSettings(next);
    setFreeOnly(next.free_only);
    setActiveModelKey(next.active_model_key ?? "");
    setChoices({ ...(next.model_assignments ?? {}) });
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
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const presets = settings?.presets ?? [];
  const providers = settings?.providers ?? [];
  const roles = settings?.roles ?? [];
  const availableRoles = roles.filter((role) => role.available);
  const availableModels = useMemo(
    () => (settings ? availableFromSettings(settings) : []),
    [settings],
  );
  const providerGroups = useMemo(() => groupAvailable(availableModels), [availableModels]);
  const usage = settings?.usage;

  function clearFeedback() {
    setProblem(null);
    setMessage(null);
  }

  async function refreshSettings() {
    const fresh = await fetchModels();
    adopt(fresh);
    return fresh;
  }

  function openConnect() {
    clearFeedback();
    setEditForm(null);
    setConnectForm(emptyConnectForm(presets[0]));
    setConnectOpen(true);
  }

  function choosePreset(preset: ProviderPreset) {
    setConnectForm((current) => ({
      ...current,
      kind: preset.kind,
      baseUrl: preset.base_url,
      chargesMoney: preset.charges_money,
      name: current.name,
      apiKey: preset.local ? "" : current.apiKey,
    }));
  }

  async function submitConnect(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    clearFeedback();
    if (!connectForm.baseUrl.trim()) {
      setProblem("Type the address of the AI service first.");
      return;
    }
    setBusy(true);
    try {
      const preset = presets.find((item) => item.kind === connectForm.kind);
      const result = await discoverModels({
        kind: connectForm.kind,
        name: connectForm.name.trim() || null,
        base_url: connectForm.baseUrl.trim(),
        api_key: connectForm.apiKey.trim() || null,
        charges_money: connectForm.chargesMoney,
      });
      setDiscovery({
        providerId: null,
        kind: connectForm.kind,
        name: connectForm.name.trim() || preset?.label || "AI service",
        baseUrl: connectForm.baseUrl.trim(),
        apiKey: connectForm.apiKey.trim(),
        chargesMoney: connectForm.chargesMoney,
        models: result.models,
        selected: [],
        search: "",
        category: "all",
      });
      setConnectOpen(false);
      setMessage(
        result.models.length > 0
          ? `Connection works. Found ${result.models.length} model${
              result.models.length === 1 ? "" : "s"
            }. Choose the ones to import.`
          : "Connection works, but the service did not list any models.",
      );
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setBusy(false);
    }
  }

  async function openDiscoveryFor(profile: ModelProfile) {
    if (discoveringId) return;
    clearFeedback();
    setEditForm(null);
    setDiscoveringId(profile.provider_id);
    try {
      const result = await discoverProviderModels(profile.provider_id);
      try {
        await refreshSettings();
      } catch {
        /* The discovery list below still shows the live result. */
      }
      setDiscovery({
        providerId: profile.provider_id,
        kind: profile.kind,
        name: profile.name,
        baseUrl: profile.base_url,
        apiKey: "",
        chargesMoney: profile.charges_money,
        models: result.models,
        selected: [],
        search: "",
        category: "all",
      });
      setMessage(
        result.models.length > 0
          ? `${profile.name} works. Found ${result.models.length} model${
              result.models.length === 1 ? "" : "s"
            }.`
          : `${profile.name} works, but the service did not list any models.`,
      );
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setDiscoveringId(null);
    }
  }

  function cancelDiscovery() {
    const wasNew = discovery?.providerId === null;
    setDiscovery(null);
    if (wasNew) setConnectOpen(true);
  }

  function toggleSelected(modelId: string) {
    setDiscovery((current) => {
      if (!current) return current;
      const exists = current.selected.includes(modelId);
      return {
        ...current,
        selected: exists
          ? current.selected.filter((item) => item !== modelId)
          : [...current.selected, modelId],
      };
    });
  }

  function selectAllVisible() {
    setDiscovery((current) => {
      if (!current) return current;
      const selectable = filteredModels(current)
        .filter((model) => !model.imported)
        .map((model) => model.model_id);
      return { ...current, selected: Array.from(new Set([...current.selected, ...selectable])) };
    });
  }

  function selectNone() {
    setDiscovery((current) => (current ? { ...current, selected: [] } : current));
  }

  function filteredModels(state: DiscoveryState): DiscoveredModel[] {
    const query = state.search.trim().toLowerCase();
    return state.models.filter((model) => {
      if (state.category !== "all" && model.category !== state.category) return false;
      if (!query) return true;
      const haystack = [
        model.model_id,
        model.display_name,
        model.description,
        model.category,
        ...model.capabilities,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });
  }

  const discoveryVisible = discovery ? filteredModels(discovery) : [];
  const discoveryCategories = useMemo(() => {
    if (!discovery) return [];
    const present = new Set(discovery.models.map((model) => model.category || "chat"));
    return CATEGORY_ORDER.filter((category) => present.has(category)).map((category) => ({
      id: category,
      label: CATEGORY_LABEL[category] ?? category,
      count: discovery.models.filter((model) => (model.category || "chat") === category).length,
    }));
  }, [discovery]);

  async function importSelected() {
    if (!discovery || importing) return;
    const chosen = discovery.models.filter((model) => discovery.selected.includes(model.model_id));
    if (chosen.length === 0) return;
    clearFeedback();
    setImporting(true);
    const inputs = chosen.map((model) => ({
      model_id: model.model_id,
      display_name: model.display_name,
      description: model.description,
      capabilities: model.capabilities,
      context_window: model.context_window,
      max_output_tokens: model.max_output_tokens,
      category: model.category,
    }));
    try {
      if (discovery.providerId) {
        const next = await importProviderModels(discovery.providerId, inputs);
        adopt(next);
        setMessage(
          `Imported ${chosen.length} model${chosen.length === 1 ? "" : "s"} for ${discovery.name}.`,
        );
      } else {
        const next = await addProvider({
          kind: discovery.kind,
          name: discovery.name,
          base_url: discovery.baseUrl,
          api_key: discovery.apiKey || null,
          charges_money: discovery.chargesMoney,
          models: inputs,
        });
        adopt(next);
        setMessage(
          `Connection saved and ${chosen.length} model${chosen.length === 1 ? "" : "s"} imported.`,
        );
      }
      setDiscovery(null);
      setConnectOpen(false);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setImporting(false);
    }
  }

  async function toggleModel(profile: ModelProfile, modelId: string, enabled: boolean) {
    if (busy) return;
    clearFeedback();
    setBusy(true);
    try {
      const next = await toggleProviderModel(profile.provider_id, modelId, enabled);
      adopt(next);
      setMessage(
        enabled
          ? "Model enabled. It can now be chosen in the chat and for writing tasks."
          : "Model disabled. It is hidden from the chat model selector.",
      );
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setBusy(false);
    }
  }

  async function dropModel(profile: ModelProfile, modelId: string) {
    if (busy) return;
    clearFeedback();
    setBusy(true);
    try {
      const next = await removeProviderModel(profile.provider_id, modelId);
      adopt(next);
      setMessage("Imported model removed from this connection.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setBusy(false);
    }
  }

  async function removeConnection(profile: ModelProfile) {
    const confirmed = window.confirm(
      `Remove “${profile.name}”? The saved key for it is deleted from this computer.`,
    );
    if (!confirmed) return;
    setBusy(true);
    clearFeedback();
    try {
      adopt(await removeProvider(profile.provider_id));
      setMessage("Connection removed.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setBusy(false);
    }
  }

  async function clearKey(profile: ModelProfile) {
    setBusy(true);
    clearFeedback();
    try {
      adopt(await changeProvider(profile.provider_id, { api_key: "" }));
      setMessage("The saved API key was removed from this computer.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setBusy(false);
    }
  }

  async function saveConnectionEdit(event: FormEvent) {
    event.preventDefault();
    if (!editForm || busy) return;
    clearFeedback();
    setBusy(true);
    try {
      const updated = await changeProvider(editForm.providerId, {
        name: editForm.name.trim(),
        base_url: editForm.baseUrl.trim(),
        charges_money: editForm.chargesMoney,
        temperature: numberOr(editForm.temperature, 0.7),
        max_output_tokens: editForm.maxOutput.trim() === "" ? null : Math.round(Number(editForm.maxOutput)),
        ...(editForm.apiKey.trim() === "" ? {} : { api_key: editForm.apiKey.trim() }),
      });
      adopt(updated);
      setEditForm(null);
      setMessage("Connection updated.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setBusy(false);
    }
  }

  async function saveChoices(event: FormEvent) {
    event.preventDefault();
    if (!settings || busy) return;
    clearFeedback();
    setBusy(true);
    try {
      const trimmed = limit.trim();
      const next = await saveRouting({
        active_provider_id: settings.active_provider_id,
        active_model_key: activeModelKey || null,
        free_only: freeOnly,
        daily_request_limit: trimmed === "" ? null : Math.round(numberOr(trimmed, 1)),
        assignments: Object.fromEntries(availableRoles.map((role) => [role.role_id, null])),
        model_assignments: Object.fromEntries(
          availableRoles.map((role) => [role.role_id, choices[role.role_id] || null]),
        ),
      });
      adopt(next);
      setMessage("Model choices saved.");
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setBusy(false);
    }
  }

  function renderModelOptions() {
    return providerGroups.map((group) => (
      <optgroup key={group.id} label={group.name}>
        {group.models.map((model) => (
          <option key={model.key} value={model.key}>
            {modelLabel(model)}
          </option>
        ))}
      </optgroup>
    ));
  }

  const selectedSet = new Set(discovery?.selected ?? []);
  const discoveryGroups =
    discovery === null
      ? []
      : CATEGORY_ORDER.map((category) => ({
          category,
          label: CATEGORY_LABEL[category] ?? category,
          models: discoveryVisible.filter((model) => (model.category || "chat") === category),
        })).filter((group) => group.models.length > 0);

  return (
    <>
      <Panel
        title="Models & Providers"
        description="Connect an AI service, find the models it offers, and import only the models you want to use. Settings are saved for this computer, not inside the novel."
        className="panel--wide"
      >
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

        {loading ? (
          <p className="muted" role="status">
            Loading model settings…
          </p>
        ) : discovery ? (
          <section className="discovery" aria-label="Find models">
            <div className="discovery__head">
              <div>
                <h3 className="panel__subtitle">
                  {discovery.providerId ? `Find models on ${discovery.name}` : "Choose models to import"}
                </h3>
                <p className="muted">
                  {discovery.baseUrl} · {discovery.models.length} discovered
                </p>
              </div>
              <button type="button" className="button button--small" onClick={cancelDiscovery}>
                Back
              </button>
            </div>

            {discovery.models.length === 0 ? (
              <div className="empty-state">
                <p>The connection worked, but this service did not list any models.</p>
                <p className="muted">
                  Check the address (it usually ends with /v1) and make sure the model server is
                  running. Discovered models must be listed by the service before you can import
                  them.
                </p>
              </div>
            ) : (
              <>
                <div className="discovery__tools">
                  <label className="visually-hidden" htmlFor="model-search">
                    Search discovered models
                  </label>
                  <input
                    id="model-search"
                    className="input"
                    type="search"
                    value={discovery.search}
                    placeholder="Search models, capabilities or descriptions"
                    onChange={(event) =>
                      setDiscovery((current) =>
                        current ? { ...current, search: event.target.value } : current,
                      )
                    }
                  />
                  <div className="discovery__categories" role="group" aria-label="Model categories">
                    <button
                      type="button"
                      className={`filter-chip${discovery.category === "all" ? " filter-chip--active" : ""}`}
                      aria-pressed={discovery.category === "all"}
                      onClick={() =>
                        setDiscovery((current) => (current ? { ...current, category: "all" } : current))
                      }
                    >
                      All ({discovery.models.length})
                    </button>
                    {discoveryCategories.map((category) => (
                      <button
                        key={category.id}
                        type="button"
                        className={`filter-chip${
                          discovery.category === category.id ? " filter-chip--active" : ""
                        }`}
                        aria-pressed={discovery.category === category.id}
                        onClick={() =>
                          setDiscovery((current) =>
                            current ? { ...current, category: category.id } : current,
                          )
                        }
                      >
                        {category.label} ({category.count})
                      </button>
                    ))}
                  </div>
                </div>

                <div className="discovery__selection">
                  <div className="panel__actions">
                    <button type="button" className="button button--small" onClick={selectAllVisible}>
                      Select all
                    </button>
                    <button type="button" className="button button--small" onClick={selectNone}>
                      Select none
                    </button>
                  </div>
                  <span className="muted">
                    {selectedSet.size} selected · only checked models are imported
                  </span>
                </div>

                <div className="discovery__list">
                  {discoveryGroups.length === 0 ? (
                    <p className="muted">No models match that search or category.</p>
                  ) : null}
                  {discoveryGroups.map((group) => (
                    <section key={group.category} className="discovery__group">
                      <h4 className="discovery__group-title">
                        {group.label} <span className="muted">({group.models.length})</span>
                      </h4>
                      <ul className="model-options">
                        {group.models.map((model) => {
                          const checked = model.imported || selectedSet.has(model.model_id);
                          return (
                            <li key={model.model_id}>
                              <label
                                className={`model-option${
                                  model.imported ? " model-option--imported" : ""
                                }`}
                              >
                                <input
                                  type="checkbox"
                                  aria-label={`Select ${model.display_name}`}
                                  checked={checked}
                                  disabled={model.imported || importing}
                                  onChange={() => toggleSelected(model.model_id)}
                                />
                                <span className="model-option__body">
                                  <span className="model-option__title">
                                    <strong>{model.display_name}</strong>
                                    {model.display_name !== model.model_id ? (
                                      <code className="model-option__id">{model.model_id}</code>
                                    ) : null}
                                    {model.imported ? (
                                      <span className="tag tag--success">
                                        {model.enabled ? "Imported" : "Imported · off"}
                                      </span>
                                    ) : null}
                                  </span>
                                  <CategoryBadges
                                    capabilities={model.capabilities}
                                    contextWindow={model.context_window}
                                  />
                                  {model.description ? (
                                    <span className="model-option__description">
                                      {model.description}
                                    </span>
                                  ) : null}
                                </span>
                              </label>
                            </li>
                          );
                        })}
                      </ul>
                    </section>
                  ))}
                </div>

                <div className="panel__actions">
                  <button
                    type="button"
                    className="button button--primary"
                    onClick={() => void importSelected()}
                    disabled={selectedSet.size === 0 || importing}
                  >
                    {importing ? "Importing…" : `Import selected (${selectedSet.size})`}
                  </button>
                  <button type="button" className="button" onClick={cancelDiscovery}>
                    Cancel
                  </button>
                </div>
              </>
            )}
          </section>
        ) : connectOpen ? (
          <form className="form connect-flow" aria-label="New connection" onSubmit={(event) => void submitConnect(event)}>
            <h3 className="panel__subtitle">Connect a provider</h3>
            <fieldset className="preset-grid">
              <legend className="field__label">Choose a service</legend>
              {presets.map((preset) => (
                <label
                  key={preset.kind}
                  className={`preset-card${connectForm.kind === preset.kind ? " preset-card--selected" : ""}`}
                >
                  <input
                    type="radio"
                    name="provider-kind"
                    value={preset.kind}
                    checked={connectForm.kind === preset.kind}
                    onChange={() => choosePreset(preset)}
                  />
                  <span className="preset-card__label">{preset.label}</span>
                  <span className="preset-card__meta">
                    {preset.local ? "On this computer" : "Cloud service"} ·{" "}
                    {preset.charges_money ? "May charge money" : "No charge"}
                  </span>
                  <span className="preset-card__note">{preset.note}</span>
                </label>
              ))}
            </fieldset>

            <div className="grid">
              <div className="field">
                <label className="field__label" htmlFor="connection-name">
                  Connection name (optional)
                </label>
                <input
                  id="connection-name"
                  className="input"
                  type="text"
                  value={connectForm.name}
                  onChange={(event) =>
                    setConnectForm((current) => ({ ...current, name: event.target.value }))
                  }
                  placeholder={presets.find((item) => item.kind === connectForm.kind)?.label ?? "My service"}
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
                  value={connectForm.baseUrl}
                  onChange={(event) =>
                    setConnectForm((current) => ({ ...current, baseUrl: event.target.value }))
                  }
                  placeholder="http://127.0.0.1:11434/v1"
                  required
                />
              </div>
            </div>

            <div className="field">
              <label className="field__label" htmlFor="connection-key">
                API key (only for cloud services)
              </label>
              <input
                id="connection-key"
                className="input"
                type="password"
                value={connectForm.apiKey}
                onChange={(event) =>
                  setConnectForm((current) => ({ ...current, apiKey: event.target.value }))
                }
                placeholder="Leave empty for a local model"
                autoComplete="off"
                maxLength={400}
              />
              <p className="field__hint">
                The key stays in the application data folder on this computer and is never shown
                again. Local models need no key.
              </p>
            </div>

            <div className="field">
              <label className="field__label" htmlFor="connection-charges">
                <input
                  id="connection-charges"
                  type="checkbox"
                  checked={connectForm.chargesMoney}
                  onChange={(event) =>
                    setConnectForm((current) => ({
                      ...current,
                      chargesMoney: event.target.checked,
                    }))
                  }
                />{" "}
                This connection may charge money
              </label>
              <p className="field__hint">
                Free-only mode blocks every connection with this mark. Novellire cannot check what a
                service charges.
              </p>
            </div>

            <p className="field__hint">
              Novellire checks the connection first. If it works, it fetches every model the service
              offers so you can choose which ones to import.
            </p>

            <div className="panel__actions">
              <button type="submit" className="button button--primary" disabled={busy}>
                {busy ? "Checking connection…" : "Connect and find models"}
              </button>
              <button type="button" className="button" onClick={() => setConnectOpen(false)}>
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <>
            {providers.length === 0 ? (
              <div className="empty-state">
                <p className="empty-state__title">No provider is connected yet.</p>
                <p className="muted">
                  Connect a local model server such as Ollama (no key and no payment) or a cloud
                  service with your own API key. Novellire then lists the models it offers.
                </p>
              </div>
            ) : (
              <ul className="provider-grid" aria-label="Saved model connections">
                {providers.map((profile) => {
                  const preset = presets.find((item) => item.kind === profile.kind);
                  const isDefault = settings?.active_provider_id === profile.provider_id;
                  const imported = legacyModels(profile);
                  const enabledCount = imported.filter((model) => model.enabled).length;
                  const editing = editForm?.providerId === profile.provider_id;
                  return (
                    <li key={profile.provider_id} className="provider-card">
                      <div className="provider-card__head">
                        <div>
                          <p className="provider-card__name">{profile.name}</p>
                          <p className="muted provider-card__kind">
                            {preset?.label ?? profile.kind} ·{" "}
                            {preset?.local ? "On this computer" : "Cloud service"}
                          </p>
                        </div>
                        <div className="provider-card__badges">
                          {isDefault ? <span className="badge badge--online">Default</span> : null}
                          {profile.charges_money ? (
                            <span className="tag tag--warning">May charge money</span>
                          ) : (
                            <span className="tag tag--quiet">No charge</span>
                          )}
                        </div>
                      </div>

                      <p className="provider-card__address">{profile.base_url}</p>
                      <p className="muted provider-card__facts">
                        {profile.has_api_key ? "API key saved on this computer." : "No API key saved."}
                        {profile.last_synced_at
                          ? ` Models checked ${formatDateTime(profile.last_synced_at)}.`
                          : ""}
                      </p>

                      <div className="panel__actions provider-card__actions">
                        <button
                          type="button"
                          className="button button--small"
                          aria-label={`Find models for ${profile.name}`}
                          onClick={() => void openDiscoveryFor(profile)}
                          disabled={discoveringId === profile.provider_id || busy}
                        >
                          {discoveringId === profile.provider_id ? "Finding models…" : "Find models"}
                        </button>
                        {profile.has_api_key ? (
                          <button
                            type="button"
                            className="button button--small"
                            aria-label={`Remove saved key of ${profile.name}`}
                            onClick={() => void clearKey(profile)}
                            disabled={busy}
                          >
                            Remove saved key
                          </button>
                        ) : null}
                        <button
                          type="button"
                          className="button button--small"
                          aria-label={`Edit ${profile.name}`}
                          onClick={() => {
                            clearFeedback();
                            setEditForm(editing ? null : editFormFor(profile));
                          }}
                          disabled={busy}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="button button--small button--danger-soft"
                          aria-label={`Remove ${profile.name}`}
                          onClick={() => void removeConnection(profile)}
                          disabled={busy}
                        >
                          Remove
                        </button>
                      </div>

                      {editing && editForm ? (
                        <form className="form edit-flow" onSubmit={(event) => void saveConnectionEdit(event)}>
                          <div className="grid">
                            <div className="field">
                              <label className="field__label" htmlFor={`edit-name-${profile.provider_id}`}>
                                Connection name
                              </label>
                              <input
                                id={`edit-name-${profile.provider_id}`}
                                className="input"
                                type="text"
                                value={editForm.name}
                                onChange={(event) =>
                                  setEditForm((current) =>
                                    current ? { ...current, name: event.target.value } : current,
                                  )
                                }
                                maxLength={80}
                              />
                            </div>
                            <div className="field">
                              <label className="field__label" htmlFor={`edit-address-${profile.provider_id}`}>
                                Address
                              </label>
                              <input
                                id={`edit-address-${profile.provider_id}`}
                                className="input"
                                type="url"
                                value={editForm.baseUrl}
                                onChange={(event) =>
                                  setEditForm((current) =>
                                    current ? { ...current, baseUrl: event.target.value } : current,
                                  )
                                }
                                required
                              />
                            </div>
                          </div>
                          <div className="field">
                            <label className="field__label" htmlFor={`edit-key-${profile.provider_id}`}>
                              New API key (leave empty to keep the saved key)
                            </label>
                            <input
                              id={`edit-key-${profile.provider_id}`}
                              className="input"
                              type="password"
                              value={editForm.apiKey}
                              onChange={(event) =>
                                setEditForm((current) =>
                                  current ? { ...current, apiKey: event.target.value } : current,
                                )
                              }
                              autoComplete="off"
                              maxLength={400}
                            />
                          </div>
                          <div className="field">
                            <label className="field__label" htmlFor={`edit-charges-${profile.provider_id}`}>
                              <input
                                id={`edit-charges-${profile.provider_id}`}
                                type="checkbox"
                                checked={editForm.chargesMoney}
                                onChange={(event) =>
                                  setEditForm((current) =>
                                    current
                                      ? { ...current, chargesMoney: event.target.checked }
                                      : current,
                                  )
                                }
                              />{" "}
                              This connection may charge money
                            </label>
                          </div>
                          <div className="grid">
                            <div className="field">
                              <label className="field__label" htmlFor={`edit-temp-${profile.provider_id}`}>
                                Temperature
                              </label>
                              <input
                                id={`edit-temp-${profile.provider_id}`}
                                className="input"
                                type="number"
                                min="0"
                                max="2"
                                step="0.1"
                                value={editForm.temperature}
                                onChange={(event) =>
                                  setEditForm((current) =>
                                    current
                                      ? { ...current, temperature: event.target.value }
                                      : current,
                                  )
                                }
                              />
                            </div>
                            <div className="field">
                              <label className="field__label" htmlFor={`edit-max-${profile.provider_id}`}>
                                Longest answer (tokens)
                              </label>
                              <input
                                id={`edit-max-${profile.provider_id}`}
                                className="input"
                                type="number"
                                min="1"
                                max="32000"
                                step="1"
                                value={editForm.maxOutput}
                                onChange={(event) =>
                                  setEditForm((current) =>
                                    current ? { ...current, maxOutput: event.target.value } : current,
                                  )
                                }
                              />
                            </div>
                          </div>
                          <div className="panel__actions">
                            <button type="submit" className="button button--primary" disabled={busy}>
                              {busy ? "Saving…" : "Save connection"}
                            </button>
                            <button type="button" className="button" onClick={() => setEditForm(null)}>
                              Cancel
                            </button>
                          </div>
                        </form>
                      ) : null}

                      <div className="provider-card__models">
                        <div className="provider-card__models-head">
                          <span>Imported models</span>
                          <span className="muted">
                            {enabledCount} of {imported.length} enabled
                          </span>
                        </div>
                        {imported.length === 0 ? (
                          <p className="muted provider-card__empty">
                            No models imported yet. Use “Find models” to discover and import models.
                          </p>
                        ) : (
                          <ul className="imported-models">
                            {imported.map((model) => (
                              <li key={model.model_id} className="imported-model">
                                <label className="imported-model__toggle">
                                  <input
                                    type="checkbox"
                                    aria-label={`Enable ${model.display_name} on ${profile.name}`}
                                    checked={model.enabled}
                                    disabled={busy}
                                    onChange={(event) =>
                                      void toggleModel(profile, model.model_id, event.target.checked)
                                    }
                                  />
                                  <span className="imported-model__body">
                                    <span className="imported-model__name">
                                      {model.display_name || model.model_id}
                                      {model.display_name !== model.model_id ? (
                                        <code className="model-option__id">{model.model_id}</code>
                                      ) : null}
                                      {!model.available ? (
                                        <span className="tag tag--warning">No longer offered</span>
                                      ) : null}
                                    </span>
                                    <CategoryBadges
                                      capabilities={model.capabilities}
                                      contextWindow={model.context_window}
                                    />
                                  </span>
                                </label>
                                <button
                                  type="button"
                                  className="icon-button"
                                  aria-label={`Remove model ${model.display_name || model.model_id} from ${profile.name}`}
                                  title="Remove imported model"
                                  onClick={() => void dropModel(profile, model.model_id)}
                                  disabled={busy}
                                >
                                  ×
                                </button>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="panel__actions">
              <button
                type="button"
                className="button button--primary"
                onClick={openConnect}
                disabled={providers.length >= 20 || busy}
              >
                Add a model connection
              </button>
            </div>
          </>
        )}
      </Panel>

      <Panel
        title="Model choices and limits"
        description="Choose which imported model answers the chat and each writing task. Only imported, enabled models appear here."
        className="panel--wide"
      >
        <form className="form" onSubmit={(event) => void saveChoices(event)}>
          <div className="field">
            <label className="field__label" htmlFor="default-model">
              Default model
            </label>
            <select
              id="default-model"
              className="input"
              value={activeModelKey}
              onChange={(event) => setActiveModelKey(event.target.value)}
              disabled={availableModels.length === 0}
            >
              <option value="">First available imported model</option>
              {renderModelOptions()}
            </select>
            <p className="field__hint">
              The chat and every task without its own choice use this model.
            </p>
          </div>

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
                disabled={availableModels.length === 0}
              >
                <option value="">Use the default model</option>
                {renderModelOptions()}
              </select>
            </div>
          ))}
          <p className="field__hint">
            Each writing task can use its own imported model. A task without a choice uses the
            default model.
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
            <button type="submit" className="button button--primary" disabled={busy || loading}>
              {busy ? "Saving…" : "Save choices"}
            </button>
          </div>
        </form>

        {providers.length > 0 && !providers.some((profile) => profile.configured) ? (
          <p className="notice">
            No connection has an imported, enabled model yet. Messages you send are saved, but you
            get no answer until you import and enable a model above.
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
