/**
 * The project sidebar: the novel, its conversations and the other views.
 *
 * It only lists conversations the backend returned. A conversation can be
 * searched by title, renamed or deleted here.
 */

import { useState } from "react";

import type { ConversationSummary } from "../services/client.ts";

export type View =
  | "chat"
  | "development"
  | "bible"
  | "plot"
  | "chapter"
  | "editorial"
  | "memory"
  | "publishing"
  | "project"
  | "settings";

interface ConversationSidebarProps {
  projectName: string;
  conversations: ConversationSummary[];
  loading: boolean;
  activeId: string | null;
  view: View;
  onSelect: (conversationId: string) => void;
  onNew: () => void;
  onRename: (conversationId: string, title: string) => void;
  onDelete: (conversationId: string) => void;
  onView: (view: View) => void;
}

function shortDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function ConversationSidebar({
  projectName,
  conversations,
  loading,
  activeId,
  view,
  onSelect,
  onNew,
  onRename,
  onDelete,
  onView,
}: ConversationSidebarProps) {
  const [search, setSearch] = useState("");
  const query = search.trim().toLowerCase();
  const shown = query
    ? conversations.filter((item) => item.title.toLowerCase().includes(query))
    : conversations;

  function handleRename(conversation: ConversationSummary) {
    const title = window.prompt("Rename this conversation", conversation.title);
    if (title !== null && title.trim()) onRename(conversation.conversation_id, title.trim());
  }

  function handleDelete(conversation: ConversationSummary) {
    const confirmed = window.confirm(
      `Delete “${conversation.title}”? Its messages and attachments are removed from this novel.`,
    );
    if (confirmed) onDelete(conversation.conversation_id);
  }

  return (
    <aside className="sidebar" aria-label="Novel and conversations">
      <div className="sidebar__brand">
        <p className="sidebar__label">Novel</p>
        <p className="sidebar__project" title={projectName}>
          {projectName}
        </p>
      </div>

      <button type="button" className="button button--primary sidebar__new" onClick={onNew}>
        New conversation
      </button>

      <div className="field">
        <label className="visually-hidden" htmlFor="conversation-search">
          Search conversations
        </label>
        <input
          id="conversation-search"
          className="input"
          type="search"
          value={search}
          placeholder="Search conversations"
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>

      <div className="sidebar__list" aria-label="Conversations">
        {loading ? <p className="muted sidebar__note">Loading conversations…</p> : null}
        {!loading && shown.length === 0 ? (
          <p className="muted sidebar__note">
            {query ? "No conversation matches that search." : "No conversations yet. Start one above."}
          </p>
        ) : null}
        <ul className="conversations">
          {shown.map((conversation) => (
            <li
              key={conversation.conversation_id}
              className={`conversations__item${
                view === "chat" && conversation.conversation_id === activeId
                  ? " conversations__item--active"
                  : ""
              }`}
            >
              <button
                type="button"
                className="conversations__open"
                aria-current={
                  view === "chat" && conversation.conversation_id === activeId ? "true" : undefined
                }
                onClick={() => onSelect(conversation.conversation_id)}
              >
                <span className="conversations__title">{conversation.title}</span>
                <span className="conversations__date">{shortDate(conversation.updated_at)}</span>
              </button>
              <span className="conversations__tools">
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Rename ${conversation.title}`}
                  title="Rename"
                  onClick={() => handleRename(conversation)}
                >
                  ✎
                </button>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Delete ${conversation.title}`}
                  title="Delete"
                  onClick={() => handleDelete(conversation)}
                >
                  ×
                </button>
              </span>
            </li>
          ))}
        </ul>
      </div>

      <nav className="sidebar__nav" aria-label="Workspace views">
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "development" ? "page" : undefined}
          onClick={() => onView("development")}
        >
          Creative development
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "bible" ? "page" : undefined}
          onClick={() => onView("bible")}
        >
          Research and Story Bible
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "plot" ? "page" : undefined}
          onClick={() => onView("plot")}
        >
          Plot architecture
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "chapter" ? "page" : undefined}
          onClick={() => onView("chapter")}
        >
          Chapter production
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "editorial" ? "page" : undefined}
          onClick={() => onView("editorial")}
        >
          Editorial review
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "memory" ? "page" : undefined}
          onClick={() => onView("memory")}
        >
          Story memory
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "publishing" ? "page" : undefined}
          onClick={() => onView("publishing")}
        >
          Publishing
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "project" ? "page" : undefined}
          onClick={() => onView("project")}
        >
          Project and backups
        </button>
        <button
          type="button"
          className="sidebar__nav-item"
          aria-current={view === "settings" ? "page" : undefined}
          onClick={() => onView("settings")}
        >
          Settings
        </button>
      </nav>
    </aside>
  );
}
