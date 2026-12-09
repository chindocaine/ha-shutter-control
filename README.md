# Shutter Control

A small Home Assistant integration that automates roller shutters (built for Shelly 2PM in cover mode, but any `cover` entity works). One config entry per window, or per group of identical windows. Everything is set up in the UI.

Requires a current Home Assistant release (2026.10 or newer).

## What it does

| Feature | Behavior |
|---|---|
| **Open in the morning, close in the evening** | Trigger by sunrise, sunset, a fixed time, or a time helper (`input_datetime` / `time` / `sensor`, e.g. a template sensor). Sun triggers support an offset and optional "not earlier / not later than" limits. Open and closed positions are percentages. |
| **Heat protection** | While your "block the sun" helper is on **and** the sun's azimuth is within the window's range, the shutter moves to the heat position. Only active between opening and closing. If it's already needed at opening time, the shutter goes straight to the heat position. |
| **Christmas lights** | While Christmas mode is on and any assigned light is on, the shutter stays open. Per window you can choose whether this overrides the morning opening and/or the evening closing, and use an optional separate position. Alternatively, set a fixed start and end time (for lights on a classic timer switch): while Christmas mode is on, the shutter opens at the start time instead of the open time and stays open after closing until the end time (same day, so before midnight). Windows with neither lights nor times ignore Christmas mode. |
| **Manual control** | Always possible, via the Shelly buttons or Home Assistant. The automation only moves a shutter when its *target changes* (a time is reached, the sun enters or leaves the range, a light goes off, ...). A manual position therefore stays until the next such change. |
| **Automation switch** | Per window. Off = fully manual. Turning it on applies the current target immediately. |

## Install

1. In HACS, add this repository as a custom repository (type: Integration), then install **Shutter Control**. Or copy `custom_components/shutter_control` into your Home Assistant `config/custom_components` folder.
2. Restart Home Assistant.
3. **Settings > Devices & services > Add integration > Shutter Control**.

## Setup

1. Enter a name and pick one or more cover entities. Covers in the same entry always move together.
2. Choose the morning and evening trigger and the positions. Defaults: open at sunrise (100 %), close at sunset (0 %).

Fine-tune later with **Configure** on the entry:

- **Schedule and positions**: triggers, offsets, limits, positions.
- **Heat protection**: helper entity, azimuth start/stop (may wrap through north, e.g. 330 to 30), heat position.
- **Christmas**: Christmas mode helper, lights or fixed start/end times, morning/evening override, optional position.
- **Advanced**: minimum time between heat moves, offline-cover cutoff, sun entity.

When you add a second entry, shared values (heat helper, Christmas helper, advanced values) are pre-filled from the most recently created entry.

## Entities (per entry)

| Entity | Purpose |
|---|---|
| `switch` Automation | On = automation active. Off = fully manual. |
| `sensor` Mode | `night`, `day`, `heat_protection`, `christmas_hold`, or `disabled`. Attributes: `manual_override`, `target_mode`, `delayed_until`. |
| `sensor` Next change | When the next open/close time is reached (diagnostic). |
| `button` Apply now | Moves the covers to what the automation wants right now, e.g. to return to automation after a manual move. |

## Details worth knowing

- **Percentages:** 0 % is closed, 100 % is open. The Shelly must be calibrated so it reports and accepts positions. Covers without position support are sent open/close (50 % or more means open).
- **Flap protection:** moves between "day" and "heat protection" are spaced at least 30 minutes apart (configurable). The same value is a quiet period before the evening close: no heat moves in that last stretch, so the shutter doesn't move right before closing. Scheduled opening/closing and Christmas moves are never delayed.
- **Settle delay:** after any change, the controller waits about 5 seconds and evaluates once. This prevents a close-and-reopen when, for example, the lights go off exactly at sunrise.
- **Restarts:** the last applied phase is stored. If a trigger was missed while Home Assistant was down, it is applied at startup. A brand-new entry does not move anything until the next change.
- **Offline covers:** if a cover is unavailable when a move is due, the move is applied when it returns, unless it's older than the configured cutoff (2 hours by default).
- **Open before close:** the open time must be before the close time on the same day. Closing after midnight is not supported.

## Development

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component ruff
.venv/bin/python -m pytest
.venv/bin/ruff check . && .venv/bin/ruff format .
```

The decision logic lives in `engine.py` (pure functions, unit tested); `controller.py` wires it to Home Assistant. See [PLAN.md](PLAN.md) for the design notes.

## License

See [LICENSE](LICENSE).
