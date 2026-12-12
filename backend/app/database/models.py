"""SQLModel database schema for Novellire project persistence.

This module defines all persistent entities for the novel project database.
Tables are created via SQLModel metadata and managed by Alembic migrations.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Optional

from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_uuid() -> str:
    return uuid.uuid4().hex


class Project(SQLModel, table=True):
    """Core project metadata — one row per novel."""

    __tablename__ = "projects"

    project_id: str = Field(default_factory=new_uuid, primary_key=True)
    name: str = Field(max_length=120)
    format_version: int = Field(default=1)
    created_at: datetime = Field(default_factory=utc_now)
    last_modified_at: Optional[datetime] = Field(default=None)
    last_opened_at: Optional[datetime] = Field(default=None)
    settings_version: int = Field(default=1)
    editor_notes: Optional[str] = Field(default=None)
    application_version: Optional[str] = Field(default=None, max_length=50)


class Conversation(SQLModel, table=True):
    """A conversation thread in the chat interface."""

    __tablename__ = "conversations"

    conversation_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    title: str = Field(max_length=200)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_archived: bool = Field(default=False)


class Message(SQLModel, table=True):
    """A single message within a conversation."""

    __tablename__ = "messages"

    message_id: str = Field(default_factory=new_uuid, primary_key=True)
    conversation_id: str = Field(foreign_key="conversations.conversation_id", index=True)
    role: str = Field(max_length=20)  # "user", "assistant", "system"
    content: str
    created_at: datetime = Field(default_factory=utc_now)
    # For assistant messages that may be revised
    revision_of: Optional[str] = Field(default=None, foreign_key="messages.message_id")
    # Optional metadata (attachments, tool calls, etc.)
    meta: Optional[str] = Field(default=None)  # JSON string


class Attachment(SQLModel, table=True):
    """File attachments linked to messages or the project."""

    __tablename__ = "attachments"

    attachment_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    conversation_id: Optional[str] = Field(default=None, foreign_key="conversations.conversation_id", index=True)
    message_id: Optional[str] = Field(default=None, foreign_key="messages.message_id", index=True)
    filename: str = Field(max_length=255)
    mime_type: Optional[str] = Field(default=None, max_length=100)
    size_bytes: int
    storage_path: str = Field(max_length=500)  # relative to project root
    created_at: datetime = Field(default_factory=utc_now)


# --- Story Bible ---------------------------------------------------------


class Character(SQLModel, table=True):
    """Character profile in the Story Bible."""

    __tablename__ = "characters"

    character_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    name: str = Field(max_length=100)
    age: Optional[str] = Field(default=None, max_length=50)
    role: Optional[str] = Field(default=None, max_length=100)  # protagonist, antagonist, etc.
    physical_appearance: Optional[str] = Field(default=None)
    personality: Optional[str] = Field(default=None)
    background: Optional[str] = Field(default=None)
    motivations: Optional[str] = Field(default=None)
    goals: Optional[str] = Field(default=None)
    fears: Optional[str] = Field(default=None)
    secrets: Optional[str] = Field(default=None)
    speech_patterns: Optional[str] = Field(default=None)
    behavioural_characteristics: Optional[str] = Field(default=None)
    character_arc: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


class Location(SQLModel, table=True):
    """World/setting location."""

    __tablename__ = "locations"

    location_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    name: str = Field(max_length=100)
    description: Optional[str] = Field(default=None)
    location_type: Optional[str] = Field(default=None, max_length=50)  # city, building, region, etc.
    parent_location_id: Optional[str] = Field(default=None, foreign_key="locations.location_id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


class Relationship(SQLModel, table=True):
    """Relationship between two characters."""

    __tablename__ = "relationships"

    relationship_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    character_a_id: str = Field(foreign_key="characters.character_id", index=True)
    character_b_id: str = Field(foreign_key="characters.character_id", index=True)
    relationship_type: str = Field(max_length=50)  # family, romantic, professional, etc.
    description: Optional[str] = Field(default=None)
    status: Optional[str] = Field(default=None, max_length=50)  # current, past, complicated
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


class WorldRule(SQLModel, table=True):
    """World building rules/constraints."""

    __tablename__ = "world_rules"

    rule_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    name: str = Field(max_length=100)
    description: str
    category: Optional[str] = Field(default=None, max_length=50)  # magic, technology, law, etc.
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


class StoryFact(SQLModel, table=True):
    """Atomic narrative fact for continuity tracking."""

    __tablename__ = "story_facts"

    fact_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    category: str = Field(max_length=50)  # character, event, location, object, etc.
    subject: str = Field(max_length=200)  # what the fact is about
    predicate: str = Field(max_length=100)  # relationship type
    object: str = Field(max_length=200)  # the value/target
    confidence: float = Field(default=1.0)  # 0.0 to 1.0
    source_chapter: Optional[int] = Field(default=None)
    source_scene: Optional[str] = Field(default=None, max_length=100)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


# --- Plot Architecture ---------------------------------------------------


class PlotPoint(SQLModel, table=True):
    """Major plot event/beat."""

    __tablename__ = "plot_points"

    plot_point_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    act: Optional[int] = Field(default=None)
    sequence: Optional[int] = Field(default=None)
    chapter: Optional[int] = Field(default=None)
    title: str = Field(max_length=200)
    description: Optional[str] = Field(default=None)
    event_type: str = Field(max_length=50)  # inciting, turning_point, midpoint, climax, etc.
    characters_involved: Optional[str] = Field(default=None)  # JSON array of character_ids
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


class ChapterOutline(SQLModel, table=True):
    """Detailed chapter outline."""

    __tablename__ = "chapter_outlines"

    outline_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    chapter_number: int = Field(index=True)
    title: Optional[str] = Field(default=None, max_length=200)
    narrative_purpose: Optional[str] = Field(default=None)
    opening_situation: Optional[str] = Field(default=None)
    main_conflict: Optional[str] = Field(default=None)
    scene_breakdown: Optional[str] = Field(default=None)  # JSON
    characters_involved: Optional[str] = Field(default=None)  # JSON array
    character_objectives: Optional[str] = Field(default=None)  # JSON
    clues_introduced: Optional[str] = Field(default=None)  # JSON
    clues_reinforced: Optional[str] = Field(default=None)  # JSON
    emotional_development: Optional[str] = Field(default=None)
    ending_hook: Optional[str] = Field(default=None)
    transition_to_next: Optional[str] = Field(default=None)
    word_count_target: Optional[int] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


# --- Chapters ------------------------------------------------------------


class Chapter(SQLModel, table=True):
    """Chapter with drafts and approvals."""

    __tablename__ = "chapters"

    chapter_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    chapter_number: int = Field(index=True)
    title: Optional[str] = Field(default=None, max_length=200)
    outline_id: Optional[str] = Field(default=None, foreign_key="chapter_outlines.outline_id")
    draft_content: Optional[str] = Field(default=None)
    approved_content: Optional[str] = Field(default=None)
    word_count: int = Field(default=0)
    status: str = Field(default="planned", max_length=30)  # planned, drafting, reviewing, approved, rejected
    current_draft_version: int = Field(default=0)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    approved_at: Optional[datetime] = Field(default=None)
    is_approved: bool = Field(default=False)


class ChapterDraft(SQLModel, table=True):
    """Versioned draft history for a chapter."""

    __tablename__ = "chapter_drafts"

    draft_id: str = Field(default_factory=new_uuid, primary_key=True)
    chapter_id: str = Field(foreign_key="chapters.chapter_id", index=True)
    version: int = Field(index=True)
    content: str
    word_count: int
    generated_by: Optional[str] = Field(default=None, max_length=100)  # agent name or "manual"
    audit_reports: Optional[str] = Field(default=None)  # JSON
    created_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)


# --- Timeline & Clues ----------------------------------------------------


class TimelineEntry(SQLModel, table=True):
    """Chronological event in the story timeline."""

    __tablename__ = "timeline_entries"

    entry_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    story_date: str = Field(max_length=100)  # flexible date format
    story_time: Optional[str] = Field(default=None, max_length=50)
    duration: Optional[str] = Field(default=None, max_length=50)
    location_id: Optional[str] = Field(default=None, foreign_key="locations.location_id")
    title: str = Field(max_length=200)
    description: Optional[str] = Field(default=None)
    characters_present: Optional[str] = Field(default=None)  # JSON array
    related_chapter: Optional[int] = Field(default=None)
    related_plot_point_id: Optional[str] = Field(default=None, foreign_key="plot_points.plot_point_id")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


class Clue(SQLModel, table=True):
    """Clue in the mystery/clue ledger."""

    __tablename__ = "clues"

    clue_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    description: str
    introduced_chapter: Optional[int] = Field(default=None)
    introduced_scene: Optional[str] = Field(default=None, max_length=100)
    noticed_by: Optional[str] = Field(default=None)  # JSON array of character_ids
    understood_by: Optional[str] = Field(default=None)  # JSON array
    actual_significance: Optional[str] = Field(default=None)
    initial_interpretation: Optional[str] = Field(default=None)
    alternative_interpretation: Optional[str] = Field(default=None)
    is_red_herring: bool = Field(default=False)
    resolved_chapter: Optional[int] = Field(default=None)
    resolution_status: str = Field(default="active", max_length=30)  # active, resolved, discarded
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)
    version: int = Field(default=1)


# --- Character Knowledge -------------------------------------------------


class CharacterKnowledge(SQLModel, table=True):
    """What a character knows/believes at a point in the story."""

    __tablename__ = "character_knowledge"

    knowledge_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    character_id: str = Field(foreign_key="characters.character_id", index=True)
    fact_id: str = Field(foreign_key="story_facts.fact_id", index=True)
    knowledge_type: str = Field(max_length=30)  # knows, believes, suspects, false_belief
    confidence: float = Field(default=1.0)  # 0.0 to 1.0
    learned_chapter: Optional[int] = Field(default=None)
    learned_scene: Optional[str] = Field(default=None, max_length=100)
    source: Optional[str] = Field(default=None, max_length=200)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    is_approved: bool = Field(default=False)


# --- Workflow & Audits ---------------------------------------------------


class WorkflowRun(SQLModel, table=True):
    """Record of a workflow execution."""

    __tablename__ = "workflow_runs"

    run_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    workflow_type: str = Field(max_length=50)  # chapter_production, editorial_review, etc.
    status: str = Field(max_length=30)  # running, waiting_approval, completed, failed, cancelled
    current_step: Optional[str] = Field(default=None, max_length=100)
    input_data: Optional[str] = Field(default=None)  # JSON
    output_data: Optional[str] = Field(default=None)  # JSON
    error: Optional[str] = Field(default=None)
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)


class AuditReport(SQLModel, table=True):
    """Structured audit findings."""

    __tablename__ = "audit_reports"

    report_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    chapter_id: Optional[str] = Field(default=None, foreign_key="chapters.chapter_id", index=True)
    audit_type: str = Field(max_length=30)  # plot, continuity, mystery, character, style
    severity: str = Field(max_length=20)  # critical, high, medium, low, advisory
    issue_id: str = Field(max_length=100)
    category: str = Field(max_length=50)
    description: str
    evidence: Optional[str] = Field(default=None)
    conflicting_fact: Optional[str] = Field(default=None)
    suggested_correction: Optional[str] = Field(default=None)
    confidence: float = Field(default=1.0)
    status: str = Field(default="open", max_length=20)  # open, fixed, dismissed, deferred
    created_at: datetime = Field(default_factory=utc_now)
    resolved_at: Optional[datetime] = Field(default=None)


# --- Research ------------------------------------------------------------


class ResearchSource(SQLModel, table=True):
    """External research source."""

    __tablename__ = "research_sources"

    source_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    title: str = Field(max_length=200)
    url: Optional[str] = Field(default=None, max_length=500)
    authors: Optional[str] = Field(default=None)
    publication_date: Optional[str] = Field(default=None, max_length=50)
    accessed_at: datetime = Field(default_factory=utc_now)
    source_type: str = Field(max_length=30)  # web, book, paper, interview, etc.
    reliability: Optional[str] = Field(default=None, max_length=20)  # high, medium, low
    notes: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)


class ResearchNote(SQLModel, table=True):
    """Extracted note from a research source."""

    __tablename__ = "research_notes"

    note_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    source_id: Optional[str] = Field(default=None, foreign_key="research_sources.source_id", index=True)
    topic: str = Field(max_length=200)
    content: str
    tags: Optional[str] = Field(default=None)  # JSON array
    is_verified: bool = Field(default=False)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


# --- Exports & Backups ---------------------------------------------------


class ExportJob(SQLModel, table=True):
    """Manuscript export tracking."""

    __tablename__ = "export_jobs"

    job_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    format: str = Field(max_length=20)  # docx, markdown, txt, pdf
    output_path: str = Field(max_length=500)
    chapter_range: Optional[str] = Field(default=None, max_length=50)  # e.g., "1-10"
    status: str = Field(max_length=30)  # pending, running, completed, failed
    error: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = Field(default=None)


class BackupRecord(SQLModel, table=True):
    """Backup history for the project."""

    __tablename__ = "backup_records"

    backup_id: str = Field(default_factory=new_uuid, primary_key=True)
    project_id: str = Field(foreign_key="projects.project_id", index=True)
    backup_type: str = Field(max_length=30)  # automatic, manual, pre_migration, pre_update
    storage_path: str = Field(max_length=500)
    size_bytes: int
    includes_database: bool = Field(default=True)
    includes_documents: bool = Field(default=True)
    status: str = Field(max_length=20)  # created, verified, failed
    created_at: datetime = Field(default_factory=utc_now)
    verified_at: Optional[datetime] = Field(default=None)


# --- Helper to get all models for metadata creation ----------------------


def get_all_models() -> list[type[SQLModel]]:
    """Return all table models for metadata operations."""
    return [
        Project,
        Conversation,
        Message,
        Attachment,
        Character,
        Location,
        Relationship,
        WorldRule,
        StoryFact,
        PlotPoint,
        ChapterOutline,
        Chapter,
        ChapterDraft,
        TimelineEntry,
        Clue,
        CharacterKnowledge,
        WorkflowRun,
        AuditReport,
        ResearchSource,
        ResearchNote,
        ExportJob,
        BackupRecord,
    ]