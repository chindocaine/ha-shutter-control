"""Apply-now button."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    async_add_entities([ApplyNowButton(entry.runtime_data)])


class ApplyNowButton(ShutterControlEntity, ButtonEntity):
    """Move the covers to what the automation wants right now."""

    def __init__(self, controller: ShutterController) -> None:
        super().__init__(controller, "apply_now")

    async def async_press(self) -> None:
        await self._controller.async_apply_now()
