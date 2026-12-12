/**
 * Backups of the open novel: create one, list them, restore one.
 *
 * Every backup lives inside the novel folder. A restore first saves the
 * current novel as a new backup, so nothing is lost by mistake.
 */

import { useCallback, useEffect, useState } from "react";

import {
  ApiProblem,
  createBackup,
  listBackups,
  restoreBackup,
  type BackupSummary,
} from "../services/client.ts";
import { formatBytes, formatDateTime } from "./format.ts";
import { Panel } from "./panel.tsx";

interface BackupPanelProps {
  projectId: string;
  onRestored: () => Promise<void>;
}

const TYPE_LABELS: Record<string, string> = {
  manual: "Manual",
  automatic: "Automatic",
  pre_restore: "Before restore",
  pre_migration: "Before database change",
  pre_update: "Before update",
};

function describe(error: unknown): string {
  return error instanceof ApiProblem ? error.message : "Novellire could not complete that request.";
}

export function BackupPanel({ projectId, onRestored }: BackupPanelProps) {
  const [backups, setBackups] = useState<BackupSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [restoringId, setRestoringId] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setBackups(await listBackups());
      setProblem(null);
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // The state is set only after the answer arrives, never during the effect.
    let cancelled = false;
    listBackups()
      .then((items) => {
        if (cancelled) return;
        setBackups(items);
        setProblem(null);
      })
      .catch((error: unknown) => {
        if (!cancelled) setProblem(describe(error));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  async function handleRefresh() {
    setLoading(true);
    await load();
  }

  async function handleCreate() {
    setCreating(true);
    setProblem(null);
    setMessage(null);
    try {
      const result = await createBackup();
      setMessage(
        `Backup created (${formatBytes(result.size_bytes)}, ${result.files} files). It is stored inside the novel.`,
      );
      await load();
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setCreating(false);
    }
  }

  async function handleRestore(backup: BackupSummary) {
    const when = formatDateTime(backup.created_at);
    const confirmed = window.confirm(
      `Restore the backup from ${when}? Novellire saves the current novel as a new backup first.`,
    );
    if (!confirmed) return;

    setRestoringId(backup.backup_id);
    setProblem(null);
    setMessage(null);
    try {
      const result = await restoreBackup(backup.backup_id);
      setMessage(
        `Backup restored (${result.restored_files} files). The state you had before is kept as ${result.pre_restore_backup}.`,
      );
      await load();
      await onRestored();
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setRestoringId(null);
    }
  }

  const busy = creating || restoringId !== null;

  return (
    <Panel
      title="Backups"
      description="A safe copy of the novel, stored in its own folder. Novellire keeps the newest five."
      className="panel--span-2"
    >
      <div className="panel__actions">
        <button
          type="button"
          className="button button--primary"
          onClick={() => void handleCreate()}
          disabled={busy}
        >
          {creating ? "Creating backup…" : "Back up now"}
        </button>
        <button type="button" className="button" onClick={() => void handleRefresh()} disabled={busy}>
          Refresh
        </button>
      </div>

      {problem ? (
        <p className="notice notice--error" role="alert">
          {problem}
        </p>
      ) : null}
      {message ? (
        <p className="notice notice--success" role="status">
          {message}
        </p>
      ) : null}

      {loading ? (
        <p className="muted" role="status">
          Loading backups…
        </p>
      ) : backups.length === 0 ? (
        <p className="muted">No backups yet. Create one to keep a safe copy.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Created</th>
              <th scope="col">Kind</th>
              <th scope="col">Size</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {backups.map((backup) => (
              <tr key={backup.backup_id}>
                <td>{formatDateTime(backup.created_at)}</td>
                <td>{TYPE_LABELS[backup.backup_type] ?? backup.backup_type}</td>
                <td>{formatBytes(backup.size_bytes)}</td>
                <td className="table__actions">
                  <button
                    type="button"
                    className="button button--small"
                    onClick={() => void handleRestore(backup)}
                    disabled={busy || !backup.exists}
                    title={
                      backup.exists
                        ? "Replace the novel with this backup"
                        : "This backup file is missing from the novel folder"
                    }
                  >
                    {restoringId === backup.backup_id ? "Restoring…" : "Restore"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}
