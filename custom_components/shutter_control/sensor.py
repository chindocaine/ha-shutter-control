"""Mode and next-change sensors."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ShutterControlConfigEntry
from .controller import MODE_DISABLED, ShutterController
from .engine import Phase
from .entity import ShutterControlEntity

MODES = [phase.value for phase in Phase] + [MODE_DISABLED]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ShutterControlConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller = entry.runtime_data
    async_add_entities([ModeSensor(controller), NextChangeSensor(controller)])


class ModeSensor(ShutterControlEntity, SensorEntity):
    """What the automation is currently doing."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = MODES

    def __init__(self, controller: ShutterController) -> None:
        super().__init__(controller, "mode")

    @property
    def native_value(self) -> str | None:
        return self._controller.mode

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self._controller
        return {
            "manual_override": c.manual_override,
            "target_mode": c.target_phase.value if c.target_phase else None,
            "delayed_until": c.delayed_until.isoformat() if c.delayed_until else None,
        }


class NextChangeSensor(ShutterControlEntity, SensorEntity):
    """When the next time-based trigger fires."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, controller: ShutterController) -> None:
        super().__init__(controller, "next_change")

    @property
    def native_value(self) -> datetime | None:
        return self._controller.next_change
