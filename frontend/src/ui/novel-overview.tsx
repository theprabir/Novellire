/** The novel that is currently open: what it is called and where it lives. */

import type { ProjectResponse } from "../services/client.ts";
import { formatDateTime, shortId } from "./format.ts";
import { Panel } from "./panel.tsx";

interface NovelOverviewProps {
  project: ProjectResponse;
  busy: boolean;
  onClose: () => Promise<void>;
}

export function NovelOverview({ project, busy, onClose }: NovelOverviewProps) {
  const { project: summary, layout } = project;

  return (
    <Panel
      title={summary.name}
      description={`Novel folder: ${summary.folder}`}
      className="panel--wide"
    >
      <ul className="facts facts--three">
        <li>
          <span className="facts__label">Novel ID</span>
          <span className="facts__value" title={summary.id}>
            {shortId(summary.id)}
          </span>
        </li>
        <li>
          <span className="facts__label">Created</span>
          <span className="facts__value">{formatDateTime(summary.created_at)}</span>
        </li>
        <li>
          <span className="facts__label">Last opened</span>
          <span className="facts__value">{formatDateTime(summary.last_opened_at)}</span>
        </li>
        <li>
          <span className="facts__label">Project file</span>
          <span className="facts__value">{layout.internal}</span>
        </li>
      </ul>

      <div className="field">
        <span className="field__label">Folders in this novel</span>
        <ul className="chips" aria-label="Novel document folders">
          {layout.documents.map((folder) => (
            <li className="chip" key={folder}>
              {folder}
            </li>
          ))}
        </ul>
      </div>

      <div className="panel__actions">
        <button
          type="button"
          className="button"
          onClick={() => void onClose()}
          disabled={busy}
        >
          {busy ? "Working…" : "Close this novel"}
        </button>
      </div>
    </Panel>
  );
}
