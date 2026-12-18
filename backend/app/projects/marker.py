"""The project marker document (``.novellire/project.json``).

The marker is the only file Novellire requires to recognise a folder as one of
its novels. It is deliberately small, human-readable and stable.

Design rules:

* The **project ID** is randomly generated and never derived from the folder
  path, so renaming or moving the folder keeps the same identity.
* Paths inside the marker are **relative** to the project folder where
  possible, so a project keeps working after being moved or copied.
* Timestamps are stored in UTC with an explicit timezone so they are
  unambiguous on any machine.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

#: Format version written by this release.
PROJECT_FORMAT_VERSION = 1

#: Format versions this release can still open (forward migration arrives with
#: the database schema in Phase 3).
SUPPORTED_FORMAT_VERSIONS: tuple[int, ...] = (1,)

#: Default relative location of the project database inside the project folder.
DEFAULT_DATABASE_PATH = ".novellire/project.db"

#: Default relative location of the project settings document.
DEFAULT_SETTINGS_PATH = ".novellire/settings.json"

#: Characters Windows forbids in a file or folder name, plus control characters.
_WINDOWS_INVALID_CHARS = set('<>:"/\\|?*')
_MAX_NAME_LENGTH = 120


def new_project_id() -> str:
    """Create a stable, opaque project identifier."""

    return uuid.uuid4().hex


def utc_now() -> datetime:
    """Current time as a timezone-aware UTC timestamp."""

    return datetime.now(UTC)


def validate_project_name(value: str) -> str:
    """Validate a human-readable novel name and return it trimmed.

    The name is stored inside JSON, so it can be more permissive than a folder
    name, but it must still be safe to use as a title and unambiguous on every
    supported platform.
    """

    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("A novel name is required.")
    if len(cleaned) > _MAX_NAME_LENGTH:
        raise ValueError(f"A novel name cannot be longer than {_MAX_NAME_LENGTH} characters.")
    if any(character in _WINDOWS_INVALID_CHARS for character in cleaned):
        invalid = "".join(sorted({c for c in cleaned if c in _WINDOWS_INVALID_CHARS}))
        raise ValueError(f"A novel name cannot contain these characters: {invalid}")
    if any(ord(character) < 32 for character in cleaned):
        raise ValueError("A novel name cannot contain control characters.")
    return cleaned


class ProjectSettingsDocument(BaseModel):
    """Project-level settings (``.novellire/settings.json``).

    Kept intentionally minimal in Phase 2; later phases extend it. It is
    separate from the machine-level application settings so that a novel can
    never change how the application itself runs.
    """

    model_config = ConfigDict(extra="forbid")

    settings_version: int = Field(default=1, ge=1)
    editor_notes: str | None = None
    author_name: str | None = Field(default=None, max_length=200)
    min_word_count: int | None = Field(default=None, ge=1, le=10_000_000)
    max_word_count: int | None = Field(default=None, ge=1, le=10_000_000)
    min_chapter_count: int | None = Field(default=None, ge=1, le=10_000)
    max_chapter_count: int | None = Field(default=None, ge=1, le=10_000)

    @model_validator(mode="after")
    def _validate_limits(self) -> "ProjectSettingsDocument":
        if (
            self.min_word_count is not None
            and self.max_word_count is not None
            and self.min_word_count > self.max_word_count
        ):
            raise ValueError(
                "The minimum word count cannot be higher than the maximum word count."
            )
        if (
            self.min_chapter_count is not None
            and self.max_chapter_count is not None
            and self.min_chapter_count > self.max_chapter_count
        ):
            raise ValueError(
                "The minimum chapter count cannot be higher than the maximum chapter count."
            )
        return self


class ProjectMarker(BaseModel):
    """Content of ``.novellire/project.json``."""

    model_config = ConfigDict(extra="allow")

    project_id: str = Field(description="Stable identity that survives folder moves.")
    name: str = Field(description="Human-readable novel title.")
    created_at: datetime
    last_modified_at: datetime | None = Field(
        default=None, description="Updated only when project content changes."
    )
    last_opened_at: datetime | None = Field(
        default=None, description="Updated every time the project is opened."
    )
    format_version: int = Field(default=PROJECT_FORMAT_VERSION, ge=1)
    database_path: str = Field(default=DEFAULT_DATABASE_PATH)
    settings_path: str = Field(default=DEFAULT_SETTINGS_PATH)
    settings_version: int = Field(default=1, ge=1)
    application_version: str | None = Field(
        default=None, description="Novellire version that last opened the project."
    )

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return validate_project_name(value)

    @field_validator("project_id")
    @classmethod
    def _validate_project_id(cls, value: str) -> str:
        cleaned = value.strip()
        try:
            uuid.UUID(cleaned)
        except ValueError as exc:
            raise ValueError("project_id must be a UUID (32 hex characters).") from exc
        return cleaned

    @field_validator("database_path", "settings_path")
    @classmethod
    def _validate_relative_path(cls, value: str) -> str:
        path = value.strip().replace("\\", "/")
        if not path:
            raise ValueError("A path inside the project is required.")
        if path.startswith("/") or ":" in path:
            raise ValueError("Project paths must be relative to the novel folder.")
        if ".." in path.split("/"):
            raise ValueError("Project paths cannot leave the novel folder.")
        return path

    @field_validator("created_at", "last_modified_at", "last_opened_at")
    @classmethod
    def _ensure_timezone(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    @classmethod
    def create(cls, name: str, *, application_version: str | None = None) -> ProjectMarker:
        """Build a marker for a brand new project."""

        now = utc_now()
        return cls(
            project_id=new_project_id(),
            name=validate_project_name(name),
            created_at=now,
            last_modified_at=now,
            last_opened_at=None,
            format_version=PROJECT_FORMAT_VERSION,
            database_path=DEFAULT_DATABASE_PATH,
            settings_path=DEFAULT_SETTINGS_PATH,
            settings_version=1,
            application_version=application_version,
        )

    @classmethod
    def from_document(cls, document: Any) -> ProjectMarker:
        """Validate a parsed JSON document as a project marker."""

        return cls.model_validate(document)

    def touches_content(self, *, application_version: str | None = None) -> ProjectMarker:
        """Return a copy with ``last_modified_at`` refreshed."""

        return self.model_copy(
            update={"last_modified_at": utc_now(), "application_version": application_version}
        )

    def opened(self, *, application_version: str | None = None) -> ProjectMarker:
        """Return a copy recording that the project was just opened."""

        return self.model_copy(
            update={"last_opened_at": utc_now(), "application_version": application_version}
        )

    def to_document(self) -> dict[str, Any]:
        """JSON-ready representation with ISO-8601 UTC timestamps."""

        document = self.model_dump(mode="json", exclude_none=True)
        # Keep the key order readable for humans editing the file.
        order = [
            "project_id",
            "name",
            "format_version",
            "created_at",
            "last_modified_at",
            "last_opened_at",
            "database_path",
            "settings_path",
            "settings_version",
            "application_version",
        ]
        ordered = {key: document[key] for key in order if key in document}
        ordered.update({key: value for key, value in document.items() if key not in ordered})
        return ordered

    @property
    def is_supported(self) -> bool:
        return self.format_version in SUPPORTED_FORMAT_VERSIONS
