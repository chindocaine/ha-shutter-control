# Shutter Control: Home Assistant Integration Plan

A small, opinionated custom integration that automates roller shutters (Shelly 2PM in cover mode, but any `cover` entity works). One config entry per window or window group, with simple setup and no feature bloat.

Status: **v0.1.0 implemented** (engine, controller, config/options/reconfigure flows, entities, EN/DE translations, tests). Next step is a field test on real Shellys. All open questions are resolved, see section 6.

---

## 1. Goals and non-goals

### Goals
1. Open in the morning and close in the evening, using a fixed time, a time helper, or sunrise/sunset with an offset and optional earliest/latest limits. Targets are percentages, not just open/closed.
2. Heat protection: while the sun is within a per-window azimuth range *and* an external binary helper says "block the sun", move to a configurable heat position.
3. Christmas hold: keep the shutter open while Christmas mode is on and any assigned light is on, with separate switches to override the morning opening and/or the evening closing.
4. Manual control always wins. The automation never fights a manual position. It only acts when its *computed target changes*.
5. Per-window kill switch that makes the shutter fully manual.
6. One entry per window, with the option to put several identical windows into one entry.
7. Setup in about 30 seconds: sensible defaults, advanced options only in the options flow.

### Non-goals (deliberately left out)
- Sun elevation, tilt/slat angles, or in-between "smart" positions.
- Computing whether heat protection is needed (your existing helper does that).
- Weather, presence, or window-contact logic.
- Any YAML configuration. Everything is done in the UI.

---

## 2. Core concept: a tiny state machine

For each entry we compute one **phase** from the current inputs. The phase maps to a position. The controller moves the covers **only when the phase changes**. This is what makes manual override work without any special override bookkeeping.

| Phase | When | Target position |
|---|---|---|
| `night` | before open time or after close time, and no Christmas hold | **Night position** (default 0 %) |
| `christmas_hold` | it would be `night`, but Christmas mode is on, at least one assigned light is on, and the matching override applies (see below) | **Christmas position** (defaults to the open position) |
| `day_heat` | between open and close time, heat input is on, and sun azimuth is within [start, stop] | **Heat position** (default 30 %) |
| `day` | between open and close time, otherwise | **Open position** (default 100 %) |
| `disabled` | automation switch is off | none (no movement at all) |

Decision order:

```
if automation switch off          -> disabled (do nothing)
if now is outside [open, close)   -> christmas_hold if (mode on and any light on and the
                                       override for this part of the night is enabled) else night
else (daytime)                    -> day_heat if (heat input on and azimuth in range) else day
```

### Christmas hold: morning and evening overrides
The night is split in two parts, and each has its own per-window option:

- **Evening part** (after the close time): hold applies only if **"Override evening closing"** is enabled. Lights on at close time keep the shutter open, and it closes once the lights go off.
- **Morning part** (before the open time): hold applies only if **"Override morning opening"** is enabled. Lights switching on open a closed shutter early, and it closes again when they go off, unless the open time has been reached by then. If the lights go off at (or within seconds of) the open time, the shutter simply stays open: it must never close and reopen. See the settle delay in section 5.2.

The Christmas hold only ever *extends* the normal daytime opening period. At the open time the normal **open position** takes over, even if a different Christmas position was in use.

If Christmas mode is on but a window has **no lights assigned**, the Christmas logic is ignored for that window.

### What counts as "a change is triggered"
Any event that makes the computed phase differ from the last *applied* phase:

- The open or close time is reached.
- A time helper or the Christmas mode or light entities change state.
- The heat input toggles while the sun is in range.
- The sun azimuth crosses the start or stop value.
- The automation switch is turned back on (see section 6).

If an event does not change the phase (for example, the heat input flips while the sun is not on that window), nothing moves. A manually set position therefore stays until the next real phase change.

### Walk-through of a typical day (summer)

```
      night            day              day_heat           day         night
 |-------------|---------------|---------------------|-----------|-------------|
0:00       sunrise+0     sun enters 140°        sun leaves 250°   22:00        24:00
 closed (0%)   open (100%)    heat pos (30%)      open (100%)      closed (0%)
                               (only if heat helper is ON)
```

### Walk-through of a Christmas evening

(Both overrides enabled in this example.)

```
 day (open) -> 22:00 close time: lights still on -> christmas_hold (stays open)
            -> 23:30 lights turn off              -> night (closes)
            -> 05:30 lights turn on (morning)     -> christmas_hold (opens)
            -> 07:00 open time                    -> day (stays open, no movement)
```

---

## 3. Configuration model (per entry)

| Section | Setting | Default | Notes |
|---|---|---|---|
| Basics | Name | none | Used for device and entity names |
| | Covers | none | `cover` entity selector, **multiple**. All move together |
| Morning | Trigger type | Sunrise | `Sunrise` / `Sunset` / `Fixed time` / `Time helper` |
| | Offset (minutes) | 0 | Only for sun triggers, range -180..+180 |
| | Earliest time | none | Optional clamp, for example "not before 07:00". Applies to sun triggers |
| | Latest time | none | Optional clamp, for example "not after 09:00". Applies to sun triggers |
| | Fixed time | none | `TimeSelector` |
| | Time helper | none | `input_datetime` (time or date+time) or `time` entity. Only the time part is used |
| Evening | same fields as morning | Sunset | |
| Positions | Open position | 100 % | Used for `day` and `christmas_hold` |
| | Night position | 0 % | |
| Heat protection | Enabled | off | Whole section optional |
| | Heat input | none | `binary_sensor` / `input_boolean` / `switch` |
| | Sun starts hitting at (azimuth °) | none | 0..360 |
| | Sun stops hitting at (azimuth °) | none | Range may wrap through north (for example 330 to 30) |
| | Heat position | 30 % | |
| Christmas | Enabled | off | Whole section optional |
| | Christmas mode entity | none | Your binary helper |
| | Lights | none | `light` / `switch`, multiple. Hold while **any** is on. No lights = Christmas logic ignored |
| | Override morning opening | on | Lights on before the open time open the shutter early |
| | Override evening closing | on | Lights on at/after the close time keep the shutter open |
| | Christmas position | open position | Optional, 0..100 % |
| Advanced | Minimum time between heat-protection moves | 30 min | Protects the motor from flapping inputs. The same value also defines the quiet period before the evening close, see section 5.2 |
| | Drop pending moves older than | 2 h | For covers that were offline, see section 6 |
| | Sun entity | `sun.sun` | Rarely changed |

### Entities created per entry (one device per entry)

| Entity | Type | Purpose |
|---|---|---|
| Automation | `switch` | On = automation active. Off = fully manual. State is restored across restarts |
| Mode | `sensor` (enum) | `night`, `day`, `heat_protection`, `christmas_hold`, `disabled`. Attribute `manual_override` is true if the covers were moved by hand since the last automatic move |
| Next change | `sensor` (timestamp, diagnostic) | When the next time-based trigger fires |
| Apply now | `button` | Re-applies the current phase target, which is the easy way to "return to automation" after a manual move |

---

## 4. Mockups

### 4.1 Add integration: step 1 (basics)

```
┌──────────────────────────────────────────────────┐
│  Add Shutter Control                          ✕  │
├──────────────────────────────────────────────────┤
│  Name                                            │
│  ┌────────────────────────────────────────────┐  │
│  │ South side windows                         │  │
│  └────────────────────────────────────────────┘  │
│                                                  │
│  Covers (one or more windows)                    │
│  ┌────────────────────────────────────────────┐  │
│  │ [Living room left ✕] [Living room right ✕] │  │
│  └────────────────────────────────────────────┘  │
│                                                  │
│                                  [ Submit ]      │
└──────────────────────────────────────────────────┘
```

### 4.2 Add integration: step 2 (schedule, all on one screen)

```
┌──────────────────────────────────────────────────┐
│  Schedule                                     ✕  │
├──────────────────────────────────────────────────┤
│  ▼ Morning: open                                 │
│    Trigger          [ Sunrise              ▾ ]   │
│    Offset (min)     [ 0                      ]   │
│    Earliest / latest[ 07:00 ] / [ --:-- ]        │
│    Fixed time       [ --:--                  ]   │
│    Time helper      [ (none)               ▾ ]   │
│    Position (%)     [ 100 ]                      │
│                                                  │
│  ▼ Evening: close                                │
│    Trigger          [ Fixed time           ▾ ]   │
│    Offset (min)     [ 0                      ]   │
│    Earliest / latest[ --:-- ] / [ --:-- ]        │
│    Fixed time       [ 22:00                  ]   │
│    Time helper      [ (none)               ▾ ]   │
│    Position (%)     [ 0   ]                      │
│                                                  │
│  Offset and earliest/latest apply to sun         │
│  triggers. Other fields are used only when       │
│  they match the selected trigger.                │
│                                  [ Submit ]      │
└──────────────────────────────────────────────────┘
```

The entry is created after this step with working defaults. Heat protection and Christmas are added later via **Configure**.

### 4.3 Options menu (Configure button on the entry)

```
┌──────────────────────────────────────────────────┐
│  South side windows: Configure                ✕  │
├──────────────────────────────────────────────────┤
│   ›  Schedule and positions                      │
│   ›  Heat protection            (off)            │
│   ›  Christmas                  (off)            │
│   ›  Advanced                                    │
└──────────────────────────────────────────────────┘
```

Changing the covers or the name uses the standard **Reconfigure** flow.

**Pre-fill:** when adding a second or later entry, the heat helper, Christmas mode helper, sun entity and advanced values default to those of the most recently created entry. Everything stays editable.

### 4.4 Options: heat protection

```
┌──────────────────────────────────────────────────┐
│  Heat protection                              ✕  │
├──────────────────────────────────────────────────┤
│  [x] Enable heat protection                      │
│                                                  │
│  Block-the-sun helper                            │
│  [ binary_sensor.sun_blocking_needed         ▾ ] │
│                                                  │
│  Sun starts hitting the window at (azimuth)      │
│  [ 120 ] °                                       │
│  Sun stops hitting the window at (azimuth)       │
│  [ 250 ] °                                       │
│                                                  │
│  Heat position   [ 30 ] %                        │
│  (0 = closed, 100 = open)                        │
│                                                  │
│                                  [ Submit ]      │
└──────────────────────────────────────────────────┘
```

### 4.5 Options: Christmas

```
┌──────────────────────────────────────────────────┐
│  Christmas                                    ✕  │
├──────────────────────────────────────────────────┤
│  [x] Keep shutters open while lights are on      │
│                                                  │
│  Christmas mode helper                           │
│  [ input_boolean.christmas_mode (pre-filled) ▾ ] │
│                                                  │
│  Lights in this window                           │
│  [ light.window_star ✕ ] [ switch.fairy_lights ✕]│
│                                                  │
│  [x] Override morning opening                    │
│  [x] Override evening closing                    │
│  Christmas position (optional)  [ ____ ] %       │
│  Empty = use the open position                   │
│                                                  │
│                                  [ Submit ]      │
└──────────────────────────────────────────────────┘
```

### 4.6 Device page

```
┌──────────────────────────────────────────────────┐
│  South side windows                              │
│  Shutter Control · 2 covers                      │
├──────────────────────────────────────────────────┤
│  Controls                                        │
│   Automation            [ ON  ●────  ]           │
│   Apply now             [ Press ]                │
│                                                  │
│  Sensors                                         │
│   Mode                  Heat protection          │
│     manual_override: false                       │
│                                                  │
│  Diagnostic                                      │
│   Next change           Today 20:48              │
└──────────────────────────────────────────────────┘
```

---

## 5. Technical design

### 5.1 Repository layout

```
ha-shutter-control/
├── custom_components/shutter_control/
│   ├── __init__.py          # setup/unload, runtime_data
│   ├── manifest.json        # config_flow: true, integration_type: service, iot_class: calculated
│   ├── const.py
│   ├── model.py             # typed config dataclass, Phase enum
│   ├── engine.py            # PURE functions: schedule resolution + decide_phase(); no HA imports
│   ├── controller.py        # listeners, timers, applies targets, retry, manual detection
│   ├── config_flow.py       # ConfigFlow, reconfigure flow, OptionsFlow
│   ├── entity.py            # base entity and device info
│   ├── switch.py
│   ├── sensor.py
│   ├── button.py
│   ├── diagnostics.py
│   ├── icons.json
│   └── translations/
│       ├── en.json          # American English
│       └── de.json          # German
├── tests/
├── hacs.json
├── README.md
└── PLAN.md
```

CI is intentionally out of scope for now. `ruff`, `mypy` and `pytest` are run locally.

### 5.2 Key implementation decisions

- **Pure engine, thin controller.** `engine.py` takes plain values (now, open time, close time, flags, azimuth) and returns a phase. It's trivial to unit test exhaustively, including azimuth wraparound and midnight edge cases.
- **Event-driven, no polling.** Use HA event helpers:
  - `async_track_point_in_time` for the next open/close moment, recomputed after each fire and on config or helper changes.
  - `async_track_sun_event` for sunrise/sunset with offset, or compute the sun time from `sun.sun` attributes `next_rising`/`next_setting`.
  - `async_track_state_change_event` for the heat input, Christmas mode, lights, time helpers, and `sun.sun` (azimuth).
- **Entry runtime data** via `ConfigEntry.runtime_data` (typed), listeners registered through `entry.async_on_unload`.
- **Options flow** uses the reload-on-change variant so listeners are rebuilt from scratch. This is simple and robust.
- **Persistence.** A small `Store` per entry holds `last_applied_phase`. On HA start, if the computed phase differs from the stored one, apply it (this catches up on a missed sunrise during a restart). If there is no stored phase (first setup), record it and do **not** move anything (see section 6).
- **Commands.** Call `cover.set_cover_position` with parallel service calls (`blocking=False`). Fall back to `open_cover`/`close_cover` if a cover does not support positions. Skip covers already within about 2 % of the target.
- **Unavailable covers.** If a cover is unavailable at trigger time, keep a pending target and apply it when the cover comes back, but only if the phase has not changed again.
- **Rate limiting.** The "minimum time between heat-protection moves" setting (default 30 min, call it `T`) applies only to transitions between `day` and `day_heat`. Such a transition is delayed (not dropped) until `T` has passed since the last automatic move. The latest phase always wins when the delay expires. Schedule-driven and Christmas-driven transitions are never delayed.
- **Quiet period before the evening close.** In the last `T` minutes before the resolved close time (for example 21:30 to 22:00 with a 22:00 close), no heat-protection transitions happen in either direction. If heat protection is active, the shutter stays at the heat position until the close. If it is not, it stays open. A heat transition that was pending when the quiet period starts is dropped.
- **Settle delay (about 5 seconds).** Trigger events are coalesced: after any event the controller waits a few seconds, then computes the phase once from the current state. This prevents flapping when two inputs change at nearly the same moment, for example the lights turning off at the exact sunrise that opens the shutter. Additionally, the controller skips a move when the target position is already within tolerance of the cover's current position, so `christmas_hold` to `day` with identical positions does nothing at all.
- **Sun clamps.** For sun triggers: `effective = min(max(sun_time + offset, earliest), latest)`, each clamp optional.
- **Pre-fill.** The config flow reads the most recently created entry of this domain and uses its shared values as form defaults.
- **Pending moves.** A pending target for an offline cover is applied when it returns, but dropped if older than the configured cutoff (default 2 h).
- **Manual-override detection (informational only).** Nothing in the control logic depends on it. It only feeds the `manual_override` attribute. A cover is "busy" from our command until it reports stopped near the target (timeout about 3 minutes). Movement outside that window counts as manual. Context IDs are not reliable here because Shelly pushes position updates with a new context, so this needs verification on real hardware.
- **Azimuth.** Read it from `sun.sun`. Wraparound range check: if `start <= stop`, in-range means `start <= az <= stop`. Otherwise it means `az >= start or az <= stop`. We need to verify how often `sun.sun` updates its azimuth. If it is too coarse, add a 1-minute timer that reads the attribute.
- **Validation.** The flow rejects: no covers, a trigger type without its required field, open time not before close time (checked on the resolved example day, warned for sun-based), identical start/stop azimuth, heat or Christmas enabled without their entities.
- **Quality bar.** Typed code (`mypy --strict`) and `ruff`, run locally. Follow the Home Assistant integration quality scale where it is cheap (config flow tests, entity unique IDs, `has_entity_name`, translations, diagnostics). No CI for now.
- **Naming.** Domain `shutter_control`, display name "Shutter Control".
- **Translations.** `translations/en.json` (American English) and `translations/de.json`. Custom integrations do not need a `strings.json`.
- **Latest HA only.** `hacs.json` sets the minimum HA version to the current release. We use current APIs (`runtime_data`, `OptionsFlowWithReload`, `section`, `reconfigure` step) with no compat shims.

### 5.3 Testing strategy

- **Unit tests (engine):** table-driven. Fixed/sun/helper triggers, offsets, earliest/latest clamps, azimuth wraparound, every phase transition, Christmas edge cases (lights on at close time, lights off later, lights on before open time, each override on and off, no lights assigned, lights off exactly at the open time, quiet period before the close).
- **Integration tests** (`pytest-homeassistant-custom-component`): fake `cover` entities, time travel, state changes on helpers. Cover these cases:
  - Manual move is not overridden until the next phase change.
  - Switch off blocks everything.
  - Restart catch-up (stored vs computed phase).
  - Offline cover gets the pending target when it returns.
  - Multi-cover entry.
  - Config and options flows, including validation errors.
- **Field test:** run against the real Shellys for a few days, with a debug log of every phase decision.

### 5.4 Milestones

| # | Milestone | Status |
|---|---|---|
| M0 | Scaffolding: manifest, local lint/type/test tooling | Done (`ruff`, `mypy --strict`, `pytest` all clean). Dev container skipped, not needed |
| M1 | `engine.py` with full unit tests | Done |
| M2 | Config flow + options flow + translations | Done, with flow tests |
| M3 | Controller: listeners, apply, persistence, retry, rate limit | Done, with integration tests |
| M4 | Entities: switch, mode sensor, next-change sensor, button | Done |
| M5 | Diagnostics, English + German translations, README, HACS metadata | Done |
| M6 | Field test on real Shelly 2PMs, fix findings | **Open** |

### Still open

- [ ] Field test on real hardware (M6).
- [ ] Verify how often `sun.sun` updates its azimuth. If it's too coarse, add a 1-minute timer.
- [ ] Verify manual-override detection with real Shelly position updates (informational attribute only).
- [ ] Boot a real HA instance and click through the UI once, including the German translation.
- [ ] Run `hassfest` (not run so far; CI is out of scope, so a one-off manual run).
- [ ] Nice-to-have, not built: options menu hints like "(off)" next to Heat protection and Christmas, a flow warning for sun-based open/close times that end up in the wrong order (the controller only logs a warning), README screenshots, brand icon.

---

## 6. Decisions and remaining questions

### Decisions (from your answers)

| Topic | Decision |
|---|---|
| No lights assigned | Christmas logic is ignored for that window |
| Christmas overrides | Two per-window options, "Override morning opening" and "Override evening closing" |
| Christmas position | Optional. Defaults to the open position |
| Heat vs. Christmas | Never conflict. Heat only in the day phase, Christmas only in the night phase |
| Takeover | First setup: record the phase, don't move. Switch turned back on: apply the current target immediately |
| Flap protection | Default 30 minutes, applies **only** to `day` <-> `day_heat` moves. Additionally, no heat moves in the last 30 minutes before the evening close (the same value is used for both) |
| Sun clamps | In scope: optional earliest/latest time for sun triggers only (fixed times and helpers are already exact) |
| Quiet period | Reuses the 30-minute value. No quiet period after the morning open. Heat already needed at opening: go straight to the heat position (never closed -> open -> heat) |
| Morning override end | Lights off before the open time close the shutter again. Lights off at the open time must leave it open, with no movement |
| Christmas position | Only extends the daytime opening period. At the open time the normal open position takes over |
| Weekday/weekend | No extra logic, handled by your time helpers |
| Manual override | No timeout. Lasts until the next phase change (a timeout may come in a later version) |
| Calibration | Shellys are calibrated, percent positions are accurate, no tilt control |
| Pre-fill | Later entries pre-fill shared values from the most recent entry |
| Offline covers | Retry when the cover returns, drop pending targets older than 2 hours |
| Name | Domain `shutter_control`, display name "Shutter Control" |
| Languages | English (American) and German |
| Distribution | Public GitHub repo, simple README, no CI for now |

### Remaining questions

None.
