"""Resolve open/close triggers into concrete datetimes."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from .const import TRIGGER_SUNRISE, TRIGGER_SUNSET, TRIGGER_TIME
from .engine import apply_clamps
from .model import TriggerSettings


def helper_time(hass: HomeAssistant, entity_id: str | None) -> time | None:
    """Return the time of day held by a time helper, or None if unusable."""
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    if (parsed := dt_util.parse_time(state.state)) is not None:
        return parsed
    if (moment := dt_util.parse_datetime(state.state)) is not None:
        if moment.tzinfo is not None:
            moment = dt_util.as_local(moment)
        return moment.time()
    return None


def resolve_trigger(hass: HomeAssistant, trigger: TriggerSettings, day: date) -> datetime | None:
    """Return the local datetime a trigger fires on a given day."""
    if trigger.kind in (TRIGGER_SUNRISE, TRIGGER_SUNSET):
        event = get_astral_event_date(hass, trigger.kind, day)
        if event is None:
            return None
        moment = dt_util.as_local(event) + timedelta(minutes=trigger.offset)
        return apply_clamps(moment, trigger.earliest, trigger.latest)
    at = trigger.time if trigger.kind == TRIGGER_TIME else helper_time(hass, trigger.helper)
    if at is None:
        return None
    return datetime.combine(day, at, tzinfo=dt_util.get_default_time_zone())
