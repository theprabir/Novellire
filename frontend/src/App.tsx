/**
 * The application shell.
 *
 * What is shown here is only what works today: the live backend connection,
 * the novel open in this window, its backups and its export/import. Features
 * that are not built are named as under development, never imitated.
 */

import { useEffect, useState } from "react";

import { ConnectionBadge } from "./ui/connection-badge";
import { HealthDetails } from "./ui/health-details";
import { Panel } from "./ui/panel";
import { ThemeSwitcher } from "./ui/theme-switcher";
import { WorkspacePlaceholder } from "./ui/workspace-placeholder";
import { BackupPanel } from "./ui/backup-panel";
import { NovelOverview } from "./ui/novel-overview";
import { NovelWelcome } from "./ui/novel-welcome";
import { TransferPanel } from "./ui/transfer-panel";
import { useBackendConnection } from "./hooks/use-connection";
import { useProject } from "./hooks/use-project";
import { useTheme } from "./hooks/use-theme";
import { ApiProblem, fetchInfo, type ApiInfoResponse } from "./services/client";

const FEATURE_LABELS: Record<string, string> = {
  health: "Connection check",
  application_info: "Application information",
  projects: "Novel folders",
  project_restoration: "Opening a novel again",
  backup: "Backups and restore",
  import_export: "Export and import",
  conversations: "Conversations and chat history",
  providers: "AI providers and models",
  workflows: "Writing workflows and approvals",
  manuscript_export: "Manuscript export (DOCX)",
};

const FEATURE_PHASES: Record<string, string> = {
  conversations: "Phase 4",
  providers: "Phase 5",
  workflows: "Phase 6 onwards",
  manuscript_export: "Phase 12",
};

export function formatUptime(seconds: number): string {
  const total = Math.max(0, Math.round(seconds));
  if (total < 60) return `${total}s`;
  const minutes = Math.floor(total / 60);
  const remainder = total % 60;
  return `${minutes}m ${String(remainder).padStart(2, "0")}s`;
}

function formatTime(value: Date | null): string {
  return value ? value.toLocaleTimeString(undefined, { hour12: false }) : "—";
}

export function App() {
  const connection = useBackendConnection();
  const theme = useTheme();
  const session = useProject();
  const [info, setInfo] = useState<ApiInfoResponse | null>(null);
  const [infoProblem, setInfoProblem] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchInfo()
      .then((result) => {
        if (cancelled) return;
        setInfo(result);
        setInfoProblem(null);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setInfo(null);
        setInfoProblem(
          error instanceof ApiProblem ? error.message : "Application information is unavailable.",
        );
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const { health, status, problem } = connection;
  const showDetails = status === "online" || status === "degraded";
  const project = session.project;

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand__name">Novellire</span>
          <span className="brand__tagline">Your AI-assisted novel-writing studio</span>
        </div>
        <div className="topbar__controls">
          <ConnectionBadge status={status} />
          <ThemeSwitcher preference={theme.preference} onChange={theme.setPreference} />
        </div>
      </header>

      <main className="content">
        {problem ? (
          <div className="alert alert--error" role="alert">
            <p className="alert__title">Novellire cannot reach its local service</p>
            <p>{problem}</p>
            {infoProblem ? <p className="muted">{infoProblem}</p> : null}
          </div>
        ) : null}

        {session.problem ? (
          <div className="alert alert--error" role="alert">
            <p className="alert__title">That did not work</p>
            <p>{session.problem}</p>
          </div>
        ) : null}

        {session.state === "loading" ? (
          <p className="muted" role="status">
            Looking for an open novel…
          </p>
        ) : null}

        {session.state === "none" ? (
          <NovelWelcome busy={session.busy} onCreate={session.create} onOpen={session.open} />
        ) : null}

        {project ? (
          <NovelOverview project={project} busy={session.busy} onClose={session.close} />
        ) : null}

        <WorkspacePlaceholder
          title="Conversations are being built"
          phase="Phase 4"
          summary="Chats with your AI writing team are not available yet. Backups, restore, export and import work now — see the panels below."
        />

        <div className="grid">
          {project ? (
            <BackupPanel projectId={project.project.id} onRestored={session.reload} />
          ) : null}

          <TransferPanel hasProject={project !== null} onImported={session.reload} />

          <Panel title="Service status" description="Reported by the running Novellire backend.">
            {showDetails && health ? (
              <ul className="facts">
                <li>
                  <span className="facts__label">Status</span>
                  <span className="facts__value">
                    {health.status === "ok" ? "All checks passed" : "Some checks need attention"}
                  </span>
                </li>
                <li>
                  <span className="facts__label">Running for</span>
                  <span className="facts__value">{formatUptime(health.uptime_seconds)}</span>
                </li>
                <li>
                  <span className="facts__label">Last checked</span>
                  <span className="facts__value">{formatTime(connection.lastCheckedAt)}</span>
                </li>
                <li>
                  <span className="facts__label">Server time</span>
                  <span className="facts__value">
                    {new Date(health.server_time).toLocaleString()}
                  </span>
                </li>
              </ul>
            ) : (
              <p className="muted" role="status">
                {status === "connecting"
                  ? "Checking the connection…"
                  : "Status is unavailable until Novellire is reachable."}
              </p>
            )}
            <div className="panel__actions">
              <button type="button" className="button" onClick={() => void connection.refresh()}>
                Check again
              </button>
            </div>
          </Panel>

          <Panel title="Internal checks" description="Only real checks performed by Novellire.">
            {showDetails && health ? (
              <HealthDetails components={health.components} />
            ) : (
              <p className="muted">No check results are available.</p>
            )}
          </Panel>

          <Panel title="Application" description="Version and feature availability.">
            {info ? (
              <>
                <ul className="facts">
                  <li>
                    <span className="facts__label">Version</span>
                    <span className="facts__value">{info.version}</span>
                  </li>
                  <li>
                    <span className="facts__label">API version</span>
                    <span className="facts__value">{info.api_version}</span>
                  </li>
                </ul>
                <ul className="features" aria-label="Feature availability">
                  {Object.entries(info.implementation_status).map(([feature, state]) => (
                    <li key={feature} className={`features__item features__item--${state}`}>
                      <span>{FEATURE_LABELS[feature] ?? feature}</span>
                      <span className="features__state">
                        {state === "available"
                          ? "Available"
                          : `Under development${FEATURE_PHASES[feature] ? ` (${FEATURE_PHASES[feature]})` : ""}`}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="muted">{infoProblem ?? "Loading application information…"}</p>
            )}
          </Panel>
        </div>
      </main>

      <footer className="footer">
        <span>Novellire runs entirely on this computer unless you connect an AI provider.</span>
      </footer>
    </div>
  );
}
