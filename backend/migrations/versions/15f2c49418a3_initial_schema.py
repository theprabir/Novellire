"""initial schema

Revision ID: 15f2c49418a3
Revises: 
Create Date: 2026-12-12 15:58:30.543343

"""

from __future__ import annotations

import os
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '15f2c49418a3'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # projects table
    op.create_table(
        "projects",
        sa.Column("project_id", sa.String(length=32), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("format_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("settings_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("editor_notes", sa.Text(), nullable=True),
        sa.Column("application_version", sa.String(length=50), nullable=True),
    )

    # conversations table
    op.create_table(
        "conversations",
        sa.Column("conversation_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default="FALSE"),
    )

    # messages table
    op.create_table(
        "messages",
        sa.Column("message_id", sa.String(length=32), primary_key=True),
        sa.Column("conversation_id", sa.String(length=32), sa.ForeignKey("conversations.conversation_id"), nullable=False, index=True),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revision_of", sa.String(length=32), sa.ForeignKey("messages.message_id"), nullable=True),
        sa.Column("meta", sa.Text(), nullable=True),
    )

    # attachments table
    op.create_table(
        "attachments",
        sa.Column("attachment_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("conversation_id", sa.String(length=32), sa.ForeignKey("conversations.conversation_id"), nullable=True, index=True),
        sa.Column("message_id", sa.String(length=32), sa.ForeignKey("messages.message_id"), nullable=True, index=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # characters table
    op.create_table(
        "characters",
        sa.Column("character_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("age", sa.String(length=50), nullable=True),
        sa.Column("role", sa.String(length=100), nullable=True),
        sa.Column("physical_appearance", sa.Text(), nullable=True),
        sa.Column("personality", sa.Text(), nullable=True),
        sa.Column("background", sa.Text(), nullable=True),
        sa.Column("motivations", sa.Text(), nullable=True),
        sa.Column("goals", sa.Text(), nullable=True),
        sa.Column("fears", sa.Text(), nullable=True),
        sa.Column("secrets", sa.Text(), nullable=True),
        sa.Column("speech_patterns", sa.Text(), nullable=True),
        sa.Column("behavioural_characteristics", sa.Text(), nullable=True),
        sa.Column("character_arc", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # locations table
    op.create_table(
        "locations",
        sa.Column("location_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location_type", sa.String(length=50), nullable=True),
        sa.Column("parent_location_id", sa.String(length=32), sa.ForeignKey("locations.location_id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # relationships table
    op.create_table(
        "relationships",
        sa.Column("relationship_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("character_a_id", sa.String(length=32), sa.ForeignKey("characters.character_id"), nullable=False, index=True),
        sa.Column("character_b_id", sa.String(length=32), sa.ForeignKey("characters.character_id"), nullable=False, index=True),
        sa.Column("relationship_type", sa.String(length=50), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # world_rules table
    op.create_table(
        "world_rules",
        sa.Column("rule_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # story_facts table
    op.create_table(
        "story_facts",
        sa.Column("fact_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("predicate", sa.String(length=100), nullable=False),
        sa.Column("object", sa.String(length=200), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("source_chapter", sa.Integer(), nullable=True),
        sa.Column("source_scene", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # plot_points table
    op.create_table(
        "plot_points",
        sa.Column("plot_point_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("act", sa.Integer(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=True),
        sa.Column("chapter", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("event_type", sa.String(length=50), nullable=True),
        sa.Column("characters_involved", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # chapter_outlines table
    op.create_table(
        "chapter_outlines",
        sa.Column("outline_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("chapter_number", sa.Integer(), nullable=False, index=True),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("narrative_purpose", sa.Text(), nullable=True),
        sa.Column("opening_situation", sa.Text(), nullable=True),
        sa.Column("main_conflict", sa.Text(), nullable=True),
        sa.Column("scene_breakdown", sa.Text(), nullable=True),
        sa.Column("characters_involved", sa.Text(), nullable=True),
        sa.Column("character_objectives", sa.Text(), nullable=True),
        sa.Column("clues_introduced", sa.Text(), nullable=True),
        sa.Column("clues_reinforced", sa.Text(), nullable=True),
        sa.Column("emotional_development", sa.Text(), nullable=True),
        sa.Column("ending_hook", sa.Text(), nullable=True),
        sa.Column("transition_to_next", sa.Text(), nullable=True),
        sa.Column("word_count_target", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # chapters table
    op.create_table(
        "chapters",
        sa.Column("chapter_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("chapter_number", sa.Integer(), nullable=False, index=True),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("outline_id", sa.String(length=32), sa.ForeignKey("chapter_outlines.outline_id"), nullable=True),
        sa.Column("draft_content", sa.Text(), nullable=True),
        sa.Column("approved_content", sa.Text(), nullable=True),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="planned"),
        sa.Column("current_draft_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
    )

    # chapter_drafts table
    op.create_table(
        "chapter_drafts",
        sa.Column("draft_id", sa.String(length=32), primary_key=True),
        sa.Column("chapter_id", sa.String(length=32), sa.ForeignKey("chapters.chapter_id"), nullable=False, index=True),
        sa.Column("version", sa.Integer(), nullable=False, index=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        sa.Column("generated_by", sa.String(length=100), nullable=True),
        sa.Column("audit_reports", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
    )

    # timeline_entries table
    op.create_table(
        "timeline_entries",
        sa.Column("entry_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("story_date", sa.String(length=100), nullable=False),
        sa.Column("story_time", sa.String(length=50), nullable=True),
        sa.Column("duration", sa.String(length=50), nullable=True),
        sa.Column("location_id", sa.String(length=32), sa.ForeignKey("locations.location_id"), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("characters_present", sa.Text(), nullable=True),
        sa.Column("related_chapter", sa.Integer(), nullable=True),
        sa.Column("related_plot_point_id", sa.String(length=32), sa.ForeignKey("plot_points.plot_point_id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # clues table
    op.create_table(
        "clues",
        sa.Column("clue_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("introduced_chapter", sa.Integer(), nullable=True),
        sa.Column("introduced_scene", sa.String(length=100), nullable=True),
        sa.Column("noticed_by", sa.Text(), nullable=True),
        sa.Column("understood_by", sa.Text(), nullable=True),
        sa.Column("actual_significance", sa.Text(), nullable=True),
        sa.Column("initial_interpretation", sa.Text(), nullable=True),
        sa.Column("alternative_interpretation", sa.Text(), nullable=True),
        sa.Column("is_red_herring", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("resolved_chapter", sa.Integer(), nullable=True),
        sa.Column("resolution_status", sa.String(length=30), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )

    # character_knowledge table
    op.create_table(
        "character_knowledge",
        sa.Column("knowledge_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("character_id", sa.String(length=32), sa.ForeignKey("characters.character_id"), nullable=False, index=True),
        sa.Column("fact_id", sa.String(length=32), sa.ForeignKey("story_facts.fact_id"), nullable=False, index=True),
        sa.Column("knowledge_type", sa.String(length=30), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("learned_chapter", sa.Integer(), nullable=True),
        sa.Column("learned_scene", sa.String(length=100), nullable=True),
        sa.Column("source", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_approved", sa.Boolean(), nullable=False, server_default="FALSE"),
    )

    # workflow_runs table
    op.create_table(
        "workflow_runs",
        sa.Column("run_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("workflow_type", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("current_step", sa.String(length=100), nullable=True),
        sa.Column("input_data", sa.Text(), nullable=True),
        sa.Column("output_data", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # audit_reports table
    op.create_table(
        "audit_reports",
        sa.Column("report_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("chapter_id", sa.String(length=32), sa.ForeignKey("chapters.chapter_id"), nullable=True, index=True),
        sa.Column("audit_type", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("issue_id", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=50), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("conflicting_fact", sa.String(length=200), nullable=True),
        sa.Column("suggested_correction", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )

    # research_sources table
    op.create_table(
        "research_sources",
        sa.Column("source_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("url", sa.String(length=500), nullable=True),
        sa.Column("authors", sa.Text(), nullable=True),
        sa.Column("publication_date", sa.String(length=50), nullable=True),
        sa.Column("accessed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_type", sa.String(length=30), nullable=False),
        sa.Column("reliability", sa.String(length=20), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # research_notes table
    op.create_table(
        "research_notes",
        sa.Column("note_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("source_id", sa.String(length=32), sa.ForeignKey("research_sources.source_id"), nullable=True, index=True),
        sa.Column("topic", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("tags", sa.Text(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default="FALSE"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # export_jobs table
    op.create_table(
        "export_jobs",
        sa.Column("job_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("format", sa.String(length=20), nullable=False),
        sa.Column("output_path", sa.String(length=500), nullable=False),
        sa.Column("chapter_range", sa.String(length=50), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # backup_records table
    op.create_table(
        "backup_records",
        sa.Column("backup_id", sa.String(length=32), primary_key=True),
        sa.Column("project_id", sa.String(length=32), sa.ForeignKey("projects.project_id"), nullable=False, index=True),
        sa.Column("backup_type", sa.String(length=30), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("includes_database", sa.Boolean(), nullable=False, server_default="TRUE"),
        sa.Column("includes_documents", sa.Boolean(), nullable=False, server_default="TRUE"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="created"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
    )

    # Create indexes for performance (handle already-present indexes from init_database create_all)
    for idx_name, tbl, cols in [
        ("ix_characters_project_id", "characters", ["project_id"]),
        ("ix_characters_name", "characters", ["name"]),
        ("ix_locations_project_id", "locations", ["project_id"]),
        ("ix_locations_name", "locations", ["name"]),
        ("ix_relationships_project_id", "relationships", ["project_id"]),
        ("ix_story_facts_project_id", "story_facts", ["project_id"]),
        ("ix_plot_points_project_id", "plot_points", ["project_id"]),
        ("ix_chapter_outlines_project_id_chapter", "chapter_outlines", ["project_id", "chapter_number"]),
        ("ix_chapters_project_id_number", "chapters", ["project_id", "chapter_number"]),
        ("ix_chapter_drafts_chapter_id_version", "chapter_drafts", ["chapter_id", "version"]),
        ("ix_timeline_entries_project_id", "timeline_entries", ["project_id"]),
        ("ix_timeline_entries_location_id", "timeline_entries", ["location_id"]),
        ("ix_clues_project_id", "clues", ["project_id"]),
        ("ix_clues_resolution_status", "clues", ["resolution_status"]),
        ("ix_character_knowledge_project_id_character_id", "character_knowledge", ["project_id", "character_id"]),
        ("ix_character_knowledge_fact_id", "character_knowledge", ["fact_id"]),
        ("ix_workflow_runs_project_id", "workflow_runs", ["project_id"]),
        ("ix_audit_reports_project_id", "audit_reports", ["project_id"]),
        ("ix_audit_reports_chapter_id_status", "audit_reports", ["chapter_id", "status"]),
        ("ix_research_sources_project_id", "research_sources", ["project_id"]),
        ("ix_research_notes_project_id_source_id", "research_notes", ["project_id", "source_id"]),
        ("ix_export_jobs_project_id", "export_jobs", ["project_id"]),
        ("ix_backup_records_project_id", "backup_records", ["project_id"]),
    ]:
        try:
            op.create_index(idx_name, tbl, cols)
        except Exception:
            # Index may already exist (e.g. from init_database create_all); skip gracefully
            pass


def downgrade() -> None:
    """Downgrade schema."""
    # Drop indexes first, then tables in reverse order
    op.drop_index("ix_backup_records_project_id", table_name="backup_records", if_exists=True)
    op.drop_index("ix_export_jobs_project_id", table_name="export_jobs", if_exists=True)
    op.drop_index("ix_research_notes_project_id_source_id", table_name="research_notes", if_exists=True)
    op.drop_index("ix_research_sources_project_id", table_name="research_sources", if_exists=True)
    op.drop_index("ix_audit_reports_chapter_id_status", table_name="audit_reports", if_exists=True)
    op.drop_index("ix_audit_reports_project_id", table_name="audit_reports", if_exists=True)
    op.drop_index("ix_workflow_runs_project_id", table_name="workflow_runs", if_exists=True)
    op.drop_index("ix_character_knowledge_fact_id", table_name="character_knowledge", if_exists=True)
    op.drop_index("ix_character_knowledge_project_id_character_id", table_name="character_knowledge", if_exists=True)
    op.drop_index("ix_clues_resolution_status", table_name="clues", if_exists=True)
    op.drop_index("ix_clues_project_id", table_name="clues", if_exists=True)
    op.drop_index("ix_timeline_entries_location_id", table_name="timeline_entries", if_exists=True)
    op.drop_index("ix_timeline_entries_project_id", table_name="timeline_entries", if_exists=True)
    op.drop_index("ix_chapter_drafts_chapter_id_version", table_name="chapter_drafts", if_exists=True)
    op.drop_index("ix_chapters_project_id_number", table_name="chapters", if_exists=True)
    op.drop_index("ix_chapter_outlines_project_id_chapter", table_name="chapter_outlines", if_exists=True)
    op.drop_index("ix_plot_points_project_id", table_name="plot_points", if_exists=True)
    op.drop_index("ix_story_facts_project_id", table_name="story_facts", if_exists=True)
    op.drop_index("ix_relationships_project_id", table_name="relationships", if_exists=True)
    op.drop_index("ix_locations_name", table_name="locations", if_exists=True)
    op.drop_index("ix_locations_project_id", table_name="locations", if_exists=True)
    op.drop_index("ix_characters_name", table_name="characters", if_exists=True)
    op.drop_index("ix_characters_project_id", table_name="characters", if_exists=True)

    # Drop tables in reverse order (dependencies first)
    op.drop_table("backup_records")
    op.drop_table("export_jobs")
    op.drop_table("research_notes")
    op.drop_table("research_sources")
    op.drop_table("audit_reports")
    op.drop_table("workflow_runs")
    op.drop_table("character_knowledge")
    op.drop_table("clues")
    op.drop_table("timeline_entries")
    op.drop_table("chapter_drafts")
    op.drop_table("chapters")
    op.drop_table("chapter_outlines")
    op.drop_table("plot_points")
    op.drop_table("story_facts")
    op.drop_table("world_rules")
    op.drop_table("relationships")
    op.drop_table("locations")
    op.drop_table("characters")
    op.drop_table("attachments")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("projects")