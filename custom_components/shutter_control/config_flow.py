"""Config flow, options flow and reconfigure flow."""

from __future__ import annotations

from typing import Any

import probatio as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TimeSelector,
)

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
    DOMAIN,
    FIELD_EARLIEST,
    FIELD_HELPER,
    FIELD_LATEST,
    FIELD_OFFSET,
    FIELD_TIME,
    FIELD_TRIGGER,
    OPEN,
    TRIGGER_FIELDS,
    TRIGGER_HELPER,
    TRIGGER_KINDS,
    TRIGGER_SUNRISE,
    TRIGGER_SUNSET,
    TRIGGER_TIME,
)

SECTION_MORNING = "morning"
SECTION_EVENING = "evening"
FIELD_POSITION = "position"

# Options that may be pre-filled from the most recently created other entry.
SHARED_KEYS = (
    CONF_HEAT_ENTITY,
    CONF_XMAS_ENTITY,
    CONF_SUN_ENTITY,
    CONF_MIN_INTERVAL,
    CONF_PENDING_MAX_AGE,
)


def _percent() -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=0,
            max=100,
            step=1,
            mode=NumberSelectorMode.SLIDER,
            unit_of_measurement="%",
        )
    )


def _schedule_schema() -> vol.Schema:
    def trigger_section() -> section:
        return section(
            vol.Schema(
                {
                    vol.Required(FIELD_TRIGGER): SelectSelector(
                        SelectSelectorConfig(
                            options=TRIGGER_KINDS,
                            translation_key="trigger",
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Optional(FIELD_OFFSET): NumberSelector(
                        NumberSelectorConfig(
                            min=-180,
                            max=180,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="min",
                        )
                    ),
                    vol.Optional(FIELD_EARLIEST): TimeSelector(),
                    vol.Optional(FIELD_LATEST): TimeSelector(),
                    vol.Optional(FIELD_TIME): TimeSelector(),
                    vol.Optional(FIELD_HELPER): EntitySelector(
                        EntitySelectorConfig(domain=["input_datetime", "time", "sensor"])
                    ),
                    vol.Required(FIELD_POSITION): _percent(),
                }
            ),
            {"collapsed": False},
        )

    return vol.Schema(
        {
            vol.Required(SECTION_MORNING): trigger_section(),
            vol.Required(SECTION_EVENING): trigger_section(),
        }
    )


def _schedule_defaults(options: dict[str, Any]) -> dict[str, Any]:
    """Return nested suggested values for the schedule form."""

    def build(prefix: str, kind: str, position_key: str, position: int) -> dict[str, Any]:
        values = {
            field: options.get(f"{prefix}_{field}")
            for field in TRIGGER_FIELDS
            if options.get(f"{prefix}_{field}") not in (None, "")
        }
        values.setdefault(FIELD_TRIGGER, kind)
        values.setdefault(FIELD_OFFSET, 0)
        values[FIELD_POSITION] = options.get(position_key, position)
        return values

    return {
        SECTION_MORNING: build(OPEN, TRIGGER_SUNRISE, CONF_OPEN_POSITION, DEFAULT_OPEN_POSITION),
        SECTION_EVENING: build(CLOSE, TRIGGER_SUNSET, CONF_NIGHT_POSITION, DEFAULT_NIGHT_POSITION),
    }


def _flatten_schedule(user_input: dict[str, Any]) -> dict[str, Any]:
    """Turn the sectioned form data into flat option keys."""
    flat: dict[str, Any] = {}
    for section_key, prefix, position_key in (
        (SECTION_MORNING, OPEN, CONF_OPEN_POSITION),
        (SECTION_EVENING, CLOSE, CONF_NIGHT_POSITION),
    ):
        data = user_input[section_key]
        for field in TRIGGER_FIELDS:
            if data.get(field) not in (None, ""):
                flat[f"{prefix}_{field}"] = data[field]
        if f"{prefix}_{FIELD_OFFSET}" in flat:
            flat[f"{prefix}_{FIELD_OFFSET}"] = int(flat[f"{prefix}_{FIELD_OFFSET}"])
        flat[position_key] = int(data[FIELD_POSITION])
    return flat


def _validate_schedule(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    for section_key in (SECTION_MORNING, SECTION_EVENING):
        data = user_input[section_key]
        kind = data[FIELD_TRIGGER]
        if kind == TRIGGER_TIME and not data.get(FIELD_TIME):
            errors["base"] = "time_required"
        elif kind == TRIGGER_HELPER and not data.get(FIELD_HELPER):
            errors["base"] = "helper_required"
        earliest, latest = data.get(FIELD_EARLIEST), data.get(FIELD_LATEST)
        if earliest and latest and earliest > latest:
            errors["base"] = "earliest_after_latest"
    if not errors:
        morning = user_input[SECTION_MORNING]
        evening = user_input[SECTION_EVENING]
        if (
            morning[FIELD_TRIGGER] == TRIGGER_TIME
            and evening[FIELD_TRIGGER] == TRIGGER_TIME
            and morning[FIELD_TIME] >= evening[FIELD_TIME]
        ):
            errors["base"] = "open_after_close"
    return errors


def _covers_schema() -> dict[Any, Any]:
    return {
        vol.Required(CONF_COVERS): EntitySelector(
            EntitySelectorConfig(domain="cover", multiple=True)
        ),
    }


@callback
def shared_defaults(hass: HomeAssistant, exclude_entry_id: str | None) -> dict[str, Any]:
    """Return shared option values from the most recently created other entry."""
    others = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.entry_id != exclude_entry_id
    ]
    result: dict[str, Any] = {}
    # Newest first, so the most recent entry that has a value wins.
    for entry in sorted(others, key=lambda e: e.created_at, reverse=True):
        for key in SHARED_KEYS:
            if key not in result and entry.options.get(key) not in (None, ""):
                result[key] = entry.options[key]
    return result


class ShutterControlConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a window (group)."""

    VERSION = 1

    def __init__(self) -> None:
        self._basics: dict[str, Any] = {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get(CONF_COVERS):
                errors["base"] = "no_covers"
            else:
                self._basics = user_input
                return await self.async_step_schedule()
        schema = vol.Schema({vol.Required(CONF_NAME): str, **_covers_schema()})
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule(user_input)
            if not errors:
                return self.async_create_entry(
                    title=self._basics[CONF_NAME],
                    data={CONF_COVERS: self._basics[CONF_COVERS]},
                    options=_flatten_schedule(user_input),
                )
        suggested = user_input if user_input is not None else _schedule_defaults({})
        return self.async_show_form(
            step_id="schedule",
            data_schema=self.add_suggested_values_to_schema(_schedule_schema(), suggested),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get(CONF_COVERS):
                errors["base"] = "no_covers"
            else:
                return self.async_update_reload_and_abort(
                    entry,
                    title=user_input[CONF_NAME],
                    data_updates={CONF_COVERS: user_input[CONF_COVERS]},
                )
        schema = vol.Schema({vol.Required(CONF_NAME): str, **_covers_schema()})
        suggested = user_input or {
            CONF_NAME: entry.title,
            CONF_COVERS: entry.data[CONF_COVERS],
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> ShutterControlOptionsFlow:
        return ShutterControlOptionsFlow()


class ShutterControlOptionsFlow(OptionsFlowWithReload):
    """Edit everything except name and covers."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="init", menu_options=["schedule", "heat", "christmas", "advanced"]
        )

    def _save(self, updates: dict[str, Any], remove: tuple[str, ...] = ()) -> ConfigFlowResult:
        options = {k: v for k, v in self.config_entry.options.items() if k not in remove}
        options.update(updates)
        return self.async_create_entry(data=options)

    def _suggested(self) -> dict[str, Any]:
        """Current options, with shared values from other entries as fallback."""
        return {
            **shared_defaults(self.hass, self.config_entry.entry_id),
            **self.config_entry.options,
        }

    async def async_step_schedule(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_schedule(user_input)
            if not errors:
                remove = tuple(
                    f"{prefix}_{field}" for prefix in (OPEN, CLOSE) for field in TRIGGER_FIELDS
                )
                return self._save(_flatten_schedule(user_input), remove)
        suggested = user_input or _schedule_defaults(dict(self.config_entry.options))
        return self.async_show_form(
            step_id="schedule",
            data_schema=self.add_suggested_values_to_schema(_schedule_schema(), suggested),
            errors=errors,
        )

    async def async_step_heat(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_HEAT_ENABLED):
                if not user_input.get(CONF_HEAT_ENTITY):
                    errors["base"] = "heat_entity_required"
                elif (
                    user_input.get(CONF_HEAT_AZIMUTH_START) is None
                    or user_input.get(CONF_HEAT_AZIMUTH_STOP) is None
                ):
                    errors["base"] = "azimuth_required"
                elif user_input[CONF_HEAT_AZIMUTH_START] == user_input[CONF_HEAT_AZIMUTH_STOP]:
                    errors["base"] = "same_azimuth"
            if not errors:
                updates = dict(user_input)
                for key in (
                    CONF_HEAT_AZIMUTH_START,
                    CONF_HEAT_AZIMUTH_STOP,
                    CONF_HEAT_POSITION,
                ):
                    if updates.get(key) is not None:
                        updates[key] = int(updates[key])
                return self._save(
                    updates,
                    remove=(
                        CONF_HEAT_ENTITY,
                        CONF_HEAT_AZIMUTH_START,
                        CONF_HEAT_AZIMUTH_STOP,
                    ),
                )
        azimuth = NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=360,
                step=1,
                mode=NumberSelectorMode.BOX,
                unit_of_measurement="°",
            )
        )
        schema = vol.Schema(
            {
                vol.Required(CONF_HEAT_ENABLED, default=False): BooleanSelector(),
                vol.Optional(CONF_HEAT_ENTITY): EntitySelector(
                    EntitySelectorConfig(domain=["binary_sensor", "input_boolean", "switch"])
                ),
                vol.Optional(CONF_HEAT_AZIMUTH_START): azimuth,
                vol.Optional(CONF_HEAT_AZIMUTH_STOP): azimuth,
                vol.Required(CONF_HEAT_POSITION): _percent(),
            }
        )
        suggested = user_input or {
            CONF_HEAT_POSITION: DEFAULT_HEAT_POSITION,
            **self._suggested(),
        }
        return self.async_show_form(
            step_id="heat",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    async def async_step_christmas(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_XMAS_ENABLED) and not user_input.get(CONF_XMAS_ENTITY):
                errors["base"] = "xmas_entity_required"
            if not errors:
                updates = dict(user_input)
                if updates.get(CONF_XMAS_POSITION) is not None:
                    updates[CONF_XMAS_POSITION] = int(updates[CONF_XMAS_POSITION])
                return self._save(
                    updates,
                    remove=(
                        CONF_XMAS_ENTITY,
                        CONF_XMAS_LIGHTS,
                        CONF_XMAS_POSITION,
                        CONF_XMAS_START,
                        CONF_XMAS_END,
                    ),
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_XMAS_ENABLED, default=False): BooleanSelector(),
                vol.Optional(CONF_XMAS_ENTITY): EntitySelector(
                    EntitySelectorConfig(domain=["binary_sensor", "input_boolean", "switch"])
                ),
                vol.Optional(CONF_XMAS_LIGHTS): EntitySelector(
                    EntitySelectorConfig(domain=["light", "switch"], multiple=True)
                ),
                vol.Optional(CONF_XMAS_START): TimeSelector(),
                vol.Optional(CONF_XMAS_END): TimeSelector(),
                vol.Required(CONF_XMAS_OVERRIDE_MORNING, default=True): BooleanSelector(),
                vol.Required(CONF_XMAS_OVERRIDE_EVENING, default=True): BooleanSelector(),
                vol.Optional(CONF_XMAS_POSITION): _percent(),
            }
        )
        suggested = user_input or self._suggested()
        return self.async_show_form(
            step_id="christmas",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    async def async_step_advanced(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            updates = dict(user_input)
            updates[CONF_MIN_INTERVAL] = int(updates[CONF_MIN_INTERVAL])
            updates[CONF_PENDING_MAX_AGE] = float(updates[CONF_PENDING_MAX_AGE])
            return self._save(updates)
        schema = vol.Schema(
            {
                vol.Required(CONF_MIN_INTERVAL): NumberSelector(
                    NumberSelectorConfig(
                        min=0,
                        max=240,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                vol.Required(CONF_PENDING_MAX_AGE): NumberSelector(
                    NumberSelectorConfig(
                        min=0.5,
                        max=48,
                        step=0.5,
                        mode=NumberSelectorMode.BOX,
                        unit_of_measurement="h",
                    )
                ),
                vol.Required(CONF_SUN_ENTITY): EntitySelector(EntitySelectorConfig(domain="sun")),
            }
        )
        suggested = {
            CONF_MIN_INTERVAL: DEFAULT_MIN_INTERVAL,
            CONF_PENDING_MAX_AGE: DEFAULT_PENDING_MAX_AGE,
            CONF_SUN_ENTITY: DEFAULT_SUN_ENTITY,
            **self._suggested(),
        }
        return self.async_show_form(
            step_id="advanced",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
        )
