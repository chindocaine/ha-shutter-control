"""Typed settings parsed from a config entry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time as time_of_day
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.util import dt as dt_util

from .const import (
    CLOSE,
    CONF_COVERS,
    CONF_HEAT_AZIMUTH_START,
    CONF_HEAT_AZIMUTH_STOP,
    CONF_HEAT_ENABLED,
    CONF_HEAT_ENTITY,
    CONF_HEAT_POSITION,
    CONF_MIN_INTERVAL,
    CONF_NIGHT_POSITION,
    CONF_OPEN_POSITION,
    CONF_PENDING_MAX_AGE,
    CONF_SUN_ENTITY,
    CONF_XMAS_ENABLED,
    CONF_XMAS_END,
    CONF_XMAS_ENTITY,
    CONF_XMAS_LIGHTS,
    CONF_XMAS_OVERRIDE_EVENING,
    CONF_XMAS_OVERRIDE_MORNING,
    CONF_XMAS_POSITION,
    CONF_XMAS_START,
    DEFAULT_HEAT_POSITION,
    DEFAULT_MIN_INTERVAL,
    DEFAULT_NIGHT_POSITION,
    DEFAULT_OPEN_POSITION,
    DEFAULT_PENDING_MAX_AGE,
    DEFAULT_SUN_ENTITY,
    FIELD_EARLIEST,
    FIELD_HELPER,
    FIELD_LATEST,
    FIELD_OFFSET,
    FIELD_TIME,
    FIELD_TRIGGER,
    OPEN,
    TRIGGER_SUNRISE,
    TRIGGER_SUNSET,
)
from .engine import Phase


def _time(value: Any) -> time_of_day | None:
    if not value:
        return None
    return dt_util.parse_time(value) if isinstance(value, str) else None


@dataclass(frozen=True, slots=True)
class TriggerSettings:
    """When the shutter opens or closes."""

    kind: str
    offset: int
    time: time_of_day | None
    helper: str | None
    earliest: time_of_day | None
    latest: time_of_day | None

    @classmethod
    def from_options(
        cls, options: dict[str, Any], prefix: str, default_kind: str
    ) -> TriggerSettings:
        def get(field: str) -> Any:
            return options.get(f"{prefix}_{field}")

        return cls(
            kind=get(FIELD_TRIGGER) or default_kind,
            offset=int(get(FIELD_OFFSET) or 0),
            time=_time(get(FIELD_TIME)),
            helper=get(FIELD_HELPER) or None,
            earliest=_time(get(FIELD_EARLIEST)),
            latest=_time(get(FIELD_LATEST)),
        )


@dataclass(frozen=True, slots=True)
class Settings:
    """All settings of one entry, with defaults applied."""

    covers: tuple[str, ...]
    open: TriggerSettings
    close: TriggerSettings
    open_position: float
    night_position: float
    heat_enabled: bool
    heat_entity: str | None
    heat_start: float
    heat_stop: float
    heat_position: float
    xmas_enabled: bool
    xmas_entity: str | None
    xmas_lights: tuple[str, ...]
    xmas_override_morning: bool
    xmas_override_evening: bool
    xmas_position: float | None
    xmas_start: time_of_day | None
    xmas_end: time_of_day | None
    min_interval: timedelta
    pending_max_age: timedelta
    sun_entity: str

    @property
    def xmas_timed(self) -> bool:
        """True if Christmas mode uses fixed times instead of lights."""
        return self.xmas_start is not None or self.xmas_end is not None

    @classmethod
    def from_entry(cls, entry: ConfigEntry) -> Settings:
        o: dict[str, Any] = dict(entry.options)
        xmas_position = o.get(CONF_XMAS_POSITION)
        return cls(
            covers=tuple(entry.data.get(CONF_COVERS, [])),
            open=TriggerSettings.from_options(o, OPEN, TRIGGER_SUNRISE),
            close=TriggerSettings.from_options(o, CLOSE, TRIGGER_SUNSET),
            open_position=float(o.get(CONF_OPEN_POSITION, DEFAULT_OPEN_POSITION)),
            night_position=float(o.get(CONF_NIGHT_POSITION, DEFAULT_NIGHT_POSITION)),
            heat_enabled=bool(o.get(CONF_HEAT_ENABLED, False)),
            heat_entity=o.get(CONF_HEAT_ENTITY) or None,
            heat_start=float(o.get(CONF_HEAT_AZIMUTH_START, 0)),
            heat_stop=float(o.get(CONF_HEAT_AZIMUTH_STOP, 0)),
            heat_position=float(o.get(CONF_HEAT_POSITION, DEFAULT_HEAT_POSITION)),
            xmas_enabled=bool(o.get(CONF_XMAS_ENABLED, False)),
            xmas_entity=o.get(CONF_XMAS_ENTITY) or None,
            xmas_lights=tuple(o.get(CONF_XMAS_LIGHTS) or []),
            xmas_override_morning=bool(o.get(CONF_XMAS_OVERRIDE_MORNING, True)),
            xmas_override_evening=bool(o.get(CONF_XMAS_OVERRIDE_EVENING, True)),
            xmas_position=None if xmas_position in (None, "") else float(xmas_position),
            xmas_start=_time(o.get(CONF_XMAS_START)),
            xmas_end=_time(o.get(CONF_XMAS_END)),
            min_interval=timedelta(minutes=float(o.get(CONF_MIN_INTERVAL, DEFAULT_MIN_INTERVAL))),
            pending_max_age=timedelta(
                hours=float(o.get(CONF_PENDING_MAX_AGE, DEFAULT_PENDING_MAX_AGE))
            ),
            sun_entity=o.get(CONF_SUN_ENTITY) or DEFAULT_SUN_ENTITY,
        )

    def position_for(self, phase: Phase) -> float:
        """Return the target position for a phase."""
        if phase == Phase.NIGHT:
            return self.night_position
        if phase == Phase.DAY_HEAT:
            return self.heat_position
        if phase == Phase.CHRISTMAS_HOLD:
            if self.xmas_position is not None:
                return self.xmas_position
            return self.open_position
        return self.open_position
