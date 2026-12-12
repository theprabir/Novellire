/**
 * Export the open novel as one archive, and import such an archive as a new
 * novel folder. Both actions use the same archive format as a backup.
 */

import { useState } from "react";

import { ApiProblem, exportNovel, importNovel } from "../services/client.ts";
import { formatBytes } from "./format.ts";
import { Panel } from "./panel.tsx";

interface TransferPanelProps {
  hasProject: boolean;
  onImported: () => Promise<void>;
}

function describe(error: unknown): string {
  return error instanceof ApiProblem ? error.message : "Novellire could not complete that request.";
}

export function TransferPanel({ hasProject, onImported }: TransferPanelProps) {
  const [destination, setDestination] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exported, setExported] = useState<string | null>(null);

  const [archive, setArchive] = useState("");
  const [folder, setFolder] = useState("");
  const [importing, setImporting] = useState(false);
  const [imported, setImported] = useState<string | null>(null);

  const [problem, setProblem] = useState<string | null>(null);

  async function handleExport() {
    setExporting(true);
    setProblem(null);
    setExported(null);
    try {
      const result = await exportNovel(destination);
      setExported(
        `Export written to ${result.output_path} (${formatBytes(result.size_bytes)}, ${result.files} files).`,
      );
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setExporting(false);
    }
  }

  async function handleImport() {
    setImporting(true);
    setProblem(null);
    setImported(null);
    try {
      const result = await importNovel({ archive, folder });
      setImported(`Imported “${result.project.name}”. It is open in this window now.`);
      setArchive("");
      setFolder("");
      await onImported();
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setImporting(false);
    }
  }

  const busy = exporting || importing;
  const canImport = archive.trim().length > 0 && folder.trim().length > 0 && !busy;

  return (
    <Panel
      title="Export and import"
      description="One archive file holds the whole novel. Use it to move a novel or to keep a copy in another place."
      className="panel--span-2"
    >
      {problem ? (
        <p className="notice notice--error" role="alert">
          {problem}
        </p>
      ) : null}

      <div className="section">
        <h3 className="section__title">Export this novel</h3>
        <p className="muted">
          The archive is written inside the novel folder. Leave the folder empty to use{" "}
          <code>.novellire/exports</code>.
        </p>
        <div className="field">
          <label className="field__label" htmlFor="export-destination">
            Folder inside the novel (optional)
          </label>
          <input
            id="export-destination"
            className="input"
            type="text"
            value={destination}
            placeholder=".novellire/exports"
            onChange={(event) => setDestination(event.target.value)}
            disabled={!hasProject || exporting}
          />
        </div>
        <div className="panel__actions">
          <button
            type="button"
            className="button"
            onClick={() => void handleExport()}
            disabled={!hasProject || busy}
          >
            {exporting ? "Exporting…" : "Export novel"}
          </button>
        </div>
        {!hasProject ? <p className="muted">Open a novel first to export it.</p> : null}
        {exported ? (
          <p className="notice notice--success" role="status">
            {exported}
          </p>
        ) : null}
      </div>

      <div className="section">
        <h3 className="section__title">Import a novel</h3>
        <p className="muted">
          Choose an export archive and an empty folder. Importing closes the novel open in this
          window.
        </p>
        <div className="field">
          <label className="field__label" htmlFor="import-archive">
            Archive file
          </label>
          <input
            id="import-archive"
            className="input"
            type="text"
            value={archive}
            placeholder="D:\Backups\novel-archive.zip"
            onChange={(event) => setArchive(event.target.value)}
            disabled={importing}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="import-folder">
            Empty folder for the imported novel
          </label>
          <input
            id="import-folder"
            className="input"
            type="text"
            value={folder}
            placeholder="D:\MyNovels\Imported Novel"
            onChange={(event) => setFolder(event.target.value)}
            disabled={importing}
          />
        </div>
        <div className="panel__actions">
          <button
            type="button"
            className="button"
            onClick={() => void handleImport()}
            disabled={!canImport}
          >
            {importing ? "Importing…" : "Import novel"}
          </button>
        </div>
        {imported ? (
          <p className="notice notice--success" role="status">
            {imported}
          </p>
        ) : null}
      </div>
    </Panel>
  );
}
