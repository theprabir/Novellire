/**
 * The conversation workspace.
 *
 * Messages are stored by the backend as they are sent, and the answer is
 * streamed back piece by piece. If no model is connected the interface says so
 * and keeps the author's message — it never invents an answer.
 */

import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import {
  ApiProblem,
  fetchConversation,
  streamAssistantReply,
  uploadAttachment,
  type AttachmentSummary,
  type ChatMessage,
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
}

interface LoadedMessages {
  conversationId: string | null;
  messages: ChatMessage[];
}

const STARTERS = [
  "Help me sharpen the premise of this novel.",
  "Ask me questions to develop my main character.",
  "List three possible endings and their trade-offs.",
];

function describe(error: unknown): string {
  return error instanceof ApiProblem ? error.message : "Novellire could not complete that request.";
}

export function ChatView({
  projectName,
  conversationId,
  conversationTitle,
  onCreateConversation,
  onConversationChanged,
  onOpenSettings,
}: ChatViewProps) {
  const [loaded, setLoaded] = useState<LoadedMessages>({
    conversationId,
    messages: [],
  });
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<AttachmentSummary[]>([]);
  const [answer, setAnswer] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);

  const messages = loaded.conversationId === conversationId ? loaded.messages : [];
  const loading = conversationId !== null && loaded.conversationId !== conversationId;

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    fetchConversation(conversationId)
      .then((detail) => {
        if (!cancelled) {
          setLoaded({ conversationId, messages: detail.messages });
          setProblem(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setProblem(describe(error));
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  useEffect(() => {
    // Not every environment implements scrollIntoView (for example jsdom).
    bottom.current?.scrollIntoView?.({ block: "end" });
  }, [messages.length, answer]);

  const append = useCallback((target: string, message: ChatMessage) => {
    setLoaded((current) =>
      current.conversationId === target
        ? { ...current, messages: [...current.messages, message] }
        : current,
    );
  }, []);

  async function handleFiles(files: FileList | null) {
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
      setProblem(describe(error));
    } finally {
      setUploading(false);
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
    const attachments = pending;
    setPending([]);

    let target = conversationId;
    try {
      if (!target) {
        target = await onCreateConversation();
        if (!target) throw new ApiProblem("Novellire could not start a conversation.", "create_failed");
      }

      for await (const event of streamAssistantReply(
        target,
        text,
        attachments.map((item) => item.attachment_id),
      )) {
        if (event.type === "user" || event.type === "done") {
          append(target, event.message);
        } else if (event.type === "delta") {
          setAnswer((current) => (current ?? "") + event.text);
        } else if (event.type === "error") {
          setProblem(event.message);
        }
      }
      if (!conversationId) setNotice("Conversation started. It is saved in this novel.");
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setAnswer(null);
      setSending(false);
      if (target) {
        onConversationChanged(target);
        // Read the stored conversation once more: this is the answer the
        // novel really holds, even if the window changed mid-answer.
        try {
          const detail = await fetchConversation(target);
          setLoaded({ conversationId: target, messages: detail.messages });
        } catch {
          /* The next open of the conversation reloads it from the novel. */
        }
      }
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void handleSubmit();
    }
  }

  const title = conversationTitle ?? "New conversation";
  const showEmpty = !loading && messages.length === 0 && answer === null;

  return (
    <section className="chat" aria-label="Conversation">
      <header className="chat__header">
        <h1 className="chat__title">{title}</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="chat__messages">
        {loading ? (
          <p className="muted" role="status">
            Opening the conversation…
          </p>
        ) : null}

        {showEmpty ? (
          <div className="chat__empty">
            <p className="chat__empty-title">Talk to your writing assistant</p>
            <p className="muted">
              Messages are saved in this novel. The assistant only sees this conversation and any
              file you attach.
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
          {messages.map((message) => (
            <li key={message.message_id} className={`message message--${message.role}`}>
              <p className="message__role">{message.role === "user" ? "You" : "Novellire"}</p>
              {message.role === "assistant" ? (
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
              <p className="message__time">{formatDateTime(message.created_at)}</p>
            </li>
          ))}

          {answer !== null ? (
            <li className="message message--assistant message--streaming">
              <p className="message__role">Novellire</p>
              {answer ? <MarkdownText text={answer} /> : <p className="muted">Thinking…</p>}
            </li>
          ) : null}
        </ol>
        <div ref={bottom} />
      </div>

      {problem ? (
        <div className="alert alert--error chat__problem" role="alert">
          <p className="alert__title">The assistant could not answer</p>
          <p>{problem}</p>
          <button type="button" className="button button--small" onClick={onOpenSettings}>
            Open settings
          </button>
        </div>
      ) : null}

      {notice ? (
        <p className="notice notice--success chat__problem" role="status">
          {notice}
        </p>
      ) : null}

      <form className="composer" onSubmit={(event) => void handleSubmit(event)}>
        {pending.length > 0 ? (
          <ul className="composer__files">
            {pending.map((file) => (
              <li key={file.attachment_id} className="chip">
                {file.filename}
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
          </ul>
        ) : null}

        <label className="visually-hidden" htmlFor="message-input">
          Your message
        </label>
        <textarea
          id="message-input"
          className="composer__input"
          value={draft}
          rows={3}
          placeholder="Ask about your novel…"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={sending}
        />

        <div className="composer__actions">
          <label className={`button button--small${sending ? " button--disabled" : ""}`}>
            {uploading ? "Adding file…" : "Attach a text file"}
            <input
              type="file"
              className="visually-hidden"
              accept=".txt,.md,.markdown,.json,.csv,.log,.yaml,.yml"
              onChange={(event) => void handleFiles(event.target.files)}
              disabled={sending || uploading}
            />
          </label>
          <span className="composer__hint">Enter sends. Shift+Enter adds a line.</span>
          <button
            type="submit"
            className="button button--primary"
            disabled={sending || uploading || draft.trim().length === 0}
          >
            {sending ? "Waiting…" : "Send"}
          </button>
        </div>
      </form>
    </section>
  );
}
