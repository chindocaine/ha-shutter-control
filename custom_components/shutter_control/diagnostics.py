"""Diagnostics."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import ShutterControlConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ShutterControlConfigEntry
) -> dict[str, Any]:
    return {
        "data": dict(entry.data),
        "options": dict(entry.options),
        "controller": entry.runtime_data.diagnostics(),
    }
