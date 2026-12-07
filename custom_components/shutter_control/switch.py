"""Automation switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ShutterControlConfigEntry
from .controller import ShutterController
from .entity import ShutterControlEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ShutterControlConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([AutomationSwitch(entry.runtime_data)])


class AutomationSwitch(ShutterControlEntity, SwitchEntity):
    """On = automation active, off = fully manual."""

    def __init__(self, controller: ShutterController) -> None:
        super().__init__(controller, "automation")

    @property
    def is_on(self) -> bool:
        return self._controller.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._controller.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._controller.async_set_enabled(False)
