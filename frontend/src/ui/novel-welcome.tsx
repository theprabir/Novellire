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
  onCreate: (options: { folder?: string; name?: string }) => Promise<void>;
  onOpen: (folder?: string) => Promise<void>;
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

      <div className="panel__actions">
        <button
          type="button"
          className="button button--primary"
          onClick={() => void onCreate({ folder: target, name })}
          disabled={working || !canCreate}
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
