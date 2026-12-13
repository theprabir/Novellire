/**
 * The conversation workspace.
 *
 * Messages are stored by the backend as they are sent, and the answer is
 * streamed back piece by piece. If no model is connected the interface says so
 * and keeps the author's message — it never invents an answer. The author can
 * stop a running answer; the text received so far is kept.
 */

import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import {
  ApiProblem,
  describeError,
  fetchConversation,
  stopAnswer,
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

/** How long Novellire waits for the backend to stop before it ends the stream. */
const STOP_GRACE_MS = 1500;

const STARTERS = [
  "Help me sharpen the premise of this novel.",
  "Ask me questions to develop my main character.",
  "List three possible endings and their trade-offs.",
];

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
  const [stopping, setStopping] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [loadProblem, setLoadProblem] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);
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
      setProblem(describeError(error));
    } finally {
      setUploading(false);
    }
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
    // The model may stay silent for a while. End this stream if the backend has
    // not stopped the answer shortly after the request.
    const stream = controller.current;
    window.setTimeout(() => stream?.abort(), STOP_GRACE_MS);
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
    stopRequested.current = false;
    setStopping(false);
    const attachments = pending;
    setPending([]);
    const stream = new AbortController();
    controller.current = stream;

    let target = conversationId;
    let received = "";
    let saved = false;
    try {
      if (!target) {
        target = await onCreateConversation();
        if (!target) throw new ApiProblem("Novellire could not start a conversation.", "create_failed");
      }

      for await (const reply of streamAssistantReply(
        target,
        text,
        attachments.map((item) => item.attachment_id),
        stream.signal,
      )) {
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
      // A stopped answer is not a failure.
      if (!stream.signal.aborted) setProblem(describeError(error));
    } finally {
      const wasStopped = stopRequested.current;
      controller.current = null;
      stopRequested.current = false;
      setStopping(false);
      setAnswer(null);
      setSending(false);

      if (wasStopped && received.trim() && !saved && target) {
        // The window ended the stream itself: show the text that arrived. The
        // backend saves it when it sees the cancelled request.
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
        {loadProblem ? (
          <p className="notice notice--error" role="alert">
            {loadProblem}
          </p>
        ) : null}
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
          {sending ? (
            <button
              type="button"
              className="button button--danger"
              onClick={() => void handleStop()}
              disabled={stopping}
            >
              {stopping ? "Stopping…" : "Stop"}
            </button>
          ) : null}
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
