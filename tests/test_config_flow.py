"""Config flow, options flow and reconfigure tests."""

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.shutter_control.const import DOMAIN

SCHEDULE = {
    "morning": {"trigger": "sunrise", "offset": 10, "position": 100},
    "evening": {"trigger": "time", "time": "22:00:00", "position": 0},
}

SETUP = "custom_components.shutter_control.async_setup_entry"


async def _start(hass, name="South"):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": name, "covers": ["cover.a", "cover.b"]}
    )
    assert result["step_id"] == "schedule"
    return result


async def test_create_entry(hass):
    result = await _start(hass)
    with patch(SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], SCHEDULE)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "South"
    assert result["data"] == {"covers": ["cover.a", "cover.b"]}
    opts = result["options"]
    assert opts["open_trigger"] == "sunrise"
    assert opts["open_offset"] == 10
    assert opts["close_trigger"] == "time"
    assert opts["close_time"] == "22:00:00"
    assert opts["open_position"] == 100
    assert opts["night_position"] == 0


async def test_no_covers_error(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "X", "covers": []}
    )
    assert result["errors"] == {"base": "no_covers"}


async def test_schedule_validation(hass):
    result = await _start(hass)
    bad = {**SCHEDULE, "evening": {"trigger": "time", "position": 0}}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], bad)
    assert result["errors"] == {"base": "time_required"}
    bad = {
        "morning": {"trigger": "time", "time": "23:00:00", "position": 100},
        "evening": {"trigger": "time", "time": "22:00:00", "position": 0},
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], bad)
    assert result["errors"] == {"base": "open_after_close"}
    bad = {
        "morning": {"trigger": "helper", "position": 100},
        "evening": SCHEDULE["evening"],
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], bad)
    assert result["errors"] == {"base": "helper_required"}


def _entry(hass, **options):
    entry = MockConfigEntry(domain=DOMAIN, title="W", data={"covers": ["cover.a"]}, options=options)
    entry.add_to_hass(hass)
    return entry


async def _open_option(hass, entry, step):
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


async def test_options_heat_and_prefill(hass):
    first = _entry(hass, heat_entity="binary_sensor.need_shade", min_interval=45)
    second = _entry(hass)
    with patch(SETUP, return_value=True):
        result = await _open_option(hass, second, "heat")
        assert result["step_id"] == "heat"
        keys = {str(k): k for k in result["data_schema"].schema}
        assert keys["heat_entity"].description["suggested_value"] == "binary_sensor.need_shade"

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "heat_enabled": True,
                "heat_entity": "binary_sensor.need_shade",
                "heat_azimuth_start": 120,
                "heat_azimuth_stop": 250,
                "heat_position": 30,
            },
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert second.options["heat_enabled"] is True
    assert second.options["heat_azimuth_start"] == 120
    assert first.options["min_interval"] == 45


async def test_options_heat_validation(hass):
    entry = _entry(hass)
    result = await _open_option(hass, entry, "heat")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"heat_enabled": True, "heat_position": 30}
    )
    assert result["errors"] == {"base": "heat_entity_required"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"heat_enabled": True, "heat_entity": "binary_sensor.x", "heat_position": 30},
    )
    assert result["errors"] == {"base": "azimuth_required"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "heat_enabled": True,
            "heat_entity": "binary_sensor.x",
            "heat_azimuth_start": 90,
            "heat_azimuth_stop": 90,
            "heat_position": 30,
        },
    )
    assert result["errors"] == {"base": "same_azimuth"}


async def test_options_christmas(hass):
    entry = _entry(hass)
    with patch(SETUP, return_value=True):
        result = await _open_option(hass, entry, "christmas")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "xmas_enabled": True,
                "xmas_entity": "input_boolean.xmas",
                "xmas_lights": ["light.star"],
                "xmas_override_morning": True,
                "xmas_override_evening": False,
            },
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["xmas_lights"] == ["light.star"]
    assert entry.options["xmas_override_evening"] is False
    assert "xmas_position" not in entry.options


async def test_options_schedule_keeps_other_options_and_replaces_schedule(hass):
    entry = _entry(hass, heat_enabled=True, close_trigger="time", close_time="21:00:00")
    with patch(SETUP, return_value=True):
        result = await _open_option(hass, entry, "schedule")
        result = await hass.config_entries.options.async_configure(result["flow_id"], SCHEDULE)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["heat_enabled"] is True
    assert entry.options["close_time"] == "22:00:00"
    assert entry.options["open_offset"] == 10


async def test_reconfigure(hass):
    entry = _entry(hass)
    with patch(SETUP, return_value=True):
        result = await entry.start_reconfigure_flow(hass)
        assert result["step_id"] == "reconfigure"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"name": "Renamed", "covers": ["cover.a", "cover.c"]}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.title == "Renamed"
    assert entry.data["covers"] == ["cover.a", "cover.c"]
