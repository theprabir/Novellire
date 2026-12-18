/**
 * The welcome panel: shown when no novel is open in this window.
 *
 * It reports what Novellire really sees in the folder, and only offers the
 * actions that folder allows: create a novel, or open the one it holds.
 */

import { useCallback, useEffect, useState } from "react";

import { ApiProblem, inspectFolder, type ProjectFolderInspection } from "../services/client.ts";
import { Panel } from "./panel.tsx";

interface NovelWelcomeProps {
  busy: boolean;
  onCreate: (options: {
    folder?: string;
    name?: string;
    minWordCount?: number | null;
    maxWordCount?: number | null;
    minChapterCount?: number | null;
    maxChapterCount?: number | null;
  }) => Promise<void>;
  onOpen: (folder?: string) => Promise<void>;
}

interface LimitsForm {
  minWords: string;
  maxWords: string;
  minChapters: string;
  maxChapters: string;
}

function parseCount(raw: string): number | null {
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const value = Number.parseInt(trimmed, 10);
  return Number.isInteger(value) && value > 0 ? value : null;
}

function checkLimits(form: LimitsForm): { problem: string | null; values: {
  minWordCount: number;
  maxWordCount: number;
  minChapterCount: number;
  maxChapterCount: number;
} | null } {
  const minWords = parseCount(form.minWords);
  const maxWords = parseCount(form.maxWords);
  const minChapters = parseCount(form.minChapters);
  const maxChapters = parseCount(form.maxChapters);
  if (minWords === null || maxWords === null || minChapters === null || maxChapters === null) {
    return {
      problem: "Enter the minimum and maximum words per chapter and the minimum and maximum chapter count as whole numbers above zero.",
      values: null,
    };
  }
  if (minWords > maxWords) {
    return { problem: "The minimum words per chapter cannot be higher than the maximum words per chapter.", values: null };
  }
  if (minChapters > maxChapters) {
    return { problem: "The minimum chapter count cannot be higher than the maximum chapter count.", values: null };
  }
  return {
    problem: null,
    values: { minWordCount: minWords, maxWordCount: maxWords, minChapterCount: minChapters, maxChapterCount: maxChapters },
  };
}

function describeFolder(inspection: ProjectFolderInspection): string {
  if (inspection.problem) return inspection.problem;
  if (!inspection.exists) {
    return "This folder does not exist yet. Novellire can create it for you.";
  }
  if (inspection.is_project) {
    if (inspection.locked) {
      return `This folder holds “${inspection.name ?? "a novel"}”, but another Novellire window has it open.`;
    }
    return `This folder holds the novel “${inspection.name ?? "Untitled"}”.`;
  }
  if (inspection.is_empty) {
    return "This folder is empty. You can start a new novel here.";
  }
  return "This folder holds other files. Choose an empty folder, or one that already holds a novel.";
}

export function NovelWelcome({ busy, onCreate, onOpen }: NovelWelcomeProps) {
  const [folder, setFolder] = useState("");
  const [name, setName] = useState("");
  const [limits, setLimits] = useState<LimitsForm>({
    minWords: "",
    maxWords: "",
    minChapters: "",
    maxChapters: "",
  });
  const [inspection, setInspection] = useState<ProjectFolderInspection | null>(null);
  const [checking, setChecking] = useState(true);
  const [problem, setProblem] = useState<string | null>(null);

  const check = useCallback(async (target: string) => {
    setChecking(true);
    setProblem(null);
    try {
      setInspection(await inspectFolder(target));
    } catch (error) {
      setInspection(null);
      setProblem(
        error instanceof ApiProblem ? error.message : "Novellire could not read that folder.",
      );
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    // Ask the backend about the launch folder once, without touching state
    // before the answer arrives.
    let cancelled = false;
    inspectFolder("")
      .then((result) => {
        if (!cancelled) setInspection(result);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setProblem(
            error instanceof ApiProblem ? error.message : "Novellire could not read that folder.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setChecking(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const target = folder.trim() ? folder : undefined;
  const canOpen = inspection?.is_project === true && !inspection.locked;
  const canCreate = inspection !== null && !inspection.is_project && !inspection.locked;
  const working = busy || checking;
  const checkedLimits = checkLimits(limits);
  const createReady = canCreate && checkedLimits.values !== null;

  return (
    <Panel
      title="Start or open a novel"
      description="No novel is open in this window yet. Novellire keeps every novel in its own folder."
      className="panel--wide"
    >
      <div className="field">
        <label className="field__label" htmlFor="novel-folder">
          Novel folder
        </label>
        <div className="field__row">
          <input
            id="novel-folder"
            className="input"
            type="text"
            value={folder}
            placeholder="Leave empty to use the folder Novellire started in"
            onChange={(event) => setFolder(event.target.value)}
            disabled={busy}
          />
          <button
            type="button"
            className="button"
            onClick={() => void check(target ?? "")}
            disabled={working}
          >
            {checking ? "Checking…" : "Check folder"}
          </button>
        </div>
        {inspection ? <p className="field__path">{inspection.path}</p> : null}
      </div>

      {problem ? (
        <p className="notice notice--error" role="alert">
          {problem}
        </p>
      ) : inspection ? (
        <p className={`notice${canOpen ? " notice--success" : ""}`}>
          {describeFolder(inspection)}
        </p>
      ) : (
        <p className="muted" role="status">
          Checking the folder…
        </p>
      )}

      <div className="field">
        <label className="field__label" htmlFor="novel-name">
          Title for a new novel (optional)
        </label>
        <input
          id="novel-name"
          className="input"
          type="text"
          value={name}
          placeholder="Uses the folder name when empty"
          onChange={(event) => setName(event.target.value)}
          disabled={busy}
        />
      </div>

      <div className="field">
        <p className="field__label">Length and chapter plan</p>
        <p className="field__hint">
          The word limits apply to each chapter. The chapter limits apply to the whole novel;
          if both chapter numbers are the same, the novel will have exactly that many chapters.
        </p>
        <div className="grid">
          <div className="field">
            <label className="field__label" htmlFor="novel-min-words">
              Minimum words per chapter
            </label>
            <input
              id="novel-min-words"
              className="input"
              type="number"
              min={1}
              value={limits.minWords}
              placeholder="e.g. 6000"
              onChange={(event) =>
                setLimits({ ...limits, minWords: event.target.value })
              }
              disabled={busy}
            />
          </div>
          <div className="field">
            <label className="field__label" htmlFor="novel-max-words">
              Maximum words per chapter
            </label>
            <input
              id="novel-max-words"
              className="input"
              type="number"
              min={1}
              value={limits.maxWords}
              placeholder="e.g. 7500"
              onChange={(event) =>
                setLimits({ ...limits, maxWords: event.target.value })
              }
              disabled={busy}
            />
          </div>
          <div className="field">
            <label className="field__label" htmlFor="novel-min-chapters">
              Minimum chapter count
            </label>
            <input
              id="novel-min-chapters"
              className="input"
              type="number"
              min={1}
              value={limits.minChapters}
              placeholder="e.g. 12"
              onChange={(event) =>
                setLimits({ ...limits, minChapters: event.target.value })
              }
              disabled={busy}
            />
          </div>
          <div className="field">
            <label className="field__label" htmlFor="novel-max-chapters">
              Maximum chapter count
            </label>
            <input
              id="novel-max-chapters"
              className="input"
              type="number"
              min={1}
              value={limits.maxChapters}
              placeholder="e.g. 14"
              onChange={(event) =>
                setLimits({ ...limits, maxChapters: event.target.value })
              }
              disabled={busy}
            />
          </div>
        </div>
        {checkedLimits.problem && (limits.minWords || limits.maxWords || limits.minChapters || limits.maxChapters) ? (
          <p className="field__hint" role="alert">
            {checkedLimits.problem}
          </p>
        ) : null}
      </div>

      <div className="panel__actions">
        <button
          type="button"
          className="button button--primary"
          onClick={() => checkedLimits.values && void onCreate({ folder: target, name, ...checkedLimits.values })}
          disabled={working || !createReady}
        >
          {busy ? "Working…" : "Create novel here"}
        </button>
        <button
          type="button"
          className="button"
          onClick={() => void onOpen(target)}
          disabled={working || !canOpen}
        >
          Open this novel
        </button>
      </div>
    </Panel>
  );
}
