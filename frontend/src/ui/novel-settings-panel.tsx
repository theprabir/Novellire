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

const LIMIT_FIELDS = [
  ["min_word_count", "Minimum words per chapter", "e.g. 6000"],
  ["max_word_count", "Maximum words per chapter", "e.g. 7500"],
  ["min_chapter_count", "Minimum chapter count", "e.g. 12"],
  ["max_chapter_count", "Maximum chapter count", "e.g. 14"],
] as const;

type LimitKey = (typeof LIMIT_FIELDS)[number][0];

function textOf(value: number | null | undefined): string {
  return value === null || value === undefined ? "" : String(value);
}

function parseLimit(raw: string): number | null | "bad" {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const value = Number.parseInt(trimmed, 10);
  if (!/^\d+$/.test(trimmed) || !Number.isInteger(value) || value < 1) return "bad";
  return value;
}

export function NovelSettingsPanel({ settings, onSaved }: NovelSettingsPanelProps) {
  const savedLimits = (): Record<LimitKey, string> => ({
    min_word_count: textOf(settings.min_word_count),
    max_word_count: textOf(settings.max_word_count),
    min_chapter_count: textOf(settings.min_chapter_count),
    max_chapter_count: textOf(settings.max_chapter_count),
  });
  const [authorName, setAuthorName] = useState(settings.author_name ?? "");
  const [limits, setLimits] = useState<Record<LimitKey, string>>(savedLimits);
  const [savedName, setSavedName] = useState(settings.author_name ?? "");
  const [savedSnapshot, setSavedSnapshot] = useState(() => JSON.stringify(savedLimits()));
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  // Keep the fields matched to the saved settings. Reloads, another novel,
  // and a restore can all change the value behind this open screen. React
  // calls this the adjust-during-render pattern: no effect is needed.
  const currentName = settings.author_name ?? "";
  const currentLimits = JSON.stringify(savedLimits());
  if (currentName !== savedName) {
    setSavedName(currentName);
    setAuthorName(currentName);
  }
  if (currentLimits !== savedSnapshot) {
    setSavedSnapshot(currentLimits);
    setLimits(savedLimits());
  }

  async function save() {
    if (saving) return;
    setSaved(false);
    setProblem(null);
    const parsed: Partial<Record<LimitKey, number | null>> = {};
    for (const [key, label, placeholder] of LIMIT_FIELDS) {
      const value = parseLimit(limits[key]);
      if (value === "bad") {
        setProblem(`${label} must be a whole number above zero. ${placeholder} is an example.`);
        return;
      }
      parsed[key] = value;
    }
    if (
      parsed.min_word_count != null &&
      parsed.max_word_count != null &&
      parsed.min_word_count > parsed.max_word_count
    ) {
      setProblem(
        "The minimum words per chapter cannot be higher than the maximum words per chapter.",
      );
      return;
    }
    if (
      parsed.min_chapter_count != null &&
      parsed.max_chapter_count != null &&
      parsed.min_chapter_count > parsed.max_chapter_count
    ) {
      setProblem("The minimum chapter count cannot be higher than the maximum chapter count.");
      return;
    }
    setSaving(true);
    try {
      await updateProjectSettings({
        editor_notes: settings.editor_notes,
        author_name: authorName.trim() || null,
        minWordCount: parsed.min_word_count ?? null,
        maxWordCount: parsed.max_word_count ?? null,
        minChapterCount: parsed.min_chapter_count ?? null,
        maxChapterCount: parsed.max_chapter_count ?? null,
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
      description="The name below appears under the title on the manuscript title page. The word limits apply to each chapter and the chapter limits apply to the whole novel; leave a limit empty for no limit."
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
      <div className="grid">
        {LIMIT_FIELDS.map(([key, label, placeholder]) => (
          <div className="field" key={key}>
            <label className="field__label" htmlFor={`novel-${key}`}>
              {label}
            </label>
            <input
              id={`novel-${key}`}
              className="input"
              type="number"
              min={1}
              value={limits[key]}
              placeholder={placeholder}
              onChange={(event) => {
                setLimits({ ...limits, [key]: event.target.value });
                setSaved(false);
              }}
              disabled={saving}
            />
          </div>
        ))}
      </div>
      <p className="field__hint">
        Word limits apply to each chapter. If both chapter counts are the same, the novel will
        have exactly that many chapters.
      </p>
      {problem ? (
        <p className="notice notice--error" role="alert">
          {problem}
        </p>
      ) : null}
      {saved ? (
        <p className="muted" role="status">
          Novel settings saved.
        </p>
      ) : null}
      <div className="panel__actions">
        <button
          type="button"
          className="button button--primary"
          onClick={() => void save()}
          disabled={saving}
        >
          {saving ? "Saving…" : "Save novel settings"}
        </button>
      </div>
    </Panel>
  );
}
