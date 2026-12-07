"""Pure decision logic. No Home Assistant imports, easy to unit test."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from enum import StrEnum


class Phase(StrEnum):
    """What the automation wants the shutter to be doing right now."""

    NIGHT = "night"
    DAY = "day"
    DAY_HEAT = "heat_protection"
    CHRISTMAS_HOLD = "christmas_hold"


def azimuth_in_range(azimuth: float, start: float, stop: float) -> bool:
    """Return True if the azimuth is within [start, stop], wrapping through north."""
    azimuth %= 360
    start %= 360
    stop %= 360
    if start <= stop:
        return start <= azimuth <= stop
    return azimuth >= start or azimuth <= stop


def apply_clamps(moment: datetime, earliest: time | None, latest: time | None) -> datetime:
    """Clamp a moment to optional earliest/latest times of the same day."""
    if earliest is not None:
        lower = datetime.combine(moment.date(), earliest, tzinfo=moment.tzinfo)
        moment = max(moment, lower)
    if latest is not None:
        upper = datetime.combine(moment.date(), latest, tzinfo=moment.tzinfo)
        moment = min(moment, upper)
    return moment


def decide_phase(
    *,
    now: datetime,
    open_at: datetime,
    close_at: datetime,
    heat_wanted: bool,
    sun_in_range: bool,
    hold_morning: bool,
    hold_evening: bool,
) -> Phase:
    """Compute the phase.

    hold_morning / hold_evening already include "Christmas mode on, any light on
    and the matching override enabled".
    """
    if open_at <= now < close_at:
        if heat_wanted and sun_in_range:
            return Phase.DAY_HEAT
        return Phase.DAY
    if now < open_at:
        return Phase.CHRISTMAS_HOLD if hold_morning else Phase.NIGHT
    return Phase.CHRISTMAS_HOLD if hold_evening else Phase.NIGHT


def is_heat_transition(current: Phase | None, target: Phase) -> bool:
    """Return True for moves between DAY and DAY_HEAT (the rate-limited ones)."""
    return {current, target} == {Phase.DAY, Phase.DAY_HEAT}


def in_quiet_period(now: datetime, close_at: datetime, interval: timedelta) -> bool:
    """Return True in the last `interval` before the evening close."""
    return interval > timedelta(0) and close_at - interval <= now < close_at


def heat_move_ready_at(last_heat_move: datetime | None, interval: timedelta) -> datetime | None:
    """Return when the next heat move is allowed, or None if there is no limit."""
    if last_heat_move is None or interval <= timedelta(0):
        return None
    return last_heat_move + interval


def is_heat_move(previous: Phase | None, target: Phase) -> bool:
    """Return True if applying `target` counts as a heat move for rate limiting."""
    return target == Phase.DAY_HEAT or (previous == Phase.DAY_HEAT and target == Phase.DAY)
