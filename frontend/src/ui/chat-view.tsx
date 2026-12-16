/**
 * The conversation workspace.
 *
 * Messages are stored by the backend as they are sent, and the answer streams
 * back piece by piece. A compact toolbar holds attachments, writing actions and
 * the searchable model picker. Only imported and enabled models appear in the
 * picker; switching models never removes conversation history.
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";

import {
  ApiProblem,
  deleteMessage,
  describeError,
  fetchConversation,
  fetchModels,
  stopAnswer,
  streamAssistantReply,
  streamRegenerateReply,
  updateMessage,
  uploadAttachment,
  type AttachmentSummary,
  type AvailableModel,
  type ChatContext,
  type ChatMessage,
  type ChatStreamOptions,
  type ImportedModelSummary,
  type ModelSettings,
} from "../services/client.ts";
import { formatBytes, formatDateTime } from "./format.ts";
import { MarkdownText } from "./markdown.tsx";

interface ChatViewProps {
  projectName: string;
  conversationId: string | null;
  conversationTitle: string | null;
  onCreateConversation: () => Promise<string | null>;
  onConversationChanged: (conversationId: string) => void;
  onOpenSettings: () => void;
  novelContext?: ChatContext | null;
}

interface LoadedMessages {
  conversationId: string | null;
  messages: ChatMessage[];
}

interface WritingAction {
  id: string;
  label: string;
  role: string;
  build: (source: string) => string;
}

const WRITING_ACTIONS: WritingAction[] = [
  {
    id: "brainstorm",
    label: "Brainstorm",
    role: "brainstorming",
    build: (source) =>
      source
        ? `Brainstorm three strong directions for the following idea or scene. Give the conflict, the promise and the trade-off of each.\n\n${source}`
        : "Brainstorm three strong directions for my novel. Give the conflict, the promise and the trade-off of each.",
  },
  {
    id: "continue",
    label: "Continue",
    role: "writing",
    build: (source) =>
      `Continue this scene in the established voice. Keep the same point of view, tense and style. Do not repeat what is already written.\n\n${
        source || "Continue the current chapter from where the approved story stands."
      }`,
  },
  {
    id: "rewrite",
    label: "Rewrite",
    role: "style",
    build: (source) =>
      `Rewrite this passage for clarity and flow. Keep its meaning, voice and point of view.\n\n${
        source || "Rewrite the passage I paste below."
      }`,
  },
  {
    id: "improve",
    label: "Improve",
    role: "style",
    build: (source) =>
      `Improve this passage. Strengthen imagery, tighten sentences and keep the meaning.\n\n${
        source || "Improve the passage I paste below."
      }`,
  },
  {
    id: "critique",
    label: "Critique",
    role: "critique",
    build: (source) =>
      `Act as a careful editor. Critique this passage. Name its strengths, its problems and concrete fixes.\n\n${
        source || "Critique the passage I paste below."
      }`,
  },
  {
    id: "research",
    label: "Research",
    role: "research",
    build: (source) =>
      `Research question: ${source || "the setting detail I describe below"}\n\nList trustworthy sources, key facts and anything that still needs checking.`,
  },
];

/** How long Novellire waits for the backend to stop before it ends the stream. */
const STOP_GRACE_MS = 1500;

const STARTERS = [
  "Help me sharpen the premise of this novel.",
  "Ask me questions to develop my main character.",
  "List three possible endings and their trade-offs.",
];

function legacyModels(profile: { models?: ImportedModelSummary[]; model: string }): ImportedModelSummary[] {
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

function formatContext(value: number | null): string {
  if (!value || value <= 0) return "";
  if (value >= 1_000_000) {
    const short = value / 1_000_000;
    return `${Number.isInteger(short) ? short : short.toFixed(1)}M ctx`;
  }
  if (value >= 1000) {
    const short = value / 1000;
    return `${Number.isInteger(short) ? short : short.toFixed(1)}k ctx`;
  }
  return `${value} ctx`;
}

function groupModels(models: AvailableModel[]): { id: string; name: string; models: AvailableModel[] }[] {
  const groups: { id: string; name: string; models: AvailableModel[] }[] = [];
  for (const model of models) {
    const existing = groups.find((group) => group.id === model.provider_id);
    if (existing) existing.models.push(model);
    else groups.push({ id: model.provider_id, name: model.provider_name, models: [model] });
  }
  return groups;
}

function modelLabel(model: AvailableModel): string {
  return model.display_name && model.display_name !== model.model_id
    ? `${model.display_name} (${model.model_id})`
    : model.model_id;
}

interface ModelPickerProps {
  models: AvailableModel[];
  selectedKey: string | null;
  onSelect: (key: string) => void;
  onOpenSettings: () => void;
}

function ModelPicker({ models, selectedKey, onSelect, onOpenSettings }: ModelPickerProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [highlight, setHighlight] = useState(0);
  const container = useRef<HTMLDivElement | null>(null);
  const searchInput = useRef<HTMLInputElement | null>(null);
  const button = useRef<HTMLButtonElement | null>(null);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return models;
    return models.filter((model) =>
      [model.display_name, model.model_id, model.provider_name, ...model.capabilities]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [models, query]);
  const groups = useMemo(() => groupModels(filtered), [filtered]);
  const flat = useMemo(() => groups.flatMap((group) => group.models), [groups]);
  const selected = models.find((model) => model.key === selectedKey) ?? null;

  useEffect(() => {
    if (!open) return;
    const focusTimer = window.setTimeout(() => searchInput.current?.focus(), 0);
    function onPointerDown(event: PointerEvent) {
      if (container.current && !container.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [open]);

  function choose(key: string) {
    onSelect(key);
    setOpen(false);
    button.current?.focus();
  }

  function toggleMenu() {
    if (open) {
      setOpen(false);
      return;
    }
    setQuery("");
    setHighlight(0);
    setOpen(true);
  }

  function handleSearchKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setHighlight((current) => Math.min(Math.max(flat.length - 1, 0), current + 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setHighlight((current) => Math.max(0, current - 1));
    } else if (event.key === "Enter") {
      event.preventDefault();
      const chosen = flat[highlight];
      if (chosen) choose(chosen.key);
    } else if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
      button.current?.focus();
    }
  }

  return (
    <div className="model-picker" ref={container}>
      <button
        type="button"
        ref={button}
        className="model-picker__button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={selected ? `Model: ${modelLabel(selected)}` : "Choose a model"}
        onClick={toggleMenu}
      >
        <span className="model-picker__name">
          {selected ? selected.display_name || selected.model_id : "Choose a model"}
        </span>
        {selected ? (
          <span className="model-picker__provider">{selected.provider_name}</span>
        ) : null}
        <span className="model-picker__caret" aria-hidden="true">
          ▾
        </span>
      </button>

      {open ? (
        <div className="model-menu" role="dialog" aria-label="Choose a model">
          <label className="visually-hidden" htmlFor="model-menu-search">
            Search models
          </label>
          <input
            id="model-menu-search"
            ref={searchInput}
            className="input model-menu__search"
            type="search"
            value={query}
            placeholder="Search imported models"
            onChange={(event) => {
              setQuery(event.target.value);
              setHighlight(0);
            }}
            onKeyDown={handleSearchKeyDown}
          />
          <div className="model-menu__list" role="listbox" aria-label="Available models">
            {flat.length === 0 ? (
              <p className="muted model-menu__empty">No imported model matches that search.</p>
            ) : null}
            {groups.map((group) => (
              <div key={group.id} className="model-menu__group">
                <p className="model-menu__group-label">{group.name}</p>
                {group.models.map((model) => {
                  const index = flat.findIndex((item) => item.key === model.key);
                  const active = index === highlight;
                  const isSelected = model.key === selectedKey;
                  return (
                    <button
                      key={model.key}
                      type="button"
                      role="option"
                      aria-selected={isSelected}
                      tabIndex={-1}
                      className={`model-menu__option${active ? " model-menu__option--active" : ""}${
                        isSelected ? " model-menu__option--selected" : ""
                      }`}
                      onMouseEnter={() => setHighlight(index)}
                      onClick={() => choose(model.key)}
                    >
                      <span className="model-menu__option-main">
                        <span className="model-menu__option-name">{model.display_name || model.model_id}</span>
                        {model.display_name !== model.model_id ? (
                          <code className="model-menu__option-id">{model.model_id}</code>
                        ) : null}
                        <span className="model-tags">
                          {model.capabilities.slice(0, 5).map((tag) => (
                            <span key={tag} className="tag">
                              {tag}
                            </span>
                          ))}
                          {model.context_window ? (
                            <span className="tag tag--quiet">{formatContext(model.context_window)}</span>
                          ) : null}
                        </span>
                      </span>
                      {isSelected ? (
                        <span className="model-menu__check" aria-hidden="true">
                          ✓
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>
            ))}
          </div>
          <div className="model-menu__footer">
            <button
              type="button"
              className="button button--ghost button--small"
              onClick={() => {
                setOpen(false);
                onOpenSettings();
              }}
            >
              Manage models &amp; providers
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

interface ActionsMenuProps {
  disabled: boolean;
  onAction: (action: WritingAction) => void;
}

function WritingActionsMenu({ disabled, onAction }: ActionsMenuProps) {
  const [open, setOpen] = useState(false);
  const container = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      if (container.current && !container.current.contains(event.target as Node)) setOpen(false);
    }
    function onKeyDown(event: globalThis.KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div className="menu-wrap" ref={container}>
      <button
        type="button"
        className="tool-button"
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((current) => !current)}
      >
        <span aria-hidden="true">✦</span> Actions
      </button>
      {open ? (
        <div className="menu" role="menu" aria-label="Writing actions">
          {WRITING_ACTIONS.map((action) => (
            <button
              key={action.id}
              type="button"
              className="menu__item"
              role="menuitem"
              disabled={disabled}
              onClick={() => {
                setOpen(false);
                onAction(action);
              }}
            >
              {action.label}
            </button>
          ))}
          <p className="menu__note">
            Writing actions use your approved Story Bible and latest chapter as background.
          </p>
        </div>
      ) : null}
    </div>
  );
}

export function ChatView({
  projectName,
  conversationId,
  conversationTitle,
  onCreateConversation,
  onConversationChanged,
  onOpenSettings,
  novelContext,
}: ChatViewProps) {
  const [loaded, setLoaded] = useState<LoadedMessages>({
    conversationId,
    messages: [],
  });
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<AttachmentSummary[]>([]);
  const [answer, setAnswer] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [loadProblem, setLoadProblem] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [modelSettings, setModelSettings] = useState<ModelSettings | null>(null);
  const [modelProblem, setModelProblem] = useState<string | null>(null);
  const [pickedModel, setPickedModel] = useState<string | null>(() => {
    try {
      return window.localStorage.getItem("novellire.chatModel");
    } catch {
      return null;
    }
  });
  const [taskRole, setTaskRole] = useState("chat");
  const [actionLabel, setActionLabel] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [messageBusy, setMessageBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [atBottom, setAtBottom] = useState(true);
  const bottom = useRef<HTMLDivElement | null>(null);
  const messagesRef = useRef<HTMLDivElement | null>(null);
  const textarea = useRef<HTMLTextAreaElement | null>(null);
  const fileInput = useRef<HTMLInputElement | null>(null);
  const controller = useRef<AbortController | null>(null);
  const stopRequested = useRef(false);

  const messages = loaded.conversationId === conversationId ? loaded.messages : [];
  const loading = conversationId !== null && loaded.conversationId !== conversationId;

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    fetchConversation(conversationId)
      .then((detail) => {
        if (!cancelled) {
          setLoaded({ conversationId, messages: detail.messages });
          setLoadProblem(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setLoadProblem(describeError(error));
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  useEffect(() => {
    let cancelled = false;
    fetchModels()
      .then((result) => {
        if (!cancelled) {
          setModelSettings(result);
          setModelProblem(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setModelSettings(null);
          setModelProblem(describeError(error));
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const availableModels = useMemo(
    () => (modelSettings ? availableFromSettings(modelSettings) : []),
    [modelSettings],
  );
  const modelAssignments = useMemo(
    () => modelSettings?.model_assignments ?? {},
    [modelSettings],
  );
  const defaultKey = useMemo(() => {
    const candidates = [modelAssignments["chat"], modelSettings?.active_model_key ?? null];
    for (const candidate of candidates) {
      if (candidate && availableModels.some((model) => model.key === candidate)) return candidate;
    }
    return availableModels[0]?.key ?? null;
  }, [availableModels, modelAssignments, modelSettings?.active_model_key]);
  const explicitPickedKey =
    pickedModel && availableModels.some((model) => model.key === pickedModel) ? pickedModel : null;
  const selectedModelKey = explicitPickedKey ?? defaultKey;

  useEffect(() => {
    // Not every environment implements scrollIntoView (for example jsdom).
    // Use an instant scroll so the smooth-scroll observer does not briefly hide auto-follow.
    if (atBottom) bottom.current?.scrollIntoView?.({ block: "end", behavior: "instant" });
  }, [messages.length, answer, atBottom]);

  const append = useCallback((target: string, message: ChatMessage) => {
    setLoaded((current) =>
      current.conversationId === target
        ? { ...current, messages: [...current.messages, message] }
        : current,
    );
  }, []);

  function streamOptionsFor(role: string): ChatStreamOptions | undefined {
    const taskAssigned = role !== "chat" ? modelAssignments[role] ?? null : null;
    const explicit = !taskAssigned && explicitPickedKey ? explicitPickedKey : null;
    if (role === "chat") {
      return explicit ? { role: "chat", modelKey: explicit } : undefined;
    }
    return explicit ? { role, modelKey: explicit } : { role };
  }

  function chooseModel(key: string) {
    setPickedModel(key);
    try {
      window.localStorage.setItem("novellire.chatModel", key);
    } catch {
      /* The choice still works for this window. */
    }
  }

  function resizeComposer() {
    const element = textarea.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 190)}px`;
  }

  async function handleFiles(files: FileList | File[] | null) {
    if (!files || files.length === 0) return;
    setUploading(true);
    setProblem(null);
    try {
      const uploaded: AttachmentSummary[] = [];
      for (const file of Array.from(files)) {
        uploaded.push(await uploadAttachment(file, conversationId));
      }
      setPending((current) => [...current, ...uploaded]);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setUploading(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setDragging(false);
    if (sending) return;
    void handleFiles(event.dataTransfer.files);
  }

  async function handleStop() {
    if (!sending || !conversationId || stopping) return;
    setStopping(true);
    stopRequested.current = true;
    try {
      await stopAnswer(conversationId);
    } catch {
      /* The stream below is ended anyway. */
    }
    const stream = controller.current;
    window.setTimeout(() => stream?.abort(), STOP_GRACE_MS);
  }

  function applyWritingAction(action: WritingAction) {
    const element = textarea.current;
    let source = "";
    if (element) {
      const start = element.selectionStart ?? 0;
      const end = element.selectionEnd ?? 0;
      if (end > start) source = draft.slice(start, end).trim();
    }
    if (!source) source = draft.trim();
    const prompt = action.build(source);
    setDraft(prompt);
    setTaskRole(action.role);
    setActionLabel(action.label);
    setNotice(null);
    window.requestAnimationFrame(() => {
      const field = textarea.current;
      if (!field) return;
      field.focus();
      field.setSelectionRange(prompt.length, prompt.length);
    });
  }

  function clearWritingAction() {
    setTaskRole("chat");
    setActionLabel(null);
  }

  async function reloadConversation(target: string) {
    try {
      const detail = await fetchConversation(target);
      setLoaded({ conversationId: target, messages: detail.messages });
    } catch {
      /* The next open of the conversation reloads it from the novel. */
    }
  }

  async function handleSubmit(event?: FormEvent) {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;

    setSending(true);
    setProblem(null);
    setNotice(null);
    setAnswer("");
    setDraft("");
    setEditingId(null);
    stopRequested.current = false;
    setStopping(false);
    const attachments = pending;
    setPending([]);
    const stream = new AbortController();
    controller.current = stream;
    const options = streamOptionsFor(taskRole);
    if (textarea.current) textarea.current.style.height = "auto";

    let target = conversationId;
    let received = "";
    let saved = false;
    try {
      if (!target) {
        target = await onCreateConversation();
        if (!target) throw new ApiProblem("Novellire could not start a conversation.", "create_failed");
      }

      const attachmentIds = attachments.map((item) => item.attachment_id);
      const replies = options
        ? streamAssistantReply(target, text, attachmentIds, stream.signal, options)
        : streamAssistantReply(target, text, attachmentIds, stream.signal);
      for await (const reply of replies) {
        if (reply.type === "user") {
          append(target, reply.message);
        } else if (reply.type === "delta") {
          received += reply.text;
          setAnswer(received);
        } else if (reply.type === "done") {
          append(target, reply.message);
          saved = true;
        } else if (reply.type === "stopped") {
          if (reply.message) append(target, reply.message);
          saved = true;
          setNotice("Answer stopped. The text so far is saved in this conversation.");
        } else if (reply.type === "error") {
          setProblem(reply.message);
        }
      }
      if (!conversationId) setNotice("Conversation started. It is saved in this novel.");
    } catch (error) {
      if (!stream.signal.aborted) setProblem(describeError(error));
    } finally {
      const wasStopped = stopRequested.current;
      controller.current = null;
      stopRequested.current = false;
      setStopping(false);
      setAnswer(null);
      setSending(false);
      clearWritingAction();

      if (wasStopped && received.trim() && !saved && target) {
        setNotice("Answer stopped. The text so far is saved in this conversation.");
        append(target, {
          message_id: `stopped-${Date.now()}`,
          role: "assistant",
          content: received.trim(),
          created_at: new Date().toISOString(),
          attachments: [],
        });
      }

      if (target) {
        onConversationChanged(target);
        if (!wasStopped) {
          await reloadConversation(target);
        }
      }
    }
  }

  async function runRegenerate(messageId: string | null, target: string, role: string) {
    if (sending) return;
    setSending(true);
    setProblem(null);
    setNotice(null);
    setAnswer("");
    setStopping(false);
    stopRequested.current = false;
    const stream = new AbortController();
    controller.current = stream;
    if (messageId) {
      setLoaded((current) =>
        current.conversationId === target
          ? { ...current, messages: current.messages.filter((item) => item.message_id !== messageId) }
          : current,
      );
    }
    const options = streamOptionsFor(role);
    let received = "";
    let saved = false;
    try {
      const replies = options
        ? streamRegenerateReply(target, messageId, stream.signal, options)
        : streamRegenerateReply(target, messageId, stream.signal);
      for await (const reply of replies) {
        if (reply.type === "delta") {
          received += reply.text;
          setAnswer(received);
        } else if (reply.type === "done") {
          append(target, reply.message);
          saved = true;
        } else if (reply.type === "stopped") {
          if (reply.message) append(target, reply.message);
          saved = true;
          setNotice("Answer stopped. The text so far is saved in this conversation.");
        } else if (reply.type === "error") {
          setProblem(reply.message);
        }
      }
    } catch (error) {
      if (!stream.signal.aborted) setProblem(describeError(error));
    } finally {
      const wasStopped = stopRequested.current;
      controller.current = null;
      stopRequested.current = false;
      setStopping(false);
      setAnswer(null);
      setSending(false);

      if (wasStopped && received.trim() && !saved) {
        setNotice("Answer stopped. The text so far is saved in this conversation.");
        append(target, {
          message_id: `stopped-${Date.now()}`,
          role: "assistant",
          content: received.trim(),
          created_at: new Date().toISOString(),
          attachments: [],
        });
      }
      onConversationChanged(target);
      if (!wasStopped) await reloadConversation(target);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void handleSubmit();
    } else if (event.key === "Escape" && actionLabel) {
      clearWritingAction();
    }
  }

  async function handleCopy(message: ChatMessage) {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopiedId(message.message_id);
      window.setTimeout(() => {
        setCopiedId((current) => (current === message.message_id ? null : current));
      }, 1600);
    } catch {
      setProblem("Novellire could not copy that message. Select the text and copy it instead.");
    }
  }

  function startEdit(message: ChatMessage) {
    setEditingId(message.message_id);
    setEditText(message.content);
    setProblem(null);
    setNotice(null);
  }

  async function saveEdit(message: ChatMessage, resend: boolean) {
    const text = editText.trim();
    if (!text || !conversationId || sending || messageBusy) return;
    const index = messages.findIndex((item) => item.message_id === message.message_id);
    const hasLater = index >= 0 && index < messages.length - 1;
    if (resend && hasLater) {
      const confirmed = window.confirm(
        "Send this edited message again? Later messages in this conversation will be removed.",
      );
      if (!confirmed) return;
    }
    setMessageBusy(true);
    setProblem(null);
    setNotice(null);
    try {
      if (resend) {
        const changed = await updateMessage(conversationId, message.message_id, text, true);
        setLoaded((current) =>
          current.conversationId === conversationId
            ? {
                ...current,
                messages: [
                  ...current.messages.slice(0, index < 0 ? current.messages.length : index),
                  changed,
                ],
              }
            : current,
        );
        setEditingId(null);
        setMessageBusy(false);
        await runRegenerate(null, conversationId, taskRole);
        return;
      }
      const changed = await updateMessage(conversationId, message.message_id, text, false);
      setLoaded((current) =>
        current.conversationId === conversationId
          ? {
              ...current,
              messages: current.messages.map((item) =>
                item.message_id === message.message_id ? changed : item,
              ),
            }
          : current,
      );
      setEditingId(null);
      setNotice("Message updated.");
      onConversationChanged(conversationId);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setMessageBusy(false);
    }
  }

  async function handleDeleteMessage(message: ChatMessage) {
    if (!conversationId || sending || messageBusy) return;
    const confirmed = window.confirm("Delete this message? This cannot be undone.");
    if (!confirmed) return;
    setMessageBusy(true);
    setProblem(null);
    setNotice(null);
    try {
      await deleteMessage(conversationId, message.message_id);
      setLoaded((current) =>
        current.conversationId === conversationId
          ? {
              ...current,
              messages: current.messages.filter((item) => item.message_id !== message.message_id),
            }
          : current,
      );
      if (editingId === message.message_id) setEditingId(null);
      setNotice("Message deleted.");
      onConversationChanged(conversationId);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setMessageBusy(false);
    }
  }

  function handleScroll() {
    const element = messagesRef.current;
    if (!element) return;
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    setAtBottom(distance < 80);
  }

  function jumpToLatest() {
    setAtBottom(true);
    bottom.current?.scrollIntoView?.({ block: "end" });
  }

  const title = conversationTitle ?? "New conversation";
  const showEmpty = !loading && messages.length === 0 && answer === null;
  const taskLabel =
    taskRole !== "chat"
      ? modelSettings?.roles.find((role) => role.role_id === taskRole)?.label ?? taskRole
      : null;

  return (
    <section
      className={`chat${dragging ? " chat--dragging" : ""}`}
      aria-label="Conversation"
      onDragOver={(event) => {
        if (event.dataTransfer.types.includes("Files")) {
          event.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={handleDrop}
    >
      <header className="chat__header">
        <div className="chat__heading">
          <h1 className="chat__title">{title}</h1>
          <p className="muted chat__subtitle">{projectName}</p>
        </div>
        {novelContext ? (
          <div className="chat__context-chips" aria-label="Approved novel context">
            {novelContext.story_bible ? (
              <span
                className="context-chip"
                title={novelContext.story_bible.overview_preview}
              >
                Story Bible: {novelContext.story_bible.title}
              </span>
            ) : null}
            {novelContext.latest_chapter ? (
              <span className="context-chip">
                Chapter {novelContext.latest_chapter.chapter_number}
                {novelContext.latest_chapter.title
                  ? ` · ${novelContext.latest_chapter.title}`
                  : ""}
              </span>
            ) : null}
            {novelContext.approved_chapter_count > 0 ? (
              <span className="context-chip context-chip--quiet">
                {novelContext.approved_chapter_count} approved chapter
                {novelContext.approved_chapter_count === 1 ? "" : "s"}
              </span>
            ) : null}
          </div>
        ) : null}
      </header>

      <div className="chat__messages" ref={messagesRef} onScroll={handleScroll}>
        {loading ? (
          <p className="muted" role="status">
            Opening the conversation…
          </p>
        ) : null}

        {showEmpty ? (
          <div className="chat__empty">
            <p className="chat__empty-title">Talk to your writing assistant</p>
            <p className="muted">
              Messages are saved in this novel. The assistant only sees this conversation, approved
              story context and any file you attach.
            </p>
            <ul className="starters">
              {STARTERS.map((starter) => (
                <li key={starter}>
                  <button type="button" className="button button--ghost" onClick={() => setDraft(starter)}>
                    {starter}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        <ol className="messages">
          {messages.map((message, index) => {
            const isLast = index === messages.length - 1;
            const editing = editingId === message.message_id;
            return (
              <li key={message.message_id} className={`message message--${message.role}`}>
                <div className="message__head">
                  <p className="message__role">{message.role === "user" ? "You" : "Novellire"}</p>
                  <p className="message__time">{formatDateTime(message.created_at)}</p>
                </div>

                {editing ? (
                  <form
                    className="message__edit"
                    onSubmit={(event) => {
                      event.preventDefault();
                      void saveEdit(message, false);
                    }}
                  >
                    <label className="visually-hidden" htmlFor={`edit-${message.message_id}`}>
                      Edit message
                    </label>
                    <textarea
                      id={`edit-${message.message_id}`}
                      className="input"
                      rows={3}
                      value={editText}
                      onChange={(event) => setEditText(event.target.value)}
                      disabled={messageBusy || sending}
                    />
                    <div className="message__actions">
                      <button
                        type="submit"
                        className="button button--primary button--small"
                        disabled={messageBusy || sending || !editText.trim()}
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        className="button button--small"
                        disabled={messageBusy || sending || !editText.trim()}
                        onClick={() => void saveEdit(message, true)}
                      >
                        Save &amp; send again
                      </button>
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => setEditingId(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : message.role === "assistant" ? (
                  <MarkdownText text={message.content} />
                ) : (
                  <p className="message__text">{message.content}</p>
                )}

                {message.attachments.length > 0 ? (
                  <ul className="message__files">
                    {message.attachments.map((file) => (
                      <li key={file.attachment_id}>
                        <a
                          className="file-link"
                          href={`/api/chat/attachments/${file.attachment_id}`}
                          download={file.filename}
                        >
                          {file.filename}
                        </a>
                        <span className="muted"> ({formatBytes(file.size_bytes)})</span>
                      </li>
                    ))}
                  </ul>
                ) : null}

                {!editing && !sending ? (
                  <div className="message__actions">
                    <button
                      type="button"
                      className="message__action"
                      aria-label={`Copy message`}
                      onClick={() => void handleCopy(message)}
                    >
                      {copiedId === message.message_id ? "Copied" : "Copy"}
                    </button>
                    {message.role === "user" ? (
                      <button
                        type="button"
                        className="message__action"
                        aria-label="Edit message"
                        disabled={messageBusy}
                        onClick={() => startEdit(message)}
                      >
                        Edit
                      </button>
                    ) : null}
                    {message.role === "assistant" && isLast && conversationId ? (
                      <button
                        type="button"
                        className="message__action"
                        aria-label="Regenerate answer"
                        disabled={messageBusy}
                        onClick={() => void runRegenerate(message.message_id, conversationId, taskRole)}
                      >
                        Regenerate
                      </button>
                    ) : null}
                    {message.role === "user" && isLast && conversationId ? (
                      <button
                        type="button"
                        className="message__action"
                        aria-label="Retry answer"
                        disabled={messageBusy}
                        onClick={() => void runRegenerate(null, conversationId, taskRole)}
                      >
                        Try again
                      </button>
                    ) : null}
                    <button
                      type="button"
                      className="message__action message__action--danger"
                      aria-label="Delete message"
                      disabled={messageBusy}
                      onClick={() => void handleDeleteMessage(message)}
                    >
                      Delete
                    </button>
                  </div>
                ) : null}
              </li>
            );
          })}

          {answer !== null ? (
            <li className="message message--assistant message--streaming">
              <div className="message__head">
                <p className="message__role">Novellire</p>
                {answer === "" ? (
                  <span className="typing-indicator" aria-label="Writing">
                    <span />
                    <span />
                    <span />
                  </span>
                ) : null}
              </div>
              {answer ? (
                <div className="streaming-text">
                  <MarkdownText text={answer} />
                  <span className="streaming-caret" aria-hidden="true" />
                </div>
              ) : (
                <p className="muted">Thinking…</p>
              )}
            </li>
          ) : null}
        </ol>
        {loadProblem ? (
          <p className="notice notice--error" role="alert">
            {loadProblem}
          </p>
        ) : null}
        <div ref={bottom} />
      </div>

      {!atBottom && (messages.length > 0 || answer !== null) ? (
        <button type="button" className="jump-latest" onClick={jumpToLatest}>
          Jump to latest ↓
        </button>
      ) : null}

      {dragging ? (
        <div className="chat__dropzone" aria-hidden="true">
          Drop text files here to attach them
        </div>
      ) : null}

      {problem ? (
        <div className="alert alert--error chat__problem" role="alert">
          <p className="alert__title">The assistant could not answer</p>
          <p>{problem}</p>
          <div className="panel__actions">
            {conversationId && messages.length > 0 && messages[messages.length - 1]?.role === "user" ? (
              <button
                type="button"
                className="button button--small"
                onClick={() => void runRegenerate(null, conversationId, taskRole)}
                disabled={sending}
              >
                Try again
              </button>
            ) : null}
            <button type="button" className="button button--small" onClick={onOpenSettings}>
              Open settings
            </button>
          </div>
        </div>
      ) : null}

      {notice ? (
        <p className="notice notice--success chat__problem" role="status">
          {notice}
        </p>
      ) : null}

      <form className="composer composer--modern" onSubmit={(event) => void handleSubmit(event)}>
        {pending.length > 0 || uploading ? (
          <ul className="composer__files" aria-label="Attachments ready to send">
            {pending.map((file) => (
              <li key={file.attachment_id} className="chip chip--file">
                <span className="chip__name">{file.filename}</span>
                <span className="muted">{formatBytes(file.size_bytes)}</span>
                <button
                  type="button"
                  className="chip__remove"
                  aria-label={`Remove ${file.filename}`}
                  onClick={() =>
                    setPending((current) =>
                      current.filter((item) => item.attachment_id !== file.attachment_id),
                    )
                  }
                >
                  ×
                </button>
              </li>
            ))}
            {uploading ? <li className="chip">Adding file…</li> : null}
          </ul>
        ) : null}

        {actionLabel ? (
          <div className="composer__context">
            <span className="tag tag--accent">Writing action: {actionLabel}</span>
            {taskLabel ? <span className="muted">Task: {taskLabel}</span> : null}
            <button
              type="button"
              className="chip__remove"
              aria-label="Clear writing action"
              onClick={clearWritingAction}
            >
              ×
            </button>
          </div>
        ) : null}

        <div className="composer__box">
          <label className="visually-hidden" htmlFor="message-input">
            Your message
          </label>
          <textarea
            id="message-input"
            ref={textarea}
            className="composer__input"
            value={draft}
            rows={1}
            placeholder={
              actionLabel
                ? "Adjust the writing prompt, or paste a passage…"
                : "Ask about your novel…"
            }
            onChange={(event) => {
              setDraft(event.target.value);
              resizeComposer();
            }}
            onKeyDown={handleKeyDown}
            disabled={sending}
          />

          <div className="composer__toolbar">
            <div className="composer__left">
              <button
                type="button"
                className="tool-button"
                aria-label="Attach a text file"
                title="Attach a text file"
                onClick={() => fileInput.current?.click()}
                disabled={sending || uploading}
              >
                <span aria-hidden="true">＋</span> Attach
              </button>
              <input
                ref={fileInput}
                type="file"
                className="visually-hidden"
                accept=".txt,.md,.markdown,.json,.csv,.log,.yaml,.yml"
                multiple
                onChange={(event) => {
                  void handleFiles(event.target.files);
                  event.target.value = "";
                }}
                disabled={sending || uploading}
              />
              <WritingActionsMenu disabled={sending} onAction={applyWritingAction} />
              {availableModels.length > 0 ? (
                <ModelPicker
                  models={availableModels}
                  selectedKey={selectedModelKey}
                  onSelect={chooseModel}
                  onOpenSettings={onOpenSettings}
                />
              ) : (
                <span className="composer__no-model">
                  <span className="muted">
                    {modelProblem ? "Models unavailable" : "No model imported"}
                  </span>
                  <button type="button" className="button button--ghost button--small" onClick={onOpenSettings}>
                    Set up models
                  </button>
                </span>
              )}
            </div>

            <div className="composer__right">
              <span className="composer__hint" id="composer-hint">
                Enter sends · Shift+Enter new line
              </span>
              {sending ? (
                <button
                  type="button"
                  className="button button--danger button--small"
                  onClick={() => void handleStop()}
                  disabled={stopping}
                >
                  {stopping ? "Stopping…" : "Stop"}
                </button>
              ) : null}
              <button
                type="submit"
                className="button button--primary composer__send"
                disabled={sending || uploading || draft.trim().length === 0}
              >
                {sending ? "Waiting…" : "Send"}
              </button>
            </div>
          </div>
        </div>
      </form>
    </section>
  );
}
