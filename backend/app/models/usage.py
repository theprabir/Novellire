"""Request and token counting.

Novellire counts what it can see: how many requests it sent and how many tokens
the answer used. Providers rarely report token counts while streaming, so a
count that Novellire estimated is marked as such and shown that way in the
interface. Novellire never claims a money figure, because providers do not
report spending in a way Novellire can trust.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.logging import get_logger

logger = get_logger("models.usage")

#: File in the application data folder that holds the usage history.
USAGE_FILE = "usage.jsonl"

#: The file is trimmed when it grows past this size, keeping the newest records.
_MAX_BYTES = 512 * 1024
_KEEP_RECORDS = 2500


@dataclass(frozen=True)
class UsageRecord:
    role: str
    provider_id: str
    model: str
    outcome: str
    prompt_tokens: int
    completion_tokens: int
    estimated: bool


@dataclass(frozen=True)
class UsageSummary:
    today_requests: int
    today_tokens: int
    month_requests: int
    month_tokens: int
    tokens_are_estimated: bool

    def public(self) -> dict[str, Any]:
        return {
            "today_requests": self.today_requests,
            "today_tokens": self.today_tokens,
            "month_requests": self.month_requests,
            "month_tokens": self.month_tokens,
            "tokens_are_estimated": self.tokens_are_estimated,
        }


def usage_path(data_dir: Path) -> Path:
    return data_dir / USAGE_FILE


def estimate_tokens(text: str) -> int:
    """A rough count for a provider that reports no token usage."""

    return max(1, len(text) // 4)


def _trim(path: Path) -> None:
    try:
        if path.stat().st_size <= _MAX_BYTES:
            return
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-_KEEP_RECORDS:]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        logger.warning("The usage history could not be trimmed.")


def record(
    data_dir: Path,
    *,
    role: str,
    provider_id: str,
    model: str,
    outcome: str,
    prompt_tokens: int,
    completion_tokens: int,
    estimated: bool,
) -> None:
    """Add one request to the usage history. A failure never breaks a chat."""

    entry = {
        "at": datetime.now(UTC).isoformat(),
        "role": role,
        "provider_id": provider_id,
        "model": model,
        "outcome": outcome,
        "prompt_tokens": max(0, int(prompt_tokens)),
        "completion_tokens": max(0, int(completion_tokens)),
        "estimated": bool(estimated),
    }
    path = usage_path(data_dir)
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
        _trim(path)
    except OSError:
        logger.warning("A usage record could not be written.")


def _records(data_dir: Path) -> list[dict[str, Any]]:
    path = usage_path(data_dir)
    if not path.is_file():
        return []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def summary(data_dir: Path, now: datetime | None = None) -> UsageSummary:
    """Count requests and tokens for today and for this month (local time)."""

    local_now = (now or datetime.now(UTC)).astimezone()
    today = local_now.date()
    month = (local_now.year, local_now.month)

    today_requests = today_tokens = month_requests = month_tokens = 0
    estimated = False
    for item in _records(data_dir):
        try:
            at = datetime.fromisoformat(str(item.get("at"))).astimezone()
        except ValueError:
            continue
        tokens = int(item.get("prompt_tokens") or 0) + int(item.get("completion_tokens") or 0)
        if (at.year, at.month) != month:
            continue
        month_requests += 1
        month_tokens += tokens
        estimated = estimated or bool(item.get("estimated"))
        if at.date() == today:
            today_requests += 1
            today_tokens += tokens

    return UsageSummary(
        today_requests=today_requests,
        today_tokens=today_tokens,
        month_requests=month_requests,
        month_tokens=month_tokens,
        tokens_are_estimated=estimated,
    )


def requests_today(data_dir: Path) -> int:
    return summary(data_dir).today_requests


__all__ = [
    "USAGE_FILE",
    "UsageRecord",
    "UsageSummary",
    "estimate_tokens",
    "record",
    "requests_today",
    "summary",
    "usage_path",
]
