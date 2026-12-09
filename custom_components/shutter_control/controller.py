"""The runtime controller of one Shutter Control entry."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.components.cover import (
    ATTR_CURRENT_POSITION,
    ATTR_POSITION,
    CoverEntityFeature,
    CoverState,
)
from homeassistant.components.cover import (
    DOMAIN as COVER_DOMAIN,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_CLOSE_COVER,
    SERVICE_OPEN_COVER,
    SERVICE_SET_COVER_POSITION,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    BUSY_TIMEOUT_SECONDS,
    DOMAIN,
    POSITION_TOLERANCE,
    SETTLE_SECONDS,
    STORAGE_VERSION,
)
from .engine import (
    Phase,
    azimuth_in_range,
    decide_phase,
    heat_move_ready_at,
    in_quiet_period,
    is_heat_move,
    is_heat_transition,
)
from .model import Settings
from .schedule import resolve_trigger

_LOGGER = logging.getLogger(__name__)

MODE_DISABLED = "disabled"


@dataclass(slots=True)
class _Computed:
    phase: Phase
    open_at: datetime
    close_at: datetime


@dataclass(slots=True)
class _Busy:
    target: float
    deadline: datetime


class ShutterController:
    """Decides when to move the covers of one entry, and moves them."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.settings = Settings.from_entry(entry)
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self._context = Context()
        self._enabled = True
        self._applied: Phase | None = None
        self._last_heat_move: datetime | None = None
        self._pending: dict[str, tuple[float, datetime]] = {}
        self._busy: dict[str, _Busy] = {}
        self._unsubs: list[CALLBACK_TYPE] = []
        self._settle_unsub: CALLBACK_TYPE | None = None
        self._boundary_unsub: CALLBACK_TYPE | None = None
        self._listeners: list[Callable[[], None]] = []
        self._warned_order = False
        self.target_phase: Phase | None = None
        self.delayed_until: datetime | None = None
        self.next_change: datetime | None = None
        self.manual_override = False

    # ------------------------------------------------------------------ public

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def mode(self) -> str | None:
        """The state of the mode sensor."""
        if not self._enabled:
            return MODE_DISABLED
        return self._applied.value if self._applied else None

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(update)

        @callback
        def remove() -> None:
            if update in self._listeners:
                self._listeners.remove(update)

        return remove

    async def async_start(self) -> None:
        """Load state, subscribe to inputs, and evaluate once HA has started."""
        data = await self._store.async_load() or {}
        self._enabled = bool(data.get("enabled", True))
        try:
            self._applied = Phase(data["applied_phase"]) if data.get("applied_phase") else None
        except ValueError:
            self._applied = None

        s = self.settings
        inputs = {
            s.heat_entity if s.heat_enabled else None,
            s.xmas_entity if s.xmas_enabled else None,
            s.open.helper,
            s.close.helper,
        }
        if s.xmas_enabled:
            inputs.update(s.xmas_lights)
        if s.heat_enabled:
            inputs.add(s.sun_entity)
        input_ids = sorted(i for i in inputs if i)
        if input_ids:
            self._unsubs.append(
                async_track_state_change_event(self.hass, input_ids, self._handle_input_event)
            )
        if s.covers:
            self._unsubs.append(
                async_track_state_change_event(self.hass, list(s.covers), self._handle_cover_event)
            )
        self._unsubs.append(async_at_started(self.hass, self._async_on_started))

    @callback
    def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_settle()
        if self._boundary_unsub:
            self._boundary_unsub()
            self._boundary_unsub = None

    async def async_set_enabled(self, enabled: bool) -> None:
        """Turn the automation on or off. Turning it on applies the current target."""
        if enabled == self._enabled:
            return
        self._enabled = enabled
        self._save()
        if enabled:
            await self._async_evaluate(force=True)
        else:
            self._cancel_settle()
            self.delayed_until = None
            self._notify()

    async def async_apply_now(self) -> None:
        """Re-apply the current target, regardless of the last applied phase."""
        await self._async_evaluate(force=True)

    def diagnostics(self) -> dict[str, Any]:
        return {
            "enabled": self._enabled,
            "applied_phase": self._applied,
            "target_phase": self.target_phase,
            "delayed_until": self.delayed_until,
            "next_change": self.next_change,
            "manual_override": self.manual_override,
            "last_heat_move": self._last_heat_move,
            "pending": {k: v[0] for k, v in self._pending.items()},
        }

    # -------------------------------------------------------------- scheduling

    async def _async_on_started(self, _hass: HomeAssistant) -> None:
        self._reschedule_boundary()
        self._schedule_evaluation()

    @callback
    def _cancel_settle(self) -> None:
        if self._settle_unsub:
            self._settle_unsub()
            self._settle_unsub = None

    @callback
    def _schedule_evaluation(self) -> None:
        """Coalesce events: evaluate once, a few seconds after the last one."""
        self._cancel_settle()
        self._settle_unsub = async_call_later(self.hass, SETTLE_SECONDS, self._async_settled)

    async def _async_settled(self, _now: datetime) -> None:
        self._settle_unsub = None
        await self._async_evaluate()

    @callback
    def _reschedule_boundary(self) -> None:
        """Arm a timer for the next open/close moment."""
        if self._boundary_unsub:
            self._boundary_unsub()
            self._boundary_unsub = None
        now = dt_util.now()
        candidates: list[datetime] = []
        for offset in (0, 1):
            day = now.date() + timedelta(days=offset)
            for trigger in (self.settings.open, self.settings.close):
                moment = resolve_trigger(self.hass, trigger, day)
                if moment is not None and moment > now:
                    candidates.append(moment)
        s = self.settings
        if s.xmas_enabled and s.xmas_timed and self._is_on(s.xmas_entity):
            for offset in (0, 1):
                day = now.date() + timedelta(days=offset)
                candidates.extend(m for m in self._xmas_window(day) if m is not None and m > now)
        self.next_change = min(candidates) if candidates else None
        if self.next_change is not None:
            self._boundary_unsub = async_track_point_in_utc_time(
                self.hass, self._handle_boundary, self.next_change
            )

    @callback
    def _handle_boundary(self, _now: datetime) -> None:
        self._boundary_unsub = None
        self._reschedule_boundary()
        self._schedule_evaluation()
        self._notify()

    # ----------------------------------------------------------------- events

    @callback
    def _handle_input_event(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        entity_id = event.data["entity_id"]
        s = self.settings
        if entity_id == s.sun_entity and s.heat_enabled:
            # The sun entity updates constantly; only care about range changes.
            if self._sun_in_range(old) == self._sun_in_range(new):
                return
        elif old is not None and new is not None and old.state == new.state:
            return
        if entity_id in (s.open.helper, s.close.helper, s.xmas_entity):
            self._reschedule_boundary()
        self._schedule_evaluation()

    @callback
    def _handle_cover_event(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        old, new = event.data["old_state"], event.data["new_state"]
        if new is None or new.state == STATE_UNAVAILABLE:
            return
        if old is None or old.state == STATE_UNAVAILABLE:
            self._retry_pending(entity_id)
            return

        old_pos = old.attributes.get(ATTR_CURRENT_POSITION)
        new_pos = new.attributes.get(ATTR_CURRENT_POSITION)
        if old.state == new.state and old_pos == new_pos:
            return

        moving = new.state in (CoverState.OPENING, CoverState.CLOSING)
        busy = self._busy.get(entity_id)
        if busy is not None and dt_util.utcnow() > busy.deadline:
            self._busy.pop(entity_id)
            busy = None
        if busy is not None:
            if moving:
                return
            near_target = new_pos is None or abs(new_pos - busy.target) <= POSITION_TOLERANCE
            self._busy.pop(entity_id)
            if near_target:
                return
        if not self.manual_override:
            self.manual_override = True
            self._notify()

    @callback
    def _retry_pending(self, entity_id: str) -> None:
        pending = self._pending.pop(entity_id, None)
        if pending is None:
            return
        position, queued = pending
        if dt_util.utcnow() - queued > self.settings.pending_max_age:
            _LOGGER.debug("Dropping stale pending move for %s", entity_id)
            return
        self._command_cover(entity_id, position)

    # ------------------------------------------------------------ computation

    @callback
    def _sun_in_range(self, state: Any) -> bool:
        s = self.settings
        if state is None:
            return False
        azimuth = state.attributes.get("azimuth")
        if azimuth is None:
            return False
        try:
            return azimuth_in_range(float(azimuth), s.heat_start, s.heat_stop)
        except (TypeError, ValueError):
            return False

    @callback
    def _is_on(self, entity_id: str | None) -> bool:
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        return state is not None and state.state == STATE_ON

    @callback
    def _xmas_window(self, day: date) -> tuple[datetime | None, datetime | None]:
        """Return the fixed Christmas start/end as local datetimes for a day."""
        s = self.settings

        def at(value: time | None) -> datetime | None:
            return None if value is None else dt_util.as_local(datetime.combine(day, value))

        return at(s.xmas_start), at(s.xmas_end)

    @callback
    def _compute(self, now: datetime) -> _Computed | None:
        s = self.settings
        open_at = resolve_trigger(self.hass, s.open, now.date())
        close_at = resolve_trigger(self.hass, s.close, now.date())
        if open_at is None or close_at is None:
            _LOGGER.warning(
                "%s: cannot resolve open/close time (helper unavailable?), skipping",
                self.entry.title,
            )
            return None
        if open_at >= close_at and not self._warned_order:
            self._warned_order = True
            _LOGGER.warning(
                "%s: open time (%s) is not before close time (%s), the shutter stays in night mode",
                self.entry.title,
                open_at,
                close_at,
            )

        heat_wanted = s.heat_enabled and self._is_on(s.heat_entity)
        in_range = s.heat_enabled and self._sun_in_range(self.hass.states.get(s.sun_entity))
        hold_morning = hold_evening = False
        if s.xmas_enabled and self._is_on(s.xmas_entity):
            if s.xmas_timed:
                # Fixed times (lights on a classic timer): extend the day mode
                # from the start time until opening, and from closing until the end time.
                start_at, end_at = self._xmas_window(now.date())
                hold_morning = (
                    s.xmas_override_morning and start_at is not None and start_at <= now < open_at
                )
                hold_evening = (
                    s.xmas_override_evening and end_at is not None and close_at <= now < end_at
                )
            elif s.xmas_lights and any(self._is_on(light) for light in s.xmas_lights):
                hold_morning = s.xmas_override_morning
                hold_evening = s.xmas_override_evening
        phase = decide_phase(
            now=now,
            open_at=open_at,
            close_at=close_at,
            heat_wanted=heat_wanted,
            sun_in_range=in_range,
            hold_morning=hold_morning,
            hold_evening=hold_evening,
        )
        return _Computed(phase, open_at, close_at)

    async def _async_evaluate(self, force: bool = False) -> None:
        """Compute the target phase and apply it if it changed."""
        self._reschedule_boundary()
        if not self._enabled and not force:
            self._notify()
            return
        now = dt_util.now()
        computed = self._compute(now)
        if computed is None:
            return
        target = computed.phase
        self.target_phase = target
        self.delayed_until = None
        s = self.settings

        if force:
            self._apply(target, now)
            return
        if self._applied is None:
            # First run: record the situation without moving anything.
            self._applied = target
            self._save()
            self._notify()
            return
        if target == self._applied:
            self._notify()
            return
        if is_heat_transition(self._applied, target):
            if in_quiet_period(now, computed.close_at, s.min_interval):
                _LOGGER.debug(
                    "%s: skipping heat move in quiet period before close",
                    self.entry.title,
                )
                self._notify()
                return
            ready_at = heat_move_ready_at(self._last_heat_move, s.min_interval)
            if ready_at is not None and now < ready_at:
                self.delayed_until = ready_at
                self._cancel_settle()
                self._settle_unsub = async_track_point_in_utc_time(
                    self.hass, self._handle_delay_done, ready_at
                )
                self._notify()
                return
        self._apply(target, now)

    @callback
    def _handle_delay_done(self, _now: datetime) -> None:
        self._settle_unsub = None
        self.hass.async_create_task(self._async_evaluate())

    # --------------------------------------------------------------- applying

    @callback
    def _apply(self, target: Phase, now: datetime) -> None:
        previous = self._applied
        position = self.settings.position_for(target)
        _LOGGER.debug("%s: %s -> %s (position %s)", self.entry.title, previous, target, position)
        if is_heat_move(previous, target):
            self._last_heat_move = now
        self._applied = target
        self.manual_override = False
        self._pending.clear()
        self._save()
        for entity_id in self.settings.covers:
            self._command_cover(entity_id, position)
        self._notify()

    @callback
    def _command_cover(self, entity_id: str, position: float) -> None:
        state = self.hass.states.get(entity_id)
        if state is None or state.state == STATE_UNAVAILABLE:
            self._pending[entity_id] = (position, dt_util.utcnow())
            return
        moving = state.state in (CoverState.OPENING, CoverState.CLOSING)
        features = state.attributes.get(ATTR_SUPPORTED_FEATURES, 0)
        current = state.attributes.get(ATTR_CURRENT_POSITION)

        service: str
        data: dict[str, Any] = {ATTR_ENTITY_ID: entity_id}
        if features & CoverEntityFeature.SET_POSITION:
            if (
                current is not None
                and not moving
                and abs(float(current) - position) <= POSITION_TOLERANCE
            ):
                return
            service = SERVICE_SET_COVER_POSITION
            data[ATTR_POSITION] = round(position)
        else:
            want_open = position >= 50
            if not moving and state.state == (CoverState.OPEN if want_open else CoverState.CLOSED):
                return
            service = SERVICE_OPEN_COVER if want_open else SERVICE_CLOSE_COVER

        self._busy[entity_id] = _Busy(
            target=position,
            deadline=dt_util.utcnow() + timedelta(seconds=BUSY_TIMEOUT_SECONDS),
        )
        self.hass.async_create_task(self._async_call(service, data))

    async def _async_call(self, service: str, data: dict[str, Any]) -> None:
        try:
            await self.hass.services.async_call(
                COVER_DOMAIN, service, data, blocking=False, context=self._context
            )
        except Exception:
            _LOGGER.exception("Calling %s for %s failed", service, data.get(ATTR_ENTITY_ID))

    # ------------------------------------------------------------------ misc

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {
                "enabled": self._enabled,
                "applied_phase": self._applied.value if self._applied else None,
            },
            1,
        )

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()
