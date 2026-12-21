"""API-facing data contracts (Pydantic schemas).

These models describe the public HTTP surface. Internal domain models stay
separate so the public API can evolve independently of storage details.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ServiceState = Literal["ok", "degraded"]


class ComponentHealth(BaseModel):
    """Health of one internal component."""

    name: str
    state: ServiceState
    detail: str | None = None


class HealthResponse(BaseModel):
    """Response of ``GET /api/health``.

    Used by the frontend (accurate connection indicator) and by the CLI and
    installer (verify a running backend before opening a browser).
    """

    status: ServiceState = Field(description="Overall application health.")
    app_version: str
    api_version: str
    environment: str
    uptime_seconds: float = Field(ge=0)
    server_time: datetime
    components: list[ComponentHealth] = Field(default_factory=list)


class ApiInfo(BaseModel):
    """Response of ``GET /api/info`` - safe, non-secret application information."""

    name: str
    version: str
    api_version: str
    implementation_status: dict[str, Literal["available", "under_development"]] = Field(
        default_factory=dict,
        description="Per-feature availability, so the UI never pretends a feature exists.",
    )


# -- projects ---------------------------------------------------------------


class ProjectSummary(BaseModel):
    """A novel as displayed by the interface."""

    id: str = Field(description="Stable identity that survives folder moves.")
    name: str
    folder: str = Field(description="Folder name only - never an absolute user path.")
    created_at: datetime
    last_opened_at: datetime | None = None
    last_modified_at: datetime | None = None
    format_version: int
    opened_at: datetime | None = Field(
        default=None, description="When this Novellire instance opened the project."
    )


class ProjectSettingsSummary(BaseModel):
    """Project-level settings (``.novellire/settings.json``)."""

    settings_version: int
    editor_notes: str | None = None
    author_name: str | None = None
    min_word_count: int | None = None
    max_word_count: int | None = None
    min_chapter_count: int | None = None
    max_chapter_count: int | None = None


class ProjectLayoutSummary(BaseModel):
    """The novel folder layout, as relative paths (never absolute)."""

    internal: str
    database: str
    settings: str
    documents: list[str] = Field(
        default_factory=list, description="Author-facing folders inside the novel folder."
    )


class ProjectResponse(BaseModel):
    """Response of ``GET /api/project`` - the full project context."""

    project: ProjectSummary
    layout: ProjectLayoutSummary
    settings: ProjectSettingsSummary


class ProjectFolderInspection(BaseModel):
    """Response of ``GET /api/project/inspect`` - what Novellire sees in a folder."""

    path: str = Field(description="Absolute path, shown only to the person at this computer.")
    folder: str
    exists: bool
    is_empty: bool
    is_project: bool
    name: str | None = None
    problem: str | None = Field(
        default=None, description="Plain-language reason the folder cannot be opened."
    )
    locked: bool = Field(default=False, description="Another Novellire instance owns it.")
    locked_by: str | None = Field(default=None, description="URL of the owning instance.")


class OpenProjectRequest(BaseModel):
    """Body of ``POST /api/project/open``."""

    folder: str | None = Field(
        default=None, description="Folder to open. Omit to open the launch folder again."
    )


class InitialiseProjectRequest(BaseModel):
    """Body of ``POST /api/project/initialise``."""

    folder: str | None = Field(default=None, description="Folder to initialise.")
    name: str | None = Field(
        default=None,
        max_length=120,
        description="Novel title. Defaults to the folder name when omitted.",
    )
    min_word_count: int | None = Field(default=None, ge=1, le=10_000_000)
    max_word_count: int | None = Field(default=None, ge=1, le=10_000_000)
    min_chapter_count: int | None = Field(default=None, ge=1, le=10_000)
    max_chapter_count: int | None = Field(default=None, ge=1, le=10_000)


class UpdateProjectSettingsRequest(BaseModel):
    """Body of ``PUT /api/project/settings``."""

    editor_notes: str | None = Field(default=None, max_length=4000)
    author_name: str | None = Field(default=None, max_length=200)
    min_word_count: int | None = Field(default=None, ge=1, le=10_000_000)
    max_word_count: int | None = Field(default=None, ge=1, le=10_000_000)
    min_chapter_count: int | None = Field(default=None, ge=1, le=10_000)
    max_chapter_count: int | None = Field(default=None, ge=1, le=10_000)


class ShutdownResponse(BaseModel):
    """Response of ``POST /api/system/shutdown``."""

    stopping: bool = True


# -- chat --------------------------------------------------------------------


class AttachmentSummary(BaseModel):
    """A file attached to a message."""

    attachment_id: str
    filename: str
    size_bytes: int
    mime_type: str | None = None
    created_at: datetime


class ChatMessageSummary(BaseModel):
    """One message in a conversation."""

    message_id: str
    role: str = Field(description="user, assistant or system.")
    content: str
    created_at: datetime
    attachments: list[AttachmentSummary] = Field(default_factory=list)


class ConversationSummary(BaseModel):
    """A conversation as listed in the sidebar."""

    conversation_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    is_archived: bool = False


class ConversationListResponse(BaseModel):
    """Response of ``GET /api/chat/conversations``."""

    conversations: list[ConversationSummary] = Field(default_factory=list)


class ConversationDetailResponse(BaseModel):
    """Response of ``GET /api/chat/conversations/{id}``."""

    conversation: ConversationSummary
    messages: list[ChatMessageSummary] = Field(default_factory=list)


class ConversationRequest(BaseModel):
    """Body of ``POST /api/chat/conversations``."""

    title: str | None = Field(default=None, max_length=200)


class ConversationUpdateRequest(BaseModel):
    """Body of ``PATCH /api/chat/conversations/{id}``."""

    title: str | None = Field(default=None, max_length=200)
    is_archived: bool | None = None


class SendMessageRequest(BaseModel):
    """Body of ``POST /api/chat/conversations/{id}/messages``."""

    content: str = Field(min_length=1, max_length=20000)
    attachment_ids: list[str] = Field(default_factory=list)
    role: str = Field(
        default="chat",
        max_length=40,
        description="Writing task role whose configured model should answer.",
    )
    model_key: str | None = Field(
        default=None,
        max_length=700,
        description="Imported model to use for this message, or the task default.",
    )


class MessageUpdateRequest(BaseModel):
    """Body of ``PATCH /api/chat/conversations/{id}/messages/{message_id}``."""

    content: str = Field(min_length=1, max_length=20000)
    truncate_after: bool = Field(
        default=False,
        description="Remove later messages, for example before sending an edited message again.",
    )


class RegenerateRequest(BaseModel):
    """Body of ``POST /api/chat/conversations/{id}/regenerate``."""

    message_id: str | None = Field(
        default=None,
        description="The assistant message to write again; omit to answer the last user message.",
    )
    role: str = Field(default="chat", max_length=40)
    model_key: str | None = Field(default=None, max_length=700)


class StoryContextSummary(BaseModel):
    """Compact approved Story Bible context shown beside the chat."""

    title: str
    overview_preview: str
    character_names: list[str] = Field(default_factory=list)


class ChapterContextSummary(BaseModel):
    """The latest approved chapter, when there is one."""

    chapter_number: int
    title: str | None = None


class ChatContextResponse(BaseModel):
    """Response of ``GET /api/chat/context``."""

    novel_name: str
    story_bible: StoryContextSummary | None = None
    latest_chapter: ChapterContextSummary | None = None
    approved_chapter_count: int = 0


class StopAnswerResponse(BaseModel):
    """Response of ``POST /api/chat/conversations/{id}/stop``."""

    stopping: bool = Field(description="An answer was running and is now stopping.")


# -- model connections --------------------------------------------------------


class ImportedModelSummary(BaseModel):
    """One model imported and kept for a connection."""

    model_id: str
    display_name: str
    description: str = ""
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    max_output_tokens: int | None = None
    category: str = "chat"
    enabled: bool = True
    available: bool = True
    imported_at: str | None = None


class ModelInfoSummary(BaseModel):
    """Facts a provider returned about one discovered model."""

    model_id: str
    display_name: str
    description: str = ""
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    max_output_tokens: int | None = None
    category: str = "chat"


class DiscoveredModelSummary(ModelInfoSummary):
    """One model offered by a provider, with its local import state."""

    imported: bool = False
    enabled: bool = False
    available: bool = True


class AvailableModelSummary(BaseModel):
    """An imported, enabled, available model for the chat selector and task choices."""

    key: str
    provider_id: str
    provider_name: str
    provider_kind: str
    model_id: str
    display_name: str
    description: str = ""
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = None
    max_output_tokens: int | None = None
    category: str = "chat"
    charges_money: bool = False
    local: bool = False


class ModelProfileSummary(BaseModel):
    """One saved model connection. The key itself is never returned."""

    provider_id: str
    kind: str
    name: str
    base_url: str
    model: str
    charges_money: bool = Field(description="The author marked this connection as paid.")
    temperature: float
    max_output_tokens: int | None
    has_api_key: bool
    configured: bool
    models: list[ImportedModelSummary] = Field(default_factory=list)
    imported_model_count: int = 0
    enabled_model_count: int = 0
    last_synced_at: str | None = None


class ModelRoleSummary(BaseModel):
    """A writing task that can have its own model."""

    role_id: str
    label: str
    phase: int
    available: bool = Field(description="The task exists in this version.")


class ProviderPresetSummary(BaseModel):
    """A service type the author can add."""

    kind: str
    label: str
    base_url: str
    needs_key: bool
    local: bool
    charges_money: bool
    note: str


class UsageSummaryResponse(BaseModel):
    """What Novellire counted for this month. It never reports money."""

    today_requests: int
    today_tokens: int
    month_requests: int
    month_tokens: int
    tokens_are_estimated: bool = Field(
        description="At least one count was estimated because the service did not report it."
    )


class ModelSettingsResponse(BaseModel):
    """Response of every ``/api/models`` route: the whole model screen."""

    providers: list[ModelProfileSummary] = Field(default_factory=list)
    active_provider_id: str | None = None
    active_model_key: str | None = None
    free_only: bool = False
    daily_request_limit: int | None = None
    assignments: dict[str, str] = Field(default_factory=dict)
    model_assignments: dict[str, str] = Field(default_factory=dict)
    available_models: list[AvailableModelSummary] = Field(default_factory=list)
    roles: list[ModelRoleSummary] = Field(default_factory=list)
    presets: list[ProviderPresetSummary] = Field(default_factory=list)
    usage: UsageSummaryResponse


class ModelImportRequest(BaseModel):
    """One model to import, with metadata from discovery when available."""

    model_id: str = Field(min_length=1, max_length=300)
    display_name: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    capabilities: list[str] = Field(default_factory=list)
    context_window: int | None = Field(default=None, ge=1, le=10_000_000)
    max_output_tokens: int | None = Field(default=None, ge=1, le=10_000_000)
    category: str | None = Field(default=None, max_length=30)


class ProviderCreateRequest(BaseModel):
    """Body of ``POST /api/models/providers``."""

    kind: str = Field(default="custom", max_length=40)
    name: str | None = Field(default=None, max_length=80)
    base_url: str | None = Field(default=None, max_length=500)
    model: str = Field(default="", max_length=200)
    api_key: str | None = Field(default=None, max_length=400)
    charges_money: bool | None = None
    temperature: float = Field(default=0.7, ge=0, le=2)
    max_output_tokens: int | None = Field(default=None, ge=1, le=32000)
    models: list[ModelImportRequest] = Field(default_factory=list)


class DiscoverModelsRequest(BaseModel):
    """Body of ``POST /api/models/discover`` for an unsaved connection."""

    kind: str = Field(default="custom", max_length=40)
    name: str | None = Field(default=None, max_length=80)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=400)
    charges_money: bool | None = None


class ImportModelsRequest(BaseModel):
    """Body of ``POST /api/models/providers/{id}/import``."""

    models: list[ModelImportRequest] = Field(min_length=1)


class ProviderModelUpdateRequest(BaseModel):
    """Body of ``PATCH /api/models/providers/{id}/models``."""

    model_id: str = Field(min_length=1, max_length=300)
    enabled: bool


class RemoveModelRequest(BaseModel):
    """Body of ``POST /api/models/providers/{id}/models/remove``."""

    model_id: str = Field(min_length=1, max_length=300)


class ProviderDiscoveryResponse(BaseModel):
    """Response of the discovery routes: live models offered by a service."""

    reachable: bool = True
    provider_id: str | None = None
    models: list[DiscoveredModelSummary] = Field(default_factory=list)


class ProviderUpdateRequest(BaseModel):
    """Body of ``PATCH /api/models/providers/{id}``."""

    name: str | None = Field(default=None, max_length=80)
    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=200)
    api_key: str | None = Field(
        default=None, description="Omit to keep the saved key, or send an empty string to clear it."
    )
    charges_money: bool | None = None
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_output_tokens: int | None = Field(
        default=None,
        ge=1,
        le=32000,
        description="Omit to keep the saved limit, or send null to clear it.",
    )


class RoutingUpdateRequest(BaseModel):
    """Body of ``PUT /api/models/routing``."""

    active_provider_id: str | None = None
    active_model_key: str | None = None
    free_only: bool = False
    daily_request_limit: int | None = Field(default=None, ge=1, le=1000)
    assignments: dict[str, str | None] = Field(default_factory=dict)
    model_assignments: dict[str, str | None] = Field(default_factory=dict)


class ProviderTestResponse(BaseModel):
    """Response of ``POST /api/models/providers/{id}/test``."""

    reachable: bool
    models: list[str] = Field(default_factory=list)


# -- creative development workflow ---------------------------------------------


class WorkflowStepSummary(BaseModel):
    """One step of a workflow run and its stored result."""

    step_key: str
    title: str
    status: str
    output: str | None = None
    error: str | None = None
    attempts: int = 0


class ResearchSourceSummary(BaseModel):
    """A source the author recorded for the research."""

    source_id: str
    title: str
    url: str | None = None
    authors: str | None = None
    publication_date: str | None = None
    source_type: str
    reliability: str | None = None
    notes: str | None = None
    created_at: datetime | None = None


class ResearchNoteSummary(BaseModel):
    """A note the author recorded for the research."""

    note_id: str
    source_id: str | None = None
    topic: str
    content: str
    created_at: datetime | None = None


class WorkflowRunSummary(BaseModel):
    """A creative development run, as the author sees it."""

    run_id: str
    workflow_type: str
    status: str = Field(description="running, waiting_author, completed, failed or cancelled")
    current_step: str | None = None
    active: bool = Field(description="A step is running in this Novellire instance right now.")
    steps: list[WorkflowStepSummary] = Field(default_factory=list)
    idea: str
    genre: str | None = None
    tone: str | None = None
    notes: str | None = None
    direction: str | None = None
    revisions: list[str] = Field(default_factory=list)
    concept_id: str | None = None
    bible_id: str | None = None
    plot_id: str | None = None
    chapter_id: str | None = None
    chapter_number: int | None = None
    memory_counts: dict[str, int] | None = None
    publishing_counts: dict[str, int] | None = None
    waiting_for: str | None = None
    research_sources: list[ResearchSourceSummary] = Field(default_factory=list)
    research_notes: list[ResearchNoteSummary] = Field(default_factory=list)
    problem: str | None = Field(default=None, description="A plain reason when a step failed.")
    warning: str | None = Field(
        default=None, description="A plain caution about the stored result, such as a short draft."
    )
    local_checks: list[dict[str, str]] = Field(
        default_factory=list,
        description="Simple local checks on the chapter draft, such as word count or stray notes.",
    )
    has_previous: bool = Field(
        default=False,
        description="True when earlier step results are saved and can be restored.",
    )
    started_at: datetime
    completed_at: datetime | None = None


class ConceptSummary(BaseModel):
    """An approved story concept. Only author approval creates one."""

    concept_id: str
    title: str
    logline: str
    summary: str
    genre: str | None = None
    status: str
    version: int
    created_at: datetime


class CreativeWorkflowOverview(BaseModel):
    """Response of ``GET /api/workflows/creative``."""

    run: WorkflowRunSummary | None = None
    concept: ConceptSummary | None = None


class StoryBibleSummary(BaseModel):
    """An approved Story Bible. Only author approval creates one."""

    bible_id: str
    title: str
    overview: str
    research_dossier: str
    characters: list[dict[str, Any]] = Field(default_factory=list)
    world: dict[str, Any] = Field(default_factory=dict)
    relationships: list[dict[str, Any]] = Field(default_factory=list)
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    concept_id: str | None = None
    status: str
    version: int
    created_at: datetime


class BibleWorkflowOverview(BaseModel):
    """Response of ``GET /api/workflows/bible``."""

    run: WorkflowRunSummary | None = None
    concept: ConceptSummary | None = None
    bible: StoryBibleSummary | None = None
    concept_changed: bool = Field(
        default=False,
        description="True when Creative development has a newer approved concept than the bible.",
    )


class ResearchOverview(BaseModel):
    """Response of ``GET /api/workflows/research``."""

    sources: list[ResearchSourceSummary] = Field(default_factory=list)
    notes: list[ResearchNoteSummary] = Field(default_factory=list)
    concept: ConceptSummary | None = None
    bible: StoryBibleSummary | None = None


class AddResearchSourceRequest(BaseModel):
    """Body of ``POST /api/workflows/research/sources``."""

    title: str = Field(min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=500)
    authors: str | None = Field(default=None, max_length=500)
    source_type: str = Field(default="web", max_length=30)
    reliability: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=4000)


class AddResearchNoteRequest(BaseModel):
    """Body of ``POST /api/workflows/research/notes``."""

    run_id: str | None = None
    source_id: str | None = None
    topic: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=8000)


class ContinueBibleRequest(BaseModel):
    """Body of ``POST /api/workflows/runs/{id}/continue-bible``."""

    note: str = Field(default="", max_length=2000)


class StartPhaseRequest(BaseModel):
    """Body of a phase start or rerun, with an optional author note."""

    note: str = Field(default="", max_length=2000)



class PlotPlanSummary(BaseModel):
    """An approved plot plan. Only author approval creates one."""

    plan_id: str
    title: str
    master_plot: str
    mystery: str
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    arcs: list[dict[str, Any]] = Field(default_factory=list)
    chapters: list[dict[str, Any]] = Field(default_factory=list)
    clues: list[dict[str, Any]] = Field(default_factory=list)
    validation: str = ""
    bible_id: str | None = None
    status: str
    version: int
    created_at: datetime


class PlotWorkflowOverview(BaseModel):
    """Response of ``GET /api/workflows/plot``."""

    run: WorkflowRunSummary | None = None
    bible: StoryBibleSummary | None = None
    plot: PlotPlanSummary | None = None
    bible_changed: bool = Field(
        default=False,
        description="True when Research and Story Bible has a newer approved bible than the plot.",
    )


class ChapterDraftSummary(BaseModel):
    """One saved draft version of a chapter."""

    version: int
    word_count: int
    created_at: datetime | None = None
    is_approved: bool = False


class ChapterSummary(BaseModel):
    """A chapter row: the draft, the approved text and its draft history."""

    chapter_id: str
    chapter_number: int
    title: str | None = None
    status: str
    word_count: int = 0
    draft_content: str | None = None
    approved_content: str | None = None
    current_draft_version: int = 0
    is_approved: bool = False
    approved_at: datetime | None = None
    created_at: datetime | None = None
    drafts: list[ChapterDraftSummary] = Field(default_factory=list)


class ChapterWorkflowOverview(BaseModel):
    """Response of ``GET /api/workflows/chapter``."""

    run: WorkflowRunSummary | None = None
    plot: PlotPlanSummary | None = None
    bible: StoryBibleSummary | None = None
    chapters: list[ChapterSummary] = Field(default_factory=list)


class StartChapterRequest(BaseModel):
    """Body of ``POST /api/workflows/chapter/start``."""

    chapter_number: int = Field(ge=1, le=10000)
    word_count_target: int | None = Field(default=None, ge=100, le=50000)


class AuditReportSummary(BaseModel):
    """One structured audit finding stored for a chapter."""

    report_id: str
    audit_type: str
    severity: str
    issue_id: str
    category: str
    description: str
    evidence: str | None = None
    conflicting_fact: str | None = None
    suggested_correction: str | None = None
    confidence: float = 1.0
    status: str
    created_at: datetime | None = None


class EditorialWorkflowOverview(BaseModel):
    """Response of ``GET /api/workflows/editorial``."""

    run: WorkflowRunSummary | None = None
    plot: PlotPlanSummary | None = None
    bible: StoryBibleSummary | None = None
    chapters: list[ChapterSummary] = Field(default_factory=list)
    audits: list[AuditReportSummary] = Field(default_factory=list)


class ChapterMemorySummary(BaseModel):
    """The short summary stored for one approved chapter."""

    chapter_number: int
    summary: str
    updated_at: datetime | None = None


class FactSummary(BaseModel):
    """One established story fact."""

    fact_id: str
    category: str
    subject: str
    predicate: str
    object: str
    source_chapter: int | None = None


class KnowledgeSummary(BaseModel):
    """One character knowledge row."""

    knowledge_id: str
    character: str
    fact: str
    knowledge_type: str
    learned_chapter: int | None = None


class EventSummary(BaseModel):
    """One story event stored from an approved chapter."""

    event_id: str
    title: str
    story_date: str | None = None
    location: str | None = None
    characters: list[str] = Field(default_factory=list)
    description: str | None = None
    source_chapter: int | None = None


class ThreadSummary(BaseModel):
    """One open or resolved story question."""

    thread_id: str
    title: str
    detail: str | None = None
    status: str
    opened_chapter: int | None = None
    resolved_chapter: int | None = None


class ClueStatusSummary(BaseModel):
    """One clue with its current story status."""

    clue_id: str
    description: str
    introduced_chapter: int | None = None
    resolved_chapter: int | None = None
    resolution_status: str
    is_red_herring: bool = False


class MemoryUpdateSummary(BaseModel):
    """What one approval stored, as counts."""

    chapter_number: int
    counts: dict[str, int] = Field(default_factory=dict)
    created_at: datetime | None = None


class RejectedChapterSummary(BaseModel):
    """One chapter that was drafted but never approved."""

    chapter_number: int
    title: str | None = None
    status: str


class MemoryOverview(BaseModel):
    """Response of ``GET /api/workflows/memory``."""

    chapters: list[ChapterSummary] = Field(default_factory=list)
    summaries: list[ChapterMemorySummary] = Field(default_factory=list)
    facts: list[FactSummary] = Field(default_factory=list)
    knowledge: list[KnowledgeSummary] = Field(default_factory=list)
    events: list[EventSummary] = Field(default_factory=list)
    threads: list[ThreadSummary] = Field(default_factory=list)
    clues: list[ClueStatusSummary] = Field(default_factory=list)
    updates: list[MemoryUpdateSummary] = Field(default_factory=list)
    rejected_chapters: list[RejectedChapterSummary] = Field(default_factory=list)
    rejected_counts: dict[str, int] = Field(default_factory=dict)


class ImpactHit(BaseModel):
    """One stored item that mentions the checked change."""

    kind: str
    title: str
    detail: str


class ImpactRequest(BaseModel):
    """Body of ``POST /api/workflows/memory/impact``."""

    query: str = Field(min_length=1, max_length=500)


class ImpactResponse(BaseModel):
    """Response of ``POST /api/workflows/memory/impact``."""

    query: str
    found: list[ImpactHit] = Field(default_factory=list)
    count: int = 0


class PublishingChapterSummary(BaseModel):
    """One approved chapter that goes into the manuscript."""

    chapter_number: int
    title: str | None = None
    word_count: int = 0


class ManuscriptExportSummary(BaseModel):
    """One finished manuscript build."""

    job_id: str
    format: str
    file: str = Field(description="Path inside the novel folder.")
    filename: str
    size_bytes: int
    chapters: int = 0
    word_count: int = 0
    chapter_range: str = ""
    status: str
    created_at: datetime | str | None = None
    exists: bool = True


class ManuscriptOverviewResponse(BaseModel):
    """Response of ``GET /api/manuscript``."""

    chapters: list[PublishingChapterSummary] = Field(default_factory=list)
    chapter_count: int = 0
    word_count: int = 0
    exports: list[ManuscriptExportSummary] = Field(default_factory=list)


class ManuscriptBuildRequest(BaseModel):
    """Body of ``POST /api/manuscript``."""

    format: Literal["docx", "markdown", "txt"] = "docx"


class PublishingWorkflowOverview(ManuscriptOverviewResponse):
    """Response of ``GET /api/workflows/publishing``."""

    run: WorkflowRunSummary | None = None


class StartEditorialRequest(BaseModel):
    """Body of ``POST /api/workflows/editorial/start``."""

    chapter_number: int = Field(ge=1, le=10000)


class StartWorkflowRequest(BaseModel):
    """Body of ``POST /api/workflows/creative/start``."""

    idea: str = Field(min_length=1, max_length=8000)
    genre: str = Field(default="", max_length=100)
    tone: str = Field(default="", max_length=100)
    notes: str = Field(default="", max_length=2000)


class ChooseDirectionRequest(BaseModel):
    """Body of ``POST /api/workflows/runs/{id}/choose``."""

    direction: str = Field(min_length=1, max_length=2000)
    note: str = Field(default="", max_length=2000)


class ApproveConceptRequest(BaseModel):
    """Body of ``POST /api/workflows/runs/{id}/approve``."""

    title: str | None = Field(default=None, max_length=200)
    logline: str | None = Field(default=None, max_length=500)


class ReviseConceptRequest(BaseModel):
    """Body of ``POST /api/workflows/runs/{id}/revise``."""

    note: str = Field(min_length=1, max_length=2000)


# -- backups, export and import ---------------------------------------------


class BackupSummary(BaseModel):
    """One backup file in the novel's history."""

    backup_id: str
    backup_type: str
    file: str = Field(description="Path inside the novel folder.")
    size_bytes: int
    status: str
    created_at: datetime
    exists: bool = Field(description="The file is still on disk.")


class BackupListResponse(BaseModel):
    """Response of ``GET /api/project/backups``."""

    backups: list[BackupSummary] = Field(default_factory=list)


class BackupCreateRequest(BaseModel):
    """Body of ``POST /api/project/backups``."""

    backup_type: Literal["manual", "automatic"] = "manual"
    retention: int = Field(
        default=5, ge=1, le=50, description="How many backups to keep inside the novel."
    )


class BackupCreatedResponse(BaseModel):
    """Response of ``POST /api/project/backups``."""

    backup_type: str
    file: str
    size_bytes: int
    files: int = Field(description="Number of files stored in the archive.")
    status: str
    created_at: datetime


class RestoreResponse(BaseModel):
    """Response of ``POST /api/project/backups/{backup_id}/restore``."""

    backup_id: str
    restored_files: int
    database_restored: bool
    pre_restore_backup: str = Field(
        description="Backup taken from the previous state before restoring."
    )


class ExportRequest(BaseModel):
    """Body of ``POST /api/project/export``."""

    destination: str | None = Field(
        default=None,
        description="Folder inside the novel. Defaults to .novellire/exports.",
    )


class ExportResponse(BaseModel):
    """Response of ``POST /api/project/export``."""

    job_id: str
    output_path: str
    size_bytes: int
    files: int
    format: str


class ProjectImportRequest(BaseModel):
    """Body of ``POST /api/project/import``."""

    archive: str = Field(description="Archive file created by an export.")
    folder: str = Field(description="Empty folder to create the novel in.")


class ApplicationSystemStatus(BaseModel):
    """Response of ``GET /api/system/status`` - what this server is doing."""

    app_version: str
    api_version: str
    environment: str
    host: str = Field(description="Bind address as configured.")
    port: int
    launch_folder: str | None = Field(
        default=None, description="Folder Novellire was started from, when known."
    )
    project_open: bool = False
    project_name: str | None = None
    project_id: str | None = None
