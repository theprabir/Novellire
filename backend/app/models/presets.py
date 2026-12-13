"""Known AI service types.

Every supported service speaks the OpenAI-compatible chat format, so one client
covers all of them. A preset only supplies the address, whether a key is needed
and whether the service normally charges money. The author can change the
address and the charge flag for any connection.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderPreset:
    """A service type the author can pick when adding a connection."""

    kind: str
    label: str
    base_url: str
    needs_key: bool
    local: bool
    charges_money: bool
    note: str

    def public(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "label": self.label,
            "base_url": self.base_url,
            "needs_key": self.needs_key,
            "local": self.local,
            "charges_money": self.charges_money,
            "note": self.note,
        }


_OPENAI = ProviderPreset(
    kind="openai",
    label="OpenAI",
    base_url="https://api.openai.com/v1",
    needs_key=True,
    local=False,
    charges_money=True,
    note="Paid service. You need your own API key.",
)

_GEMINI = ProviderPreset(
    kind="gemini",
    label="Google Gemini",
    base_url="https://generativelanguage.googleapis.com/v1beta/openai",
    needs_key=True,
    local=False,
    charges_money=True,
    note="Paid service with a limited free tier. You need your own API key.",
)

_OPENROUTER = ProviderPreset(
    kind="openrouter",
    label="OpenRouter",
    base_url="https://openrouter.ai/api/v1",
    needs_key=True,
    local=False,
    charges_money=True,
    note="Many models, some free. Free models have limits that can change at any time.",
)

_OLLAMA = ProviderPreset(
    kind="ollama",
    label="Ollama (on this computer)",
    base_url="http://127.0.0.1:11434/v1",
    needs_key=False,
    local=True,
    charges_money=False,
    note="Runs on your computer. No key and no payment.",
)

_LM_STUDIO = ProviderPreset(
    kind="lmstudio",
    label="LM Studio (on this computer)",
    base_url="http://127.0.0.1:1234/v1",
    needs_key=False,
    local=True,
    charges_money=False,
    note="Runs on your computer. No key and no payment.",
)

_CUSTOM = ProviderPreset(
    kind="custom",
    label="Other OpenAI-compatible service",
    base_url="",
    needs_key=False,
    local=False,
    charges_money=False,
    note="Any service that understands the OpenAI chat format.",
)

PRESETS: tuple[ProviderPreset, ...] = (
    _OLLAMA,
    _LM_STUDIO,
    _OPENAI,
    _GEMINI,
    _OPENROUTER,
    _CUSTOM,
)

_BY_KIND = {preset.kind: preset for preset in PRESETS}


def preset_for(kind: str) -> ProviderPreset | None:
    return _BY_KIND.get(kind.strip().lower())


def preset_payloads() -> list[dict[str, object]]:
    return [preset.public() for preset in PRESETS]


__all__ = ["PRESETS", "ProviderPreset", "preset_for", "preset_payloads"]
