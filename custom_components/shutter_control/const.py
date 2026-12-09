"""Constants for Shutter Control."""

from __future__ import annotations

DOMAIN = "shutter_control"

# Entry data
CONF_COVERS = "covers"

# Trigger kinds
TRIGGER_SUNRISE = "sunrise"
TRIGGER_SUNSET = "sunset"
TRIGGER_TIME = "time"
TRIGGER_HELPER = "helper"
TRIGGER_KINDS = [TRIGGER_SUNRISE, TRIGGER_SUNSET, TRIGGER_TIME, TRIGGER_HELPER]

# Schedule options. Per-trigger keys are "<prefix>_<field>".
OPEN = "open"
CLOSE = "close"
FIELD_TRIGGER = "trigger"
FIELD_OFFSET = "offset"
FIELD_TIME = "time"
FIELD_HELPER = "helper"
FIELD_EARLIEST = "earliest"
FIELD_LATEST = "latest"
TRIGGER_FIELDS = (
    FIELD_TRIGGER,
    FIELD_OFFSET,
    FIELD_TIME,
    FIELD_HELPER,
    FIELD_EARLIEST,
    FIELD_LATEST,
)

CONF_OPEN_POSITION = "open_position"
CONF_NIGHT_POSITION = "night_position"

# Heat protection
CONF_HEAT_ENABLED = "heat_enabled"
CONF_HEAT_ENTITY = "heat_entity"
CONF_HEAT_AZIMUTH_START = "heat_azimuth_start"
CONF_HEAT_AZIMUTH_STOP = "heat_azimuth_stop"
CONF_HEAT_POSITION = "heat_position"

# Christmas
CONF_XMAS_ENABLED = "xmas_enabled"
CONF_XMAS_ENTITY = "xmas_entity"
CONF_XMAS_LIGHTS = "xmas_lights"
CONF_XMAS_OVERRIDE_MORNING = "xmas_override_morning"
CONF_XMAS_OVERRIDE_EVENING = "xmas_override_evening"
CONF_XMAS_POSITION = "xmas_position"
CONF_XMAS_START = "xmas_start"
CONF_XMAS_END = "xmas_end"

# Advanced
CONF_MIN_INTERVAL = "min_interval"  # minutes
CONF_PENDING_MAX_AGE = "pending_max_age"  # hours
CONF_SUN_ENTITY = "sun_entity"

# Defaults
DEFAULT_OPEN_POSITION = 100
DEFAULT_NIGHT_POSITION = 0
DEFAULT_HEAT_POSITION = 30
DEFAULT_MIN_INTERVAL = 30
DEFAULT_PENDING_MAX_AGE = 2
DEFAULT_SUN_ENTITY = "sun.sun"

# Behavior
SETTLE_SECONDS = 5
POSITION_TOLERANCE = 2
BUSY_TIMEOUT_SECONDS = 180

STORAGE_VERSION = 1
