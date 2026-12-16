/**
 * The contextual workspace beside the chat.
 *
 * It shows real facts about the open novel, the current conversation and the
 * approved Story Bible and chapter context. Nothing is invented: when a piece
 * of context does not exist yet, the panel says so.
 */

import type {
  ChatContext,
  ConversationSummary,
  ProjectResponse,
} from "../services/client.ts";
import { formatDateTime, shortId } from "./format.ts";

interface ContextPanelProps {
  project: ProjectResponse;
  conversation: ConversationSummary | null;
  context?: ChatContext | null;
}

export function ContextPanel({ project, conversation, context }: ContextPanelProps) {
  const { project: summary, layout } = project;
  const bible = context?.story_bible ?? null;
  const latest = context?.latest_chapter ?? null;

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
        <h2 className="context__title">Approved story context</h2>
        {bible ? (
          <>
            <p className="context__story-title">{bible.title}</p>
            <p className="muted context__preview">{bible.overview_preview}</p>
            {bible.character_names.length > 0 ? (
              <ul className="chips context__chips" aria-label="Story Bible characters">
                {bible.character_names.slice(0, 8).map((name) => (
                  <li className="chip" key={name}>
                    {name}
                  </li>
                ))}
              </ul>
            ) : null}
          </>
        ) : (
          <p className="muted context__note">
            No approved Story Bible yet. Build it in Research and Story Bible.
          </p>
        )}
        {latest ? (
          <p className="context__chapter">
            Latest approved chapter: <strong>{latest.chapter_number}</strong>
            {latest.title ? ` — ${latest.title}` : ""}
          </p>
        ) : (
          <p className="muted context__note">No approved chapters yet.</p>
        )}
        {context && context.approved_chapter_count > 0 ? (
          <p className="muted context__note">
            {context.approved_chapter_count} approved chapter
            {context.approved_chapter_count === 1 ? "" : "s"} in the manuscript.
          </p>
        ) : null}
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
          These folders stay in the novel folder. Writing actions use the approved Story Bible and
          latest chapter as background.
        </p>
      </section>
    </aside>
  );
}
