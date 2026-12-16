/**
 * The application shell.
 *
 * The workspace has three parts: the project sidebar with the conversations,
 * the central workspace (chat, project and backups, or settings) and the
 * contextual panel. Everything shown comes from the backend; features that are
 * not built yet are named as under development.
 */

import { useEffect, useState } from "react";

import { ChatView } from "./ui/chat-view";
import { ConnectionBadge } from "./ui/connection-badge";
import { ContextPanel } from "./ui/context-panel";
import { ConversationSidebar, type View } from "./ui/conversation-sidebar";
import { HealthDetails } from "./ui/health-details";
import { Panel } from "./ui/panel";
import { SettingsView } from "./ui/settings-view";
import { ThemeSwitcher } from "./ui/theme-switcher";
import { BackupPanel } from "./ui/backup-panel";
import { NovelOverview } from "./ui/novel-overview";
import { NovelSettingsPanel } from "./ui/novel-settings-panel";
import { NovelWelcome } from "./ui/novel-welcome";
import { TransferPanel } from "./ui/transfer-panel";
import { WorkflowView } from "./ui/workflow-view";
import { BibleView } from "./ui/bible-view";
import { PlotView } from "./ui/plot-view";
import { ChapterView } from "./ui/chapter-view";
import { EditorialView } from "./ui/editorial-view";
import { MemoryView } from "./ui/memory-view";
import { PublishingView } from "./ui/publishing-view";
import { useBackendConnection } from "./hooks/use-connection";
import { useConversations } from "./hooks/use-conversations";
import { useNovelContext } from "./hooks/use-novel-context";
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
  research: "Research and dossiers",
  story_bible: "Story Bible",
  plot_architecture: "Plot architecture",
  chapter_production: "Chapter production",
  editorial_review: "Editorial review",
  narrative_memory: "Story memory",
  manuscript_export: "Manuscript export",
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
  const project = session.project;
  const conversations = useConversations(project?.project.id ?? null);

  const [info, setInfo] = useState<ApiInfoResponse | null>(null);
  const [infoProblem, setInfoProblem] = useState<string | null>(null);
  const [view, setView] = useState<View>("chat");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [contextOpen, setContextOpen] = useState(true);
  const novelContext = useNovelContext(project?.project.id ?? null, view);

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
  const activeConversation =
    conversations.items.find((item) => item.conversation_id === selectedId) ??
    conversations.items[0] ??
    null;

  async function startConversation(select: boolean): Promise<string | null> {
    const created = await conversations.create();
    if (!created) return null;
    if (select) {
      setSelectedId(created.conversation_id);
      setView("chat");
    }
    return created.conversation_id;
  }

  function handleDeleteConversation(conversationId: string) {
    void conversations.remove(conversationId);
    setSelectedId((current) => (current === conversationId ? null : current));
  }

  function handleConversationChanged(conversationId: string) {
    setSelectedId(conversationId);
    void conversations.refresh();
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand__name">Novellire</span>
          <span className="brand__tagline">Novel-writing studio</span>
        </div>
        <div className="topbar__controls">
          {project ? (
            <button
              type="button"
              className="button button--small"
              aria-pressed={contextOpen}
              onClick={() => setContextOpen((current) => !current)}
            >
              {contextOpen ? "Hide context" : "Show context"}
            </button>
          ) : null}
          <ConnectionBadge status={status} />
          <ThemeSwitcher preference={theme.preference} onChange={theme.setPreference} />
        </div>
      </header>

      {problem ? (
        <div className="alert alert--error topbar-alert" role="alert">
          <p className="alert__title">Novellire cannot reach its local service</p>
          <p>{problem}</p>
          {infoProblem ? <p className="muted">{infoProblem}</p> : null}
        </div>
      ) : null}

      {session.problem ? (
        <div className="alert alert--error topbar-alert" role="alert">
          <p className="alert__title">That did not work</p>
          <p>{session.problem}</p>
        </div>
      ) : null}

      {!project ? (
        <main className="content">
          {session.state === "loading" ? (
            <p className="muted" role="status">
              Looking for an open novel…
            </p>
          ) : null}

          {session.state === "none" ? (
            <NovelWelcome busy={session.busy} onCreate={session.create} onOpen={session.open} />
          ) : null}

          <TransferPanel hasProject={false} onImported={session.reload} />

          <div className="grid">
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
                          {state === "available" ? "Available" : "Under development"}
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
      ) : (
        <div className={`workspace${contextOpen ? "" : " workspace--no-context"}`}>
          <ConversationSidebar
            projectName={project.project.name}
            conversations={conversations.items}
            loading={conversations.loading}
            activeId={activeConversation?.conversation_id ?? null}
            view={view}
            onSelect={(conversationId) => {
              setSelectedId(conversationId);
              setView("chat");
            }}
            onNew={() => {
              setView("chat");
              void startConversation(true);
            }}
            onRename={(conversationId, title) => void conversations.rename(conversationId, title)}
            onDelete={handleDeleteConversation}
            onView={setView}
          />

          <main className="main">
            {conversations.problem ? (
              <div className="alert alert--error" role="alert">
                <p className="alert__title">Conversations could not be updated</p>
                <p>{conversations.problem}</p>
              </div>
            ) : null}

            {view === "chat" ? (
              <ChatView
                projectName={project.project.name}
                conversationId={activeConversation?.conversation_id ?? null}
                conversationTitle={activeConversation?.title ?? null}
                onCreateConversation={() => startConversation(false)}
                onConversationChanged={handleConversationChanged}
                onOpenSettings={() => setView("settings")}
                novelContext={novelContext.context}
              />
            ) : null}

            {view === "development" ? (
              <WorkflowView
                key={project.project.id}
                projectId={project.project.id}
                projectName={project.project.name}
              />
            ) : null}

            {view === "bible" ? (
              <BibleView
                key={`bible-${project.project.id}`}
                projectId={project.project.id}
                projectName={project.project.name}
              />
            ) : null}

            {view === "plot" ? (
              <PlotView
                key={`plot-${project.project.id}`}
                projectId={project.project.id}
                projectName={project.project.name}
              />
            ) : null}

            {view === "chapter" ? (
              <ChapterView
                key={`chapter-${project.project.id}`}
                projectId={project.project.id}
                projectName={project.project.name}
              />
            ) : null}

            {view === "editorial" ? (
              <EditorialView
                key={`editorial-${project.project.id}`}
                projectId={project.project.id}
                projectName={project.project.name}
              />
            ) : null}

            {view === "memory" ? (
              <MemoryView
                key={`memory-${project.project.id}`}
                projectId={project.project.id}
                projectName={project.project.name}
              />
            ) : null}

            {view === "publishing" ? (
              <PublishingView
                key={`publishing-${project.project.id}`}
                projectId={project.project.id}
                projectName={project.project.name}
              />
            ) : null}

            {view === "project" ? (
              <div className="panels">
                <NovelOverview project={project} busy={session.busy} onClose={session.close} />
                <BackupPanel projectId={project.project.id} onRestored={session.reload} />
                <TransferPanel hasProject onImported={session.reload} />
              </div>
            ) : null}

            {view === "settings" ? (
              <div className="panels">
                <NovelSettingsPanel settings={project.settings} onSaved={session.reload} />
                <SettingsView />
                <div className="grid">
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
                          <span className="facts__label">Server time</span>
                          <span className="facts__value">
                            {new Date(health.server_time).toLocaleString()}
                          </span>
                        </li>
                      </ul>
                    ) : (
                      <p className="muted" role="status">
                        Status is unavailable until Novellire is reachable.
                      </p>
                    )}
                    <div className="panel__actions">
                      <button
                        type="button"
                        className="button"
                        onClick={() => void connection.refresh()}
                      >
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
                                {state === "available" ? "Available" : "Under development"}
                              </span>
                            </li>
                          ))}
                        </ul>
                      </>
                    ) : (
                      <p className="muted">{infoProblem ?? "Loading application information…"}</p>
                    )}
                  </Panel>

                  <Panel title="Appearance" description="Light, dark or the system theme.">
                    <p className="muted">
                      Use the theme buttons in the top bar. Novellire remembers your choice on this
                      computer.
                    </p>
                  </Panel>
                </div>
              </div>
            ) : null}
          </main>

          {contextOpen ? (
            <ContextPanel
              project={project}
              conversation={activeConversation}
              context={novelContext.context}
            />
          ) : null}
        </div>
      )}

      {!project ? (
        <footer className="footer">
          <span>Novellire runs entirely on this computer unless you connect an AI provider.</span>
        </footer>
      ) : null}
    </div>
  );
}
