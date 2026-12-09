"""Integration tests: controller behavior with fake covers."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.shutter_control.const import DOMAIN

BERLIN = ZoneInfo("Europe/Berlin")
COVER = "cover.window"
COVER2 = "cover.window_2"
SUN = "sun.test"
SET_POSITION = 15  # open | close | set_position | stop


def local(h: int, m: int = 0, s: int = 0) -> datetime:
    return datetime(2026, 12, 7, h, m, s, tzinfo=BERLIN)


@pytest.fixture
async def setup_env(hass, freezer):
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.config.latitude = 52.52
    hass.config.longitude = 13.4
    calls = async_mock_service(hass, "cover", "set_cover_position")
    yield calls
    for entry in hass.config_entries.async_entries(DOMAIN):
        await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


def set_cover(hass, entity_id=COVER, position=0):
    state = "closed" if position == 0 else "open"
    hass.states.async_set(
        entity_id, state, {"current_position": position, "supported_features": SET_POSITION}
    )


async def advance(hass, freezer, seconds: float):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def go_to(hass, freezer, when: datetime):
    """Move time forward to `when` and let the controller settle."""
    delta = (when - datetime.now(BERLIN)).total_seconds()
    assert delta >= 0, "cannot go back in time"
    # Step in chunks so timers fire in order.
    while delta > 0:
        step = min(delta, 600)
        await advance(hass, freezer, step)
        delta -= step
    await advance(hass, freezer, 6)


def make_entry(options=None, covers=(COVER,), **kwargs):
    base = {
        "open_trigger": "time",
        "open_time": "07:00:00",
        "close_trigger": "time",
        "close_time": "22:00:00",
        "sun_entity": SUN,
    }
    return MockConfigEntry(
        domain=DOMAIN,
        title="South",
        data={"covers": list(covers)},
        options={**base, **(options or {})},
        **kwargs,
    )


async def setup(hass, freezer, start: datetime, entry=None, position=0):
    freezer.move_to(start)
    set_cover(hass, position=position)
    entry = entry or make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, freezer, 6)
    return entry


def positions(calls):
    return [c.data["position"] for c in calls]


def mode(hass):
    return hass.states.get("sensor.south_mode")


async def test_first_setup_does_not_move(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(3))
    assert calls == []
    assert mode(hass).state == "night"


async def test_opens_at_open_time_and_closes_at_close_time(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(3))
    await go_to(hass, freezer, local(7))
    assert positions(calls) == [100]
    assert mode(hass).state == "day"
    set_cover(hass, position=100)
    await go_to(hass, freezer, local(22))
    assert positions(calls) == [100, 0]
    assert mode(hass).state == "night"


async def test_manual_move_is_kept_until_next_change(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(8), position=100)
    assert calls == []
    set_cover(hass, position=40)
    await hass.async_block_till_done()
    assert mode(hass).attributes["manual_override"] is True
    await go_to(hass, freezer, local(15))
    assert calls == []
    await go_to(hass, freezer, local(22))
    assert positions(calls) == [0]
    assert mode(hass).attributes["manual_override"] is False


async def test_switch_off_blocks_everything_and_on_applies_now(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(21), position=100)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.south_automation"}, blocking=True
    )
    assert mode(hass).state == "disabled"
    await go_to(hass, freezer, local(23))
    assert calls == []
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.south_automation"}, blocking=True
    )
    await hass.async_block_till_done()
    assert positions(calls) == [0]
    assert mode(hass).state == "night"


async def test_apply_now_button(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(12), position=100)
    set_cover(hass, position=30)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.south_apply_now"}, blocking=True
    )
    await hass.async_block_till_done()
    assert positions(calls) == [100]


async def test_skips_cover_already_at_target(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(3), position=0)
    set_cover(hass, position=1)  # within tolerance of the night target
    await go_to(hass, freezer, local(7))
    assert positions(calls) == [100]
    set_cover(hass, position=100)
    await go_to(hass, freezer, local(22))
    set_cover(hass, position=0)
    assert positions(calls) == [100, 0]


async def test_multiple_covers_move_together(hass, freezer, setup_env):
    calls = setup_env
    set_cover(hass, COVER2, 0)
    entry = make_entry(covers=(COVER, COVER2))
    await setup(hass, freezer, local(3), entry=entry)
    await go_to(hass, freezer, local(7))
    assert sorted(c.data["entity_id"] for c in calls) == [COVER, COVER2]


HEAT = {
    "heat_enabled": True,
    "heat_entity": "input_boolean.heat",
    "heat_azimuth_start": 120,
    "heat_azimuth_stop": 250,
    "heat_position": 30,
}


def set_sun(hass, azimuth):
    hass.states.async_set(SUN, "above_horizon", {"azimuth": azimuth})


async def test_heat_at_opening_goes_directly_to_heat_position(hass, freezer, setup_env):
    calls = setup_env
    set_sun(hass, 150)
    hass.states.async_set("input_boolean.heat", "on")
    await setup(hass, freezer, local(3), entry=make_entry(HEAT))
    await go_to(hass, freezer, local(7))
    assert positions(calls) == [30]
    assert mode(hass).state == "heat_protection"


async def test_heat_move_and_rate_limit(hass, freezer, setup_env):
    calls = setup_env
    set_sun(hass, 100)
    hass.states.async_set("input_boolean.heat", "on")
    await setup(hass, freezer, local(10), entry=make_entry(HEAT), position=100)
    assert calls == []
    set_sun(hass, 130)  # sun enters the range
    await hass.async_block_till_done()
    await advance(hass, freezer, 6)
    assert positions(calls) == [30]
    set_cover(hass, position=30)
    # helper turns off 10 minutes later: delayed until 30 minutes after the last heat move
    await advance(hass, freezer, 600)
    hass.states.async_set("input_boolean.heat", "off")
    await advance(hass, freezer, 6)
    assert positions(calls) == [30]
    assert mode(hass).attributes["delayed_until"] is not None
    await go_to(hass, freezer, local(10, 40))
    assert positions(calls) == [30, 100]
    assert mode(hass).state == "day"


async def test_no_heat_moves_in_quiet_period_before_close(hass, freezer, setup_env):
    calls = setup_env
    set_sun(hass, 100)
    hass.states.async_set("input_boolean.heat", "on")
    await setup(hass, freezer, local(21, 20), entry=make_entry(HEAT), position=100)
    await go_to(hass, freezer, local(21, 40))
    set_sun(hass, 130)
    await advance(hass, freezer, 10)
    assert calls == []
    await go_to(hass, freezer, local(22))
    assert positions(calls) == [0]


XMAS = {
    "xmas_enabled": True,
    "xmas_entity": "input_boolean.xmas",
    "xmas_lights": ["light.star"],
    "xmas_override_morning": True,
    "xmas_override_evening": True,
}


async def test_christmas_holds_evening_closing_until_lights_off(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    hass.states.async_set("light.star", "on")
    await setup(hass, freezer, local(21), entry=make_entry(XMAS), position=100)
    await go_to(hass, freezer, local(22))
    assert calls == []
    assert mode(hass).state == "christmas_hold"
    hass.states.async_set("light.star", "off")
    await advance(hass, freezer, 6)
    assert positions(calls) == [0]


async def test_christmas_evening_override_can_be_disabled(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    hass.states.async_set("light.star", "on")
    entry = make_entry({**XMAS, "xmas_override_evening": False})
    await setup(hass, freezer, local(21), entry=entry, position=100)
    await go_to(hass, freezer, local(22))
    assert positions(calls) == [0]


async def test_christmas_morning_lights_open_early_and_close_again(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    hass.states.async_set("light.star", "off")
    await setup(hass, freezer, local(5), entry=make_entry(XMAS))
    hass.states.async_set("light.star", "on")
    await advance(hass, freezer, 6)
    assert positions(calls) == [100]
    set_cover(hass, position=100)
    hass.states.async_set("light.star", "off")
    await advance(hass, freezer, 6)
    assert positions(calls) == [100, 0]


async def test_lights_off_at_open_time_leaves_shutter_open_without_moving(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    hass.states.async_set("light.star", "off")
    await setup(hass, freezer, local(5), entry=make_entry(XMAS))
    hass.states.async_set("light.star", "on")
    await advance(hass, freezer, 6)
    assert positions(calls) == [100]
    set_cover(hass, position=100)
    await go_to(hass, freezer, local(6, 59, 59))
    hass.states.async_set("light.star", "off")  # one second before the open time
    await go_to(hass, freezer, local(7, 1))
    assert positions(calls) == [100]
    assert mode(hass).state == "day"


async def test_christmas_without_lights_is_ignored(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    await setup(
        hass, freezer, local(21), entry=make_entry({**XMAS, "xmas_lights": []}), position=100
    )
    await go_to(hass, freezer, local(22))
    assert positions(calls) == [0]


async def test_christmas_position(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    hass.states.async_set("light.star", "off")
    await setup(hass, freezer, local(23), entry=make_entry({**XMAS, "xmas_position": 60}))
    hass.states.async_set("light.star", "on")
    await advance(hass, freezer, 6)
    assert positions(calls) == [60]
    set_cover(hass, position=60)
    await go_to(hass, freezer, local(23, 59, 59))
    await go_to(hass, freezer, datetime(2026, 12, 8, 7, 1, tzinfo=BERLIN))
    # Lights still on at the open time: the normal open position takes over.
    assert positions(calls) == [60, 100]


async def test_restart_catches_up_missed_open(hass, freezer, setup_env, hass_storage):
    calls = setup_env
    entry = make_entry(entry_id="abc")
    hass_storage[f"{DOMAIN}.abc"] = {
        "version": 1,
        "minor_version": 1,
        "key": f"{DOMAIN}.abc",
        "data": {"enabled": True, "applied_phase": "night"},
    }
    await setup(hass, freezer, local(7, 30), entry=entry)
    assert positions(calls) == [100]


async def test_offline_cover_gets_pending_move_when_back(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(3))
    hass.states.async_set(COVER, "unavailable")
    await go_to(hass, freezer, local(7))
    assert calls == []
    set_cover(hass, position=0)
    await hass.async_block_till_done()
    assert positions(calls) == [100]


async def test_offline_cover_pending_move_expires(hass, freezer, setup_env):
    calls = setup_env
    await setup(hass, freezer, local(3))
    hass.states.async_set(COVER, "unavailable")
    await go_to(hass, freezer, local(7))
    await go_to(hass, freezer, local(9, 30))
    set_cover(hass, position=0)
    await hass.async_block_till_done()
    assert calls == []


async def test_time_helper_trigger(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_datetime.morning", "08:30:00")
    entry = make_entry({"open_trigger": "helper", "open_helper": "input_datetime.morning"})
    await setup(hass, freezer, local(3), entry=entry)
    await go_to(hass, freezer, local(8, 30))
    assert positions(calls) == [100]


async def test_sunrise_offset_and_clamp(hass, freezer, setup_env):
    calls = setup_env
    # Dec 7 in Berlin: sunrise ~08:00 local. A "not earlier than 08:45" clamp must win.
    entry = make_entry(
        {
            "open_trigger": "sunrise",
            "open_offset": 0,
            "open_earliest": "08:45:00",
        }
    )
    await setup(hass, freezer, local(3), entry=entry)
    await go_to(hass, freezer, local(8, 40))
    assert calls == []
    await go_to(hass, freezer, local(8, 46))
    assert positions(calls) == [100]


XMAS_TIMED = {
    "xmas_enabled": True,
    "xmas_entity": "input_boolean.xmas",
    "xmas_start": "05:30:00",
    "xmas_end": "23:30:00",
}


async def test_christmas_fixed_end_holds_evening_until_end_time(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    await setup(hass, freezer, local(21), entry=make_entry(XMAS_TIMED), position=100)
    await go_to(hass, freezer, local(22, 1))
    assert calls == []
    assert mode(hass).state == "christmas_hold"
    await go_to(hass, freezer, local(23, 31))
    assert positions(calls) == [0]


async def test_christmas_fixed_start_opens_before_open_time(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "on")
    await setup(hass, freezer, local(5), entry=make_entry(XMAS_TIMED))
    await go_to(hass, freezer, local(5, 31))
    assert positions(calls) == [100]


async def test_christmas_fixed_times_ignored_when_mode_off(hass, freezer, setup_env):
    calls = setup_env
    hass.states.async_set("input_boolean.xmas", "off")
    await setup(hass, freezer, local(21), entry=make_entry(XMAS_TIMED), position=100)
    await go_to(hass, freezer, local(22, 1))
    assert positions(calls) == [0]
