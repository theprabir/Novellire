/**
 * The contextual workspace beside the chat.
 *
 * It shows real facts about the open novel and the current conversation.
 * Story Bible and outline previews arrive with the phases that build them.
 */

import type { ConversationSummary, ProjectResponse } from "../services/client.ts";
import { formatDateTime, shortId } from "./format.ts";

interface ContextPanelProps {
  project: ProjectResponse;
  conversation: ConversationSummary | null;
}

export function ContextPanel({ project, conversation }: ContextPanelProps) {
  const { project: summary, layout } = project;

  return (
    <aside className="context" aria-label="Context">
      <section className="context__section">
        <h2 className="context__title">Novel</h2>
        <dl className="context__facts">
          <dt>Title</dt>
          <dd>{summary.name}</dd>
          <dt>Folder</dt>
          <dd>{summary.folder}</dd>
          <dt>Novel ID</dt>
          <dd>{shortId(summary.id)}</dd>
          <dt>Last opened</dt>
          <dd>{formatDateTime(summary.last_opened_at)}</dd>
        </dl>
      </section>

      <section className="context__section">
        <h2 className="context__title">Conversation</h2>
        {conversation ? (
          <dl className="context__facts">
            <dt>Title</dt>
            <dd>{conversation.title}</dd>
            <dt>Started</dt>
            <dd>{formatDateTime(conversation.created_at)}</dd>
            <dt>Last message</dt>
            <dd>{formatDateTime(conversation.updated_at)}</dd>
          </dl>
        ) : (
          <p className="muted">No conversation is open.</p>
        )}
      </section>

      <section className="context__section">
        <h2 className="context__title">Novel folders</h2>
        <ul className="chips">
          {layout.documents.map((folder) => (
            <li className="chip" key={folder}>
              {folder}
            </li>
          ))}
        </ul>
        <p className="muted context__note">
          These folders stay in the novel folder. Research and the Story Bible have their own
          screen in the sidebar.
        </p>
      </section>
    </aside>
  );
}
