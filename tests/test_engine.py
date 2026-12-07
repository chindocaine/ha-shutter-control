"""Unit tests for the pure decision logic."""

from datetime import UTC, datetime, time, timedelta

import pytest

from custom_components.shutter_control.engine import (
    Phase,
    apply_clamps,
    azimuth_in_range,
    decide_phase,
    heat_move_ready_at,
    in_quiet_period,
    is_heat_move,
    is_heat_transition,
)

TZ = UTC


def at(h: int, m: int = 0) -> datetime:
    return datetime(2026, 12, 7, h, m, tzinfo=TZ)


OPEN, CLOSE = at(7), at(22)


def phase(now, heat=False, in_range=False, morning=False, evening=False):
    return decide_phase(
        now=now,
        open_at=OPEN,
        close_at=CLOSE,
        heat_wanted=heat,
        sun_in_range=in_range,
        hold_morning=morning,
        hold_evening=evening,
    )


@pytest.mark.parametrize(
    ("az", "start", "stop", "expected"),
    [
        (180, 120, 250, True),
        (120, 120, 250, True),
        (250, 120, 250, True),
        (100, 120, 250, False),
        (300, 120, 250, False),
        (350, 330, 30, True),
        (10, 330, 30, True),
        (180, 330, 30, False),
    ],
)
def test_azimuth(az, start, stop, expected):
    assert azimuth_in_range(az, start, stop) is expected


def test_clamps():
    assert apply_clamps(at(5, 30), time(7), None) == at(7)
    assert apply_clamps(at(9, 30), None, time(9)) == at(9)
    assert apply_clamps(at(8), time(7), time(9)) == at(8)
    assert apply_clamps(at(8), None, None) == at(8)


def test_night_and_day():
    assert phase(at(3)) == Phase.NIGHT
    assert phase(at(12)) == Phase.DAY
    assert phase(at(23)) == Phase.NIGHT
    assert phase(OPEN) == Phase.DAY
    assert phase(CLOSE) == Phase.NIGHT


def test_heat_needs_both_conditions():
    assert phase(at(12), heat=True, in_range=True) == Phase.DAY_HEAT
    assert phase(at(12), heat=True, in_range=False) == Phase.DAY
    assert phase(at(12), heat=False, in_range=True) == Phase.DAY


def test_heat_at_open_goes_directly_to_heat():
    assert phase(OPEN, heat=True, in_range=True) == Phase.DAY_HEAT


def test_heat_ignored_at_night():
    assert phase(at(23), heat=True, in_range=True) == Phase.NIGHT


def test_christmas_hold_morning_and_evening_are_independent():
    assert phase(at(5), morning=True) == Phase.CHRISTMAS_HOLD
    assert phase(at(5), evening=True) == Phase.NIGHT
    assert phase(at(23), evening=True) == Phase.CHRISTMAS_HOLD
    assert phase(at(23), morning=True) == Phase.NIGHT


def test_christmas_never_affects_daytime():
    assert phase(at(12), morning=True, evening=True) == Phase.DAY
    assert phase(at(12), heat=True, in_range=True, morning=True) == Phase.DAY_HEAT


def test_lights_off_exactly_at_open_time_stays_open():
    # Lights were on (hold), then both lights-off and the open time are reached.
    assert phase(OPEN, morning=False) == Phase.DAY


def test_empty_day_when_open_not_before_close():
    result = decide_phase(
        now=at(12),
        open_at=at(20),
        close_at=at(10),
        heat_wanted=False,
        sun_in_range=False,
        hold_morning=False,
        hold_evening=False,
    )
    assert result == Phase.NIGHT


def test_heat_transitions():
    assert is_heat_transition(Phase.DAY, Phase.DAY_HEAT)
    assert is_heat_transition(Phase.DAY_HEAT, Phase.DAY)
    assert not is_heat_transition(Phase.NIGHT, Phase.DAY_HEAT)
    assert not is_heat_transition(Phase.DAY_HEAT, Phase.NIGHT)
    assert is_heat_move(Phase.NIGHT, Phase.DAY_HEAT)
    assert is_heat_move(Phase.DAY_HEAT, Phase.DAY)
    assert not is_heat_move(Phase.NIGHT, Phase.DAY)


def test_quiet_period():
    interval = timedelta(minutes=30)
    assert not in_quiet_period(at(21, 29), CLOSE, interval)
    assert in_quiet_period(at(21, 30), CLOSE, interval)
    assert in_quiet_period(at(21, 59), CLOSE, interval)
    assert not in_quiet_period(at(22), CLOSE, interval)
    assert not in_quiet_period(at(21, 45), CLOSE, timedelta(0))


def test_heat_move_ready_at():
    interval = timedelta(minutes=30)
    assert heat_move_ready_at(None, interval) is None
    assert heat_move_ready_at(at(10), interval) == at(10, 30)
    assert heat_move_ready_at(at(10), timedelta(0)) is None
