/**
 * The open novel's own settings, shown above the model settings.
 *
 * The author name goes on the manuscript title page. Saving writes only
 * this novel's settings file; the editor notes are sent back unchanged.
 */

import { useState } from "react";

import {
  describeError,
  updateProjectSettings,
  type ProjectSettingsSummary,
} from "../services/client.ts";
import { Panel } from "./panel.tsx";

interface NovelSettingsPanelProps {
  settings: ProjectSettingsSummary;
  onSaved: () => Promise<void>;
}

export function NovelSettingsPanel({ settings, onSaved }: NovelSettingsPanelProps) {
  const [authorName, setAuthorName] = useState(settings.author_name ?? "");
  const [savedName, setSavedName] = useState(settings.author_name ?? "");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  // Keep the field matched to the saved settings. Reloads, another novel,
  // and a restore can all change the value behind this open screen. React
  // calls this the adjust-during-render pattern: no effect is needed.
  const currentName = settings.author_name ?? "";
  if (currentName !== savedName) {
    setSavedName(currentName);
    setAuthorName(currentName);
  }

  async function save() {
    if (saving) return;
    setSaving(true);
    setSaved(false);
    setProblem(null);
    try {
      await updateProjectSettings({
        editor_notes: settings.editor_notes,
        author_name: authorName.trim() || null,
      });
      setSaved(true);
      await onSaved();
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel
      title="Novel settings"
      description="The name below appears under the title on the manuscript title page."
      className="panel--wide"
    >
      <div className="field">
        <label className="field__label" htmlFor="novel-author-name">
          Author name on the title page
        </label>
        <input
          id="novel-author-name"
          className="input"
          type="text"
          maxLength={200}
          value={authorName}
          placeholder="Leave empty for no author name"
          onChange={(event) => {
            setAuthorName(event.target.value);
            setSaved(false);
          }}
          disabled={saving}
        />
      </div>
      {problem ? (
        <p className="notice notice--error" role="alert">
          {problem}
        </p>
      ) : null}
      {saved ? (
        <p className="muted" role="status">
          Author name saved.
        </p>
      ) : null}
      <div className="panel__actions">
        <button
          type="button"
          className="button button--primary"
          onClick={() => void save()}
          disabled={saving}
        >
          {saving ? "Saving…" : "Save author name"}
        </button>
      </div>
    </Panel>
  );
}
