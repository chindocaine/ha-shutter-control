"""Shutter Control: simple, per-window automation for roller shutters."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .controller import ShutterController

PLATFORMS = [Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]

type ShutterControlConfigEntry = ConfigEntry[ShutterController]


async def async_setup_entry(hass: HomeAssistant, entry: ShutterControlConfigEntry) -> bool:
    """Set up one Shutter Control entry."""
    controller = ShutterController(hass, entry)
    await controller.async_start()
    entry.runtime_data = controller
    entry.async_on_unload(controller.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ShutterControlConfigEntry) -> bool:
    """Unload an entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
